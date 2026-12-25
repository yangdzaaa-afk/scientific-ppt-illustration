# SPDX-License-Identifier: MIT
"""An advanced generator is one editable scene object, not orphan slide shapes."""
from copy import deepcopy
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from edit_native import N, patch_pptx
from scene_baseline import seed_bundle
from scene_diff import compare_pptx, diff_scenes
from scene_registry import compiler_for_scene
from scene_update import UpdateRefused, apply_update, create_update_plan


def source_scene():
    return {'schema_version': 1, 'page': {'width': 400, 'height': 250},
            'parameters': {'rad': 20}, 'objects': [
                {'id': 'site', 'type': 'sphere_material', 'geometry': {
                    'frame': {'center': [80, 80], 'radius': 'rad + 2'},
                    'material': {'material': 'metal', 'base_rgb': 'BF956B'},
                    'appearance': {'kind': 'native_metal'}}},
                {'id': 'label_box', 'type': 'rect',
                 'geometry': {'x': 150, 'y': 80, 'width': 85, 'height': 30},
                 'style': {'fill': '995522'}}]}


def native_group(pptx):
    with ZipFile(pptx) as package:
        root = E.fromstring(package.read('ppt/slides/slide1.xml'))
    group = root.find('p:cSld/p:spTree/p:grpSp', N)
    assert group is not None and len(group.findall('p:sp', N)) >= 2
    return E.tostring(group, method='c14n'), group


def test_source_component_is_opaque_but_preserved_in_actual_candidate(tmp_path):
    scene = source_scene()
    base, out = tmp_path/'base.pptx', tmp_path/'out.pptx'
    compiler_for_scene(scene).compile(scene).canvas.save(base)
    revised = deepcopy(scene)
    revised['objects'][1]['style']['fill'] = 'A8D5E8'
    seed = seed_bundle(scene, base, tmp_path/'accepted', actor='tester', reason='generated figure')
    plan = create_update_plan(scene, revised, base, base, accepted_bundle=seed.path)
    assert [(x['scene_id'], x['operation']['fill_rgb']) for x in plan.payload['operations']] == [('label_box', 'A8D5E8')]
    apply_update(plan, out)
    assert native_group(out)[0] == native_group(base)[0]
    report = compare_pptx(base, out)
    assert report['unidentified_source_shapes'] == report['unidentified_edited_shapes'] == []
    assert report['manual_change_ids'] == ['label_box']


def test_changed_child_never_disappears_from_update_guard(tmp_path):
    scene = source_scene()
    base, edited = tmp_path/'base.pptx', tmp_path/'manual.pptx'
    compiler_for_scene(scene).compile(scene).canvas.save(base)
    _, group = native_group(base)
    child = group.find('p:sp/p:nvSpPr/p:cNvPr', N)
    patch_pptx(base, edited, [{'slide': 1, 'shape_id': int(child.get('id')), 'rename': 'manual name'}])
    manual = compare_pptx(base, edited)
    assert manual['manual_change_ids'] == ['site']
    assert 'native_component_contents' in next(r for r in manual['objects'] if r['scene_id'] == 'site')['fields']
    plan = create_update_plan(scene, scene, base, edited)
    assert plan.payload['status'] == 'blocked'
    with pytest.raises(UpdateRefused):
        apply_update(plan, tmp_path/'unsafe.pptx')
    assert not (tmp_path/'unsafe.pptx').exists()


def test_advanced_input_or_parameter_change_is_not_a_finite_recolor(tmp_path):
    scene = source_scene()
    base = tmp_path/'base.pptx'
    compiler_for_scene(scene).compile(scene).canvas.save(base)
    for revision in ('radius', 'material'):
        revised = deepcopy(scene)
        if revision == 'radius':
            revised['parameters']['rad'] = 18
        else:
            revised['objects'][0]['geometry']['material']['base_rgb'] = '113344'
        diff = diff_scenes(scene, revised)
        assert 'site' in diff['affected_ids']
        plan = create_update_plan(scene, revised, base, base)
        assert plan.payload['status'] == 'blocked'
        assert not plan.payload['operations']


def test_guard_refuses_rendered_adapters_and_honors_exact_font():
    scene = source_scene()
    scene['objects'][0]['type'] = 'rendered_structure'
    with pytest.raises(ValueError, match='built-in geometry adapter'):
        diff_scenes(scene, scene)  # refusal before renderer preparation
    scene = source_scene()
    scene['metadata'] = {'registry_sans_family': 'Definitely Not A Real Sans Typeface 9383'}
    with pytest.raises(ValueError, match='font'):
        diff_scenes(scene, scene)



def test_scientific_input_hash_on_atom_and_site_is_not_a_scene_identity(tmp_path):
    from periodic_structure import parse_poscar
    from structure_data import parse_xyz
    xyz = '3\nWater\nO 0 0 0\nH .8 .6 0\nH -.8 .6 0\n'
    bonds = {'schema': 'structure-bonds-v1', 'index_base': 1, 'bonds': [
        {'a': 1, 'b': 2, 'order': 1}, {'a': 1, 'b': 3, 'order': 1}]}
    poscar = 'Cubic example\n1\n3 0 0\n0 3 0\n0 0 3\nNa Cl\n1 1\nDirect\n0 0 0\n.5 .5 .5\n'
    structure = parse_xyz(xyz, bonds=bonds, length_unit='angstrom')
    crystal = parse_poscar(poscar)
    scene = source_scene()
    scene['page'] = {'width': 1200, 'height': 675}
    scene['objects'] = [
        {'id': 'water', 'type': 'ball_stick', 'geometry': {'structure': structure.record(),
         'camera': {'origin': [260, 260], 'scale': 75}, 'style': 'vesta', 'chemistry': 'organic'}},
        {'id': 'cell', 'type': 'periodic_structure', 'geometry': {'structure': crystal.record(),
         'camera': {'origin': [630, 240], 'scale': 42}, 'colors': {'Na': '9064C2', 'Cl': '67BC58'}}},
        scene['objects'][1]]
    revised = deepcopy(scene)
    revised['objects'][2]['style']['fill'] = 'CB9856'
    base, out = tmp_path/'scientific.pptx', tmp_path/'edited.pptx'
    compiler_for_scene(scene).compile(scene).canvas.save(base)
    plan = create_update_plan(scene, revised, base, base)
    assert plan.payload['status'] == 'ready'
    apply_update(plan, out)
    def component_xml(deck):
        with ZipFile(deck) as package:
            xml = E.fromstring(package.read('ppt/slides/slide1.xml'))
        return [E.tostring(node, method='c14n') for node in xml.xpath('./p:cSld/p:spTree/p:grpSp', namespaces=N)]
    original = component_xml(base)
    assert len(original) == 2 and original == component_xml(out)
    assert structure.source_sha256.encode() in original[0] and crystal.source_sha256.encode() in original[1]
    assert compare_pptx(base, out)['manual_change_ids'] == ['label_box']
