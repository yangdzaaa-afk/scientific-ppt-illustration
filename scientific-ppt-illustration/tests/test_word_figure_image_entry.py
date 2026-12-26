# SPDX-License-Identifier: MIT
from pathlib import Path
from hashlib import sha256
import sys
from copy import deepcopy
from zipfile import ZipFile
from PIL import Image,ImageDraw
from docx import Document
from docx.shared import Cm
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request,plan_request
from word_figure_image import intent, bind, apply_bound
from office_pictures import locate
from office_output import xml
from native_scripts import W
from origin_package import R

Q='把 Word 图 2 换成这张新图，保留图注和交叉引用'
H=lambda p:sha256(Path(p).read_bytes()).hexdigest()
def field(p, instruction, text, *,complex=False,dirty=False):
    if not complex:
        n=OxmlElement('w:fldSimple');n.set(qn('w:instr'),instruction)
        if dirty:n.set(qn('w:dirty'),'true')
        r=OxmlElement('w:r');t=OxmlElement('w:t');t.text=text;r.append(t);n.append(r);p._p.append(n)
    else:
        for tag,v in [('fldChar','begin'),('instrText',instruction),('fldChar','separate'),('t',text),('fldChar','end')]:
            r=OxmlElement('w:r');n=OxmlElement('w:'+tag)
            if tag=='fldChar':
                n.set(qn('w:fldCharType'),v)
                if dirty and v=='begin':n.set(qn('w:dirty'),'true')
            else:n.text=v
            r.append(n);p._p.append(r)
def caption(d,n,*,complex=False,dirty=False):
    p=d.add_paragraph(style='Caption');a=OxmlElement('w:bookmarkStart');a.set(qn('w:id'),str(n));a.set(qn('w:name'),'FigTarget'+str(n));p._p.append(a)
    p.add_run('Figure ');field(p,' SEQ Figure \\* ARABIC ',str(n),complex=complex,dirty=dirty)
    a=OxmlElement('w:bookmarkEnd');a.set(qn('w:id'),str(n));p._p.append(a);p.add_run('. Independent panel '+str(n)+'.')
    return p
def files(root, *, variant=None,complex=False,before=False):
    old=root/'old.png';img=root/'new.png';small=Image.new('RGB',(240,90),'#f0fafc');dr=ImageDraw.Draw(small);dr.rectangle((17,18,80,70),fill='#293C73');small.save(old)
    im=Image.new('RGB',(240,90),'white');ImageDraw.Draw(im).polygon([(4,78),(80,20),(160,62),(220,5),(215,25),(163,73),(82,35)],fill='#E27335');im.save(img)
    d=Document();d.add_heading('Independent two-panel note',0)
    p=d.add_paragraph('Existing target: ');field(p,' REF FigTarget2 \\h ','Figure 7' if variant=='stale' else 'Figure 2',complex=True)
    d.add_picture(str(old),width=Cm(7))._inline.docPr.set('name','Other')
    caption(d,1);p=d.add_paragraph('Some protected text. ');field(p,' ADDIN ZOTERO_ITEM CSL_CITATION {} ','[1]',complex=True)
    if before:caption(d,2,complex=complex,dirty=variant=='dirty')
    if variant!='noimage':d.add_picture(str(old),width=Cm(7))._inline.docPr.set('name','Chosen')
    if not before:cp=caption(d,2,complex=complex,dirty=variant=='dirty')
    if variant=='two-pictures':d.add_picture(str(old),width=Cm(4))
    if variant=='other-side-caption':
        e=deepcopy(cp._p);cp._p.getprevious().addprevious(e)
        for t in e.iter(W+'t'):
            if t.text=='2':t.text='9'
    if variant=='duplicate':
        d.add_paragraph('End of section.');d.add_paragraph('Figure 2. A second purported panel.',style='Caption')
    if variant=='prose-only':
        d.styles['Caption'].hidden=False
        for n in list(cp._p):
            if n.tag!=W+'pPr':cp._p.remove(n)
        cp.style='Normal';cp.add_run('Figure 2. This is only a prose mention.')
    if variant=='hidden-picture':
        shp=d.inline_shapes[-1]._inline
        r=shp.getparent().getparent();pr=OxmlElement('w:rPr');pr.append(OxmlElement('w:vanish'));r.insert(0,pr)
    d.add_paragraph('End of independent demonstration.')
    f=root/'manuscript.docx';d.save(f);return f,img,old
def parts(f):
    with ZipFile(f) as z:return {n:z.read(n)for n in z.namelist()}

@pytest.mark.parametrize('complex,before,reverse',[(False,False,False),(True,True,False),(False,True,True),(True,False,True)])
def test_real_entry_swaps_single_shared_occurrence_and_preserves_document(tmp_path,complex,before,reverse):
    src,img,old=files(tmp_path,complex=complex,before=before);out=tmp_path/'candidate.docx'
    sources=[img,src] if reverse else [src,img];sh=H(src);ih=H(img);orig=parts(src)
    plan=plan_request(Q,sources=sources);receipt=plan['source_binding']
    assert plan['route']['route']=='word_document_revision' and receipt['state']=='bound_not_executed' and not out.exists()
    assert receipt['parameters']['source_sha256']==sh and receipt['parameters']['original_image_sha256']==H(old)
    result=run_request(Q,sources=sources,destination=out);assert result['status']=='succeeded',result['nodes']
    rep=result['artifacts']['result_1']['metadata']['report'];assert rep['new_part']!=rep['original_part']
    assert rep['figure']=='2' and rep['caption_position']==('before' if before else 'after')
    assert list(Document(out).paragraphs)[0].text=='Independent two-panel note'
    new=parts(out);assert all(new[n]==orig[n] for n in orig if n not in ('word/document.xml','word/_rels/document.xml.rels','docProps/core.xml','[Content_Types].xml'))
    with ZipFile(src)as a,ZipFile(out)as b:
        _,_,_,stay=locate(b,{'name':'Other'});_,_,_,changed=locate(b,{'name':'Chosen'})
        assert b.read(stay)==old.read_bytes() and b.read(changed)==img.read_bytes()
        _,x,one,_=locate(a,{'name':'Chosen'});_,y,two,_=locate(b,{'name':'Chosen'})
        two.set(R+'embed',one.get(R+'embed'));assert E.tostring(x,method='c14n')==E.tostring(y,method='c14n')
    assert H(src)==sh and H(img)==ih

@pytest.mark.parametrize('variant',['noimage','two-pictures','other-side-caption','duplicate','prose-only','stale','dirty','hidden-picture'])
def test_unverified_number_or_picture_cannot_write(tmp_path,variant):
    src,img,_=files(tmp_path,variant=variant,complex=True);out=tmp_path/'no.docx'
    st=run_request(Q,sources=[src,img],destination=out)
    assert st['status']=='needs_input' and not out.exists()

@pytest.mark.parametrize('bad',['two-targets','subpanel','extra-command','readonly','image-only','doc-only','extra-source','aspect','encoding','same'])
def test_scoped_edit_never_accepts_other_changes_or_wrong_inputs(tmp_path,bad):
    src,img,old=files(tmp_path);out=tmp_path/'no.docx';sources=[src,img];q=Q
    if bad=='two-targets':q=q.replace('图 2','图 1 和图 2')
    if bad=='subpanel':q=q.replace('图 2','图 2a')
    if bad=='extra-command':q='把 Word 图 2 换成这张新图，并把图注改成新的结论'
    if bad=='readonly':q='不要把 Word 图 2 换成这张新图，只检查'
    if bad=='image-only':sources=[img]
    if bad=='doc-only':sources=[src]
    if bad=='extra-source':sources.append(old)
    if bad=='aspect':Image.new('RGB',(400,300),'green').save(img)
    if bad=='encoding':Image.new('RGB',(240,90),'green').save(img,format='JPEG')
    if bad=='same':sources=[src,old]
    st=run_request(q,sources=sources,destination=out)
    assert st['status']!='succeeded' and not out.exists()

def test_changed_file_and_existing_destination_refused(tmp_path):
    src,img,_=files(tmp_path);pins={p:H(p)for p in [src,img]};r=bind(src,img,'2',pins)
    out=tmp_path/'existing.docx';out.write_bytes(b'keep')
    with pytest.raises(ValueError):apply_bound(src,img,out,'2',pins,r)
    assert out.read_bytes()==b'keep'
    Image.new('RGB',(240,90),'#CC7766').save(img);other=tmp_path/'other.docx'
    with pytest.raises(ValueError):apply_bound(src,img,other,'2',pins,r)
    assert not other.exists()

def test_linked_registration_not_replaced_by_simple_docx_route():
    assert intent('修改 PPT 的 Figure 2 后替换 Word 正文和 SI 的图片，同步图注') is None

@pytest.mark.parametrize("q",["把图2换成附件新图，图注和交叉引用保持不变",
                              "请将 Word 文档中的 Figure 2 替换为所附 PNG，不修改图注和交叉引用",
                              "把正文图2换成这张新图，保持图框尺寸，正文和其他图片不变"])
def test_source_roles_and_preservation_phrasing(tmp_path,q):
    src,img,_=files(tmp_path);o=tmp_path/"result.docx"
    assert run_request(q,sources=[img,src],destination=o)["status"]=="succeeded"
    assert o.exists()

def test_group_with_single_picture_is_not_the_requested_ordinary_raster(tmp_path):
    src,img,_=files(tmp_path);d=Document(src);g=d.inline_shapes[-1]._inline.graphic.graphicData
    g.set("uri","http://schemas.microsoft.com/office/word/2010/wordprocessingGroup")
    d.save(src)
    assert run_request(Q,sources=[src,img],destination=tmp_path/"no.docx")["status"]=="needs_input"


def test_unstyled_competing_number_can_block_but_not_select_a_target(tmp_path):
    src,img,old=files(tmp_path);d=Document(src)
    d.add_picture(str(old),width=Cm(2));d.add_paragraph("Figure 2. Another unstyled drawing label.")
    d.save(src)
    assert run_request(Q,sources=[src,img],destination=tmp_path/"no.docx")["status"]=="needs_input"

@pytest.mark.parametrize('case',['protected-true','protected-1','protected-on','alternate-settings','unknown-enforcement','macro-type','template-type','vba-part','vba-declared','vba-relation','disabled'])
def test_ordinary_docx_protection_and_macro_envelope(tmp_path,case):
    from office_output import serialize
    src,img,_=files(tmp_path);modified=tmp_path/(case+'.docx');out=tmp_path/'out.docx'
    members=parts(src);ct=xml(members['[Content_Types].xml']);settings=xml(members['word/settings.xml']);rels=xml(members['word/_rels/document.xml.rels'])
    if case.startswith('protected') or case in ('alternate-settings','unknown-enforcement','disabled'):
        p=E.SubElement(settings,W+'documentProtection')
        p.set(W+'edit','readOnly');p.set(W+'enforcement',{'protected-true':'true','protected-1':'1','protected-on':'on','disabled':'0','unknown-enforcement':'other','alternate-settings':'true'}[case])
        if case=='alternate-settings':
            for rel in rels:
                if rel.get('Type','').endswith('/settings'):rel.set('Target','settingsB.xml')
            for t in ct:
                if t.get('PartName')=='/word/settings.xml':t.set('PartName','/word/settingsB.xml')
            del members['word/settings.xml'];members['word/settingsB.xml']=serialize(settings)
        else:members['word/settings.xml']=serialize(settings)
    elif case in ('macro-type','template-type'):
        for t in ct:
            if t.get('PartName')=='/word/document.xml':
                t.set('ContentType','application/vnd.ms-word.document.macroEnabled.main+xml' if case=='macro-type' else 'application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml')
    elif case=='vba-part':
        members['word/vbaProject.bin']=b'Inert test marker; no VBA code.'
    elif case=='vba-declared':
        t=E.SubElement(ct,ct[0].tag.replace('Default','Override'));t.set('PartName','/word/inert.bin');t.set('ContentType','application/vnd.ms-office.vbaProject')
        members['word/inert.bin']=b'Inert test marker; no VBA code.'
    elif case=='vba-relation':
        t=E.SubElement(rels,rels[0].tag);t.set('Id','rIdMacroCheck');t.set('Type','http://schemas.microsoft.com/office/2006/relationships/vbaProject');t.set('Target','inert.bin')
        members['word/inert.bin']=b'Inert test marker; no VBA code.'
    members['[Content_Types].xml']=serialize(ct);members['word/_rels/document.xml.rels']=serialize(rels)
    with ZipFile(modified,'w')as z:
        for n,b in members.items():z.writestr(n,b)
    h=H(modified);p=plan_request(Q,sources=[modified,img]);state=run_request(Q,sources=[modified,img],destination=out)
    if case=='disabled':
        assert p['source_binding']['state']=='bound_not_executed' and state['status']=='succeeded'
        assert parts(out)['word/settings.xml']==members['word/settings.xml']
    else:
        assert p['source_binding']['state']=='invalid_supplied_input'
        assert state['status']=='needs_input' and not out.exists()
    assert H(modified)==h
