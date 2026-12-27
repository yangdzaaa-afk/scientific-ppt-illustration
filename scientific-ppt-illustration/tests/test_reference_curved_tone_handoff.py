# SPDX-License-Identifier: MIT
"""Expose an already-supported 2D native paint option; never make geometry from the noun."""
import sys
from pathlib import Path
from PIL import Image
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request


@pytest.fixture
def png(tmp_path):
    p=tmp_path/'observed.png';Image.new('RGB',(190,155),'white').save(p);return p


@pytest.mark.parametrize('features,show',[
    ('保留柱面柔和连续、低对比度的明暗色调变化，端盖与夹持片仍用平面色块；不增加高光。',True),
    ('preserve the diffuse shading of the visible cylindrical side; do not add highlights.',True),
    ('保留圆柱和它的端盖，不添加任何渐变、明暗或立体光效。',False),
    ('需要实心圆柱的几何尺寸，没有外观或相机参数。',False),
    ('保持圆柱轮廓；无明暗，不需要渐变。',False),
    ('保留纯色圆柱。另一块背景要呈现柔和的明暗变化。',False),
    ('保留同心圆环的两个纯色色带和中央孔，不添加任何渐变或立体效果。',False),
    ('保留曲面热力图的明暗与色标，数值必须与原始数据配对。',False),
    ('保留平面样片的明暗，用实数表格说明来源。',False)])
def test_reference_only_offers_curve_field_for_observed_tone(png,tmp_path,features,show):
    out=tmp_path/'not-a-draft';r=run_request('请按这张参考图原样重建可编辑原生 PPT。'+features,sources=[png],destination=out)
    assert r['status']=='needs_input' and not out.exists()
    hint=r['reference_inspection'].get('review_visible_curved_tone')
    assert bool(hint)==show
    if hint:
        assert 'page_affine_rgb' in hint['entry'] and 'second unobscured' in hint['review']
        assert 'not a detected cylinder' in hint['boundary']
