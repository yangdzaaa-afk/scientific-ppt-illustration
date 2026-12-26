# SPDX-License-Identifier: MIT
"""Independent native glyph/leader read-back for fixed-view, opt-in site labels."""
import json
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import sys
import numpy as np
import pytest
from pptx import Presentation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request,_brief_result
from periodic_site_labels import requested

Q='把 POSCAR 画成可编辑的原生晶胞和原子点阵，'
OPT='，用引线错开重叠的原子标签'
F0=np.array([[.15,.15,.1],[.4,.15,.35],[.27,.61,.72]])
A0=np.array([[6,.2,1],[1.2,5.4,.8],[2.2,-.4,7.]])
def src(p,case):
    a=A0 if case=='exact' else np.eye(3)*7
    f=F0 if case=='exact' else np.array([[.25,.35,.12],[{'near':.295,'margin':.49,'grid':.250000003,'subgrid':.2500000000004,'plain':.82}[case],.36 if case=='near' else .35,.87],[.72,.68,.45]])
    p.write_text('\n'.join(['Synthetic projected sites','1',*[' '.join(map(str,r)) for r in a],
       'Cu Ag O','1 1 1','Direct',*[' '.join(map(str,r)) for r in f]])+'\n')
    return a,f
def md(s):
    return json.loads(next(s._element[0][0].iter('{urn:scientific-ppt-illustration:semantic}metadata')).text)
def corners(s):
    return [s.left/10160,s.top/10160,(s.left+s.width)/10160,(s.top+s.height)/10160]
def group(f):return Presentation(f).slides[0].shapes[0]
def pathxy(s):
    path,=s._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')
    pts=np.array([[int(el.get(k)) for k in ('x','y')] for el in path.xpath('./*/a:pt')])
    return (np.array([s.left,s.top])+pts*[s.width/int(path.get('w')),s.height/int(path.get('h'))])/10160
def slide(f):
    with ZipFile(f)as z:return z.read('ppt/slides/slide1.xml')

@pytest.mark.parametrize('case,idx,nleaders',[('exact',[1,0,1],1),('exact',[-1,0,-1],1),('near',[0,0,1],2)])
def test_saved_labels_share_only_true_projection_and_preserve_ink(tmp_path,case,idx,nleaders):
    pytest.importorskip("shapely",minversion="2")
    from shapely.geometry import LineString,box
    p=tmp_path/'POSCAR';a,f=src(p,case);u=np.array(idx)@a;u=u/np.linalg.norm(u);h=sha256(p.read_bytes()).hexdigest()
    q=Q+'从 ['+' '.join(map(str,idx))+'] 晶向看向原点'
    for mode in ('before','after'):
        dest=tmp_path/mode
        st=run_request(q+(OPT if mode=='after' else '')+'。',sources=[p],destination=dest);assert st['status']=='succeeded'
    assert sha256(p.read_bytes()).hexdigest()==h
    brief=_brief_result(st)['result']['metadata']['report']['site_label_callouts'];assert brief=={'status':'placed','affected_labels':2,'atom_positions_changed':False,'live_attachment':False}
    old,new=[group(tmp_path/k/'scenes.pptx') for k in ('before','after')]
    od={s.name:s for s in old.shapes};nd={s.name:s for s in new.shapes}
    changed=[k for k in od if od[k]._element.xml!=nd[k]._element.xml]
    assert len(changed)==2 and all(' / atom_label ' in k for k in changed)
    ids=['Cu1','Ag2','O3'];depth=dict(zip(ids,(f@a)@u));labels={md(nd[k])['periodic_site']:nd[k] for k in changed}
    assert set(labels)=={'Cu1','Ag2'}
    assert box(*corners(labels['Ag2'])).distance(box(*corners(labels['Cu1'])))>=2.99
    leaders=[s for s in new.shapes if ' / site label leader ' in s.name];assert len(leaders)==nleaders
    assert set(nd)-set(od)=={s.name for s in leaders}
    assert len({s.shape_id for s in new.shapes})==len(new.shapes)
    xyzpoints={md(s)['periodic_site']:s for s in od.values() if ' / atom_point ' in s.name}
    for s in leaders:
        meta=md(s);members=meta['front_to_back'];anchor=np.array(meta['source_anchor']);rows=[]
        assert meta['source_sha256']==h
        for i,m in enumerate(members,1):
            ident=m['site'];actual=xyzpoints[ident]
            xy=np.array([(actual.left+actual.width/2)/10160,(actual.top+actual.height/2)/10160]);assert np.linalg.norm(xy-anchor)<.0002
            assert m['depth_angstrom']==pytest.approx(depth[ident],abs=1e-12) and m['front_to_back_rank']==i and m['cell']==[0,0,0]
            rows.append(labels[ident]); assert md(labels[ident])['front_to_back_rank']==i
        if len(rows)>1:
            assert [m['site'] for m in members]==sorted(labels,key=depth.get,reverse=True)
            assert rows[0].top<rows[1].top and '[near 1/2]' in rows[0].text and '[far 2/2]' in rows[1].text
        else: assert rows[0].text==od[rows[0].name].text
        a0,b0=pathxy(s);d=b0-a0;assert np.linalg.norm(a0-anchor)==pytest.approx(6,abs=.001)
        assert abs(d[0]*(anchor-a0)[1]-d[1]*(anchor-a0)[0])/np.linalg.norm(d)<.002
        for ident,org in xyzpoints.items():
            if ident not in {m['site'] for m in members}:assert LineString([a0,b0]).distance(box(*corners(org)))>1
    assert not new._element.xpath('.//p:pic|.//p:oleObj|.//p:cxnSp')
    rec=md(new)['site_label_callouts'];assert rec['labels']==2 and rec['leaders']==nleaders and rec['font_sha256']

@pytest.mark.parametrize('case',['plain','margin'])
def test_no_visual_collision_keeps_original_native_slide(tmp_path,case):
    p=tmp_path/'POSCAR';src(p,case);q=Q+'从 [001] 晶向看向原点'
    for k,extra in [('before',''),('after',OPT),('no','，不要用引线错开重叠的原子标签')]:
        out=tmp_path/(k+'.pptx');r=run_request(q+extra+'。',sources=[p],destination=out); assert r['status']=='succeeded'
        if k=='after':assert _brief_result(r)['result']['metadata']['report']['site_label_callouts']['status']=='no_site_label_collision'
    assert slide(tmp_path/'after.pptx')==slide(tmp_path/'no.pptx')==slide(tmp_path/'before.pptx')

@pytest.mark.parametrize('kind',['misleading-grid','subgrid','read-only','conflict','sphere'])
def test_refuse_when_identity_or_scope_is_not_supported(tmp_path,kind):
    p=tmp_path/'POSCAR';src(p,'grid' if kind=='misleading-grid' else 'subgrid' if kind=='subgrid' else 'exact')
    q=(Q+'从 [001] 晶向看向原点'+OPT if kind in ('misleading-grid','subgrid') else
       Q+'只读核查，从 [101] 晶向看向原点'+OPT if kind=='read-only' else
       Q+'从 [101] 晶向看向原点'+OPT+'，移动原子位置' if kind=='conflict' else
       '把 POSCAR 画成原生球棍图，Cu–O 5.5–7.5 Å，仅晶胞内'+OPT)
    out=tmp_path/'refuse';s=run_request(q+'。',sources=[p],destination=out)
    assert s['status']!='succeeded' and not out.exists()

def test_scoped_opt_in_not_inferred_from_generic_style():
    assert requested('保留原子标签，绘制晶胞') is False
    assert requested('请把重叠的原子标签用引线错开，只移动原子标签，不移动原子坐标。') is True
