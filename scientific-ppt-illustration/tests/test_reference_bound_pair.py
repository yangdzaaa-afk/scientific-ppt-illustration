"""Actual optional pair binding reuses the existing scalar editor; independent synthetic values."""
from pathlib import Path
import hashlib,json,subprocess,sys
import pytest
from PIL import Image,ImageDraw
from pptx import Presentation
SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
CLI=SCRIPTS/'scientific_ppt.py'
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
def state(deck):
    p=Presentation(deck);assert len(p.slides)==1
    s={x.name:x for x in p.slides[0].shapes}
    assert set(s)=={'Band','Readout','固定点'} and str(s['固定点'].fill.fore_color.rgb)=='34495E'
    return str(s['Band'].fill.fore_color.rgb),s['Readout'].text
def fixture(p,field='fill_rgb',lang='en',scope='original_and_second'):
    image=p/'diagram.png';plan=p/'reviewed.json';manifest=p/'binding.json'
    im=Image.new('RGB',(330,180),'white');g=ImageDraw.Draw(im);g.rectangle((22,44,115,83),fill='#A77040');g.ellipse((205,103,232,130),fill='#34495E');g.text((120,50),'Warm',fill='black');im.save(image)
    scene={'schema_version':1,'page':{'width':330,'height':180},'objects':[
        {'type':'rect','id':'Band','geometry':{'x':22,'y':44,'width':93,'height':39},'style':{'fill':'A77040'}},
        {'type':'text','id':'Readout','geometry':{'x':120,'y':50,'width':90,'height':32,'text':'Warm'}},
        {'type':'ellipse','id':'固定点','geometry':{'x':205,'y':103,'width':27,'height':27},'style':{'fill':'34495E'}}]}
    save(plan,{'source':image.name,'sha256':sha(image),'delivery_mode':'Native','visual_review':False,'style_policy':{'mode':'preserve','source_look':'flat'},'scene_ir':scene})
    name='Band' if field=='fill_rgb' else 'Readout'; old,new=('A77040','4476B2') if field=='fill_rgb' else ('Warm','Cool')
    if lang=='en':
        q='Please rebuild the attached figure as an editable PPT. Next, create a separate second copy by '+('changing only the Band fill to #4476b2' if field=='fill_rgb' else 'changing the text of "Readout" from "Warm" to "Cool"')+'; leave the rest unchanged.'
        q+=' Return both files.' if scope=='original_and_second' else ' Please return only the final deck.'
    else:
        q='请按这张参考图重建可编辑 PPT，然后做第二版，'+('只把“Band”的填充色由 #A77040 改为 #4476B2' if field=='fill_rgb' else '把现有原生标签“Readout”的文字从“Warm”换成“Cool”')+'，其余对象不变。'
        q+='请分别交付两份文件。' if scope=='original_and_second' else '只需交付最终版 PPT。'
    step={'version':'version_2','from':'version_1','semantic_id':name,'name':name,'field':field,'before':old,'after':new}
    b={'schema':'reviewed-native-versions-v1','image_sha256':sha(image),'reviewed_plan_sha256':sha(plan),'request_sha256':hashlib.sha256(q.encode()).hexdigest(),'deliver':scope,'steps':[step]};save(manifest,b)
    return image,plan,manifest,q
def cli(src,q,out=None,bound=True):
    image,plan,manifest=src;cmd=[sys.executable,'-B',str(CLI),'--brief','--request',q,'--source',str(image),'--source',str(plan)]
    if bound:cmd+=['--version-bindings',str(manifest)]
    if out:cmd+=['--execute','--output',str(out)]
    r=subprocess.run(cmd,capture_output=True);assert r.stdout,r.stderr
    return r.returncode,json.loads(r.stdout)
@pytest.mark.parametrize('field,lang,scope',[
    ('fill_rgb','en','original_and_second'),('text','en','final_only'),('fill_rgb','zh','final_only'),('text','zh','original_and_second')])
def test_cli_really_delivers_requested_versions(tmp_path,field,lang,scope):
    *src,q=fixture(tmp_path,field,lang,scope);before=list(map(sha,src));out=tmp_path/'out'
    rc,j=cli(src,q);assert rc==0 and j['status']=='planned_not_executed' and not out.exists()
    rc,j=cli(src,q,out);assert rc==0 and j['status']=='succeeded',j
    names=['version_1','version_2'] if scope=='original_and_second' else ['version_2']
    assert sorted(x.stem for x in out.iterdir())==names and [r['version'] for r in j['requested_deliverables']]==names
    assert state(out/'version_2.pptx')==(('4476B2','Warm') if field=='fill_rgb' else ('A77040','Cool'))
    receipt=j['edits'][0];assert len(j['edits'])==1 and receipt['parent']=='version_1' and receipt['sha256']==sha(out/'version_2.pptx')
    if scope=='original_and_second':
        assert state(out/'version_1.pptx')==('A77040','Warm') and receipt['parent_sha256']==sha(out/'version_1.pptx')
    assert all(r['status']=='written' and r['sha256']==sha(Path(r['path'])) for r in j['requested_deliverables'])
    assert list(map(sha,src))==before and not list(tmp_path.glob('.reviewed-versions-*'))
@pytest.mark.parametrize('cause',['wrong-image','wrong-reviewed-bytes','duplicate-json-key','bad-parent','wrong-scope','wrong-name','wrong-stable-id','case-sensitive-name','after-mismatch','old-late','extra-step','unsupported-geometry','another-named-file','another-quoted-file-zh','late-rich-text','producer-extra','producer-restrict','producer-negated-zh','producer-unknown-file','already-exists','unbound'])
def test_pair_never_publishes_partial_output(tmp_path,cause):
    chinese=cause in ('another-quoted-file-zh','producer-negated-zh');field='text' if cause=='late-rich-text' else 'fill_rgb'
    *src,q=fixture(tmp_path,field,lang='zh' if chinese else 'en');im,plan,manifest=src;b=json.loads(manifest.read_text());s=b['steps'][0];out=tmp_path/'out'
    if cause=='wrong-image':im.write_bytes(im.read_bytes()+b' ')
    if cause=='wrong-reviewed-bytes':plan.write_bytes(plan.read_bytes()+b' ')
    if cause=='bad-parent':s['from']='version_2'
    if cause=='wrong-scope':b['deliver']='final_only'
    if cause=='wrong-name':s['name']='Readout'
    if cause=='wrong-stable-id':s['semantic_id']='固定点'
    if cause=='case-sensitive-name':q=q.replace('Band fill','band fill')
    if cause=='after-mismatch':s['after']='113355'
    if cause=='old-late':s['before']='000000'
    if cause=='extra-step':q=q.replace('; leave the rest unchanged',' and also rotate the fixed point')
    if cause=='unsupported-geometry':q=q.replace('changing only the Band fill to #4476b2','resizing Band by ten percent')
    if cause=='another-named-file':q=q.replace('the attached figure','another.png, the attached figure')
    if cause=='another-quoted-file-zh':q=q.replace('这张参考图','“other.png”这张参考图')
    if cause=='producer-extra':q=q.replace('as an editable PPT','with a new legend as an editable PPT')
    if cause=='producer-restrict':q=q.replace('as an editable PPT','as an editable PPT; use only text')
    if cause=='producer-negated-zh':q=q.replace('重建可编辑 PPT','重建可编辑 PPT，但不保留原有标签')
    if cause=='producer-unknown-file':q=q.replace('the attached figure','the attached figure with notes from a.pdf')
    if cause=='late-rich-text':
        p=json.loads(plan.read_text());g=p['scene_ir']['objects'][1]['geometry'];g.pop('text');g['runs']=[{'text':'Wa','bold':True},{'text':'rm'}];save(plan,p);b['reviewed_plan_sha256']=sha(plan)
    if cause=='already-exists':out.mkdir();(out/'sentinel').write_text('unchanged')
    b['request_sha256']=hashlib.sha256(q.encode()).hexdigest();save(manifest,b)
    if cause=='duplicate-json-key':manifest.write_text(manifest.read_text().replace('"steps":','"steps": [], "steps":'))
    before=list(map(sha,src));rc,j=cli(src,q,out,bound=cause!='unbound')
    assert rc==2 and j['status']=='needs_input' and list(map(sha,src))==before
    if cause=='unbound':assert [r['status'] for r in j['requested_deliverables']]==['pending','pending']
    else:assert j['requested_deliverables']==[]
    if cause=='already-exists':assert [x.name for x in out.iterdir()]==['sentinel']
    else:assert not out.exists()
    assert not list(tmp_path.glob('.reviewed-versions-*'))
def test_failure_after_both_valid_decks_before_publication(tmp_path,monkeypatch):
    sys.path.insert(0,str(SCRIPTS));import reference_bound_versions as mod
    *src,q=fixture(tmp_path);visited=[]
    def late(staged,dst):
        assert state(staged/'version_1.pptx')==('A77040','Warm')
        assert state(staged/'version_2.pptx')==('4476B2','Warm')
        visited.append(1);raise OSError('simulated exclusive publish refusal')
    monkeypatch.setattr(mod,'publish_new_directory',late)
    with pytest.raises(OSError,match='exclusive publish'):
        mod.run(q,src[:2],src[2],tmp_path/'never',execute=True)
    assert visited==[1] and not (tmp_path/'never').exists() and not list(tmp_path.glob('.reviewed-versions-*'))

def test_independently_worded_edit_and_chinese_stable_name(tmp_path):
    *src,q=fixture(tmp_path);im,plan,bp=src;b=json.loads(bp.read_text())
    q=('Please recreate diagram.png as one fully editable PowerPoint slide; use native shapes and editable text, matching the reference. '
       'Then make a second version in which the only change is the solid fill of the named native object "固定点": set it to #097D62. '
       'Please return both the unchanged reconstruction and the second version.')
    b['request_sha256']=hashlib.sha256(q.encode()).hexdigest()
    b['steps'][0].update(name='固定点',semantic_id='固定点',before='34495E',after='097D62')
    save(bp,b);out=tmp_path/'new';rc,j=cli(src,q,out);assert rc==0 and j['status']=='succeeded',j
    for v,col in ((1,'34495E'),(2,'097D62')):
        sh={s.name:s for s in Presentation(out/('version_%s.pptx'%v)).slides[0].shapes}
        assert str(sh['固定点'].fill.fore_color.rgb)==col and str(sh['Band'].fill.fore_color.rgb)=='A77040'

def test_unbound_final_pair_has_optional_guide_and_correct_parent(tmp_path):
    *src,q=fixture(tmp_path,scope='final_only')
    rc,j=cli(src,q,bound=False)
    assert rc==0 and j['parameters']['optional_pair_binding_guide'].endswith('reviewed-reference-versions.md')
    assert 'edit the saved original' in str(j) and not list(tmp_path.glob('*.pptx'))
