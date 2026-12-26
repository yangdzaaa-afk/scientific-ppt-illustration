# SPDX-License-Identifier: MIT
"""Two human-readable names may be identical; a number is not an image occurrence by itself."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json,sys
import pytest
from lxml import etree as E
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from office_pictures import locate,word_drawing_id,A,PIC,R,W,WP
from word_figure_image import _select,apply_bound,bind
from office_text import edit_text
from scientific_ppt import main,plan_request,run_request


def make(tmp,*,shared=True,before=False,ids=('41','7'),names=('Photo','Photo'),issue=''):
    a,b,n=[tmp/(k+'.png') for k in ('one','two','replacement')]
    for p,v in zip([a,b,n],['#346A73','#96587C','#B88F35']):Image.new('RGB',(12,10),v).save(p)
    d=Document()
    for i,(ident,name) in enumerate(zip(ids,names),1):
        d.add_paragraph('Independent native panel.')
        cap=lambda:d.add_paragraph(f'Figure {i}. Output.',style='Caption')
        if before:cap()
        shp=d.add_picture(str(a if shared or i==1 else b),width=Mm(20));pr=shp._inline.docPr
        if ident is None:pr.attrib.pop('id')
        else:pr.set('id',ident)
        pr.set('name',name)
        if i==2 and issue:
            if issue=='hidden':pr.set('hidden','true')
            if issue=='hidden picture':next(shp._inline.iter(PIC+'cNvPr')).set('hidden','1')
            if issue=='locked':
                c=next(shp._inline.iter(PIC+'cNvPicPr'));E.SubElement(c,A+'picLocks',noSelect='1')
            if issue=='duplicate metadata':shp._inline.insert(1,E.Element(WP+'docPr',id='80',name='second metadata'))
        if not before:cap()
    src=tmp/'doc.docx';d.save(src);return src,n


def patch_query(num):return f'把 Word 图 {num} 换成这张新图，保留图注和交叉引用'


@pytest.mark.parametrize('shared,before,num',[(True,False,2),(False,True,1)])
def test_actual_cli_pins_id_and_selected_image_only(tmp_path,capsys,shared,before,num):
    src,im=make(tmp_path,shared=shared,before=before);raw=src.read_bytes();dest=tmp_path/'out.docx';q=patch_query(num)
    main(['--request',q,'--source',str(im),'--source',str(src),'--brief'])
    r=json.loads(capsys.readouterr().out);b=r['source_binding']['parameters'];id_=(41,7)[num-1]
    assert b['drawing']=='Photo' and b['drawing_id']==id_ and b['source_sha256']==sha256(raw).hexdigest()
    main(['--request',q,'--source',str(src),'--source',str(im),'--brief','--execute','--output',str(dest)])
    r=json.loads(capsys.readouterr().out);assert r['status']=='succeeded' and not r['result']['metadata']['host_started']
    with ZipFile(src) as old,ZipFile(dest) as new:
        def part(z,i):return locate(z,{'name':'Photo','drawing_id':i})[-1]
        other=7 if id_==41 else 41
        assert old.read(part(old,other))==new.read(part(new,other))
        assert old.read(part(old,id_))!=new.read(part(new,id_))==im.read_bytes()
        assert (part(new,id_)!=part(old,id_))==shared
        assert src.read_bytes()==raw
        with pytest.raises(ValueError,match='one named Word drawing'):locate(old,{'name':'Photo'})
        with pytest.raises(ValueError,match='one named Word drawing'):_select(old,str(num)) # legacy multi-asset route not expanded


@pytest.mark.parametrize('ids,names,issue',[
    (('41','0041'),('Photo','Photo'),''),
    (('41',' +0041 '),('Other','Photo'),''),
    ((None,'7'),('Photo','Photo'),''),
    (('41','99999999999'),('Other','Photo'),''),
    (('41','7'),('Photo','Photo'),'hidden'),
    (('41','7'),('Photo','Photo'),'hidden picture'),
    (('41','7'),('Photo','Photo'),'locked'),
    (('41','7'),('Photo','Photo'),'duplicate metadata'),
])
def test_ambiguous_bad_or_ineligible_owners_never_fall_back_to_index(tmp_path,ids,names,issue):
    src,im=make(tmp_path,ids=ids,names=names,issue=issue);raw=src.read_bytes();dest=tmp_path/'no.docx'
    r=run_request(patch_query(2),sources=[src,im],destination=dest)
    assert r['status']=='needs_input' and not dest.exists() and src.read_bytes()==raw


@pytest.mark.parametrize('raw,val',[('0',0),('-0',0),(' +0041 ',41),('4294967295',4294967295),('4294967296',None),('-1',None),('41.0',None),('NaN',None),('',None),(None,None)])
def test_word_numeric_id_is_not_a_display_string(raw,val):assert word_drawing_id(raw)==val


def test_same_name_occurrences_require_matching_type_id_and_name(tmp_path):
    src,im=make(tmp_path)
    with ZipFile(src) as z:
        for spec in ({'name':'Other','drawing_id':7},{'drawing_id':7},{'name':'Photo','drawing_id':True},
                     {'name':'Photo','drawing_id':'7'},{'name':'Photo','drawing_id':7,'bookmark':'unbound'},
                     {'name':'Photo','drawing_id':7,'slide':1}):
            with pytest.raises((ValueError,KeyError)):locate(z,spec)
        h=sha256(z.read(locate(z,{'name':'Photo','drawing_id':7})[-1])).hexdigest()
    with pytest.raises(ValueError,match='isolated'):
        edit_text(src,{'images':[{'name':'Photo','drawing_id':7,'source':str(im),'expected_sha256':h}]},tmp_path/'no.docx')
    assert not (tmp_path/'no.docx').exists()


def test_multiline_field_cache_is_not_editable_word_artwork(tmp_path):
    src,_=make(tmp_path);d=Document(src);target=d.inline_shapes[1]._inline
    owner=next(target.iterancestors(W+'p'));previous=owner.getprevious()
    p=OxmlElement('w:p');previous.addnext(p)
    def mark(parent,k):
        r=OxmlElement('w:r');m=OxmlElement('w:fldChar');m.set(qn('w:fldCharType'),k);r.append(m);parent.append(r)
    mark(p,'begin');r=OxmlElement('w:r');i=OxmlElement('w:instrText');i.text=' INCLUDEPICTURE synthetic ';r.append(i);p.append(r);mark(p,'separate')
    end=OxmlElement('w:p');owner.addnext(end);mark(end,'end');dest=tmp_path/'field-managed.docx';d.save(dest)
    with ZipFile(dest) as z,pytest.raises(ValueError,match='field or revision'):
        locate(z,{'name':'Photo','drawing_id':7})


def test_a_changed_frozen_receipt_does_not_authorize_another_same_name(tmp_path):
    src,im=make(tmp_path);pins={p.resolve():sha256(p.read_bytes()).hexdigest() for p in (src,im)}
    receipt=bind(src,im,'2',pins);receipt['drawing_id']=41;dest=tmp_path/'no.docx'
    with pytest.raises(ValueError,match='binding changed'):apply_bound(src,im,dest,'2',pins,receipt)
    assert not dest.exists()

def test_zero_id_and_shared_header_media_keep_crop_and_other_story(tmp_path):
    src,im=make(tmp_path,ids=('0','7'));d=Document(src);target=d.inline_shapes[0]._inline
    fill=next(target.iter(PIC+'blipFill'));crop=E.Element(A+'srcRect',l='1200',t='800');fill.insert(1,crop)
    head=d.sections[0].header.paragraphs[0].add_run().add_picture(str(tmp_path/'one.png'),width=Mm(15))
    head._inline.docPr.set('id','73');head._inline.docPr.set('name','Photo')
    renamed=tmp_path/'shared-header.docx';d.save(renamed);out=tmp_path/'only-one.docx'
    assert run_request(patch_query(1),sources=[renamed,im],destination=out)['status']=='succeeded'
    with ZipFile(renamed) as a,ZipFile(out) as b:
        assert a.read('word/header1.xml')==b.read('word/header1.xml')
        assert a.read('word/_rels/header1.xml.rels')==b.read('word/_rels/header1.xml.rels')
        old=locate(a,{'name':'Photo','drawing_id':0})[-1]
        _,_,new_blip,new=locate(b,{'name':'Photo','drawing_id':0})
        assert old!=new and b.read(old)==a.read(old) and b.read(new)==im.read_bytes()
        assert new_blip.getparent().find(A+'srcRect').attrib=={'l':'1200','t':'800'}
