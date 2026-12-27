"""Real read-only planning and execution boundary for explicitly retained revision chains."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hashlib,json
from PIL import Image,ImageDraw
import pytest

from reference_version_chain import pending
from scientific_ppt import main

ORIGINAL=('Please make a fully editable PowerPoint version of this figure, keeping its original appearance. '
          'Keep that original; for a second version, change just the orange Guide post to plum. '
          'Then, starting with the plum version, shorten that same post to three-quarters of its original height '
          'without moving its foot. Please keep everything else as it was and let me see all three versions.')
ALT=('Reconstruct an editable PPT from the reference. Preserve the first copy. '
     'In a separate second copy, rename the label to phase. Next, from that copy, '
     'move the label down. Provide 3 separate copies.')
ZH = ('请按这张参考图原样重建可编辑 PPT，保留原稿；第二版把橙色导柱改成梅紫色。'
      '然后从第二版继续，把同一根导柱缩短到原来的四分之三，底部不动。请分别交付三份文件。')
FILES = ORIGINAL.replace('all three versions', 'all three files')
FINAL_ONLY = ORIGINAL.replace('and let me see all three versions', '; you need not show all three versions. Return only the final deck')
CONFUSING_BASE = ORIGINAL.replace('the plum version', 'the not yet edited version')
ZH_FINAL = ZH.replace('请分别交付三份文件', '不必交付三份文件，只给我最后一版')
ZH_UNKNOWN = ZH.replace('从第二版继续', '从尚未修改的版本继续')

@pytest.mark.parametrize('q',[ORIGINAL,ALT,ORIGINAL.replace('without moving its foot', "but do not move its foot")])
def test_named_dependent_copy(q):
    rows=pending(q); assert [r['input_from']for r in rows]==['reviewed_reference_plan','version_1','version_2']
    assert ''.join(''.join(r['request'].split())for r in rows)==''.join(q.split())
    assert [r['version']for r in rows]==['version_1','version_2','version_3']

@pytest.mark.parametrize('swap,expected',[('original','version_1'),('initial','version_1'),
    ('orange','confirm_named_prior_version'),('blue','confirm_named_prior_version'),('edited','version_2')])
def test_never_infer_target_from_any_preceding_color(swap,expected):
    assert pending(ORIGINAL.replace('with the plum version','with the '+swap+' version'))[2]['input_from']==expected

@pytest.mark.parametrize('q',[
    'Please remake this figure and keep it editable.',
    'Please reconstruct this figure for the third version of a paper.',
    'Please remake this caption literally: “'+ORIGINAL+'”',
    ORIGINAL.replace('change just','do not change just'),
    ORIGINAL.replace('let me see all three versions','do not show all three versions'),
    ORIGINAL.replace('Keep that original;', 'If we keep that original;'),
    ORIGINAL.replace('Then, starting with the plum version,','Then,'),
    ORIGINAL.replace('all three versions','the original only'),
    ORIGINAL.replace('Keep that original;', 'Remove that original;'),
    'The reviewer suggested: '+ORIGINAL,
])
def test_nonchain_not_converted_to_revision_queue(q): assert pending(q) is None

def test_actual_cli_unbound_versions_never_write_only_original(tmp_path,capsys):
    ref=tmp_path/'panel.png';im=Image.new('RGB',(220,140),'white');draw=ImageDraw.Draw(im);draw.rectangle((40,50,160,90),fill='#BA8844');draw.ellipse((20,20,30,30),fill='#777777');im.save(ref)
    cfg=tmp_path/'reviewed.json';cfg.write_text(json.dumps({'delivery_mode':'Native','source':ref.name,
       'sha256':hashlib.sha256(ref.read_bytes()).hexdigest(),'style_policy':{'mode':'preserve','source_look':'flat'},
       'scene_ir':{'schema_version':1,'page':{'width':220,'height':140},'objects':[
          {'id':'patch','type':'rect','geometry':{'x':40,'y':50,'width':120,'height':40},'style':{'fill':'BA8844'}},
          {'id':'dot','type':'ellipse','geometry':{'x':20,'y':20,'width':10,'height':10},'style':{'fill':'777777'}}]}}))
    hashes=[p.read_bytes() for p in (ref,cfg)]
    def run(q,*args):
        try:main(['--request',q,'--source',str(ref),'--source',str(cfg),'--brief',*args])
        except SystemExit as e:assert e.code == 2
        return json.loads(capsys.readouterr().out)
    for q in (ORIGINAL,ALT,FILES,ZH,CONFUSING_BASE,ZH_UNKNOWN):
        plan=run(q);assert plan['parameters']['state']=='explicit_interstep_binding_required'
        assert [r['version'] for r in plan['parameters']['unbound_stages']]==['version_1','version_2','version_3']
        dst=tmp_path/'never';result=run(q,'--execute','--output',str(dst))
        assert not dst.exists() and result['status']=='needs_input' and result['result'] is None
        assert all(r['status']=='pending' and r['path'] is None for r in result['requested_deliverables'])
        assert result['requested_deliverables'][2]['input_from']==('confirm_named_prior_version' if q in (CONFUSING_BASE,ZH_UNKNOWN) else 'version_2')
    for q in (ORIGINAL+' Actually, only the final version is wanted.', ZH+'只给我最终版。',
              ORIGINAL+' Return only the final deck.'):
        plan=run(q)
        assert plan['parameters']['delivery_scope']=='confirm_requested_files'
        assert len(plan['parameters']['unbound_stages'])==3
        dst=tmp_path/'clarify'; result=run(q,'--execute','--output',str(dst))
        assert result['status']=='needs_input' and result['result'] is None and not dst.exists()
        assert result['requested_deliverables']==[] and result['delivery_scope']['state']=='confirm_requested_files'
    for q in (FINAL_ONLY, ZH_FINAL, ORIGINAL.replace('let me see all three versions', 'return only the final deck')):
        assert run(q)['parameters']['delivery_scope']=='final_only'
        dst=tmp_path/'final'; result=run(q,'--execute','--output',str(dst))
        assert result['status']=='needs_input' and result['result'] is None and not dst.exists()
        assert result['delivery_scope']=={'state':'final_only','required_work_versions':['version_1','version_2','version_3']}
        assert [(r['version'],r['status'],r['path']) for r in result['requested_deliverables']]==[('version_3','pending',None)]
    zh_single=run(ZH.split('，保留原稿')[0]+'。','--execute','--output',str(tmp_path/'single-zh'))
    assert zh_single['status']=='succeeded' and (tmp_path/'single-zh'/'figure.pptx').is_file()
    verified=run(ORIGINAL.split('. Keep that original')[0]+'.','--execute','--output',str(tmp_path/'single'))
    assert verified['status']=='succeeded' and (tmp_path/'single'/'figure.pptx').is_file(), verified
    assert [p.read_bytes() for p in (ref,cfg)]==hashes

@pytest.mark.parametrize('req,expected',[
    (FILES,'version_2'), (CONFUSING_BASE, 'confirm_named_prior_version'),
    (ORIGINAL.replace('the plum version','the other edited version'),'confirm_named_prior_version'),
    (ZH, 'version_2'), (ZH.replace('从第二版','从第一版'), 'version_1'),
    (ZH.replace('从第二版','从梅紫色版'), 'version_2'), (ZH_UNKNOWN, 'confirm_named_prior_version'),
])
def test_explicit_dependencies_use_complete_names(req,expected):
    rows=pending(req)
    assert rows[2]['input_from']==expected
    assert ''.join(''.join(r['request'].split())for r in rows)==''.join(req.split())

@pytest.mark.parametrize('req',[
    FINAL_ONLY, ZH_FINAL, ZH.replace('原样重建', '不要重建'), ZH.replace('把橙色导柱改成梅紫色','不要把橙色导柱改成梅紫色'),
    '请按参考图重建可编辑 PPT，图中的注释原文：“'+ZH+'”',
    '假设有人这样说：'+ZH, '请按参考图重建可编辑 PPT，保留原稿；第二版是标签文字。',
])
def test_do_not_report_unauthorized_files(req):
    assert pending(req) is None
