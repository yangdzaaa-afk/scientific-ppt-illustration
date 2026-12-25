# SPDX-License-Identifier: MIT
"""Review an exact component change, then continue from the retained native deck."""
from copy import deepcopy
import json
import shutil
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from edit_native import N, patch_pptx
from scene_baseline import accept_bundle, inspect_acceptance, seed_bundle
from scene_registry import compiler_for_scene
from scene_update import create_update_plan
from scene_workflow import SceneWorkflowError, run
from scientific_ppt import run_request


def group(deck):
    with ZipFile(deck) as archive:
        root = E.fromstring(archive.read('ppt/slides/slide1.xml'))
    return root.find('p:cSld/p:spTree/p:grpSp', N)


@pytest.fixture(scope='module')
def reviewed(tmp_path_factory):
    d = tmp_path_factory.mktemp('reviewed-parent')
    scene = {'schema_version': 1, 'page': {'width': 400, 'height': 200}, 'objects': [
        {'id': 'site', 'type': 'sphere_material', 'geometry': {
            'frame': {'center': [80, 80], 'radius': 20},
            'material': {'material': 'metal', 'base_rgb': 'BF956B'},
            'appearance': {'kind': 'native_metal'}}},
        {'id': 'drop', 'type': 'ellipse', 'geometry': {'x': 150, 'y': 80, 'width': 25, 'height': 30}}]}
    original, manual = d/'original.pptx', d/'manual.pptx'
    compiler_for_scene(scene).compile(scene).canvas.save(original)
    child_id = int(group(original).find('p:sp/p:nvSpPr/p:cNvPr', N).get('id'))
    patch_pptx(original, manual, [{'slide': 1, 'shape_id': child_id, 'rename': 'reviewed native highlight'}])
    seed = seed_bundle(scene, original, d/'seed', actor='fixture', reason='compiler equivalent seed')
    report = inspect_acceptance(seed.path, manual)['save_report']
    items = report['review_items']
    assert {(i['kind'], i['part'], i['field'], i['scene_id']) for i in items} == {
        ('package_part','ppt/slides/slide1.xml','raw_member_bytes',None),
        ('shape_field','ppt/slides/slide1.xml','native_component_contents','site')}
    assert not report['refusals']
    decision = {'report_sha256': report['report_sha256'], 'actor': 'fixture reviewer', 'reason': 'reviewed one exact native rename'}
    with pytest.raises(ValueError, match='acceptance refused'):
        accept_bundle(seed.path, manual, d/'incomplete', selected_tokens=[items[0]['token']], **decision)
    accepted = accept_bundle(seed.path, manual, d/'accepted', selected_tokens=[i['token'] for i in items], **decision)
    return scene, original, manual, accepted, child_id


def test_natural_language_resumes_the_reviewed_deck_not_a_clean_recompile(reviewed, tmp_path):
    _, original, manual, accepted, _ = reviewed
    state = run_request('把 drop 向右移动12px', sources=[accepted.path/'scene.json'], destination=tmp_path/'out')
    assert state['status'] == 'succeeded'
    out = tmp_path/'out'; result = json.loads((out/'result.json').read_text())
    assert result['resumed_baseline']['revision'] == 1
    assert result['resumed_baseline']['reviewed_override_ids'] == ['site']
    assert result['steps'][0] == 'resume_reviewed_baseline'
    assert (out/'work/baseline.pptx').read_bytes() == manual.read_bytes()
    native = lambda p: E.tostring(group(p), method='c14n')
    assert native(out/'updated.pptx') == native(manual) != native(original)
    plan = json.loads((out/'update.plan.json').read_text())['payload']
    assert plan['accepted_bundle']['bundle_sha256'] == accepted.sha256
    bound = {(r['path'], r['sha256']) for r in plan['scene_files']}
    assert all((r['path'], r['sha256']) in bound for r in accepted.input_files)
    assert [r['scene_id'] for r in plan['operations']] == ['drop']
    assert plan['decisions'][0]['desired'][0] - plan['decisions'][0]['current'][0] == 121920
    regen = json.loads((out/'analyze.json').read_text())
    assert regen['has_conflicts'] and regen['accepted_baseline']['replacement_override_ids'] == ['site']


def test_resume_does_not_authorize_a_later_native_edit_or_a_substituted_baseline(reviewed, tmp_path):
    scene, original, manual, accepted, child_id = reviewed
    unknown = tmp_path/'later.pptx'
    patch_pptx(manual, unknown, [{'slide': 1, 'shape_id': child_id, 'rename': 'a second unreviewed change'}])
    spec = {'scene': str(accepted.path/'scene.json'), 'ops': [{'op':'move','id':'drop','dx':12,'dy':0}]}
    with pytest.raises(ValueError, match='generated_component_contents_changed_requires_review') as refusal:
        run(None, tmp_path/'no-write', spec_override=spec, edited_pptx=unknown)
    assert 'references/scene-baseline.md' in str(refusal.value) and 'site' in str(refusal.value)
    assert not (tmp_path/'no-write/updated.pptx').exists()
    with pytest.raises(SceneWorkflowError, match='retained deck'):
        run(None, tmp_path/'substitution', spec_override=spec, baseline_pptx=original)
    changed = deepcopy(scene); changed['objects'][1]['geometry']['x'] += 10
    path = tmp_path/'unrelated.scene.json';path.write_text(json.dumps(changed))
    with pytest.raises(SceneWorkflowError, match='does not match'):
        run(None,tmp_path/'wrong-scene',spec_override={**spec,'scene':str(path),'accepted_bundle':str(accepted.path)})
    assert create_update_plan(scene, scene, original, manual).payload['status'] == 'blocked'


def test_damaged_bundle_does_not_fall_back_to_clean_scene(reviewed,tmp_path):
    scene, _, _, _, _ = reviewed
    directory = tmp_path/'copied';directory.mkdir()
    scene_file = directory/'scene.json';scene_file.write_text(json.dumps(scene))
    (directory/'acceptance.json').write_text('{}')
    with pytest.raises((FileNotFoundError,ValueError)):
        run(None,tmp_path/'no-deck',spec_override={'scene':str(scene_file),'ops':[{'op':'move','id':'drop','dx':1,'dy':0}]})
    assert not (tmp_path/'no-deck').exists()


def test_member_changed_after_initial_read_is_not_silently_recompiled(reviewed,tmp_path,monkeypatch):
    import scene_baseline
    _, _, _, accepted, _ = reviewed
    clone = tmp_path/'relocated'
    shutil.copytree(accepted.path, clone)
    original_plan = scene_baseline.plan_from_bundle
    def change_one_member(bundle, *args, **kwargs):
        # Same JSON semantics, different exact member bytes.
        lineage = clone/'lineage.json'
        lineage.write_bytes(lineage.read_bytes() + b'\n')
        return original_plan(bundle, *args, **kwargs)
    monkeypatch.setattr(scene_baseline, 'plan_from_bundle', change_one_member)
    with pytest.raises(ValueError, match='member hash'):
        run(None, tmp_path/'blocked', spec_override={'scene':str(clone/'scene.json'),
            'ops':[{'op':'move','id':'drop','dx':12,'dy':0}]})
    assert not (tmp_path/'blocked/updated.pptx').exists()
