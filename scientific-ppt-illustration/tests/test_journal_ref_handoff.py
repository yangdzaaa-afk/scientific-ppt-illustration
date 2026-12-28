# SPDX-License-Identifier: MIT
"""The explicit REF audit has to see the formatted candidate and untouched SI."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json
import sys

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request

H=lambda p:sha256(p.read_bytes()).hexdigest()
BASE="按 JACS 投稿要求排版正文"
JOINT="核查正文和 SI 的图注、原生 Word REF 域和书签"

def fixture(root):
    paths=[root/"b.docx", root/"a.docx"]
    for i,path in enumerate(paths):
        d=Document();d.add_heading("Synthetic testing specimen",0)
        d.add_heading("Results",1);p=d.add_paragraph("Native table and figure control.");p.runs[0].font.size=Pt(15)
        p=d.add_paragraph("Figure ",style="Caption");b=OxmlElement("w:bookmarkStart");b.set(qn("w:id"),"7");b.set(qn("w:name"),"target");p._p.append(b)
        if i:p.add_run("S")
        def field(p,code,val):
            f=OxmlElement("w:fldSimple");f.set(qn("w:instr"),code);r=OxmlElement("w:r");t=OxmlElement("w:t");t.text=val;r.append(t);f.append(r);p._p.append(f)
        field(p,"SEQ Figure",str(i+1));b=OxmlElement("w:bookmarkEnd");b.set(qn("w:id"),"7");p._p.append(b);p.add_run(". Synthetic sample.")
        p=d.add_paragraph("Observe Figure ");field(p,"REF "+("bad" if i else "target"),"S2" if i else "9")
        p=d.add_paragraph("H");p.add_run("2").font.subscript=True;p.add_run("O; m");p.add_run("2").font.superscript=True
        m=OxmlElement("m:oMath");r=OxmlElement("m:r");t=OxmlElement("m:t");t.text="x + y";r.append(t);m.append(r);p._p.append(m)
        d.save(path)
    return paths

def signature(src):
    with ZipFile(src) as z:xml=etree.fromstring(z.read("word/document.xml"))
    return [(n.tag,dict(n.attrib),tuple(n.itertext())) for n in xml.iter() if n.tag in {
        qn(t) for t in ("w:fldSimple","w:bookmarkStart","w:bookmarkEnd","m:oMath","w:vertAlign")}]

def run(tmp,query,*,sources=None,output=True):
    ps=fixture(tmp) if sources is None else sources
    old=[H(p) for p in ps];out=tmp/'journal-package'
    state=run_request(query,sources=ps,destination=out if output else None)
    assert [H(p) for p in ps]==old
    return state,ps,out

@pytest.mark.parametrize("q",[
    BASE+"，"+JOINT, "先"+BASE+"，然后"+JOINT,
    "先"+BASE+"，再与 SI 一起检查表注和 Word 交叉引用",
    BASE+"；随后和补充材料一并核对表号和 REF 域",
])
def test_native_check_runs_on_two_delivered_parts(tmp_path,q):
    state,ps,out=run(tmp_path,q)
    assert state["status"]=="succeeded",state["nodes"]
    assert {p.name for p in out.iterdir()}=={"main.docx","SI.docx","journal-review.json"}
    assert all(p["status"]=="succeeded" for p in state["requested_deliverables"])
    r=json.loads((out/"journal-review.json").read_text(encoding="utf-8"));m=r["lint"];s=m["companion"]
    assert r["format"]["revisions"]>0 and r["format"]["format_reversal_verified"]
    assert m["source_sha256"]==H(out/"main.docx")!=H(ps[0])
    assert s["source_sha256"]==H(out/"SI.docx")==H(ps[1])
    assert m["spec"]=="jacs_article" and s["spec"]=="jacsat"
    assert m["native_word_references"]["counts"]=={"stale_cache":1}
    assert s["native_word_references"]["counts"]=={"not_found_in_main_story":1}
    assert r["visual_validation"]=="not_run" and r["review_required"]
    assert signature(ps[0])==signature(out/"main.docx")

@pytest.mark.parametrize("suffix,roles",[
    ("检查正文和 SI 的图注",set()),
    ("检查正文和 SI 的图注里“REF”这个字样",set()),
    ("检查正文和 SI 的图注，不核对 Word 书签",set()),
    ("检查正文和 SI 的图注，不刷新 Word REF 域",set()),
    ("检查正文和 SI 的图注并保留 Word REF 域",set()),
    ("检查正文和 SI 的图注，另核查 SI 的 Word REF 域",{"si"}),
    ("检查正文和 SI 的图注，核查正文的 REF 域，不检查 SI 的书签",{"main"}),
    ("检查正文和 SI 的交叉引用，不检查 SI 的原生书签",{"main"}),
    ("核查正文和 SI 已更新的 REF 域，不要刷新这些域",{"main","si"}),
    ("核查正文和 SI 的 REF 域，并保留写着“刷新全部域”的批注",{"main","si"}),
])
def test_protection_is_not_inspection_and_role_selection_does_not_spread(tmp_path,suffix,roles):
    state,_,out=run(tmp_path,BASE+"，"+suffix)
    assert state['status']=='succeeded',state['nodes']
    r=json.loads((out/'journal-review.json').read_text(encoding="utf-8"))['lint']
    assert {role for role,p in [('main',r),('si',r['companion'])] if 'native_word_references' in p}==roles

@pytest.mark.parametrize("q",[
    BASE+"，"+JOINT+"，刷新 Word REF 域", BASE+"，"+JOINT+"并刷新 REF 域",
    BASE+"，"+JOINT+"并刷新域", BASE+"，"+JOINT+"，刷新全部域",
    BASE+"，"+JOINT+"，把这些域更新一下", BASE+"，"+JOINT+"，refresh all fields",
    BASE+"，"+JOINT+"，将 REF 域刷新", BASE+"，然后"+JOINT+"，导出 PPTX",
    BASE+"，然后"+JOINT+"，并替换图像", BASE+"，然后"+JOINT+"，再导出 PDF",
    BASE+"，随后核查 SI 的图注和 Word REF 域", # no authorization to audit both roles
    "按 JACS 投稿要求重新排版正文和 SI，然后"+JOINT,
    "先删除 Figure 4 后按 JACS 投稿要求排版正文，然后"+JOINT,
    "先改写实验结果再按 JACS 投稿要求排版正文，然后"+JOINT,
    "先按 JACS 投稿要求把正文排版为三栏，然后"+JOINT,
    BASE+"，然后"+JOINT+"，再做一个其他任务",
])
def test_not_an_authorization_for_another_stage(tmp_path,q):
    state,_,out=run(tmp_path,q)
    assert state['status']=='needs_input',state['nodes']
    assert not out.exists()
    assert not any(d.get('status')=='succeeded' for d in state.get('requested_deliverables',[]))

def test_two_docs_required_and_extra_figure_not_silently_ignored(tmp_path):
    docs=fixture(tmp_path);pdf=tmp_path/'attached.pdf';pdf.write_bytes(b'not a Word companion')
    for ps in (docs[:1],docs[:1]*2,docs+[pdf],[docs[0],pdf]):
        st,_,out=run(tmp_path,BASE+'，然后'+JOINT,sources=ps)
        assert st['status']=='needs_input' and not out.exists()

def test_original_readonly_route_does_not_format_or_refresh(tmp_path):
    st,ps,out=run(tmp_path,'按 JACS 投稿要求只读检查正文和 SI 的图注、REF 域与书签，不修改文件。',output=False)
    assert st['status']=='succeeded' and not out.exists()
    rep=st['artifacts']['result_1']['metadata']['report']
    assert rep['source_sha256']==H(ps[0]) and rep['native_word_references']['counts']=={'stale_cache':1}

@pytest.mark.parametrize("suffix,ok", [
    ("，不刷新这些域", True), ("，不修改 SI", True),
    ("，不修改 SI，不刷新这些域", True), ("，不刷新这些域，不修改 SI", True),
    ("，刷新这些域", False), ("，删除 Figure 4，不刷新这些域", False),
    ("，不刷新这些域，然后导出 PDF", False), ("，不刷新这些域并更新书签", False),
    ("，重新排版 SI，不刷新这些域", False),
])
def test_second_stage_only_peels_complete_readonly_protections(tmp_path,suffix,ok):
    q="先按 JACS 投稿要求排版正文，然后核查正文和 SI 的图表引用、原生 Word REF 域"+suffix+"。"
    state,ps,out=run(tmp_path,q)
    assert out.is_dir() == ok and state["status"] == ("succeeded" if ok else "needs_input")
    if ok:
        lint=json.loads((out/"journal-review.json").read_text(encoding="utf-8"))["lint"]
        assert lint["native_word_references"]["counts"]=={"stale_cache":1}
        assert lint["companion"]["native_word_references"]["counts"]=={"not_found_in_main_story":1}
        assert H(out/"SI.docx")==H(ps[1])

def test_protective_suffix_does_not_give_other_role_authority(tmp_path):
    state,ps,out=run(tmp_path,"先按 JACS 投稿要求排版正文，然后只核查 SI 的图表引用、原生 Word REF 域，不刷新这些域。")
    assert state["status"]=="needs_input" and not out.exists()

def test_readonly_comma_joins_field_nouns_not_an_unrelated_protection(tmp_path):
    from caption_bindings import journal_ref_roles
    start = "只读核查正文和 SI 的图号、表号与题注，"
    q = start+"以及正文和 SI 的原生 Word REF 域和书签，不修改原稿。"
    state,ps,out=run(tmp_path,q,output=False)
    report=state['artifacts']['result_1']['metadata']['report']
    assert state['status']=='succeeded' and not out.exists()
    assert report['native_word_references']['counts']=={'stale_cache':1}
    assert report['companion']['native_word_references']['counts']=={'not_found_in_main_story':1}
    for suffix in ["以及正文和 SI 的原生 Word REF 域的保护说明",
                   "以及正文和 SI 的“原生 Word REF 域和书签”",
                   "以及正文和 SI 的书签，不核查正文的书签，不核查 SI 的书签"]:
        assert not journal_ref_roles(start+suffix,joint_read_only=True)
    for suffix, expected in [("，但原生域只核查 SI 的书签。", {"si"}),
                             ("，其中 SI 的原生 Word REF 域和书签不在本次核查范围内。", set()),
                             ("，先暂停。", set())]:
        qualified=start+"以及正文和 SI 的原生 Word REF 域和书签"+suffix
        assert journal_ref_roles(qualified,joint_read_only=True)==journal_ref_roles(qualified)==expected
    assert not journal_ref_roles(q)  # no widening of format/write workflows
