# SPDX-License-Identifier: MIT
"""Source-verified local isomer selection; never classify structures from appearance."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json,sys
from lxml import etree as E
from pptx import Presentation
from pptx.util import Mm
import pytest
K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from coordination_group_move import requested
from edit_native import N,_identity,_metadata,set_semantic_metadata
from organic_biomolecules import verify_coordination
from organic_synthesis import build
from scientific_ppt import plan_request,run_request

Q='把第2页的顺式 Pt 配位组整体向右移动 1 mm，反式保持不变'
L='把第1页含 Br 配体的顺式 Pd 配位组整体向上移动 1 mm'
def digest(p):return sha256(p.read_bytes()).hexdigest()

@pytest.fixture(scope='module')
def examples(tmp_path_factory):
    root=tmp_path_factory.mktemp('coord-src')
    g=json.loads((K/'examples/coordination-bridges.json').read_text(encoding="utf-8"))
    d={'pages':[{'kind':'biomolecules','view':'coordination','title':'Two authored groups','entries':[
        {'geometry':'square_planar','centre':'Pd','ligands':[b,b,'NH_{3}','H_{3}N'],'charge':0,'stereochemistry':'cis'} for b in ('Br','Cl')]}]}
    for k,spec in [('gallery',g),('different',d)]:
        (root/(k+'.json')).write_text(json.dumps(spec,ensure_ascii=False),encoding="utf-8");build(spec,root/(k+'.pptx'))
    return root

@pytest.mark.parametrize('q,kind,centre,ligand',[(Q,'cis','Pt',None),(L,'cis','Pd','Br'),
    ('帮我把第2页中的顺式铂配合物整体右移 1 mm，保留反式原样','cis','Pt',None),
    ('第3页的经式钴配合物往下移2毫米，别动面式那组','mer','Co',None),
    ('请把这份PPT第2页的反式铂配合物图整体向上平移1 mm，结构保持不变','trans','Pt',None),
    ('Move the trans Pt coordination group on slide 2 left by 1 mm.','trans','Pt',None),
    ('Move the cis Pd complex containing ligand Br on slide 1 1 mm up, leave other groups unchanged.','cis','Pd','Br')])
def test_closed_requests(q,kind,centre,ligand):
    a=requested(q)['coordination'];assert (a['stereochemistry'],a['centre'],a.get('ligand'))==(kind,centre,ligand)
    assert requested('如何移动第2页的顺式配位组？') is None
    assert requested('绘制作者指定的顺反式配合物；图例不要移动。') is None
    assert requested('将第1页的组“反式配合物”向右移动1mm') is None

@pytest.mark.parametrize('q,input,slide,shape,delta',[(Q,'gallery',2,13,(36000,0)),
    (L,'different',1,13,(0,-36000)),(L.replace('Br','Cl'),'different',1,24,(0,-36000)),
    ('把第3页的面式 Co 配位组整体往上平移2 mm','gallery',3,29,(0,-72000)),
    ('Move the trans Pt coordination isomer on slide 2 left by 1 mm.','gallery',2,24,(-36000,0))])
def test_real_target_only(examples,tmp_path,q,input,slide,shape,delta):
    src=examples/(input+'.pptx');before=digest(src);out=tmp_path/'moved.pptx'
    plan=plan_request(q,sources=[src]);b=plan['source_binding'];target=b['targets'][0]
    assert b['state']=='bound_not_executed' and b['source_sha256']==before and target['shape_id']==shape
    result=run_request(q,sources=[src],destination=out)
    assert result['status']=='succeeded' and result['artifacts']['result_1']['metadata']['report']['coordination_target']==target
    spec=json.loads((examples/(input+'.json')).read_text(encoding="utf-8"))
    assert verify_coordination(out,spec['pages'])==verify_coordination(src,spec['pages'])
    with ZipFile(src) as a,ZipFile(out) as c:
        k=f'ppt/slides/slide{slide}.xml'
        assert a.namelist()==c.namelist()
        assert {n for n in a.namelist() if a.read(n)!=c.read(n)}<={k,'docProps/core.xml'}
        old,new=[E.fromstring(z.read(k)) for z in (a,c)]
        xp='.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@id="%d"]]/p:grpSpPr/a:xfrm/a:off'%shape
        x,y=[r.xpath(xp,namespaces=N)[0] for r in (old,new)]
        for key,d in zip(('x','y'),delta):
            assert int(y.get(key))-int(x.get(key))==d;y.set(key,x.get(key))
        assert E.tostring(old,method='c14n')==E.tostring(new,method='c14n')
    assert digest(src)==before

@pytest.mark.parametrize('case',['ambiguous','shared-ligand','bridge','wrong-ligand','case-sensitive','wrong-metal',
    'missing-page','page-range','malformed-distance','no-source','json-source','extra','compound','contradiction',
    'visible-label','without-stereo','missing-role','duplicate-id','hidden','locked','manual-site','manual-script','protected',
    'macro','nested','explicit-operation','off-slide','missing-bond','named-bridge'])
def test_cannot_guess_or_lose_constraints(examples,tmp_path,case):
    g=examples/'gallery.pptx';d=examples/'different.pptx';q=Q;sources=[g];ops=None
    if case in ('ambiguous','shared-ligand','wrong-ligand','case-sensitive'):
        q={'ambiguous':L.replace('含 Br 配体的',''),'shared-ligand':L.replace('Br','NH₃'),'wrong-ligand':L.replace('Br','I'),'case-sensitive':L.replace('Br','br')}[case];sources=[d]
    elif case=='bridge':q='把第1页含 N′ 配体的反式 Pd 配位组向右移1mm'
    elif case=='named-bridge':q='将第1页的组“Bridging ligands”整体向右移动 1 mm'
    elif case=='wrong-metal':q=Q.replace('Pt','Cu')
    elif case=='missing-page':q=Q.replace('第2页','第8页')
    elif case=='page-range':q=Q.replace('第2页','第2至3页')
    elif case=='malformed-distance':q=Q.replace('1 mm','1 cm')
    elif case=='no-source':sources=[]
    elif case=='json-source':sources=[examples/'gallery.json']
    elif case=='extra':sources=[g,d]
    elif case=='compound':q=Q+'，再换配体'
    elif case=='contradiction':q=Q.replace('反式保持','顺式保持')
    elif case=='explicit-operation':ops=[{'slide':2,'shape_id':24,'move_mm':[1.,0.]}]
    elif case=='off-slide':q=Q.replace('1 mm','999 mm')
    elif case in ('macro','protected'):
        p=tmp_path/'test.pptx'
        with ZipFile(g)as a,ZipFile(p,'w')as c:
            for item in a.infolist():
                z=a.read(item)
                if case=='protected' and item.filename=='ppt/presentation.xml':
                    root=E.fromstring(z);E.SubElement(root,'{'+N['p']+'}modifyVerifier');z=E.tostring(root)
                if case=='macro' and item.filename=='[Content_Types].xml':
                    root=E.fromstring(z);E.SubElement(root,root.tag.replace('Types','Override'),PartName='/ppt/vbaProject.bin',ContentType='application/vnd.ms-office.vbaProject');z=E.tostring(root)
                c.writestr(item,z)
        sources=[p]
    else:
        doc=Presentation(g);pg=doc.slides[1];group,peer=[v for v in pg.shapes if hasattr(v,'shapes')];c={v.name:v for v in group.shapes}
        if case=='visible-label':c['Geometry'].text='Square planar · trans'
        if case=='missing-bond':
            bond=c['Site 1'];bond._element.getparent().remove(bond._element)
        if case=='manual-site':c['Site 1 ligand'].left+=Mm(1)
        if case=='manual-script':
            rn=next(r for s in c.values() if 'NH3' in getattr(s,'text','') or 'H3N' in getattr(s,'text','') for r in s.text_frame.paragraphs[0].runs if '3' in r.text)
            rn._r.get_or_add_rPr().set('baseline','30000')
        if case=='without-stereo':
            meta=_metadata(_identity(group._element));meta['entry'].pop('stereochemistry');set_semantic_metadata(group,meta)
        if case=='missing-role':
            meta=_metadata(_identity(group._element));del meta['role'];set_semantic_metadata(group,meta)
        if case=='duplicate-id':_identity(peer._element).set('id',str(group.shape_id))
        if case=='hidden':_identity(group._element).set('hidden','1')
        if case=='locked':
            prop=group._element.xpath('./p:nvGrpSpPr/p:cNvGrpSpPr')[0];E.SubElement(prop,'{'+N['a']+'}grpSpLocks',noMove='1')
        if case=='nested':pg.shapes.add_group_shape([peer])
        p=tmp_path/'changed.pptx';doc.save(p);sources=[p]
    orig=[digest(f) for f in sources];out=tmp_path/'none.pptx'
    r=run_request(q,sources=sources,destination=out,operations=ops)
    assert r['status']=='needs_input' and not out.exists(),(case,r['nodes'])
    assert orig==[digest(f) for f in sources]
