# SPDX-License-Identifier: MIT
"""A saved deck can be the figure without a literal PPT noun or a separate print-spec JSON."""
from hashlib import sha256
from pathlib import Path
import sys
from unittest.mock import patch
import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from saved_figure_print import binding
from scientific_ppt import plan_request,run_request,_brief_result

EXACT="把科研图导出为 90 mm 宽 300 dpi 的 PDF 和 PNG。"
SRC=ROOT.parent/'docs/gallery/output/flow-cell/figure.pptx'


@pytest.mark.parametrize(('text','want'),[
    (EXACT,{'width_mm':90,'formats':['pdf','png'],'dpi':300}),
    ('把科研图导出为90mm宽300dpi的PDF和PNG',{'width_mm':90,'formats':['pdf','png'],'dpi':300}),
    ('请将这张图稿按 12.7 cm 宽导出 600 dpi TIFF',{'width_mm':127,'formats':['tif'],'dpi':600}),
    ('请导出这张科研图为宽 8.5 厘米的 PDF',{'width_mm':85,'formats':['pdf']}),
    ('Export this figure at 90 mm wide as PDF and 300 dpi PNG.',{'width_mm':90,'dpi':300,'formats':['pdf','png']}),
    ('把附件里的科研示意图按 95 mm 宽同时导出成 300 dpi PDF+PNG',{'width_mm':95,'dpi':300,'formats':['pdf','png']}),
    ('请将图稿第 1 页按 100 mm 宽导出 PDF',{'slides':[1],'width_mm':100,'formats':['pdf']}),
])
def test_real_bound_discovery_and_original_host_guard(tmp_path,text,want):
    original=sha256(SRC.read_bytes()).hexdigest();p=plan_request(text,sources=[SRC])
    assert p['route']['route']=='figure_print' and p['route']['parameters']['print']==want
    assert p['source_binding']['mode']=='saved_figure_print' and p['workflow']['artifacts']['source_1']['sha256']==original
    out=tmp_path/'print'
    with patch('figure_print.print_figures',side_effect=RuntimeError('test stops at existing PowerPoint boundary')) as host:
        state=run_request(text,sources=SRC,destination=out)
        assert state['status']=='needs_input' and [*state['action_registry']['missing_parameters'].values()]==[['allow_host']]
        host.assert_not_called()
        state=run_request(text,sources=SRC,destination=out,allow_host=True)
        assert state['status']=='failed' and not state['deliverable_ready']
        host.assert_called_once_with(SRC.resolve(),out,slides=want.get('slides'),width_mm=want['width_mm'],
                    formats=tuple(want['formats']),dpi=want.get('dpi',600))
    assert not out.exists() and sha256(SRC.read_bytes()).hexdigest()==original


@pytest.mark.parametrize(('text','message'),[
 ('把科研图导出成 PNG','宽度'),('把科研图按 90mm 宽导出 PDF 和 PNG','分辨率'),
 ('把科研图按 90 mm 宽导出','输出格式'),('把科研图按 90 mm 宽、80 mm 宽导出 PDF','width'),
 ('把科研图按 90 mm 宽导出 300 dpi 和 600 dpi 的 PNG','分辨率'),
 ('把科研图按 90 mm 宽导出 200 dpi PNG','分辨率'),
 ('把科研图第 2 页按 90 mm 宽导出 PDF','实际存在的页码'),
 ('把科研图按 90 或 120 mm 宽导出 PDF','唯一宽度'),
 ('把科研图按 90mm 宽导出 600.300 dpi PNG','分辨率'),
 ('把科研图按 -90 mm 宽导出 PDF','宽度'),('把科研图按 0 mm 宽导出 PDF','宽度'),
 ('把科研图按 90 mm 宽导出 PDF 或 PNG','备选'),('把科研图按 90 mm 宽导出 SVG 和 PDF','未识别'),
 ('把科研图导出为90mm宽600dpi PNG并上传到网站','未识别'),
 ('把科研图不要导出为90mm宽PDF','没有肯定'),('把科研图按90mm宽导出最后一页PDF','未识别'),
])
def test_does_not_choose_unknown_conflicting_or_missing_specs(tmp_path,text,message):
    out=tmp_path/'export'
    with patch('figure_print.print_figures') as host:
        p=plan_request(text,sources=SRC);assert p['route']['route']=='figure_print'
        assert message in p['source_role_issue']
        s=_brief_result(run_request(text,sources=SRC,destination=out,allow_host=True));assert s['status']=='needs_input'
        assert message in str(s['missing']);host.assert_not_called()
    assert not out.exists()


@pytest.mark.parametrize('q',['把科研图先按模板统一字体，再导出为90mm宽300dpi的PNG',
  '检查这张科研图是否符合 90 mm 的投稿要求','先画一张科研图，然后导出为90mm宽300dpi PNG',
  '把标签改为“把科研图导出为90mm宽300dpi的PDF和PNG”','用 Origin 导出 300 dpi 的图',
  '检查已导出的 PDF 字体和分辨率'])
def test_no_unrelated_read_edit_or_origin_handoff(q):
    assert binding(q) is None and 'saved_figure_print' not in plan_request(q,sources=SRC)


def test_scope_requires_one_saved_pptx_and_does_not_erase_producer_chain(tmp_path):
    other=tmp_path/'ref.png'
    from PIL import Image
    Image.new('RGB',(96,96),'white').save(other)
    assert 'saved_figure_print' not in plan_request(EXACT,sources=other)
    assert 'saved_figure_print' not in plan_request(EXACT)
    request='编译 Scene IR，然后导出 PDF 和 300 dpi PNG'
    assert 'saved_figure_print' not in plan_request(request,sources=SRC)
