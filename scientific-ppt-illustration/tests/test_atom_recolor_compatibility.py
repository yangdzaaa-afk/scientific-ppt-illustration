# SPDX-License-Identifier: MIT
"""Real native atom emitters must support strict, local, reversible recoloring."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from edit_native import N, patch_pptx, read_inventory
from scene_compiler import SceneCompiler


def current_molecule(folder):
    data = json.loads((ROOT/'tests/fixtures/benzaldehyde-structure.json').read_text())
    scene = {'schema_version': 1, 'page': {'width': 960, 'height': 540}, 'objects': [{
        'type': 'ball_stick', 'id': 'molecule',
        'geometry': {'structure': data, 'camera': {'origin': [480, 270], 'scale': 100,
            'automatic_view': True}, 'style': 'vesta', 'chemistry': 'organic'}}]}
    compiled = SceneCompiler().compile(scene)
    deck = folder/'original.pptx'
    compiled.canvas.save(deck)
    return deck


def parts(deck):
    with ZipFile(deck) as z:
        members = {name: z.read(name) for name in z.namelist()}
    return E.fromstring(members.pop('ppt/slides/slide1.xml')), members


def canonical(node):
    return E.tostring(node, method='c14n', with_comments=True)


def test_current_cylinder_atom_recolors_only_target_and_restores_exact_native_xml(tmp_path):
    original = current_molecule(tmp_path)
    before, other = parts(original)
    initial = read_inventory(original)['slides'][0]['shapes']
    target = next(r for r in initial if r['metadata'].get('kind') == 'cylinder_bond_atom'
                  and r['metadata']['identity'] == 5)
    key = {'slide': 1, 'within': 'molecule', 'metadata': {'kind': 'cylinder_bond_atom', 'identity': 5}}
    changed = tmp_path/'changed.pptx'
    result = patch_pptx(original, changed, [{**key, 'atom_rgb': '007A84'}])['changes'][0]
    assert result['shape_id'] == target['shape_id'] and result['base_rgb'] == '007A84'
    assert {r['role'] for r in result['layers']} == {'base', 'diffuse', 'specular', 'rim'}
    after, unchanged = parts(changed)
    assert unchanged == other
    def mask(document):
        root = deepcopy(document)
        group, = root.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@id=$id]]', namespaces=N, id=str(target['shape_id']))
        group.getparent().remove(group)
        return canonical(root)
    assert mask(before) == mask(after)
    final = read_inventory(changed)['slides'][0]['shapes']
    assert [(r['bounds_emu'], r['metadata']) for r in initial] == [(r['bounds_emu'], r['metadata']) for r in final]
    restored = tmp_path/'restored.pptx'
    patch_pptx(changed, restored, [{**key, 'atom_rgb': result['previous_rgb']}])
    assert canonical(before) == canonical(parts(restored)[0])
    assert parts(restored)[1] == other


def test_manual_station_or_non_atom_cannot_be_silently_converted(tmp_path):
    original = current_molecule(tmp_path)
    key = {'slide': 1, 'within': 'molecule', 'metadata': {'kind': 'cylinder_bond_atom', 'identity': 5}}
    rows = read_inventory(original)['slides'][0]['shapes']
    target = next(r for r in rows if r['metadata'].get('kind') == 'cylinder_bond_atom' and r['metadata']['identity']==5)
    layer = next(r for r in rows if any(p['shape_id'] == target['shape_id'] for p in r['parent_path'])
                 and r['fill']['type']=='gradFill')
    manual = tmp_path/'manual.pptx'
    patch_pptx(original, manual, [{'slide': 1, 'shape_id': layer['shape_id'],
        'gradient_stops': [{'index': 2, 'rgb': 'AA3131'}]}])
    with pytest.raises(ValueError, match='manually edited'):
        patch_pptx(manual, tmp_path/'must-not-exist.pptx', [{**key, 'atom_rgb': '007A84'}])
    bond = next(r for r in rows if r['metadata'].get('kind') == 'cylinder_bond_side')
    with pytest.raises(ValueError, match='atom_rgb requires'):
        patch_pptx(original, tmp_path/'must-not-exist.pptx', [{'slide':1,'shape_id':bond['shape_id'],'atom_rgb':'007A84'}])
    assert not (tmp_path/'must-not-exist.pptx').exists()


def test_legacy_emitter_roundtrip_accepts_only_the_same_recipe_text(tmp_path, monkeypatch):
    import material_compiler
    from ball_stick_scene import AtomDisplay, BallStickCamera, emit_ball_stick, prepare_ball_stick
    from pptx_primitives import Canvas
    from structure_data import parse_xyz
    # Create a separate same-runtime legacy fixture, with CRLF as its recorded
    # recipe bytes. Never rewrite the shipped, validated Windows presentation.
    text = material_compiler.RECIPE_PATH.read_bytes().replace(b'\r\n', b'\n')
    recipe = tmp_path/'recipe.json'; recipe.write_bytes(text.replace(b'\n',b'\r\n'))
    monkeypatch.setattr(material_compiler, 'RECIPE_PATH', recipe)
    source = parse_xyz('1\nIsolated C display\nC 0 0 0\n',
                       bonds={'schema':'structure-bonds-v1','index_base':1,'bonds':[]},length_unit='angstrom')
    canvas = Canvas(400, 250)
    emit_ball_stick(canvas,'legacy',prepare_ball_stick(source,BallStickCamera(origin=(180,120),scale=100),
        [AtomDisplay(1,.28,'94A3B2','matte-polymer')]))
    deck = tmp_path/'legacy.pptx';canvas.save(deck)
    target = {'slide':1,'within':'legacy','metadata':{'kind':'ball_stick_atom','identity':1},'atom_rgb':'007A84'}
    recipe.write_bytes(text)
    edited = tmp_path/'edited.pptx'; patch_pptx(deck,edited,[target])
    restored = tmp_path/'restored.pptx'; patch_pptx(edited,restored,[{**target,'atom_rgb':'94A3B2'}])
    assert canonical(parts(restored)[0]) == canonical(parts(deck)[0])
    recipe.write_bytes(text+b' ')
    with pytest.raises(ValueError, match='recipe'):
        patch_pptx(deck,tmp_path/'bad.pptx',[target])
    assert not (tmp_path/'bad.pptx').exists()
