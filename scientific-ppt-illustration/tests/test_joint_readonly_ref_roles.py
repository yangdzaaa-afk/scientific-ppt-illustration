# SPDX-License-Identifier: MIT
"""Same two-doc caption review, independently opted-in local native field checks."""
import hashlib
import sys
from pathlib import Path

import pytest
from docx.oxml.ns import qn

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL/'scripts'))
from scientific_ppt import plan_request, run_request
from test_journal_ref_handoff import fixture
import word_ref_audit


@pytest.mark.parametrize("suffix,checked", [
    ("检查正文和 SI 的图注，另核查 SI 的原生 Word REF 域，不修改原稿。", ["si"]),
    ("检查正文和 SI 的题注，核查正文的 REF 域，不检查 SI 的书签。", ["main"]),
    ("核查正文和 SI 的图注并仅核查 SI 的原生 REF 域。", ["si"]),
    ("检查正文和 SI 的图号与交叉引用，但只检查 SI 的原生 Word REF 域。", ["si"]),
    ("核查正文和 SI 的图号及 Word REF 域并且不检查 SI 的书签。", ["main"]),
    ("只读检查正文和 SI 的图注、REF 域与书签。", ["main","si"]),
    ("检查正文和 SI 图注里“检查 Word REF 域”这几个字，不修改原稿。", []),
    ("检查正文和 SI 的题注并保护 Word REF 域，不刷新书签。", []),
])
def test_plan_and_real_auditor_agree_on_each_document(tmp_path, monkeypatch, suffix, checked):
    files = fixture(tmp_path)
    request = "按 JACS Communication 投稿要求"+suffix
    before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
    real = word_ref_audit.inspect_local_refs
    calls = []
    def counted(root):
        # Actual synthetic field instruction, not a role from the planner or a filename.
        codes = [n.get(qn("w:instr"), "") for n in root.iter(qn("w:fldSimple"))]
        calls.append("si" if "REF bad" in codes else "main")
        return real(root)
    monkeypatch.setattr(word_ref_audit, "inspect_local_refs", counted)
    plan = plan_request(request, sources=files)["source_binding"]
    assert plan["parameters"]["native_ref_roles"] == checked and not calls
    state = run_request(request, sources=files)
    assert state["status"] == "succeeded" and calls == checked
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    assert report["document_scope"]["native_ref_roles"] == checked
    for i,(role, doc) in enumerate((("main",report), ("si",report["companion"]))):
        assert doc["journal_scope"]["part"] == role and doc["source_sha256"] == before[i]
        assert ("native_word_references" in doc) == (role in checked)
        if role in checked:
            assert doc["native_word_references"]["counts"] == (
                {"stale_cache":1} if role=="main" else {"not_found_in_main_story":1})
    assert [hashlib.sha256(f.read_bytes()).hexdigest() for f in files] == before
    assert set(tmp_path.iterdir()) == set(files)


@pytest.mark.parametrize("request_tail", [
    "检查正文和 SI 的图注，不检查 SI。",  # not merely its field subtask
    "检查正文和 SI 的图注，不检查 SI 全文与书签。",
    "只读检查正文，不检查 SI。",
    "检查正文和 SI 的图注，然后刷新 Word REF 域。",
    "核查正文和 SI 的图号及原生 REF 域，随后更新全部域。",
])
def test_no_global_part_or_refresh_turned_into_successful_partial_review(tmp_path, monkeypatch, request_tail):
    ps = fixture(tmp_path)
    def forbidden(*args, **kwargs): pytest.fail("no native audit is authorized")
    monkeypatch.setattr(word_ref_audit, "inspect_local_refs", forbidden)
    s = run_request("按 JACS Article 投稿要求"+request_tail, sources=ps)
    assert s["status"] == "needs_input" and "result_1" not in s["artifacts"]
    assert set(tmp_path.iterdir()) == set(ps)
