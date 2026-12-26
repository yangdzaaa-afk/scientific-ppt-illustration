# SPDX-License-Identifier: MIT
"""Real source-local XML identity; preserve independent package bytes, not just what looks alike."""
import hashlib,json,sys
from copy import copy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile,ZIP_STORED
from lxml import etree as E
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import edit_native as native
from scientific_ppt import main

C='637A89'
def deck(p,count=2):
    prs=Presentation();prs.core_properties.author='Original author';prs.core_properties.last_modified_by='Previous editor'
    for pg in (1,2):
        sh=prs.slides.add_slide(prs.slide_layouts[6]).shapes
        for i in range(count):
            n=sh.add_shape(MSO_SHAPE.RECTANGLE,Mm(4+i*3),Mm(3),Mm(2),Mm(12));n.name=f'band-{i}'
            n.fill.solid();n.fill.fore_color.rgb=RGBColor.from_string(C)
        sh.add_textbox(Mm(5),Mm(24),Mm(50),Mm(9)).text='CO₂'  # keep original warning even for an exact copy
        n=sh.add_textbox(Mm(5),Mm(40),Mm(30),Mm(9));n.name='signal';n.text='I0'
    tmp=BytesIO();prs.save(tmp);tmp.seek(0)
    with ZipFile(tmp) as z,ZipFile(p,'w') as w:
        w.comment=b'Original ZIP handoff'
        for idx,n in enumerate(reversed(z.namelist())):
            info=copy(z.getinfo(n));info.comment=f'Part {idx}'.encode();info.date_time=(2014,8,1,6,0,10);data=z.read(n)
            if n.startswith('ppt/slides/slide') and n.endswith('.xml'):
                data=b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'+data.split(b'?>',1)[1].lstrip()+b'\n';info.compress_type=ZIP_STORED
            w.writestr(info,data)
    return p


def test_exact_copy_no_recompression_but_both_audits_and_long_brief(tmp_path,monkeypatch,capsys):
    import office_zip
    src=deck(tmp_path/'original.pptx',24);raw=src.read_bytes();d=tmp_path/'copy.pptx';calls=[];audit=native.audit
    def logged(archive):calls.append(archive);return audit(archive)
    monkeypatch.setattr(native,'audit',logged)
    monkeypatch.setattr(office_zip,'rewrite',lambda *a,**kw:pytest.fail('Unchanged original was reserialized'))
    names=[f'band-{i}' for i in range(24)];q='只把第2页形状'+'、'.join('“'+n+'”' for n in names)+'的填充色统一改为 #'+C
    main(['--source',str(src),'--request',q,'--execute','--brief','--output',str(d)])
    result=json.loads(capsys.readouterr().out);r=result['result']['metadata']['report']
    assert r['file_effect']=='byte_identical_copy' and not r['changes'] and not r['changed_parts']
    assert [a['name'] for a in r['checked_unchanged']]==names and len(calls)==2
    assert any('Unicode script characters' in w for w in r['validation']['warnings']) and not result['deliverable_ready']
    assert src.read_bytes()==d.read_bytes()==raw and not src.samefile(d)
    assert r['source_sha256']==r['output_sha256']==hashlib.sha256(raw).hexdigest()
    assert Presentation(d).core_properties.last_modified_by=='Previous editor'


def test_mixed_slide_is_preserved_not_just_appearance(tmp_path):
    src=deck(tmp_path/'src.pptx');dst=tmp_path/'mix.pptx'
    r=native.patch_pptx(src,dst,[{'slide':2,'name':'band-0','fill_rgb':C},
                                {'slide':1,'name':'band-0','fill_rgb':'847350'}])
    assert r['file_effect']=='edited_copy' and [v['slide'] for v in r['changes']]==[1]
    assert [v['slide'] for v in r['checked_unchanged']]==[2]
    with ZipFile(src) as a,ZipFile(dst) as b:
        diffs={n for n in a.namelist() if a.read(n)!=b.read(n)}
        assert diffs==set(r['changed_parts'])=={'docProps/core.xml','ppt/slides/slide1.xml'}
        n='ppt/slides/slide2.xml';assert a.read(n)==b.read(n) and b.getinfo(n).comment==a.getinfo(n).comment


def test_same_visible_characters_but_different_native_scientific_identity(tmp_path):
    src=deck(tmp_path/'src.pptx');dst=tmp_path/'script.pptx'
    r=native.patch_pptx(src,dst,[{'slide':1,'name':'signal','formula':'I_{0}'}])
    assert len(r['changes'])==1 and 'checked_unchanged' not in r
    with ZipFile(src) as a,ZipFile(dst) as b:
        root=[E.fromstring(z.read('ppt/slides/slide1.xml')) for z in (a,b)]
        path='.//p:sp[p:nvSpPr/p:cNvPr[@name="signal"]]/p:txBody'
        v=[t.xpath(path,namespaces=native.N)[0] for t in root]
        assert [''.join(t.xpath('.//a:t/text()',namespaces=native.N)) for t in v]==['I0','I0']
        assert v[0].xpath('.//a:rPr/@baseline',namespaces=native.N)==[]
        assert v[1].xpath('.//a:rPr/@baseline',namespaces=native.N)==['-25000']
    second=tmp_path/'confirmed.pptx'
    native.patch_pptx(dst,second,[{'slide':1,'name':'signal','formula':'I_{0}'}])
    assert second.read_bytes()==dst.read_bytes()


def test_changed_or_invalid_source_not_excused_by_requested_noop(tmp_path,monkeypatch):
    p=deck(tmp_path/'input.pptx');q=[{'slide':1,'name':'band-0','fill_rgb':C}];out=tmp_path/'absent.pptx'
    with pytest.raises(ValueError,match='SHA256'):native.patch_pptx(p,out,q,expected_sha256='0'*64)
    assert not out.exists()
    with pytest.raises(ValueError):native.patch_pptx(p,out,[*q,{'slide':1,'name':'missing','fill_rgb':C}])
    assert not out.exists()
    # A second, concurrent writer changes the source after validation but before publication.
    orig=native.audit
    def change(view):
        result=orig(view)
        if isinstance(view,Path):p.write_bytes(p.read_bytes()+b'changed by external author')
        return result
    monkeypatch.setattr(native,'audit',change)
    with pytest.raises(RuntimeError,match='Source changed'):native.patch_pptx(p,out,q)
    assert not out.exists()


def test_requested_fresh_path_cannot_overwrite_same_source_or_existing_output(tmp_path):
    p=deck(tmp_path/'s.pptx');raw=p.read_bytes();ops=[{'slide':1,'name':'band-0','fill_rgb':C}]
    with pytest.raises(ValueError,match='new destination'):native.patch_pptx(p,p,ops)
    out=tmp_path/'existing.pptx';out.write_bytes(b'retain')
    with pytest.raises(FileExistsError):native.patch_pptx(p,out,ops)
    assert out.read_bytes()==b'retain' and p.read_bytes()==raw

def test_equivalent_looking_alpha_is_still_a_real_encoding_change(tmp_path):
    p=deck(tmp_path/'src.pptx');pr=Presentation(p);shape=pr.slides[0].shapes[0]
    clr=shape._element.find('p:spPr/a:solidFill/a:srgbClr',native.N)
    E.SubElement(clr,'{'+native.N['a']+'}alpha',val='100000')
    decorated=tmp_path/'explicit-opaque.pptx';pr.save(decorated)
    out=tmp_path/'new.pptx';r=native.patch_pptx(decorated,out,[{'slide':1,'name':'band-0','opacity':100}])
    assert len(r['changes'])==1 and 'checked_unchanged' not in r
    with ZipFile(decorated) as a,ZipFile(out) as b:
        def alpha(z):
            x=E.fromstring(z.read('ppt/slides/slide1.xml'))
            return x.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="band-0"]]/p:spPr/a:solidFill/a:srgbClr/a:alpha/@val',namespaces=native.N)
        assert alpha(a)==['100000'] and alpha(b)==[]


def test_later_reversal_is_not_an_initially_satisfied_request(tmp_path):
    p=deck(tmp_path/'src.pptx');d=tmp_path/'two-real-ops.pptx'
    r=native.patch_pptx(p,d,[{'slide':1,'name':'band-0','fill_rgb':'CC7733'},
                             {'slide':1,'name':'band-0','fill_rgb':C}])
    assert len(r['changes'])==2 and 'checked_unchanged' not in r

def test_noop_is_not_an_escape_from_unselected_page_audit(tmp_path):
    src=deck(tmp_path/'src.pptx');bad=tmp_path/'bad.pptx'
    with ZipFile(src) as a,ZipFile(bad,'w') as b:
        for n in a.namelist():
            raw=a.read(n)
            if n=='ppt/slides/slide1.xml':
                root=E.fromstring(raw);pr=root.find('.//p:sp/p:spPr',native.N)
                pr.append(E.Element('{'+native.N['a']+'}noFill'));raw=E.tostring(root)
            b.writestr(n,raw)
    target=tmp_path/'no.pptx'
    with pytest.raises(ValueError,match='structural audit'):native.patch_pptx(bad,target,[{'slide':2,'name':'band-0','fill_rgb':C}])
    assert not target.exists()


def test_concurrently_created_destination_survives_noop(tmp_path,monkeypatch):
    p=deck(tmp_path/'src.pptx');out=tmp_path/'new.pptx';raw=p.read_bytes();org=native.audit
    def intervene(arg):
        r=org(arg)
        if isinstance(arg,Path):out.write_bytes(b'independently created')
        return r
    monkeypatch.setattr(native,'audit',intervene)
    with pytest.raises(FileExistsError):native.patch_pptx(p,out,[{'slide':2,'name':'band-0','fill_rgb':C}])
    assert out.read_bytes()==b'independently created' and p.read_bytes()==raw
