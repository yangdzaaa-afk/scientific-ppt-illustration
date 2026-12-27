# SPDX-License-Identifier: MIT
"""Scoped cross-file audit; compare actual CLI plan, exported fields and protected source bytes."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import pytest
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import main
from test_joint_word_native_refs import cap, inline
from test_word_physical_metric_headings import SRC, setup_case

HEAD = "把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值"
SI = "只核查 SI 的原生 Word REF 域与书签"
BOTH = "核查正文和 SI 的原生 Word REF 域与书签"
Q = HEAD + "，同时" + SI + "，不修改原稿。"
digest = lambda path: sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def case(tmp_path):
    # Onset and half-wave columns deliberately exchange headings only in SI;
    # an agreement of 0.750 V and 750 mV must NOT clear physical identity.
    cfg = setup_case(tmp_path, [s.replace("(V vs RHE)", "[mV vs RHE]") for s in reversed(SRC)], ("750", "810"))
    cfg["lint"] = {"documents": ["main", "SI"]}
    # Give neither file a role-implying basename. Manifest keys are authoritative.
    for k, name in (("main", "zeta.docx"), ("SI", "alpha.docx")):
        doc = Document(tmp_path / (k + ".docx"))
        cap(doc, "Table", "nativeT" if k == "main" else "other", 1, 1, k == "main")
        inline(doc.add_paragraph("Figure " if k == "main" else "Table "), "REF nativeT", "1", k == "SI")
        cfg["documents"][k]["source"] = name
        doc.save(tmp_path / name)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(cfg))
    return path


def call(path, request, capsys, *flags, extra=(), success=True):
    args = ["--brief", "--request", request, "--source", str(path), *extra]
    main(args)
    plan = json.loads(capsys.readouterr().out)
    out = path.parent / "audit.json"
    before = {p: digest(p) for p in path.parent.iterdir()}
    if success:
        main([*args, "--execute", "--audit-json", str(out), *flags])
        r = json.loads(capsys.readouterr().out)
        assert r["status"] == "succeeded" and digest(out) == r["audit_json"]["sha256"]
        result = json.loads(out.read_bytes())
        assert result == r["result"]["metadata"]["report"]
    else:
        with pytest.raises(SystemExit) as err:
            main([*args, "--execute", "--audit-json", str(out), *flags])
        assert err.value.code != 0 and not out.exists()
        capsys.readouterr()
        result = None
    assert all(digest(p) == h for p, h in before.items())
    assert set(path.parent.iterdir()) == set(before) | ({out} if success else set())
    return plan, result


@pytest.mark.parametrize("suffix,roles", [
    (SI, ["si"]), (BOTH, ["main", "si"]), (SI.replace("SI", "正文"), ["main"]),
    (SI + "，同时" + SI, ["si"]), (SI + "，不核查正文的 REF 域与书签", ["si"]),
    ("不要核查 SI 的原生 Word REF 域与书签", []), ("不检查原生 Word REF 域与书签", [])])
def test_roles_and_scientific_evidence(case, capsys, suffix, roles):
    plan, r = call(case, HEAD + "，同时" + suffix + "，不修改原稿。", capsys)
    b = plan["source_binding"]
    assert b["state"] == "bound_not_executed" and b["parameters"]["native_ref_roles"] == roles
    assert set(r["checks"]) == {"quantities", "lint"}
    for row in r["checks"]["quantities"]:
        a, b = row["observations"]
        assert (a["status"], b["status"], b["coordinate_comparison"]) == ("found", "unverified_table_metric_heading", "found")
    rows = r["checks"]["lint"]
    assert [v["native_word_references"]["document_role"] for v in rows] == roles
    for role, row in zip(roles, rows):
        f, = row["native_word_references"]["fields"]
        assert (f["field"], f["bookmark"], f["status"]) == (
            "REF", "nativeT", "caption_kind_mismatch" if role == "main" else "not_found_in_main_story")
        assert [x["code"] for x in row["findings"]] == ["word_ref_" + f["status"]]


@pytest.mark.parametrize("tail", ["，然后修改原稿", "，同时导出 PDF", "，顺便收集气象数据", "，同时刷新这些域",
                                 "，同时只核查正文的原生 Word REF 域与书签", "，不用核查 SI 的 REF 域与书签",
                                 "，同时检查另一个工作表", "，用红色标记错误并保存新稿"])
def test_never_partial_success(case, capsys, tail):
    plan, _ = call(case, Q.rstrip("。") + tail, capsys, success=False)
    assert plan["source_binding"]["state"] == "needs_input"


@pytest.mark.parametrize("bad", ["lint_off", "lint_main_only", "no_quantities", "missing_excel", "missing_doc",
                                "duplicate_role", "alias", "extra_manifest", "operations", "missing_declared_role"])
def test_missing_and_unsupported_bindings(case, capsys, bad):
    cfg = json.loads(case.read_bytes())
    extra, flags = (), ()
    if bad == "lint_off": cfg["lint"] = False
    if bad == "lint_main_only": cfg["lint"] = {"documents": ["main"]}
    if bad == "no_quantities": cfg["quantities"] = []
    if bad == "missing_excel": cfg["sources"]["data"] = "absent.xlsx"
    if bad == "missing_doc": cfg["documents"]["SI"]["source"] = "absent.docx"
    if bad == "duplicate_role": cfg["documents"]["si"] = cfg["documents"]["SI"]
    if bad == "alias": cfg["documents"]["SI"] = cfg["documents"]["main"]
    if bad == "extra_manifest": extra = ("--source", str(case))
    if bad == "operations":
        ops = case.parent / "edits.json"; ops.write_text("[]"); flags = ("--operations", str(ops))
    if bad == "missing_declared_role": del cfg["documents"]["SI"]
    case.write_text(json.dumps(cfg))
    call(case, Q, capsys, *flags, extra=extra, success=False)


def test_extra_unselected_manifest_sections_not_evaluated(case, capsys):
    cfg = json.loads(case.read_bytes())
    cfg.update(citations="deliberately not executable", semantics=True, colors="not selected")
    case.write_text(json.dumps(cfg))
    _, r = call(case, Q, capsys)
    assert set(r["checks"]) == {"quantities", "lint"} and len(r["checks"]["lint"]) == 1


def test_changed_dependencies_cannot_use_stale_binding(case):
    from quantity_ref_review import bind, requested, run
    _, bound = bind([case], requested(Q))
    file = case.parent / "source.xlsx"
    file.write_bytes(file.read_bytes() + b"changed-after-binding")
    with pytest.raises(ValueError, match="changed"):
        run(case, Q, bound)
