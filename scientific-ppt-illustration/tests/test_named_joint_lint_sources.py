# SPDX-License-Identifier: MIT
"""Named Word roles must select the actual file, journal scope and local REF audit."""
import hashlib
import json
from pathlib import Path
from shutil import copyfile
import sys

from docx import Document
import pytest

S = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(S))
from scientific_ppt import main, plan_request, run_request
from journal_document_roles import bind_lint_pair
from test_journal_ref_handoff import fixture

J = "按 JACS Communication 投稿要求只读检查正文和 SI 的标题与图注，另核查 SI 的原生 Word REF 域，不修改原稿。"
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def q(a,b,body=J):return f'补充材料=“{b.name}”，正文=`{a.name}`；'+body

def test_real_cli_binds_named_manuscripts_without_importing_metadata_as_journal_rules(tmp_path, capsys):
    a,b=fixture(tmp_path)
    # Protected scientific/field fixture; deliberately named journal, type and stage unrelated to task.
    a=a.rename(tmp_path/"Science Review REF.docx")
    b=b.rename(tmp_path/"Final Supplement.docx")
    d=Document(a);d.paragraphs[0].text="Novel Titanium Electrodes";d.save(a)
    before=[h(a),h(b)]
    plan=plan_request(q(a,b),sources=[b,a])["source_binding"]["parameters"]
    assert [v["file"]for v in plan["documents_in_order"]]==[a.name,b.name]
    assert plan["journal"]["id"]=="jacsat" and plan["journal"]["article_type"]=="Communication"
    assert plan["journal"]["stage"]=="initial" and plan["native_ref_roles"]==["si"]
    main(["--execute","--brief","--request",q(a,b),"--source",str(b),"--source",str(a)])
    state=json.loads(capsys.readouterr().out)
    assert state["status"]=="succeeded" and state["result"]["metadata"]["host_started"] is False
    rep=state["result"]["metadata"]["report"];si=rep["companion"]
    assert rep["document_scope"]["role_basis"]=="explicit exact main/SI filenames"
    assert [rep["source_sha256"],si["source_sha256"]]==before==[h(a),h(b)]
    assert any(f["code"]=="prohibited_title_word" for f in rep["findings"]) and "native_word_references" not in rep
    assert si["native_word_references"]["counts"]=={"not_found_in_main_story":1}
    assert set(tmp_path.iterdir())=={a,b}


def test_rules_json_is_not_a_manuscript_and_only_its_si_spec_applies_to_si(tmp_path):
    a,b=fixture(tmp_path);rule=tmp_path/"rules.json"
    style={"schema":"scientific-manuscript-spec-v1","name":"local-main","roles":{},
           "constraints":[{"role":"title","property":"words","kind":"maximum","value":1,"strength":"required"}]}
    request=q(a,b,"用所附规则 JSON 检查正文和 SI 的标题，另核查正文的 REF 域。")
    for scoped in (False,True):
        if scoped:style["supplement_spec"]={"schema":style["schema"],"name":"local-si","roles":{}}
        rule.write_text(json.dumps(style));pins=[h(f) for f in (a,b,rule)]
        files=[rule,b,a];plan=plan_request(request,sources=files)["source_binding"]["parameters"]
        assert plan["journal"] is None and plan["rule_file"]=={"file":rule.name,"sha256":pins[2]}
        result=run_request(request,sources=files)["artifacts"]["result_1"]["metadata"]["report"]
        assert result["document_scope"]["rule_file"]==plan["rule_file"]
        assert result["spec"]=="local-main" and result["companion"]["spec"]==("local-si"if scoped else None)
        assert [h(f)for f in (a,b,rule)]==pins


@pytest.mark.parametrize("case", ["wrong_case","absent","one_role","same_selector","duplicate","double_declaration",
                                  "hardlink","same_bytes","same_basename","extra_rule","extra_doc","single_doc_missing"])
def test_explicit_bad_pair_never_falls_back_to_attachment_order(tmp_path,case):
    a,b=fixture(tmp_path);files=[a,b];text=q(a,b)
    if case=="wrong_case":text=q(a.with_name(a.name.upper()),b)
    elif case=="absent":text=q(tmp_path/"absent.docx",b)
    elif case=="one_role":text=f'正文={a.name}；'+J
    elif case=="same_selector":text=q(a,a)
    elif case=="duplicate":files.append(a)
    elif case=="double_declaration":text=q(a,b,f'SI={a.name}；'+J)
    elif case=="hardlink":
        link=tmp_path/"linked.docx";link.hardlink_to(a);files=[a,link];text=q(a,link)
    elif case=="same_bytes":copyfile(a,b)
    elif case=="same_basename":
        folder=tmp_path/"companion";folder.mkdir();b=b.rename(folder/a.name);files=[a,b];text=q(a,b)
    elif case in {"extra_doc","extra_rule"}:
        n=2 if case=="extra_rule"else 1
        for k in range(n):
            suffix=".json"if n==2 else".docx";files.append(Path(copyfile(a,tmp_path/(str(k)+suffix))))
    else:files=[a];text=q(tmp_path/"absent.docx",b,"按 JACS 投稿要求只检查正文，不检查 SI。")
    before=[h(f)for f in files]
    state=run_request(text,sources=files)
    assert state["status"]=="needs_input" and "result_1" not in state["artifacts"]
    assert [h(f)for f in files]==before


def test_independent_identical_copies_still_allow_legacy_positional_role_evaluation(tmp_path):
    a,b=fixture(tmp_path);copyfile(a,b)
    assert bind_lint_pair(J,[a,b])==(a,b,None,"explicit positional order")
    with pytest.raises(ValueError):bind_lint_pair(J,[a,a])
    assert bind_lint_pair("正文：检查标题；SI：检查图号。"+J,[a,b])[:2]==(a,b)


@pytest.mark.parametrize("tamper", ["swap", "drop_spec", "wrong_basis"])
def test_execution_rebinds_to_frozen_request_not_just_editable_plan(tmp_path, tamper):
    from workflow_actions import _route_handoff
    from workflow_engine import Artifact, NodeContext, WorkflowNode
    a,b=fixture(tmp_path);spec=tmp_path/"rules.json";spec.write_text('{"name":"local","roles":{}}')
    # Frozen source ordering deliberately is NOT main, SI, spec.
    entries=[{"path":str(f),"sha256":h(f)} for f in (b,spec,a)]
    req=q(a,b,"用所附规则 JSON 检查正文和 SI 的标题与图号。")
    args={"source":str(a),"companion":str(b),"spec":str(spec),"lint_role_basis":"explicit exact main/SI filenames"}
    if tamper=="swap":args.update(source=str(b),companion=str(a))
    if tamper=="drop_spec":args.pop("spec")
    if tamper=="wrong_basis":args["lint_role_basis"]="explicit positional order"
    node=WorkflowNode("test","route:manuscript_lint", outputs=["result"], metadata={"route":"manuscript_lint","execution":args})
    manifest=Artifact("source_manifest",kind="value",metadata={"sources":entries,"request_text":req})
    with pytest.raises(ValueError,match="Frozen joint review"):
        _route_handoff(NodeContext(node,{"source_manifest":manifest},{}, "test"))
