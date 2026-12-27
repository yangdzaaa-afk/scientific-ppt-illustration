# SPDX-License-Identifier: MIT
"""A paragraph-spacing override is not an edit to either style-definition table."""
from pathlib import Path
import json,sys
from zipfile import ZipFile
import pytest
from lxml import etree as E
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_format import apply_styles,_local_text_spacing,_direct_spacing_requested
from scientific_ppt import run_request
from manuscript_semantics import W,M
REQ=("按 Angewandte Chemie Research Article 的投稿要求排版正文，正文段落采用单倍行距，"
     "保留作者样式定义，核查正文和 SI 的图表交叉引用，SI 保持不变。")
def mark(p,kind):
 x=OxmlElement('w:fldChar');x.set(qn('w:fldCharType'),kind);p.add_run()._r.append(x)
def node(p,kind,text):
 x=OxmlElement('w:'+kind);x.text=text;p.add_run()._r.append(x)
def set_style(d,name,base):d.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH).base_style=d.styles[base]
def xml(p):
 with ZipFile(p) as z:return E.fromstring(z.read('word/document.xml'))
def c(p):return E.tostring(p,method='c14n',exclusive=True)
def source(tmp):
 m=Document();m.styles['Normal'].paragraph_format.line_spacing=2.
 set_style(m,'Local Parent','Normal');set_style(m,'Local Body','Local Parent')
 m.add_paragraph('Results','Heading 1');m.add_paragraph('Synthetic data are not experimental results.',style='Local Body')
 p=m.add_paragraph('See reference ',style='Local Body');mark(p,'begin');node(p,'instrText',' ADDIN ZOTERO_ITEM CSL_CITATION {"id":1} ');mark(p,'separate');p.add_run('[1]');mark(p,'end')
 p=m.add_paragraph('The area is 1.0 cm',style='Local Body');p.add_run('2').font.superscript=True
 eq=E.SubElement(p._p,M+'oMath');r=E.SubElement(eq,M+'r');E.SubElement(r,M+'t').text='A'
 f=tmp/'main.docx';m.save(f);s=Document();s.add_paragraph('Supporting Information',style='Title');s.add_paragraph('Table S1. Synthetic counts.',style='Caption');si=tmp/'SI.docx';s.save(si);return f,si

def test_custom_primary_cascade_is_not_copied_redefined_or_mutated(tmp_path):
 main,si=source(tmp_path);source_main=main.read_bytes();s=si.read_bytes();dst=tmp_path/'review'
 state=run_request(REQ,sources=[main,si],destination=dst);assert state['status']=='succeeded'
 report=json.loads((dst/'journal-review.json').read_bytes());applied=report['format']['applied']
 assert len(applied)==3 and {row['retained_style'] for row in applied}=={'LocalBody'}
 assert all(row['direct_paragraph_spacing']==1 for row in applied) and report['format']['reversal_verified']
 new=dst/'main.docx';orig=xml(main);out=xml(new)
 with ZipFile(main) as a,ZipFile(new) as b:
  assert a.namelist()==b.namelist() and [name for name in a.namelist() if a.read(name)!=b.read(name)]==['word/document.xml']
 for old,p in zip(orig.iter(W+'p'),out.iter(W+'p'),strict=True):
  prev=p.find(W+'pPr/'+W+'pPrChange')
  if prev is None:assert c(p)==c(old);continue
  assert p.find(W+'pPr/'+W+'pStyle').get(W+'val')=='LocalBody'
  assert p.find(W+'pPr/'+W+'spacing').get(W+'line')=='240'
  assert [c(x) for x in p if x.tag!=W+'pPr']==[c(x) for x in old if x.tag!=W+'pPr']
 assert main.read_bytes()==source_main and si.read_bytes()==s==(dst/'SI.docx').read_bytes()

@pytest.mark.parametrize('text',["只改写段落样式定义，正文段落采用单倍行距","不要设置单倍行距","设置模板字体",""])
def test_unrelated_authority_not_used_to_apply_direct_properties(tmp_path,text):
 main,_=source(tmp_path);dst=tmp_path/'out.docx'
 with pytest.raises(ValueError,match='Unverified paragraph style base'):apply_styles(main,None,dst,profile='science',request_text=text)
 assert not dst.exists()

def test_cross_paragraph_fields_are_kept_whole(tmp_path):
 main,_=source(tmp_path);m=Document(main);p=m.add_paragraph('Citation ',style='Local Body');mark(p,'begin');node(p,'instrText',' ADDIN ZOTERO_BIBL ');mark(p,'separate')
 mid=m.add_paragraph('Bibliography body.',style='Local Body');end=m.add_paragraph('[end]',style='Local Body');mark(end,'end');m.save(main)
 out=tmp_path/'result.docx';apply_styles(main,None,out,profile='science',request_text='正文段落采用单倍行距')
 assert [c(p) for p in list(xml(main).iter(W+'p'))[-3:]]==[c(p) for p in list(xml(out).iter(W+'p'))[-3:]]

@pytest.mark.parametrize('shape',['nested','orphan','no-code','no-result','image','bookmarks','ins','math-markup'])
def test_incomplete_or_unknown_safe_scope_never_claimed(shape):
 d=Document();p=d.add_paragraph('x')
 if shape=='nested':
  for k in ('begin','begin','separate','end','separate','end'):mark(p,k)
 if shape=='orphan':node(p,'instrText',' REF missing ')
 if shape in ('no-code','no-result'):
  mark(p,'begin')
  if shape!='no-code':node(p,'instrText',' REF x ')
  mark(p,'separate')
  if shape!='no-result':p.add_run('1')
  mark(p,'end')
 if shape=='image':p.add_run()._r.append(OxmlElement('w:drawing'))
 if shape=='bookmarks':p._p.append(OxmlElement('w:bookmarkStart'))
 if shape=='ins':p._p.append(OxmlElement('w:ins'))
 if shape=='math-markup':
  eq=E.SubElement(p._p,M+'oMath');E.SubElement(eq,W+'ins')
 assert not _local_text_spacing(p._p)

@pytest.mark.parametrize('damage',["missing-parent","cycle","duplicate","not-custom"])
def test_unproved_custom_parent_chain_is_not_repaired(tmp_path,damage):
 main,_=source(tmp_path);bad=tmp_path/'bad.docx'
 with ZipFile(main) as a,ZipFile(bad,'w') as b:
  for info in a.infolist():
   v=a.read(info.filename)
   if info.filename=='word/styles.xml':
    root=E.fromstring(v);row=next(s for s in root.findall(W+'style') if s.get(W+'styleId')=='LocalParent')
    if damage=='missing-parent':row.find(W+'basedOn').set(W+'val','NotDefined')
    elif damage=='cycle':row.find(W+'basedOn').set(W+'val','LocalBody')
    elif damage=='duplicate':root.append(E.fromstring(E.tostring(row)))
    else:row.set(W+'customStyle','0')
    v=E.tostring(root)
   b.writestr(info,v)
 out=tmp_path/'must-not-exist.docx'
 with pytest.raises((ValueError,KeyError)):apply_styles(bad,None,out,profile='science',request_text='正文段落采用单倍行距')
 assert not out.exists()

def test_conflicting_requested_value_does_not_satisfy_fixed_journal_spacing(tmp_path):
 main,_=source(tmp_path);out=tmp_path/'must-not-exist.docx'
 with pytest.raises(ValueError,match='Unverified paragraph style base'):
  apply_styles(main,None,out,profile='science',request_text='正文段落采用双倍行距')
 assert not out.exists()
