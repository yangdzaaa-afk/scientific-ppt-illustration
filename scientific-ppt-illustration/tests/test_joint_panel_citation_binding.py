# SPDX-License-Identifier: MIT
"""Joint Word/SI read-only caption identities. No image/field/host truth inferred."""
import hashlib
from pathlib import Path
import sys
from docx import Document
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_lint import lint,_citation_labels
from scientific_ppt import plan_request,run_request
Q="按 JACS 的投稿要求检查正文和 SI"

def doc(path,captions=(),refs=()):
    d=Document()
    for t in refs:d.add_paragraph(t)
    for t in captions:d.add_paragraph(t,style="Caption")
    d.save(path);return path
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def action(q,paths):return run_request(q,sources=paths)
def report(state):return state["artifacts"]["result_1"]["metadata"]["report"]

def test_complete_source_bound_status_per_citation_and_document_roles(tmp_path):
    m=doc(tmp_path/"coded-B.docx",["Figure 2. (a) First; (c) Third.", "Table 1. Measurements.", "Figure 3b. Direct label.", "Figure 5. Whole figure.","Figure 7. Duration (s)."],["See Fig. 2a, Fig. 2b and Fig. S3(a).", "See Fig. 5, Fig. 18b, Fig. 3b, Table 1 and Fig. 7s."])
    s=doc(tmp_path/"coded-A.docx",["Figure S3. (a) First; (b) Second.","Figure 5. Another figure."],["See Fig. 2c."])
    old={p:sha(p) for p in (m,s)};br=plan_request(Q,sources=[m,s])["source_binding"]
    assert [d["role"] for d in br["parameters"]["documents_in_order"]]==["main","si"]
    state=action(Q,[m,s]);assert state["status"]=="succeeded"
    r=report(state);refs={(v['kind'],v['label']):v for v in r['citation_bindings']}
    assert refs["Figure","2a"]["status"]=="explicit_panel"
    assert refs["Figure","2b"]["status"]=="parent_only_unverified"
    assert refs["Figure","S3a"]["targets"][0]["document_role"]=="si"
    assert refs["Figure","3b"]["status"]==refs["Table","1"]["status"]=="exact_caption"
    assert refs["Figure","18b"]["status"]=="missing"
    assert refs["Figure","7s"]["status"]=="parent_only_unverified" and refs["Figure","7s"]["targets"][0]["declared_panels"]==[]
    assert refs["Figure","5"]["status"]=="ambiguous" and {t["file"] for t in refs["Figure","5"]["targets"]}=={m.name,s.name}
    assert r['cross_document_duplicate_captions'][0]['label']=='5'
    assert sorted((d['role'],d['source_sha256']) for d in r['document_scope']['documents'])==[("main",sha(m)),("si",sha(s))]
    assert r['document_scope']['documents'][0]['profile']=='jacs_article'
    assert r['companion']['citation_bindings'][0]['document_role']=='si' and r['companion']['citation_bindings'][0]['targets'][0]['document_role']=='main'
    assert set(tmp_path.iterdir())=={m,s} and {p:sha(p) for p in old}==old

@pytest.mark.parametrize("form,expected", [("Fig. S2a–c",["S2a","S2b","S2c"]),("Fig. 4a–4c",["4a","4b","4c"]),("Fig.1e",["1e"]),("Fig.S4(a)",["S4a"]),
    ("Fig. 3(a, c)",["3a","3c"]),("Fig. 4(a–c)",["4a","4b","4c"]),("Figures A and B",["A","B"]),("Figs. S4–6",["S4","S5","S6"])])
def test_panel_and_numeric_references_keep_own_parent(form,expected):
    assert [k for _,k in _citation_labels(form)]==expected

@pytest.mark.parametrize('reversed_order',[False,True])
def test_duplicate_parent_not_resolved_by_order_or_single_matching_letter(tmp_path,reversed_order):
    a=doc(tmp_path/'x.docx',['Figure 1. (e) Temperature.'],['See Fig. 1e.'])
    b=doc(tmp_path/'y.docx',['Figure 1. (a) Pressure.'],['See Fig. 1e.'])
    r=report(action(Q,[b,a] if reversed_order else [a,b]))
    for part in (r,r["companion"]):
        hit=part["citation_bindings"][0];assert hit["status"]=="ambiguous" and len(hit["targets"])==2

def test_single_parent_without_any_panel_information_is_review_not_invented_error(tmp_path):
    a=doc(tmp_path/'p.docx',["Figure 8. Overview; a later comment refers to (d) in another work."],["See Fig. 8d."])
    r=lint(a);assert r["status"]=="review" and r["citation_bindings"][0]["status"]=="parent_only_unverified"
    assert not any(f["code"]=="missing_caption" for f in r["findings"])

@pytest.mark.parametrize('missing', ['one','same','absent'])
def test_joint_review_requires_two_distinct_docs_no_silent_single_fallback(tmp_path,missing):
    a=doc(tmp_path/'sample.docx', ["Figure 2. Control."], ["See Figure 2."])
    paths=[a] if missing=='one' else [a,a] if missing=='same' else []
    b=plan_request(Q,sources=paths);assert '两份' in str(b['route']['support']['missing_inputs'])
    old=sha(a);state=action(Q,paths)
    assert state["status"]=="needs_input" and sha(a)==old


def test_compact_abbreviations_in_real_caps_and_cites_and_unreferenced_collision(tmp_path):
    m=doc(tmp_path/"m.docx",["Fig.1. (a) Signal; (b) Control.", "Figure 7. Uncited."], ["Look at Fig.1e and Fig.1b."])
    s=doc(tmp_path/"s.docx",["Figure 7. Also uncited."])
    r=lint(m,companion=s);key={v["label"]:v for v in r["citation_bindings"]}
    assert key["1e"]["status"]=="parent_only_unverified" and key["1b"]["status"]=="explicit_panel"
    assert r["cross_document_duplicate_captions"][0]["label"]=="7"


def test_main_only_with_explicit_si_exclusion_is_not_joint_permission(tmp_path):
    m=doc(tmp_path/"draft.docx",["Figure 1. Control."],["See Fig. 1."])
    s=doc(tmp_path/"appendix.docx",["Figure 1. Same number in an excluded document."])
    q="按 JACS 的投稿要求只检查正文，不检查 SI"
    r=report(action(q,[m]));assert "companion" not in r and r["document_scope"]["documents"][0]["role"]=="main"
    bad=action(q,[m,s]);assert bad["status"]=="needs_input"
