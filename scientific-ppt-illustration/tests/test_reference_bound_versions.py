"""User-entry replay of source/parent-bound scalar versions. All data is invented."""
import copy, hashlib, json, subprocess, sys
from pathlib import Path
from zipfile import ZipFile
from PIL import Image, ImageDraw
from pptx import Presentation
import pytest

CLI=Path(__file__).resolve().parents[1]/'scripts/scientific_ppt.py'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v): p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
def fixture(root,scope='all_three',parent='version_2',zh=False):
    image=root/'panel.png';plan=root/'review.json';binding=root/'binding.json'
    im=Image.new('RGB',(360,200),'white');g=ImageDraw.Draw(im);g.rectangle((28,44,108,104),fill='#CE8042');g.text((160,56),'Standby',fill='black');g.ellipse((234,125,259,150),fill='#324358');im.save(image)
    scene={'schema_version':1,'page':{'width':360,'height':200},'objects':[
      {'id':'gate','type':'rect','geometry':{'x':28,'y':44,'width':80,'height':60},'style':{'fill':'CE8042'}},
      {'id':'legend','type':'text','geometry':{'x':160,'y':56,'width':145,'height':40,'text':'Standby'},'style':{'font_size':12}},
      {'id':'sentinel','type':'ellipse','geometry':{'x':234,'y':125,'width':25,'height':25},'style':{'fill':'324358'}}]}
    save(plan,{'source':image.name,'sha256':sha(image),'delivery_mode':'Native','visual_review':False,'style_policy':{'mode':'preserve','source_look':'flat'},'scene_ir':scene})
    steps=[dict(version='version_2',**{'from':'version_1'},name='gate',semantic_id='gate',field='fill_rgb',before='CE8042',after='26765F'),
           dict(version='version_3',**{'from':parent},name='legend',semantic_id='legend',field='text',before='Standby',after='Active')]
    if zh:
        req=('请按参考图重建可编辑 PPT，保留原稿；第二版把“gate”的填充从 #CE8042 改为 #26765F。然后从'+
             ('第一版' if parent=='version_1' else '第二版')+'继续，把“legend”的文字从“Standby”改为“Active”。'+
             ('请分别交付三份文件。' if scope=='all_three' else '只给我最终版。'))
    else:
        req=('Reconstruct an editable PPT from the reference. Keep the original; for a second version, change the fill of "gate" from #CE8042 to #26765F. Then, starting with the '+
             ('original' if parent=='version_1' else 'second')+' version, rename the label "legend" from "Standby" to "Active". '+
             ('Return all three files.' if scope=='all_three' else 'Return only the final deck.'))
    b=dict(schema='reviewed-native-versions-v1',image_sha256=sha(image),reviewed_plan_sha256=sha(plan),request_sha256=hashlib.sha256(req.encode()).hexdigest(),deliver=scope,steps=steps);save(binding,b)
    return image,plan,binding,req

def cli(sources,req,output=None,execute=True,extra=()):
    image,plan,binding=sources
    cmd=[sys.executable,'-B',str(CLI),'--brief','--request',req,'--source',str(image),'--source',str(plan),'--version-bindings',str(binding)]
    if execute:cmd+=['--execute']
    if output:cmd+=['--output',str(output)]
    r=subprocess.run(cmd+list(extra),capture_output=True)
    assert r.stdout, r.stderr
    return r.returncode,json.loads(r.stdout)

def inspect(p):
    deck=Presentation(p);assert len(deck.slides)==1
    with ZipFile(p) as z:assert z.testzip() is None and not any(n.startswith('ppt/media/') for n in z.namelist())
    sh={s.name:s for s in deck.slides[0].shapes}
    assert len(sh)==3 and str(sh['sentinel'].fill.fore_color.rgb)=='324358'
    return str(sh['gate'].fill.fore_color.rgb),sh['legend'].text

@pytest.mark.parametrize('scope,parent,zh',[('all_three','version_2',False),('final_only','version_2',True),('all_three','version_1',True),('final_only','version_1',False)])
def test_real_versions(tmp_path,scope,parent,zh):
    *src,q=fixture(tmp_path,scope,parent,zh);before=list(map(sha,src));out=tmp_path/'out'
    rc,plan=cli(src,q,execute=False);assert rc==0 and plan['status']=='planned_not_executed' and not out.exists()
    rc,r=cli(src,q,out);assert (rc,r['status'])==(0,'succeeded'),r
    paths={p.stem:p for p in out.iterdir()}
    assert list(map(sha,src))==before and set(paths)==(set(['version_1','version_2','version_3']) if scope=='all_three' else {'version_3'})
    finalcolor='26765F' if parent=='version_2' else 'CE8042'
    assert inspect(paths['version_3'])==(finalcolor,'Active')
    if scope=='all_three':
        assert inspect(paths['version_1'])==('CE8042','Standby') and inspect(paths['version_2'])==('26765F','Standby')
        assert r['edits'][1]['parent_sha256']==sha(paths[parent])
    else:
        assert r['edits'][1]['parent_sha256']==r['edits'][0]['sha256' if parent=='version_2' else 'parent_sha256']
    assert all(sha(Path(x['path']))==x['sha256'] for x in r['requested_deliverables'])

@pytest.mark.parametrize('cause',['image','plan','intent','parent','output_scope','id_mismatch','value_mismatch','failed_third','unreviewed','host','preexisting'])
def test_refuses_without_partial_output(tmp_path,cause):
    *src,req=fixture(tmp_path);image,plan,binding=src;b=json.loads(binding.read_text());out=tmp_path/'out';extra=[]
    if cause=='image':image.write_bytes(image.read_bytes()+b' ')
    if cause=='plan':plan.write_text(plan.read_text()+' ')
    if cause=='intent':req=req.replace('26765F','A04F32');b['request_sha256']=hashlib.sha256(req.encode()).hexdigest()
    if cause=='parent':b['steps'][1]['from']='version_1'
    if cause=='output_scope':b['deliver']='final_only'
    if cause=='id_mismatch':b['steps'][0]['semantic_id']='sentinel'
    if cause=='value_mismatch':
        req=req.replace('CE8042','FFFF00');b['request_sha256']=hashlib.sha256(req.encode()).hexdigest();b['steps'][0]['before']='FFFF00'
    if cause=='failed_third':
        req=req.replace('Standby','Broken');b['request_sha256']=hashlib.sha256(req.encode()).hexdigest();b['steps'][1]['before']='Broken'
    if cause=='unreviewed':
        j=json.loads(plan.read_text());j.pop('visual_review');save(plan,j);b['reviewed_plan_sha256']=sha(plan)
    if cause=='host':extra=['--allow-host']
    if cause=='preexisting':out.mkdir();(out/'keep').write_text('retain')
    save(binding,b);before=list(map(sha,src));rc,r=cli(src,req,out,extra=extra)
    assert rc==2 and r['status']=='needs_input' and r['requested_deliverables']==[] and list(map(sha,src))==before
    assert not list(tmp_path.glob('.reviewed-versions-*'))
    if cause=='preexisting':assert [p.name for p in out.iterdir()]==['keep'] and (out/'keep').read_text()=='retain'
    else:assert not out.exists()

def test_third_edit_on_actual_changed_scalar_uses_parent_precondition(tmp_path):
    *src,q=fixture(tmp_path); b=json.loads(src[2].read_text()); last=b['steps'][1]
    last.update(semantic_id='gate',name='gate',field='fill_rgb',before='26765F',after='814C95')
    q=q.replace('rename the label "legend" from "Standby" to "Active"','change the fill of "gate" from #26765F to #814C95')
    b['request_sha256']=hashlib.sha256(q.encode()).hexdigest();save(src[2],b)
    rc,r=cli(src,q,tmp_path/'lineage');assert rc==0,r
    assert inspect(tmp_path/'lineage/version_3.pptx')==('814C95','Standby')
    assert r['edits'][1]['parent_sha256']==sha(tmp_path/'lineage/version_2.pptx')
    # Same supported target and value on the wrong earlier file must not pass.
    q=q.replace('the second version, change the fill of "gate" from #26765F','the original version, change the fill of "gate" from #26765F')
    last['from']='version_1';b['request_sha256']=hashlib.sha256(q.encode()).hexdigest();save(src[2],b)
    rc,refused=cli(src,q,tmp_path/'wrong');assert rc==2 and not (tmp_path/'wrong').exists()
    assert 'solid RGB fill' in refused['errors'][0]

def test_preflight_conflict_and_unsupported_text_are_not_normalized(tmp_path):
    *src,q=fixture(tmp_path)
    q=q.replace('Return all three files.','Return all three files. Also resize the gate.')
    b=json.loads(src[2].read_text());b['request_sha256']=hashlib.sha256(q.encode()).hexdigest();save(src[2],b)
    rc,r=cli(src,q,tmp_path/'extra');assert rc==2 and r['requested_deliverables']==[] and not (tmp_path/'extra').exists()
