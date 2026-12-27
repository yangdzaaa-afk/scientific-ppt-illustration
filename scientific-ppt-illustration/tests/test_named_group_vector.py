"""Direct CLI of one typed native group translation, never a scene reconstruction."""
import json,hashlib,sys,subprocess
from zipfile import ZipFile
from pathlib import Path
import pytest
from lxml import etree as E
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt
S=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(S))
from named_group_move import requested_move
from edit_native import N
Q='请把第 2 张幻灯片的“Carrier, B.v2”组合整体向右移动 32 pt、向上移动 16 pt，保持“Carrier, A.v2”组合不动。'
def saved(folder,*,conflict=False,nested=False,alias=False):
    path=folder/'latest.pptx';p=Presentation()
    for k in range(2):
        slide=p.slides.add_slide(p.slide_layouts[6]);gs=[]
        for j,n in enumerate(('Carrier, A.v2','Carrier, B.v2')):
            r=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Pt(40+j*130),Pt(80+k*10),Pt(70),Pt(28));r.name='box'+str(j)
            t=slide.shapes.add_textbox(Pt(40+j*130),Pt(64+k*10),Pt(70),Pt(14));t.name='label'+str(j);t.text='Bin 1' if not conflict or j!=1 else 'Bin 2'
            g=slide.shapes.add_group_shape([r,t]);g.name=n;gs.append(g)
            if alias:
                from edit_native import set_semantic_metadata
                set_semantic_metadata(g,{'scene_id':'zone-'+str(j)})
        if nested:
            g=slide.shapes.add_group_shape([gs[0],gs[1]]);g.name='Outer group'
    p.save(path);return path
def cli(q,source,out=None,ops=None):
    cmd=[sys.executable,'-B',str(S/'scientific_ppt.py'),'--brief','--request',q]
    for p in (source if isinstance(source,list) else [source]):cmd+=['--source',str(p)]
    if out is not None:cmd+=['--execute','--output',str(out)]
    if ops:cmd+=['--operations',str(ops)]
    r=subprocess.run(cmd,capture_output=True);assert r.stdout,r.stderr
    return r.returncode,json.loads(r.stdout)
def changed(src,out,delta):
    p=Presentation(out);assert len(p.slides)==2
    with ZipFile(src) as a,ZipFile(out) as b:
        parts=[n for n in a.namelist() if a.read(n)!=b.read(n)]
        # The app may record the editor in core.xml; all other parts are invariant.
        assert set(parts)-{'docProps/core.xml'}=={'ppt/slides/slide2.xml'}
        if 'docProps/core.xml' in parts:
            pa,pb=(E.fromstring(z.read('docProps/core.xml')) for z in (a,b))
            ns='{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}lastModifiedBy';ca,cb=pa.find(ns),pb.find(ns)
            if ca is None:pb.remove(cb)
            else:cb.text=ca.text
            assert E.tostring(pa,method='c14n')==E.tostring(pb,method='c14n')
        pa,pb=(E.fromstring(z.read('ppt/slides/slide2.xml')) for z in (a,b))
        def at(root):return root.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@name="Carrier, B.v2"]]/p:grpSpPr/a:xfrm/a:off',namespaces=N)[0]
        x,y=at(pa),at(pb)
        assert [int(y.get(k))-int(x.get(k)) for k in ('x','y')]==delta
        for k in ('x','y'):y.set(k,x.get(k))
        assert E.tostring(pa,method='c14n')==E.tostring(pb,method='c14n')
@pytest.mark.parametrize('q,dxdy',[
    (Q,[406400,-203200]),
    ('将第2页的原生组“Carrier, B.v2”下移 6.35 mm，左平移 18 磅；其余对象不变。',[-228600,228600]),
    ('请将第2页的组“Carrier, B.v2”整体向左移18 pt、向下移9 pt（dx=-6.35 mm, dy=+9 pt；对应逻辑坐标 -22.5 px、+11.25 px）。',[-228600,114300])])
def test_real_named_group_two_axes(tmp_path,q,dxdy):
    src=saved(tmp_path);orig=src.read_bytes();rc,brief=cli(q,src);binding=brief['source_binding']
    assert rc==0 and binding['source_sha256']==hashlib.sha256(orig).hexdigest() and binding['target_count']==1
    out=tmp_path/'moved.pptx';rc,j=cli(q,src,out);assert rc==0 and j['status']=='succeeded',j
    changed(src,out,dxdy);assert src.read_bytes()==orig
@pytest.mark.parametrize('case',[
    'same-axis','wrong-signed-dx','wrong-px-note','missing-primary-unit','ambiguous-px','extra-edit','extra-object','extra-output','also-protect-target','nonexistent-fixed','wrong-fixed-type','wrong-target-type','missing-slide','absent-target','contradict-ops','contradict-with-ops','unverified-shared-label','missing-arrow','fixed-parent','fixed-child','truncated-guard','negated','negated-ops','duplicate-source','multiple-sources','extra-print','below-emu','wrong-panel','existing-output'])
def test_no_partial_or_conflicting_move(tmp_path,case):
    q=Q;src=saved(tmp_path,conflict=case=='unverified-shared-label',nested=case in ('fixed-parent','fixed-child'));old=src.read_bytes();out=tmp_path/'reject.pptx';ops=None
    if case=='same-axis':q=q.replace('向上移动','向左移动')
    if case=='wrong-signed-dx':q=q.replace('16 pt，','16 pt（dx=-32 pt，dy=-16 pt），')
    if case=='wrong-px-note':q=q.replace('16 pt，','16 pt（dx=32 pt，dy=-16 pt；对应逻辑坐标 +39 px、-20 px），')
    if case=='missing-primary-unit':q=q.replace('32 pt','32')
    if case=='ambiguous-px':q=q.replace('32 pt','40 px')
    if case=='extra-edit':q+='把标签改成“Done”。'
    if case=='extra-object':q+='也把“Carrier, A.v2”向右移动 2 pt。'
    if case=='extra-output':q+='然后再返回一个汇总表。'
    if case=='also-protect-target':q=q.replace('Carrier, A.v2','Carrier, B.v2')
    if case=='nonexistent-fixed':q=q.replace('Carrier, A.v2','Ghost')
    if case=='wrong-fixed-type':q=q.replace('Carrier, A.v2','box0')
    if case=='wrong-target-type':q=q.replace('Carrier, B.v2','box1')
    if case=='missing-slide':q=q.replace('第 2 张','第 4 张')
    if case=='absent-target':q=q.replace('Carrier, B.v2','ghost group')
    if case in ('contradict-ops','contradict-with-ops'):
        if case=='contradict-with-ops':q=q.replace('向上移动','向左移动')
        ops=tmp_path/'extra.json';ops.write_text(json.dumps([{'slide':2,'name':'Carrier, A.v2','move_mm':[9,1]}]))
    if case=='unverified-shared-label':q=q.replace('保持“Carrier, A.v2”组合不动','A 面板中同名文字对应的“Carrier, A.v2”组合以及其他对象全部保持不变')
    if case=='missing-arrow':q=q.replace('保持“Carrier, A.v2”组合不动','箭头和文字一起平移')
    if case=='fixed-parent':q=q.replace('Carrier, A.v2','Outer group')
    if case=='fixed-child':q=q.replace('Carrier, B.v2','Outer group')
    if case=='truncated-guard':q=q.replace('组合不动。','组合。')
    if case in ('negated','negated-ops'):q='请不要'+q.lstrip('请')
    if case=='negated-ops':
        ops=tmp_path/'neg.json';ops.write_text(json.dumps([{'slide':2,'name':'Carrier, B.v2','move_mm':[1,1]}]))
    if case=='below-emu':q=q.replace('32 pt','0.00001 pt')
    if case=='wrong-panel':q=q.replace('保持“Carrier, A.v2”组合不动','C 面板中“Carrier, A.v2”组合以及其他对象全部保持不变')
    if case=='extra-print':q+='然后导出第2页为 PNG。'
    sources=src
    if case=='duplicate-source':sources=[src,src]
    if case=='multiple-sources':
        other=tmp_path/'other.pptx';other.write_bytes(old);sources=[src,other]
    if case=='existing-output':out.write_bytes(b'unchanged')
    rc,j=cli(q,sources,out,ops);assert rc!=0 and j['status']!='succeeded',j
    assert src.read_bytes()==old
    if case=='existing-output':assert out.read_bytes()==b'unchanged'
    else:assert not out.exists()
def test_existing_one_axis_unchanged():
    assert requested_move('将第2页的组“B”整体向上移动 2 mm')=={'slide':2,'group':'B','move_mm':[0.0,-2.0]}
