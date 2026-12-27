# SPDX-License-Identifier: MIT
"""Consistency checks for the WS13 indirect-capability verification report.

The committed report ``docs/indirect-capability-verification.json`` (and its
Chinese companion ``.md``) records, for the capabilities that the audit
snapshot ``4934008`` classified as ``B_indirect`` (plus C053, promoted to B
when path_algorithms entered the handler closure), one concrete unified-entry
task each and whether functions of the capability's own implementation
modules really ran.  The historical report is not re-run. A small isolated optical control exercises the
later C029 cohort and verifies saved DrawingML rather than accepting an import.

Tier drift: the working tree's ``docs/entry-coverage.json`` may promote some of
the 63 to ``A_route`` when new routes wire them (at the time of writing
C102/C120/C129/C130 are A_route and the live B tier has 59 ids).  The report
therefore keeps covering the assigned ids and annotates each with
``tier_now``; the test requires every capability still classified
``B_indirect`` by the live audit to be covered, and every report row's
``tier_now`` to be a valid audit tier, without freezing the live tier.
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs"
TOOLS = REPO / "tools"
AUDIT = DOCS / "entry-coverage.json"
REPORT_JSON = DOCS / "indirect-capability-verification.json"
REPORT_MD = DOCS / "indirect-capability-verification.md"

sys.path.insert(0, str(TOOLS))
import indirect_capability_probe as probe  # noqa: E402

VERDICTS = ("executed", "imported_only", "not_reached")
FEATURE_LEVELS = ("yes", "partial", "no")
TIERS = ("A_route", "B_indirect", "C_script_only", "D_planned_or_no_script")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def audit_caps():
    return {cap["id"]: cap for cap in load_json(AUDIT)["capabilities"]}


def live_tier_b():
    return sorted(cid for cid, cap in audit_caps().items() if cap["tier"] == "B_indirect")


def report():
    return load_json(REPORT_JSON)


def rows():
    return report()["capabilities"]


def md():
    return REPORT_MD.read_text(encoding="utf-8")


def md_rows_by_id():
    """Parse the section-3 table (one row per capability) back into a mapping."""
    text = md()
    start = text.index("## 3. ")
    end = text.index("## 4. ")
    section = text[start:end]
    header = None
    parsed = {}
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ")]
        if header is None:
            header = cells
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        parsed[cells[0].strip("`")] = dict(zip(header, cells))
    return parsed


def test_assigned_ids_are_the_snapshot_tier_b_capabilities():
    # The assigned ids are the tier-B set of docs/entry-coverage.json at the
    # audit snapshot (git 4934008) plus C053, which entered the handler closure.
    assert len(probe.ASSIGNED_TIER_B) == 64
    assert list(probe.ASSIGNED_TIER_B) == sorted(set(probe.ASSIGNED_TIER_B))
    head_audit = probe.AUDIT_SNAPSHOT
    assert head_audit == "4934008"
    # Every assigned id must still exist in the live audit as a capability.
    caps = audit_caps()
    assert set(probe.ASSIGNED_TIER_B) <= set(caps)
    # Keep the historic batch frozen: later entrants must have their own receipt.
    assert set(probe.ASSIGNED_TIER_B).isdisjoint(probe.SUPPLEMENTAL_AUDITS)
    assert set(live_tier_b()) <= set(probe.ASSIGNED_TIER_B) | probe.SUPPLEMENTAL_AUDITS.keys()


def test_report_json_covers_exactly_the_tier_b_capabilities():
    entries = rows()
    ids = [entry["id"] for entry in entries]
    assert ids == sorted(probe.ASSIGNED_TIER_B)
    assert len(ids) == len(set(ids)) == 64
    # Every capability still classified B_indirect by the live audit is covered.
    problems = []
    assert set(live_tier_b()) <= set(ids) | probe._supplement_ids(problems)
    assert not problems
    data = report()
    assert data["schema"] == "indirect-capability-verification-v1"
    assert data["tier"] == "B_indirect"
    assert data["audit_snapshot"] == probe.AUDIT_SNAPSHOT
    assert [e["id"] for e in data["capabilities"]] == ids


def test_each_row_has_a_valid_verdict_and_consistent_evidence():
    caps = audit_caps()
    for entry in rows():
        cap_id = entry["id"]
        assert entry["verdict"] in VERDICTS, cap_id
        assert entry["feature_evidence"] in FEATURE_LEVELS, cap_id
        assert entry["tier_at_audit"] == "B_indirect", cap_id
        assert entry["tier_now"] in TIERS, cap_id
        assert entry["run_status"] in {"succeeded", "needs_input", "failed", "exception"}, cap_id
        impl = set(entry["implementation_modules"])
        live_impl = {Path(s).stem for s in caps[cap_id]["implementation_scripts"] if s.endswith(".py")}
        # C031 gained a direct native Cube entry after the historical probe.
        # Its new implementation has independent tests, not retroactive
        # execution evidence in this frozen report.
        # C079 now has an actual read-only source-binding receipt with independent
        # tests in test_scene_request_brief.py. Keep the frozen probe evidence
        # separate from the exact new implementation module.
        # The opt-in portable sphere implementation is separately covered by
        # test_portable_sphere_paint.py; it is not an old probe execution.
        later_additions = {"C031": {"native_cube_surface"},
                           "C079": {"scene_request_brief", "sphere_portable",
                                    "sphere_portable_issue", "sphere_paint_replay"}}
        assert live_impl == impl | later_additions.get(cap_id, set()), cap_id
        assert not (impl & later_additions.get(cap_id, set())), cap_id
        if cap_id in later_additions:
            assert caps[cap_id]["tier"] == "A_route", cap_id
        assert set(entry["characteristic_modules"]) <= impl, cap_id
        entered = entry["entered_functions"]
        assert set(entered) <= impl, cap_id
        executed = set(entry["modules_executed"])
        assert executed == set(entered), cap_id
        assert set(entry["modules_imported_not_executed"]) <= impl - executed, cap_id
        assert set(entry["modules_not_imported"]) <= impl, cap_id
        assert set(entry["import_time_functions"]) <= impl, cap_id
        assert isinstance(entry["note"], str) and entry["note"].strip(), cap_id
        if entry["verdict"] == "executed":
            assert executed and entered, cap_id
            assert all(names for names in entered.values()), cap_id
        elif entry["verdict"] == "imported_only":
            assert not entered, cap_id
            assert entry["modules_imported_not_executed"], cap_id
        else:
            assert not executed and not entry["modules_imported_not_executed"], cap_id
            assert set(entry["modules_not_imported"]) == impl, cap_id


def test_summary_counts_match_rows():
    entries = rows()
    summary = report()["summary"]
    for verdict in VERDICTS:
        assert summary[verdict] == sum(1 for e in entries if e["verdict"] == verdict)
    for level in FEATURE_LEVELS:
        assert summary["feature_" + level] == sum(1 for e in entries if e["feature_evidence"] == level)
    assert summary["total"] == len(entries) == 64
    assert summary["executed"] + summary["imported_only"] + summary["not_reached"] == summary["total"]
    assert summary["feature_yes"] + summary["feature_partial"] + summary["feature_no"] == summary["total"]
    assert summary["characteristic_executed"] == sum(1 for e in entries if e["characteristic_executed"])
    assert summary["characteristic_missing"] == sum(1 for e in entries if not e["characteristic_executed"])
    assert summary["characteristic_executed"] + summary["characteristic_missing"] == summary["total"]
    assert summary["executed_characteristic_missing"] == sum(
        1 for e in entries if e["verdict"] == "executed" and not e["characteristic_executed"])


def test_markdown_summary_matches_json_counts():
    text = md()
    summary = report()["summary"]
    for verdict in VERDICTS:
        assert f"| {verdict} | {summary[verdict]} |" in text
    assert f"| 合计 | {summary['total']} |" in text
    labels = {"yes": "yes（功能已执行）", "partial": "partial（部分执行）", "no": "no（未执行到功能）"}
    for level in FEATURE_LEVELS:
        assert f"| {labels[level]} | {summary['feature_' + level]} |" in text
    assert f"| 特征模块已执行 | {summary['characteristic_executed']} |" in text
    assert f"| 特征模块未执行 | {summary['characteristic_missing']} |" in text


def test_markdown_has_one_row_per_capability_matching_json():
    parsed = md_rows_by_id()
    entries = {entry["id"]: entry for entry in rows()}
    assert set(parsed) == set(entries)
    assert len(parsed) == 64
    for cap_id, entry in entries.items():
        row = parsed[cap_id]
        assert row["判定"] == entry["verdict"], cap_id
        assert row["功能证据"] == entry["feature_evidence"], cap_id
        assert row["路由"] == (entry["route"] or "—"), cap_id
        assert row["run_request 状态"] == entry["run_status"], cap_id
        assert row["当前档位"].startswith(entry["tier_now"]), cap_id
        assert row["名称"] == entry["name"], cap_id
        # Evidence: executed rows list the modules whose functions were entered.
        if entry["verdict"] == "executed":
            assert any(module in row["执行到的实现函数（模块: 函数）"] for module in entry["modules_executed"]), cap_id
        else:
            assert row["执行到的实现函数（模块: 函数）"] == "—", cap_id


def test_not_reached_and_imported_only_sections_list_matching_ids():
    text = md()
    section4 = text[text.index("## 4. "):text.index("## 5. ")]
    section5 = text[text.index("## 5. "):text.index("## 6. ")]
    entries = rows()
    for entry in entries:
        row = f"| `{entry['id']}` |"
        if entry["verdict"] == "imported_only":
            assert row in section4, entry["id"]
            assert row not in section5, entry["id"]
        elif entry["verdict"] == "not_reached":
            assert row in section5, entry["id"]
            assert row not in section4, entry["id"]
    assert f"：{sum(1 for e in entries if e['verdict'] == 'imported_only')} 条" in section4.splitlines()[0]
    assert f"：{sum(1 for e in entries if e['verdict'] == 'not_reached')} 条" in section5.splitlines()[0]


def test_probe_tables_cover_the_assigned_ids_and_reference_known_scenarios_and_modules():
    ids = set(probe.ASSIGNED_TIER_B)
    assert set(probe.PROBES) == ids | probe.SUPPLEMENTAL_AUDITS.keys()
    assert set(probe.FEATURES) == ids
    assert set(probe.NOTES) == ids
    assert ids <= set(probe.SCENARIOS) | set(probe.PROBES)
    caps = audit_caps()
    for cap_id in probe.PROBES:
        scenario, core = probe.PROBES[cap_id]
        assert scenario in probe.SCENARIOS, (cap_id, scenario)
        impl = {Path(s).stem for s in caps[cap_id]["implementation_scripts"] if s.endswith(".py")}
        assert set(core) <= impl, (cap_id, sorted(set(core) - impl))
        if cap_id in ids:
            assert probe.FEATURES[cap_id][0] in FEATURE_LEVELS, cap_id
    assert probe.check_reports() == 0


def test_runtime_evidence_never_inherits_historical_rating(tmp_path):
    failed = {"id": "C129", "run_status": "failed", "node_errors": ["Batch preview requires desktop PowerPoint"],
              "characteristic_executed": ["iteration_preview"]}
    assert probe._runtime_evidence(failed, {}, tmp_path/"preview")[:2] == ("environment_blocked", "no")
    ok = dict(failed, run_status="succeeded", node_errors=[])
    assert probe._runtime_evidence(ok, {"artifacts": {}}, tmp_path/"preview")[:2] == ("missing_artifact", "no")
    assert not probe._accepted({"run_status": "failed", "feature_evidence": "yes", "runtime_verdict": "verified"})


def test_cli_subset_returns_failure_for_blocked_probe(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "run_probes", lambda root, only: [{"run_status": "failed", "runtime_verdict": "environment_blocked"}])
    assert probe.main(["--only", "C129", "--workroot", str(tmp_path)]) != 0


def test_saved_results_separate_environment_and_output_evidence():
    data = report()
    assert data["observed_runtime"] == probe.runtime_summary(data["capabilities"])
    snapshots = {row["snapshot"] for row in data["capabilities"]}
    assert len(snapshots) == 1 and len(next(iter(snapshots))) == 64
    for row in data["capabilities"]:
        verified = row["runtime_verdict"] == "verified"
        assert (row["feature_evidence"] == "yes") == verified
        if row["runtime_verdict"] == "environment_blocked":
            assert row["feature_evidence"] == "no"
        if verified:
            result = row["observed_artifact"]
            assert row["run_status"] == "succeeded"
            assert result["name"] == Path(result["name"]).name
            assert result["bytes"] > 0 and len(result["sha256"]) == 64


def test_later_optical_receipt_is_not_a_historical_rerun(tmp_path, monkeypatch):
    stored = load_json(probe._supplement_path("C029"))
    assert "C029" not in {entry["id"] for entry in rows()}
    assert stored["snapshot"] != rows()[0]["snapshot"]
    assert "historical_feature_rating" not in stored
    assert stored["source_base_revision"] and stored["tier_source_revision"] == "8453e44"
    assert not stored["task"]["allow_host"] and stored["route"] == "scene_compile"
    # Merely registering an ID cannot satisfy --check if its receipt is missing or fabricated.
    invalid = tmp_path / "receipt.json"
    monkeypatch.setattr(probe, "_supplement_path", lambda cid: invalid)
    assert probe.check_reports() == 1
    stored["entered_functions"]["optical_layers"] = ["register_only"]
    invalid.write_text(json.dumps(stored))
    assert probe.check_reports() == 1


def test_later_optical_probe_reopens_geometry_and_rejects_an_opaque_or_reordered_window(tmp_path):
    from zipfile import ZipFile
    from lxml import etree as E
    import subprocess, pytest

    result = subprocess.run([sys.executable, str(TOOLS/"indirect_capability_probe.py"),
                             "--only", "C029", "--workroot", str(tmp_path)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr + result.stdout
    folder = tmp_path/"C029"
    row = load_json(folder/"result.json")
    assert row["runtime_verdict"] == "verified" and row["artifact_checks"]["native_paths"] == 11
    deck = folder/"optical-window.pptx"
    calls = row["entered_functions"]
    for change, error in (("opaque", "opacity"), ("move", "position"), ("reorder", "order"), ("clip", "rectangle")):
        dest = tmp_path/(change+".pptx")
        with ZipFile(deck) as src, ZipFile(dest, "w") as dst:
            for key in src.namelist():
                data = src.read(key)
                if key == "ppt/slides/slide1.xml":
                    n = E.fromstring(data)
                    ns = n.nsmap
                    by = {s.find("p:nvSpPr/p:cNvPr",ns).get("name"): s for s in n.findall(".//p:sp",ns)}
                    bulk = by["Cell / liquid_bulk"]
                    if change == "opaque":
                        by["Cell / front_wall"].find(".//a:alpha",ns).set("val","100000")
                    elif change == "move":
                        bulk.find("p:spPr/a:xfrm/a:off",ns).set("y","976")
                    elif change == "reorder":
                        bulk.addnext(by["Cell / insert_behind_liquid_Rear"])
                    else:
                        bulk.find(".//a:lnTo/a:pt",ns).set("x","5000")
                    data = E.tostring(n)
                dst.writestr(key, data)
        with pytest.raises(ValueError, match=error):
            probe._optical_window_assertions(dest, calls)
    with pytest.raises(ValueError, match="calls"):
        probe._optical_window_assertions(deck, {"scene_optical": ["register_optical_vessel"]})


def test_optical_probe_missing_author_level_does_not_fabricate_a_deck(tmp_path):
    task = probe.sc_optical_window(tmp_path)
    src, = task["sources"]
    spec = load_json(src)
    del spec["objects"][0]["geometry"]["liquid"]["level"]
    src.write_text(json.dumps(spec))
    raw = src.read_bytes()
    sys.path.insert(0, str(probe.SCRIPTS))
    try:
        from scientific_ppt import run_request
        state = run_request(task["request"], sources=[src], destination=task["destination"])
    finally:
        sys.path.remove(str(probe.SCRIPTS))
    assert state["status"] != "succeeded"
    assert not task["destination"].exists() and src.read_bytes() == raw


def test_catalog_supplements_trace_each_stage_and_reopen_native_artifacts(tmp_path):
    import subprocess
    from indirect_discovery_checks import artifact, digest, validate, FILENAMES
    cmd=[sys.executable,str(TOOLS/"indirect_capability_probe.py"),"--only","C080,C108","--workroot",str(tmp_path)]
    result=subprocess.run(cmd,capture_output=True,text=True)
    assert result.returncode==0, result.stderr+result.stdout
    for cid in ("C080","C108"):
        run=tmp_path/cid
        row=load_json(run/"result.json");stored=load_json(probe._supplement_path(cid))
        src,out=[run/n for n in FILENAMES[cid]]
        assert row["runtime_verdict"]==stored["runtime_verdict"]=="verified"
        assert "historical_feature_rating" not in row and cid not in {r["id"] for r in rows()}
        assert row["tier_source_revision"]==stored["tier_source_revision"]=="8369e02"
        assert row["observed_artifact"]["sha256"]==digest(out)
        proof=row["artifact_checks"]
        assert proof["source_before"]==digest(src) and proof["native"]==artifact(cid,out)
        assert proof["native"]==stored["artifact_checks"]["native"]
        assert set(row["entered_functions"])<=set(row["implementation_modules"])
        if cid=="C080":assert proof["original_native"]==artifact(cid,src)
        validate(cid,proof,row["entered_functions"])


def test_catalog_supplements_reject_false_discovery_or_wrong_native_output(tmp_path,monkeypatch):
    from copy import deepcopy
    import pytest
    from indirect_discovery_checks import validate
    real=probe._supplement_path
    for cid in ("C080","C108"):
        row=load_json(real(cid))
        def fails(change):
            altered=deepcopy(row);change(altered["artifact_checks"])
            with pytest.raises(ValueError):validate(cid,altered["artifact_checks"],altered["entered_functions"])
            bad=tmp_path/(cid+".json");bad.write_text(json.dumps(altered))
            monkeypatch.setattr(probe,"_supplement_path",lambda key:bad if key==cid else real(key))
            issues=[]
            assert cid not in probe._supplement_ids(issues) and any(cid in issue for issue in issues)
        if cid=="C080":
            fails(lambda x:x["phases"]["warm"]["functions"].append("_read_catalog_uncached"))
            fails(lambda x:x["phases"]["cold"]["catalog_and_reference_opens"].update({"references/techniques.md":1}))
            fails(lambda x:x["native"]["fills"].update({"O / 3":"3978A3"}))
        else:
            fails(lambda x:x["phases"]["category_miss"]["rows"].extend(x["phases"]["hit"]["rows"]))
            fails(lambda x:x["phases"]["hit"]["rows"][0].update({"entry":"scripts/unrelated.py"}))
            fails(lambda x:x["linked_execution"]["path_algorithms"].clear())
            fails(lambda x:x["native"]["outline_emu"][5].__setitem__(1,123))
