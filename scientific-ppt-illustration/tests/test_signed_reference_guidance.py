# SPDX-License-Identifier: MIT
import hashlib
from pathlib import Path
import sys
from PIL import Image
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from reference_reconstruction import reconstruction_handoff


@pytest.mark.parametrize('brief', ['按这张参考重建原生 PPT 分子轨道图','Rebuild the orbital as editable native faces'])
def test_signed_reference_handoff_binds_this_source_without_inventing_phase_or_camera(tmp_path, brief):
    f=tmp_path/'ref.png'; Image.new('RGB',(100,90),'white').save(f)
    handoff=reconstruction_handoff(f,brief)
    guide=handoff['capability_handoffs'][0]
    assert guide['reference_sha256']==hashlib.sha256(f.read_bytes()).hexdigest()
    assert 'mesh_scene' in guide['entry'] and 'phase_display_anchors' in guide['review_in_scene_metadata']
    assert 'front/back' in guide['review_in_scene_metadata']['view_framing']
    assert 'not a field' in guide['review_in_scene_metadata']['field_source']
    assert not handoff['advanced_plan_template']['scene_ir']['objects']


def test_flat_reference_does_not_pay_for_irrelevant_field_guidance(tmp_path):
    f=tmp_path/'ref.png';Image.new('RGB',(100,90),'white').save(f)
    handoff=reconstruction_handoff(f,'重建二维工艺流程图')
    assert not any('phase_display_anchors' in g.get('review_in_scene_metadata',{}) for g in handoff['capability_handoffs'])
    assert handoff['other_scientific_input_guides']['signed_surface'].endswith('#signed-surface-reference')  # discoverable, not active
