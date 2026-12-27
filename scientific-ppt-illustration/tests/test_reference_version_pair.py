"""An editable reconstruction and an explicitly requested second native copy are not one output."""
from pathlib import Path
import hashlib,json,sys
import pytest
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_version_chain import pair_intent
from scientific_ppt import main

A=('Please recreate diagram.png as one fully editable PowerPoint slide; use native shapes and editable text, matching the reference. '
   'Then make a second version changing only the indicator fill to copper; keep all labels and the outline.')
B=('Rebuild the attached figure in an editable PPT. Next, create a separate second copy by moving only the pointer down.')
Z='请按这张参考图原样重建可编辑 PPT。然后再做第二版，只把指针移到下方，保持其他对象不变。'

@pytest.mark.parametrize('q',[A,B,Z])
def test_pair_literal_provenance(q):
    rows,scope=pair_intent(q,'diagram.png')
    assert scope=='original_and_second' and [r['input_from'] for r in rows]==['reviewed_reference_plan','version_1']
    assert [r['version'] for r in rows]==['version_1','version_2']
    assert ''.join(''.join(r['request'].split()) for r in rows)==''.join(q.split())

@pytest.mark.parametrize('q',[
    A.split('. Then')[0]+'.', A.replace('Then make','Do not make'),
    A.replace('Then make a second version changing','Then allow future changes to'),
    'Please recreate diagram.png as an editable PPT with the legend “'+A+'”.',
    'The reviewer proposed: '+A, A.replace('fully editable','flattened').replace('editable text','pixels'),
    Z.replace('原样重建','不要重建'), Z.replace('然后再做','不要做'), Z.replace('第二版，只把','第二版的文字说明：'),
])
def test_not_a_second_copy_directive(q):
    assert pair_intent(q,'diagram.png') is None

@pytest.mark.parametrize('q,scope',[(A+' Return only the final deck.','final_only'),
    (Z+' 只给我最终版。','final_only'), (A+' Then create a third version.','confirm_requested_files'),
    (A+' Do not deliver the original.','confirm_requested_files'),(Z+'然后做第三版。','confirm_requested_files'),
    (A+' Return all three files.','confirm_requested_files'),(A.replace('diagram.png','unrelated.png'),'confirm_requested_files'),
    (A+' Do not actually create a second file.','confirm_requested_files'),(Z+'不要生成第二个文件。','confirm_requested_files')])
def test_exceptions_do_not_become_two_deliveries(q,scope):
    assert pair_intent(q,'diagram.png')[1]==scope

def test_cli_plan_execute_no_artifacts_and_single_success(tmp_path,capsys):
    image=tmp_path/'diagram.png';p=Image.new('RGB',(220,140),'white');ImageDraw.Draw(p).rectangle((40,50,160,90),fill='#B98140');p.save(image)
    review=tmp_path/'review.json';review.write_text(json.dumps({'source':image.name,'sha256':hashlib.sha256(image.read_bytes()).hexdigest(),'delivery_mode':'Native','visual_review':False,'style_policy':{'mode':'preserve','source_look':'flat'},'scene_ir':{'schema_version':1,'page':{'width':220,'height':140},'objects':[{'id':'panel','type':'rect','geometry':{'x':40,'y':50,'width':120,'height':40},'style':{'fill':'B98140'}},{'id':'index','type':'text','geometry':{'x':10,'y':12,'width':55,'height':30,'text':'Index'}}]}}))
    before=[p.read_bytes() for p in (image,review)]
    def run(q,out=None):
        args=['--brief','--request',q,'--source',str(image),'--source',str(review)]
        if out:args+=['--execute','--output',str(out)]
        try:main(args)
        except SystemExit as e:assert e.code==2
        return json.loads(capsys.readouterr().out)
    for q,versions in [(A,['version_1','version_2']),(B,['version_1','version_2']),(Z,['version_1','version_2']),
                      (A+' Return only the final deck.',['version_2']),(Z+' 只给我最终版。',['version_2']),
                      (A+' Then create a third version.',[])]:
        plan=run(q);assert plan['parameters']['state']=='explicit_interstep_binding_required'
        assert 'bounded_execution_guide' not in plan['parameters']
        dst=tmp_path/'not-delivered';r=run(q,dst)
        assert r['status']=='needs_input' and r['result'] is None and not dst.exists()
        assert [x['version'] for x in r['requested_deliverables']]==versions
        assert all(x['status']=='pending' and x['path'] is None for x in r['requested_deliverables'])
    single=run('Please make a fully editable PowerPoint version of this figure, keeping its original appearance.',tmp_path/'original')
    assert single['status']=='succeeded' and (tmp_path/'original/figure.pptx').is_file()
    assert before==[p.read_bytes() for p in (image,review)]

def test_different_named_reference_is_not_bound_to_attachment():
    rows,scope=pair_intent(A.replace('diagram.png','unrelated.png'),'diagram.png')
    assert rows[0]['input_from']=='confirm_named_reference' and scope=='confirm_requested_files'
