"""A reviewed reconstruction may not replace explicitly named native groups with flat lookalikes."""
from pathlib import Path
import hashlib,json,subprocess,sys
import pytest
from PIL import Image,ImageDraw
from pptx import Presentation

S=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(S))
from reference_group_contract import declared,has_list,names_raster_as_original

REQUEST=('请把 levels.png 原样重绘成第 1 页可编辑的 PPT。两处 Probe 的箭头和对应文字各自组合为一个原生组合，'
         '分别命名为“Lower trace”和“Upper trace”；组合内部箭杆、箭头和文字需独立编辑。')
def cli(q,src,dest=None):
    cmd=[sys.executable,'-B',str(S/'scientific_ppt.py'),'--brief','--request',q]
    for p in src:cmd+=['--source',str(p)]
    if dest:cmd+=['--execute','--output',str(dest)]
    r=subprocess.run(cmd,capture_output=True);assert r.stdout,r.stderr
    return r.returncode,json.loads(r.stdout)
def recipe(folder):
    image=folder/'levels.png';im=Image.new('RGB',(290,180),'white');draw=ImageDraw.Draw(im)
    def arrow(name,y):
        draw.line((40,y,150,y),fill='#41695A',width=3);draw.polygon([(150,y-7),(163,y),(150,y+7)],fill='#41695A');draw.text((60,y-20),'Probe',fill='black')
        def child(kind,role,geom,style):return {'type':kind,'id':role+' '+name,'geometry':geom,'style':style}
        return {'id':name,'type':'group','children':[
            child('path','wire',{'commands':[['M',40,y],['L',150,y]]},{'fill':None,'stroke':'41695A','line_width':3}),
            child('path','tip',{'commands':[['M',150,y-7],['L',163,y],['L',150,y+7],['Z']]},{'fill':'41695A'}),
            child('text','label',{'x':60,'y':y-23,'width':80,'height':16,'text':'Probe'},{'font_size':10})]}
    one=arrow('Lower trace',125);two=arrow('Upper trace',62);im.save(image)
    spec={'source':image.name,'sha256':hashlib.sha256(image.read_bytes()).hexdigest(),'delivery_mode':'Native','visual_review':False,'style_policy':{'mode':'preserve','source_look':'flat'},
          'scene_ir':{'schema_version':1,'page':{'width':290,'height':180},'objects':[one,two]}}
    return image,spec
def test_original_language_as_build_not_saved_deck_edit(tmp_path):
    image,p=recipe(tmp_path);plan=tmp_path/'reviewed.json';plan.write_text(json.dumps(p))
    status,j=cli(REQUEST,[image,plan]);assert status==0 and j['route']=='reference_figure_reconstruction'
    status,j=cli(REQUEST,[image,plan],tmp_path/'out');assert status==0 and j['status']=='succeeded'
    actual=Presentation(tmp_path/'out/figure.pptx').slides[0].shapes
    assert [(s.name,len(s.shapes)) for s in actual]==[('Lower trace',3),('Upper trace',3)]
    report=json.loads((tmp_path/'out/reconstruction.json').read_text())
    assert [s['group'] for s in report['verified_native_groups']]==['Lower trace','Upper trace']
@pytest.mark.parametrize('cause',['flatten','wrong-case','missing-name','wrong-caption','tip-only','placeholder','unpainted-tip','invisible-shaft','degenerate-tip','detached-decoy','nested-instead','omitted-plan','duplicate-request','ambiguous-list','stale-source'])
def test_refuse_group_substitution_or_unbound_names(tmp_path,cause):
    image,p=recipe(tmp_path);plan=tmp_path/'reviewed.json';src=[image,plan];q=REQUEST
    scene=p['scene_ir'];a,b=scene['objects'];kids=b['children'];op=kids[1]
    if cause=='flatten':scene['objects']=a['children']+kids
    if cause=='wrong-case':b['id']='upper trace'
    if cause=='missing-name':b['id']='Some other group'
    if cause=='wrong-caption':kids[2]['geometry']['text']='Not the stated label'
    if cause=='tip-only':kids.pop(0)
    if cause=='placeholder':kids[1]={'type':'rect','id':'placeholder','geometry':{'x':160,'y':55,'width':13,'height':13}}
    if cause=='unpainted-tip':op['style']['fill']=['41695A',0]
    if cause=='invisible-shaft':kids[0]['style']['line_width']=0
    if cause=='degenerate-tip':op['geometry']['commands']=[['M',120,60],['L',130,60],['L',140,60],['Z']]
    if cause=='detached-decoy':op['geometry']['commands']=[['M',210,80],['L',230,89],['L',210,98],['Z']]
    if cause=='nested-instead':scene['objects']=[a,{'type':'group','id':'Outer','children':[b]}]
    if cause=='omitted-plan':src=[image]
    if cause=='duplicate-request':q=q.replace('“Upper trace”','“Lower trace”')
    if cause=='ambiguous-list':q=q.replace('“Upper trace”','Upper trace')
    if cause=='stale-source':p['sha256']='1'*64
    plan.write_text(json.dumps(p));old=image.read_bytes(),plan.read_bytes()
    status,j=cli(q,src,tmp_path/'reject');assert status!=0 and j['status']!='succeeded' and not (tmp_path/'reject').exists()
    assert (image.read_bytes(),plan.read_bytes())==old
@pytest.mark.parametrize('text,names',[
    ('两个原生组合分别命名为“左边”和“右边”。',['左边','右边']),
    ('Make separate native groups named "Low", "Middle", and "High".',['Low','Middle','High']),
    ('Keep the caption “原生组合，分别命名为甲和乙”.',None)])
def test_group_name_list_and_literals(text,names):
    b=declared(text)
    assert (b['names'] if b else None)==names
@pytest.mark.parametrize('q',[REQUEST.replace('levels.png','other.png'),REQUEST.replace('原样重绘','不要重绘'),
    '如果'+REQUEST,REQUEST+'然后另存第二版。',REQUEST.replace('原样重绘成','只把右边图的颜色改成'),REQUEST.replace('。两处','，同时导出 PNG。两处')])
def test_attachment_not_authority_to_redraw(q):assert not names_raster_as_original(q,'levels.png')
