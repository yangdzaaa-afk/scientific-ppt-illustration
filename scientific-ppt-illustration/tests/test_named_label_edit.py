# SPDX-License-Identifier: MIT
"""Do not flatten authored science text; inspect the actual native target once."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json
import sys
from lxml import etree as E
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.util import Mm,Pt
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N,patch_pptx,set_semantic_metadata
from scientific_ppt import main,plan_request,run_request
from named_label_edit import requested_edit

def label(name='phase-id',txt='β phase'):return f'把第1页标签“{name}”的文字改为“{txt}”'
def formula(name='phase-id',val='ΔG_{ads}^{2−}'):return f'把第1页的“{name}”改为{val}，使用原生上下标'
def make(p,kind='plain'):
    prs=Presentation();s=prs.slides.add_slide(prs.slide_layouts[6])
    box=s.shapes.add_textbox(Mm(15),Mm(15),Mm(60),Mm(12));box.name='Working label'
    set_semantic_metadata(box,{'id':'phase-id','role':'an authored label'})
    paragraph=box.text_frame.paragraphs[0];r=paragraph.add_run();r.text='α phase'
    if kind!='unstyled':
        r.font.name='Arial';r.font.bold=True;r.font.size=Pt(14);r.font.color.rgb=RGBColor.from_string('456C84')
        r._r.get_or_add_rPr().set('lang','el-GR')
    if kind=='complex':
        r.text='α';a=paragraph.add_run();a.text='Fe';a.font.name='Arial';a.font.color.rgb=RGBColor.from_string('B73721')
        b=paragraph.add_run();b.text='2−';b.font.name='Times New Roman';b.font.italic=True;b._r.get_or_add_rPr().set('baseline','26000')
        c=paragraph.add_run();c.text='β';c._r.get_or_add_rPr().set('baseline','-18500')
    if kind=='styled runs':
        r.text='α';second=deepcopy(r._r);second.find('a:t',N).text='β';paragraph._p.append(second)
    if kind=='manual script':r._r.get_or_add_rPr().set('baseline','18400')
    if kind=='link':r.hyperlink.address='https://example.org/'
    if kind=='hidden':box._element.find('p:nvSpPr/p:cNvPr',N).set('hidden','1')
    if kind=='multipara':box.text_frame.add_paragraph().text='Keep β intact'
    if kind=='field':r._r.tag='{'+N['a']+'}fld';r._r.set('id','{711C3741-465E-4CF3-90AD-E52F8077B3C0}')
    if kind=='old unicode script':r.text='α₂'
    if kind=='placeholder':E.SubElement(box._element.find('p:nvSpPr/p:nvPr',N),'{'+N['p']+'}ph',idx='3')
    if kind=='shape hyperlink':
        E.SubElement(box._element.find('p:nvSpPr/p:cNvPr',N),'{'+N['a']+'}hlinkClick',action='ppaction://hlinkshowjump?jump=nextslide')
    if kind=='inherited script':
        pr=paragraph._p.get_or_add_pPr();E.SubElement(pr,'{'+N['a']+'}defRPr',baseline='30000')
    other=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(90),Mm(18),Mm(20),Mm(15));other.text='α manual';other.name='Guarded marker'
    if kind=='duplicate':other.name='Working label'
    if kind=='collision':other.name='phase-id'
    prs.save(p);return p

def tree(p):
    with ZipFile(p) as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))
def target(root,name):return root.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name=$n]]',namespaces=N,n=name)[0]
def canon(x):return E.tostring(x,method='c14n')
def runs(sh):return sh.findall('p:txBody/a:p/a:r',N)
def collect(sh):
    return [(r.find('a:t',N).text,r.find('a:rPr',N).get('baseline') if r.find('a:rPr',N) is not None else None) for r in runs(sh)]

@pytest.mark.parametrize('native_formula',[False,True])
def test_real_binding_and_execute_share_actual_source_without_overwriting(tmp_path,capsys,monkeypatch,native_formula):
    import edit_native
    p=make(tmp_path/'source.pptx');src=p.read_bytes();dst=tmp_path/'new.pptx';q=formula() if native_formula else label()
    with monkeypatch.context() as noedit:
        noedit.setattr(edit_native,'patch_pptx',lambda *a,**k:pytest.fail('discovery wrote a new file'))
        main(['--request',q,'--source',str(p),'--brief'])
    b=json.loads(capsys.readouterr().out);r=b['source_binding']
    assert b['route']==('scientific_text_formatting' if native_formula else 'localized_style_edit')
    assert r['state']=='bound_not_executed' and 'missing_inputs' not in b and set(tmp_path.iterdir())=={p}
    assert r['source_sha256']==sha256(src).hexdigest() and r['target_count']==1
    assert r['targets'][0]['name']=='Working label' and r['targets'][0]['previous_text']=='α phase'
    assert ['references/local-editing.md']==b['documents'] and b['parameters']==r['parameters']
    main(['--request',q,'--source',str(p),'--brief','--execute','--output',str(dst)])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded' and p.read_bytes()==src
    old,new=tree(p),tree(dst);a,bb=[target(x,'Working label') for x in (old,new)]
    expect=[('ΔG',None),('ads','-25000'),('2−','30000')] if native_formula else [('β phase',None)]
    assert collect(bb)==expect
    for nr in runs(bb):
        clone=deepcopy(nr);clone.find('a:t',N).text='α phase';clone.find('a:rPr',N).attrib.pop('baseline',None)
        assert canon(clone)==canon(deepcopy(runs(a)[0]))
    parent=runs(bb)[0].getparent();idx=parent.index(runs(bb)[0]);parent[idx:idx+len(runs(bb))]=[deepcopy(runs(a)[0])]
    assert canon(old)==canon(new)
    with ZipFile(p) as x, ZipFile(dst) as y:
        assert set(x.namelist())==set(y.namelist())
        changed={n for n in x.namelist() if x.read(n)!=y.read(n)}
        assert changed <={'ppt/slides/slide1.xml','docProps/core.xml'}
        if 'docProps/core.xml' in changed:
            from office_output import EDITOR,username
            l,h=[E.fromstring(z.read('docProps/core.xml')) for z in (x,y)]
            prev,curr=l.find(EDITOR),h.find(EDITOR);assert curr.text==username()
            if prev is None:h.remove(curr)
            else:curr.text=prev.text
            assert canon(l)==canon(h)


@pytest.mark.parametrize('kind',['plain','unstyled'])
def test_supported_second_formula_keeps_canonical_runs_and_plain_cannot_flatten(tmp_path,kind):
    p=make(tmp_path/'orig.pptx',kind);first=tmp_path/'first.pptx';second=tmp_path/'second.pptx'
    assert run_request(formula(val='X_{ads}'),sources=p,destination=first)['status']=='succeeded'
    before=first.read_bytes();q=formula(val='ΔG_{ox}^{−}')
    target_row=plan_request(q,sources=first)['source_binding']['targets'][0]
    assert target_row['previous_runs']==[{'text':'X','baseline':0},{'text':'ads','baseline':-25000}]
    assert run_request(q,sources=first,destination=second)['status']=='succeeded'
    assert collect(target(tree(second),'Working label'))==[('ΔG',None),('ox','-25000'),('−','30000')]
    assert run_request(label(),sources=first,destination=tmp_path/'flatten.pptx')['status']!='succeeded'
    assert not (tmp_path/'flatten.pptx').exists() and first.read_bytes()==before


@pytest.mark.parametrize('kind',['complex','styled runs','manual script','link','hidden','multipara','field',
                                    'old unicode script','placeholder','shape hyperlink','inherited script','duplicate','collision'])
@pytest.mark.parametrize('style',['text','formula'])
def test_protected_rich_and_unbound_labels_refuse_both_paths(tmp_path,kind,style):
    p=make(tmp_path/'source.pptx',kind);name='Working label' if kind=='duplicate' else 'phase-id'
    q=label(name) if style=='text' else formula(name);src=p.read_bytes()
    b=plan_request(q,sources=p)['source_binding'];assert b['state']=='invalid_supplied_input' and 'targets' not in b
    result=run_request(q,sources=p,destination=tmp_path/'no.pptx')
    assert result['status']!='succeeded' and not (tmp_path/'no.pptx').exists() and p.read_bytes()==src


@pytest.mark.parametrize('kind,q',[
    ('plain',label(txt='Fe^{2+}')),('plain',label(txt='α₂')),('plain',label(txt='V_RHE')),
    ('plain',formula(val='X_{2')),('plain',formula(val='X_{}')),('plain',formula(val='X_{{A}}')),
    ('plain',formula(val='X^{²}')),('plain',formula(val='X_{A}+Y^')),('plain',formula(val='X₂')),
    ('plain',label('Guarded marker')),('plain',label('missing')),('plain',label().replace('第1页','第2页'))])
def test_scientific_ambiguity_and_wrong_objects_are_never_guessed(tmp_path,kind,q):
    p=make(tmp_path/'src.pptx',kind);dst=tmp_path/'no.pptx';before=p.read_bytes()
    r=run_request(q,sources=p,destination=dst)
    assert r['status']!='succeeded' and not dst.exists() and p.read_bytes()==before


@pytest.mark.parametrize('q',['把第1页标签的文字改为“Feed A”','把标签“Working label”的文字改为“Feed A”'])
def test_missing_explicit_scope_needs_input(tmp_path,q):
    p=make(tmp_path/'x.pptx')
    assert plan_request(q,sources=p)['source_binding']['state']=='needs_input'
    assert run_request(q,sources=p,destination=tmp_path/'no.pptx')['status']!='succeeded'


@pytest.mark.parametrize('q',['图注写着：把第1页标签“Label 1”的文字改为“Feed A”',
        '仅检查标签中的X_{ads}，不要改字','把第1页标签“Label 1”的文字改为“Feed A”，然后重绘箭头',
        '把第1页的“Label 1”改为X_{ads}，使用原生上下标，并移动标签','将整页的 H2O 自动纠正为化学式'])
def test_caption_and_multi_intent_are_not_scoped_label_edits(q):assert requested_edit(q) is None


def test_literal_text_does_not_infer_scientific_meaning(tmp_path):
    p=make(tmp_path/'x.pptx');dst=tmp_path/'changed.pptx'
    assert run_request(label(txt='CO2 at α phase'),sources=p,destination=dst)['status']=='succeeded'
    assert collect(target(tree(dst),'Working label'))==[('CO2 at α phase',None)]


def test_explicit_conflicting_target_is_not_applied(tmp_path):
    p=make(tmp_path/'src.pptx');dst=tmp_path/'no.pptx';r=run_request(label(),sources=p,destination=dst,
        operations=[{'slide':1,'name':'Guarded marker','text':'unrelated'}])
    assert r['status']!='succeeded' and not dst.exists()

def test_long_source_and_advanced_paint_not_duplicated_in_formula(tmp_path):
    for case in ('long','advanced'):
        src=make(tmp_path/(case+'.pptx'));prs=Presentation(src);sh=prs.slides[0].shapes[0]
        run=sh.text_frame.paragraphs[0].runs[0]
        if case=='long':run.text='long label ' * 30
        else:E.SubElement(run._r.get_or_add_rPr(),'{'+N['a']+'}effectLst')
        prs.save(src);before=src.read_bytes();dst=tmp_path/(case+'-out.pptx')
        b=plan_request(formula(),sources=src)['source_binding']
        assert b['state']=='invalid_supplied_input' and 'targets' not in b
        assert run_request(formula(),sources=src,destination=dst)['status']!='succeeded'
        assert src.read_bytes()==before and not dst.exists()


@pytest.mark.parametrize('old,new,expected',[
    ('ΔG_{ads}^{‡}','ΔG_{des}^{‡}',[('ΔG',None),('des','-25000'),('‡','30000')]),
    ('G′_{gel}','G′_{sol}',[('G′',None),('sol','-25000')]),
])
def test_explicit_symbols_bind_and_reedit_true_native_runs(tmp_path,old,new,expected):
    src=make(tmp_path/'source.pptx');first=tmp_path/'first.pptx';out=tmp_path/'out.pptx'
    # Exercise introduction into a previously ordinary label as well as
    # source-side canonical replay of the resulting formula on its next edit.
    assert run_request(formula(val=old),sources=src,destination=first)['status']=='succeeded'
    before=first.read_bytes();q=formula(val=new);brief=plan_request(q,sources=first)['source_binding']
    assert brief['source_sha256']==sha256(before).hexdigest() and brief['state']=='bound_not_executed'
    assert brief['targets'][0]['proposed_runs']==[{'text':t,'baseline':int(b or 0)} for t,b in expected]
    assert run_request(q,sources=first,destination=out)['status']=='succeeded'
    assert first.read_bytes()==before and collect(target(tree(out),'Working label'))==expected


@pytest.mark.parametrize('markup',['G_{‡}','G‡_{ads}','G^{‡x}','G^{†}','G^{′}',"G'_{gel}",'G″_{gel}',
                                     'G′′_{gel}','′G_{gel}','3′_{gel}','ΔG^{‡_{a}}'])
def test_noncontract_symbol_and_placement_remain_refused(tmp_path,markup):
    p=make(tmp_path/'source.pptx');src=p.read_bytes();out=tmp_path/'unexpected.pptx'
    q=formula(val=markup)
    assert plan_request(q,sources=p)['source_binding']['state']=='invalid_supplied_input'
    assert run_request(q,sources=p,destination=out)['status']!='succeeded'
    assert not out.exists() and p.read_bytes()==src


@pytest.mark.parametrize('style',['manual offset','selected color'])
def test_known_symbols_do_not_grant_permission_to_normalize_author_runs(tmp_path,style):
    src=make(tmp_path/'source.pptx');std=tmp_path/'standard.pptx';manual=tmp_path/'manual.pptx'
    assert run_request(formula(val='ΔG_{ads}^{‡}'),sources=src,destination=std)['status']=='succeeded'
    p=Presentation(std);last=p.slides[0].shapes[0].text_frame.paragraphs[0].runs[-1]
    if style=='manual offset':last._r.get_or_add_rPr().set('baseline','31800')
    else:last.font.color.rgb=RGBColor.from_string('A52B33')
    p.save(manual);before=manual.read_bytes();q=formula(val='ΔG_{des}^{‡}');out=tmp_path/'no.pptx'
    assert plan_request(q,sources=manual)['source_binding']['state']=='invalid_supplied_input'
    assert run_request(q,sources=manual,destination=out)['status']!='succeeded'
    assert not out.exists() and manual.read_bytes()==before
