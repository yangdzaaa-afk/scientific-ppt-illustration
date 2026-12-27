# SPDX-License-Identifier: MIT
"""Convert only source-authored static palette members; never guess a class or rewrite neighbors."""
from hashlib import sha256
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_import import import_svg
from edit_native import read_inventory
from scientific_ppt import run_request,_brief_result
Q='请把这份剖面示意图 SVG 原样转成一页原生可编辑 PowerPoint，保留配色和原有分组，不加高光'
rule='.rock {fill:#368;} .guide{fill:none;stroke:#344556;stroke-width:1.4;stroke-linecap:round;}'
members='<g id="rock" class="rock"><path id="lower" d="M12 60H120V80H12Z"/></g><rect id="lens" x="15" y="31" width="25" height="8" fill="#FA0000" class="rock"/><path id="spot" class="rock" style="fill:#541851" d="M80 43H88V50H80Z"/><path id="line" class="guide" d="M70 22L96 14"/>'
def svg(r=rule,content=members,extra=''):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="110"><style{extra}>{r}</style>{content}</svg>'
def test_public_original_bytes_inherited_paint_cascade_and_local_edit(tmp_path):
    raw=svg();src=tmp_path/'old.svg';src.write_text(raw);deck=tmp_path/'base.pptx'
    r=run_request(Q,sources=src,destination=deck);assert r['status']=='succeeded'
    report=r['artifacts']['result_1']['metadata']['report'];note=report['svg_static_classes']
    assert note['class_member_counts']=={'rock':3,'guide':1} and note['source_members']==4
    assert _brief_result(r)['result']['metadata']['report']['svg_static_classes']==note
    assert report['source_svg_sha256']==sha256(raw.encode()).hexdigest()
    def by_id(p):
        return {v:r for r in read_inventory(p)['slides'][0]['shapes'] for v in r['semantic_ids'] if v.startswith('svg:')}
    items=by_id(deck);colors=lambda it:[it['svg:'+k]['fill']['rgb'] for k in ('lower','lens','spot')]
    assert colors(items)==['336688','336688','541851']
    new=tmp_path/'new.pptx';assert run_request('把第1页形状“svg:lens”的填充色改为#AB6543。',sources=deck,destination=new)['status']=='succeeded'
    assert colors(by_id(new))==['336688','AB6543','541851'] and src.read_text()==raw
    assert 'svg:rock' not in items['svg:lens']['semantic_ids'] # IDs of class members, not a class edit target.

def test_no_sheet_no_change_and_low_level_strict_default():
    raw=svg();src=raw.replace('<style>'+rule+'</style>','').replace(' class="rock"','').replace(' class="guide"','')
    assert import_svg(src,static_classes=True)==import_svg(src)
    with pytest.raises(ValueError,match='style'):import_svg(raw)
    assert import_svg(raw,static_classes=True)['metadata']['source_sha256']==sha256(raw.encode()).hexdigest()
    with pytest.raises(ValueError,match='element budget'):import_svg(raw,static_classes=True,max_elements=6)
    with pytest.raises(ValueError,match='boolean'):import_svg(raw,static_classes='yes')

@pytest.mark.parametrize('bad',[
    '.rock:hover{fill:#123}', '.rock .lens{fill:#123}', '.rock,.guide{fill:#123}', '#rock{fill:#123}', '*{fill:#123}',
    '@import "external.css"; .rock{fill:#123}', '@media print{.rock{fill:#123}}', '.rock{fill:url(#gradient)}',
    '.rock{fill:var(--x)}','.rock{fill:#123!important}', '.rock{fill:#123;fill:#234}',
    '.rock{stroke-width:-4}', '.rock{fill:rgb(3,5,7)}', '.rock{stroke-dasharray:2 4}',
    '.rock{fill:}', '.rock{font-size:0px}', '.rock{font-family:initial}', '.rock{fill:#123} .rock{fill:#234}', '.rock{fill:#123} /*skip*/',
    '.rock{fill:#123} .spare{fill:#888}', '.rock{fill:#123}'+' '*8200+'.far{fill:#abc}', '.rock{fill:#123}'+' '*8200,
    '@namespace url(https://example.invalid); .rock{fill:#123}'])
def test_cannot_discard_unhandled_sheet_semantics(bad):
    with pytest.raises(ValueError):import_svg(svg(bad,'<rect id="m" class="rock" width="20" height="10"/>'),static_classes=True)

@pytest.mark.parametrize('body,extra',[
    ('<rect class="rock" width="20" height="10"/>',''),
    ('<rect id="m" class="rock other" width="20" height="10"/>',''),
    ('<rect id="m" class="missing" width="20" height="10"/>',''),
    ('<rect id="m" class="rock" width="20" height="10" fill="url(https://example.invalid/x)"/>',''),
    ('<g><style>.other{fill:#abc}</style><path d="M0 0L1 1"/></g>',''),
    ('<defs><rect id="m" class="rock" width="20" height="10"/></defs><use href="#m"/>',''),
    ('<rect id="m" class="rock" width="20" height="10"/>',' media="print"'),
    ('<rect id="m" class="rock" width="20" height="10"/>',' type="text/plain"')])
def test_incomplete_application_never_publishes(tmp_path,body,extra):
    p=tmp_path/'source.svg';p.write_text(svg('.rock{fill:#345}',body,extra));dst=tmp_path/'out.pptx'
    result=run_request(Q,sources=p,destination=dst)
    assert result['status']!='succeeded' and not dst.exists()
