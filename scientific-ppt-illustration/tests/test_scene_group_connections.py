# SPDX-License-Identifier: MIT
"""Same-container attachment is explicit. Never trade a native group for copied page coordinates."""
from copy import deepcopy
from pathlib import Path
import json,sys
from zipfile import ZipFile
from lxml import etree as E
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scene_compiler import SceneCompiler,GeneratorRegistry,default_registry
from scene_diff import _scene_snapshot,diff_scenes
from scientific_ppt import run_request
from edit_native import N

def item(i,k,x,y):
    return {'id':i,'type':k,'geometry':dict(x=x,y=y,width=42,height=24),'style':{'fill':'738B77'}}
def fixture():
    a=item('spot','ellipse',0,36);b=item('block','rect',110,66);shield=item('shield','rect',78,46)
    label={'id':'T','type':'text','geometry':dict(text='probe',x=210,y=15,width=45,height=18),'style':{'text_alignment':'center'}}
    wire={'id':'feed','within_group':'cell','source':'spot','target':'block','source_site':6,'target_site':1,'paint_before':'shield'}
    return {'schema_version':1,'page':{'width':600,'height':260},'objects':[
        item('first','rect',0,8),{'id':'rack','type':'group','transform':{'translate':[18,27],'scale':1.2},
        'children':[{'id':'cell','type':'group','transform':{'translate':[30,9],'scale':.75},'children':[a,b,shield,label]}]},
        item('last','ellipse',420,101)],'connections':[wire,dict(wire,id='other',source='T',target='spot',source_site=3,target_site=2),
        {'id':'root','source':'first','target':'last','source_site':3,'target_site':2,'paint_before':'rack'}]}
def xml(path):
    with ZipFile(path) as z:
        assert not any(n.startswith(('ppt/media/','ppt/embeddings/')) for n in z.namelist())
        return E.fromstring(z.read('ppt/slides/slide1.xml'))
def name(s):return s.xpath('string(./*/p:cNvPr/@name)',namespaces=N)
def children(p):return [name(s) for s in p if s.tag.rsplit('}',1)[-1] in ('sp','grpSp','cxnSp')]
def byname(r):return {name(n):n for n in r.xpath('.//p:sp|.//p:grpSp|.//p:cxnSp',namespaces=N)}
def c14(n):return E.tostring(n,method='c14n')

def test_saved_nested_native_ids_scope_and_order_match_snapshot_and_edit(tmp_path):
    sc=fixture();src=tmp_path/'source.json';src.write_text(json.dumps(sc));f=tmp_path/'cell.pptx'
    assert run_request('按这份场景方案原样生成可编辑的 PPT',sources=src,destination=f)['status']=='succeeded'
    r=xml(f);ob=byname(r);ids=[int(n.get('id')) for n in r.findall('.//p:cNvPr',N)]
    assert len(set(ids))==len(ids)
    top=r.find('p:cSld/p:spTree',N);assert children(top)==['first','root','rack','last']
    assert children(ob['cell'])==['spot','block','feed','other','shield','T']
    sn=_scene_snapshot(sc)
    for parent,child_set in [(None,children(top)),('rack',children(ob['rack'])),('cell',children(ob['cell']))]:
        if parent:assert sn['nodes'][parent]['hierarchy']['children']==child_set
        for i,c in enumerate(child_set):
            h=sn['nodes'][c]['hierarchy'];assert (h['parent'],h['index'])==(parent,i)
    for edge in sc['connections']:
        line=ob[edge['id']]
        for key,tag in (('source','stCxn'),('target','endCxn')):
            target=ob[edge[key]];assert line.getparent() is target.getparent()
            ref=line.find('.//a:'+tag,N);assert (ref.get('id'),ref.get('idx'))==(target.xpath('string(./*/p:cNvPr/@id)',namespaces=N),str(edge[key+'_site']))
    # Independently compose both explicit parent transforms, then evaluate right/left sites.
    expected=[]
    for x,y in ((42,48),(110,78)):expected.append([round((18+1.2*(30+.75*x))*10160),round((27+1.2*(9+.75*y))*10160)])
    assert sn['nodes']['feed']['geometry']['endpoints_emu']==expected
    xf=ob['feed'].find('p:spPr/a:xfrm',N);p=xf.find('a:off',N);d=xf.find('a:ext',N)
    assert [int(p.get('x')),int(p.get('y'))]==expected[0]
    assert [int(d.get('cx')),int(d.get('cy'))]==[b-a for a,b in zip(*expected)]
    out=tmp_path/'moved.pptx'
    assert run_request('将第1页的组“cell”整体向右移动 4 mm',sources=f,destination=out)['status']=='succeeded'
    new=xml(out);a,b=[byname(root)['cell'].find('p:grpSpPr/a:xfrm/a:off',N) for root in (r,new)]
    assert int(b.get('x'))-int(a.get('x'))==144000 and b.get('y')==a.get('y')
    b.set('x',a.get('x'));assert c14(r)==c14(new)

def test_diff_repositions_sibling_connector_not_the_root_or_source_geometry():
    sc=fixture();v=deepcopy(sc);v['connections'][0].pop('paint_before')
    changes={c['scene_id']:c for c in diff_scenes(sc,v)['changes']}
    for k in ('cell','feed'):
        assert 'hierarchy' in changes[k]['effective_changes'] and 'geometry' not in changes[k]['effective_changes']
    assert 'root' not in changes or not changes['root']['effective_changes']
    # Moving an apparatus by its declared transform affects the edge, not just the two nodes.
    v=deepcopy(sc);v['objects'][1]['transform']['translate'][1]+=17
    d=diff_scenes(sc,v);assert 'geometry' in next(r for r in d['changes'] if r['scene_id']=='feed')['effective_changes']

@pytest.mark.parametrize('key,value', [('within_group',None),('within_group','rack'),('within_group','absent'),('within_group','spot'),
    ('source','rack'),('target','first'),('target','cell'),('source_site',True),('source_site',8),('paint_before','rack'),
    ('paint_before','root'),('paint_before','feed'),('paint_before','last')])
def test_never_guess_cross_frame_hidden_sites_or_foreground(key,value):
    sc=fixture();sc['connections'][0][key]=value
    with pytest.raises(ValueError):SceneCompiler().compile(sc)

def test_implicit_nested_scope_and_combined_budget_are_rejected():
    sc=fixture();sc['connections'][0].pop('within_group');sc['connections'][0].pop('paint_before')
    with pytest.raises(ValueError,match='root'):SceneCompiler().compile(sc)
    # 8 declared nodes plus three real connectors.
    with pytest.raises(ValueError,match='budget'):SceneCompiler(max_shapes=10).compile(fixture())

@pytest.mark.parametrize('mode',['shape','position','flip'])
def test_untrusted_actual_endpoint_geometry_is_not_bound_to_prepared_coordinates(mode):
    sc=fixture();reg=GeneratorRegistry();base=default_registry()
    for k in ('ellipse','rect','text'):
        a=base.get(k)
        def emit(c,n,p,s,a=a):
            obj=a.emit(c,n,p,s)
            if n=='spot':
                if mode=='shape':obj._element.xpath('p:spPr/a:prstGeom')[0].set('prst','rect')
                elif mode=='position':obj.left+=36000
                else:obj._element.xpath('p:spPr/a:xfrm')[0].set('flipH','1')
            return obj
        reg.register(k,a.prepare,emit)
    with pytest.raises(ValueError,match='group endpoint'):SceneCompiler(reg).compile(sc)


def test_image_handoff_is_requested_not_implicit(tmp_path):
    from PIL import Image
    from scientific_ppt import plan_request
    ref=tmp_path/'source.png';Image.new('RGB',(220,110),'white').save(ref)
    basic='按参考图重建原生可编辑PPT'
    for suffix,expected in [('',False),('，保留这条箭头',False),('，把部件放在同一组',False),('，把箭头和它两端的部件放在同一组',True)]:
        p=plan_request(basic+suffix,sources=[ref])['reference_inspection']
        assert ('attached_leader_layers' in p)==expected
        if expected:assert 'within_group' in p['attached_leader_layers']['plan']
