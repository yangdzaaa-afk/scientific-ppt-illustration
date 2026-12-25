# SPDX-License-Identifier: MIT
"""Wire the remaining standalone review/style/audit scripts into the unified entry.

* template_profile  -> route ``template_style`` (C102): learn / apply / check / reuse-master
* paper_visual      -> route ``paper_visual`` (C123): cross-deck visual comparison
* origin_decks      -> route ``origin_decks`` (C017): review or restyle embedded Origin panels
* origin_batch      -> route ``origin_batch`` (C017): per-panel Origin projects and exports
* document_audit    -> route ``document_audit`` (C118): series bindings + Word/PPT version audit
* manuscript_review -> route ``manuscript_review`` (C126): cross-file review manifest
* origin_delivery   -> route ``origin_delivery`` (C017): post-build delivery gate
* figure_task_contract / iteration_preview -> routes ``figure_contract`` (C130) /
  ``iteration_preview`` (C129), the two side entries every route summary advertises

Fast tests replace only the desktop step (PowerPoint session / Origin session);
the ``real_*`` tests at the end drive the installed PowerPoint and Origin
(real Origin is opt-in with ``SPI_REAL_ORIGIN=1``).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Mm, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import task_router  # noqa: E402
import workflow_actions  # noqa: E402
from scientific_ppt import run_request  # noqa: E402


def _errors(state):
    return [node.get("error") for node in state["nodes"] if node.get("error")]


def _ok(state):
    assert state["status"] == "succeeded", _errors(state)
    assert not state["deliverable_ready"]
    json.dumps(state, default=str)
    return state["artifacts"]["result_1"]["metadata"]


def _deck(path, *, fonts=("Arial", "Arial"), sizes=(10, 10), rgb=(0, 127, 135), two=True):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i in range(2 if two else 1):
        box = slide.shapes.add_textbox(Mm(10 + i * 70), Mm(10), Mm(50), Mm(10))
        box.name = f"panel_{i}_label"
        run = box.text_frame.paragraphs[0].add_run()
        run.text = f"Panel {i}"
        run.font.name = fonts[i]
        run.font.size = Pt(sizes[i])
        run.font.color.rgb = RGBColor(*rgb)
    deck.save(path)
    return path


# ---------------------------------------------------------------------------
# Routing: request -> route -> primary script
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "route", "primary", "capability"), [
    ("学习这个参考 PPT 的标题字体和颜色并套用到目标 PPT", "template_style", "scripts/template_profile.py", "C102"),
    ("按参考母版统一风格", "template_style", "scripts/template_profile.py", "C102"),
    ("提取模板样式", "template_style", "scripts/template_profile.py", "C102"),
    ("对比正文 PPT 和 SI 的图稿面板是否一致", "paper_visual", "scripts/paper_visual.py", "C123"),
    ("批量检查两个 PPT 的配色是否一致，生成视觉差异报告", "paper_visual", "scripts/paper_visual.py", "C123"),
    ("多页 Origin 图稿统一改样式", "origin_decks", "scripts/origin_decks.py", "C017"),
    ("把正文 PPT 里所有 Origin 图页的图例和线宽统一改成出版样式", "origin_decks", "scripts/origin_decks.py", "C017"),
    ("用 Origin 审阅正文和 SI 两个 PPT 里所有 Origin 图页的字体和线宽", "origin_decks", "scripts/origin_decks.py", "C017"),
    ("批量导出每个 Origin 图页", "origin_batch", "scripts/origin_batch.py", "C017"),
    ("把 Origin 里所有图页批量导出 300 dpi 的 TIFF", "origin_batch", "scripts/origin_batch.py", "C017"),
    ("合并系列绑定、Word 版本和 PPT 版本的论文级审计", "document_audit", "scripts/document_audit.py", "C118"),
    ("综合审计", "document_audit", "scripts/document_audit.py", "C118"),
    ("把正文、SI 和 PPT 放在一起做联合审查", "manuscript_review", "scripts/manuscript_review.py", "C126"),
    ("对正文、SI 和 PPT 做一个综合审查", "manuscript_review", "scripts/manuscript_review.py", "C126"),
    ("校验 Origin 交付文件夹", "origin_delivery", "scripts/origin_delivery.py", "C017"),
    ("为这次图稿修改生成任务契约，锁定范围和视觉约束", "figure_contract", "scripts/figure_task_contract.py", "C130"),
    ("用缓存的预览批量检查修改后的图稿", "iteration_preview", "scripts/iteration_preview.py", "C129"),
    ("统一整篇论文图稿的视觉风格", "paper_visual_consistency", "scripts/semantic_palette.py", "C123"),
])
def test_new_requests_route_to_their_entry(text, route, primary, capability):
    from route_support import ROUTE_SUPPORT

    routed = task_router.route(text)
    assert routed["route"] == route
    assert routed["primary"] == primary
    assert capability in routed["capability_ids"]
    assert routed["matched_triggers"]
    assert routed["support"]["execution_boundary"] == ROUTE_SUPPORT[route]["execution"]
    assert routed["support"]["implementation_status"] == ROUTE_SUPPORT[route]["implementation_status"]


def test_new_routes_are_declared_with_existing_primary_and_support():
    declared = {item["route"]: item for item in task_router.ROUTES}
    for route in ("template_style", "paper_visual", "origin_decks", "origin_batch", "document_audit",
                  "manuscript_review", "origin_delivery", "figure_contract", "iteration_preview"):
        item = declared[route]
        assert (ROOT / item["primary"]).is_file(), route
        assert item["documents"] and all((ROOT / doc).is_file() for doc in item["documents"]), route
        assert route in workflow_actions._FILE_ROUTES or route in workflow_actions._READ_ONLY, route
        assert item["capability_ids"], route
    from route_support import ROUTE_SUPPORT

    for route in ("template_style", "paper_visual", "origin_decks", "origin_batch", "document_audit",
                  "manuscript_review", "origin_delivery", "figure_contract", "iteration_preview"):
        assert route in ROUTE_SUPPORT, route
    for route in ("paper_visual", "document_audit", "manuscript_review", "origin_delivery"):
        assert route in workflow_actions._READ_ONLY and route not in workflow_actions._FILE_ROUTES
    for route in ("origin_decks", "origin_batch", "iteration_preview"):
        assert route in workflow_actions._HOST_BUILDS


@pytest.mark.parametrize(("text", "expected"), [
    # Existing behaviour that the new triggers must not take over.
    ("比较两个 PPT 版本的对象变化", "document_comparison"),
    ("不需要 VESTA，只比较两个 PPT 版本", "document_comparison"),
    ("只检查配色，不要修改 Figure 3", "style_audit"),
    ("别重画参考图，只检查配色", "style_audit"),
    ("按 JACS 的投稿要求整理，不要模板", "manuscript_format"),
    ("按 JACS 的投稿要求检查正文和 SI", "manuscript_lint"),
    ("修改 Figure 3 后同步正文、SI 和汇报", "paper_linked_revision"),
    ("做一个带动画的组会汇报", "research_talk"),
    ("把 Origin 曲线线宽改成 1.5 pt并导出", "origin_curve_style"),
    ("帮我用 Origin 画 EIS 曲线", "origin_curve_analysis"),
    ("画 Nyquist 曲线", "scientific_data_plot"),
    ("用 Origin 导出 300 dpi 的图", "figure_reflow"),
    ("把 figures.pptx 按 180 mm 宽导出 PDF 和 600 dpi PNG，检查分辨率", "figure_print"),
    ("给 TEM 图把比例尺从 50 nm 改成 100 nm 并绑定放大区域", "microscopy"),
    ("不要用 JACS 的投稿要求整理这篇论文", "scientific_ppt_illustration"),
])
def test_existing_requests_keep_their_route(text, expected):
    assert task_router.route(text)["route"] == expected


def test_negated_template_request_is_not_routed_to_template_style():
    for text in ("不要学习这个模板", "不用套用母版样式", "禁止复用母版"):
        routed = task_router.route(text)
        assert routed["route"] != "template_style", text
        assert all(row["route"] != "template_style" for row in routed.get("suggestions", []))


def test_route_summaries_advertise_executable_side_entries():
    routed = task_router.route("用缓存的预览批量检查修改后的图稿")
    assert routed["iteration_route"] == "iteration_preview"
    assert routed["contract_route"] == "figure_contract"
    assert routed["iteration_entry"] == "scripts/iteration_preview.py"
    assert routed["contract_entry"] == "scripts/figure_task_contract.py"
    declared = {item["route"] for item in task_router.ROUTES}
    assert {"iteration_preview", "figure_contract"} <= declared


# ---------------------------------------------------------------------------
# template_style (C102)
# ---------------------------------------------------------------------------


def _roles(path, *, role="labels", fields=("font", "font_pt", "text_rgb")):
    path.write_text(json.dumps([
        {"role": role, "slides": [1], "select": {"suffix": "_label"}, "fields": list(fields)}
    ]), encoding="utf-8")
    return path


def test_template_style_learns_an_explicit_profile_json(tmp_path):
    template = _deck(tmp_path / "template.pptx", rgb=(0, 127, 135))
    roles = _roles(tmp_path / "roles.json")
    out = tmp_path / "profile.json"
    meta = _ok(run_request("学习这个参考 PPT 的模板样式并提取模板样式",
                           sources=[template, roles], destination=out))
    assert meta["route"] == "template_style" and meta["host_started"] is False
    assert meta["output"] == str(out.resolve()) and meta["review_required"] is True
    profile = json.loads(out.read_text(encoding="utf-8"))
    assert profile["version"] == 1 and profile["source_sha256"]
    role = profile["roles"][0]
    assert role["role"] == "labels" and role["matched"] == 2 and not role["conflicts"]
    assert role["values"] == {"font": "Arial", "font_pt": 10.0, "text_rgb": "007F87"}
    assert meta["report"]["mode"] == "learn"
    assert meta["report"]["roles"]["labels"]["values"]["text_rgb"] == "007F87"
    # The learned profile is a plain JSON that apply can consume.
    assert profile["masters"]["masters"]


def test_template_style_learn_apply_writes_one_styled_deck(tmp_path):
    template = _deck(tmp_path / "template.pptx", rgb=(0, 127, 135))
    target = _deck(tmp_path / "target.pptx", fonts=("Calibri", "Calibri"), sizes=(12, 12))
    roles = _roles(tmp_path / "roles.json")
    out = tmp_path / "styled.pptx"
    before = target.read_bytes()
    meta = _ok(run_request("从模板学习并套用模板样式到目标 PPT",
                           sources=[template, roles, target], destination=out))
    assert meta["route"] == "template_style" and meta["host_started"] is False
    assert meta["output"] == str(out.resolve()) and meta["review_required"] is True
    report = meta["report"]
    assert report["mode"] == "learn-apply" and report["review"] == []
    assert report["profile"]["roles"][0]["values"]["font"] == "Arial"
    assert report["revision"]["source_sha256"] == report["source_sha256"]
    assert target.read_bytes() == before
    restored = Presentation(out)
    for shape in restored.slides[0].shapes:
        run = shape.text_frame.paragraphs[0].runs[0]
        assert run.font.name == "Arial" and run.font.size == Pt(10)
        assert str(run.font.color.rgb) == "007F87"


def test_template_style_apply_parses_profile_as_source_and_checks_masters(tmp_path):
    template = _deck(tmp_path / "template.pptx")
    target = _deck(tmp_path / "target.pptx", fonts=("Calibri", "Calibri"), sizes=(12, 12))
    roles = _roles(tmp_path / "roles.json")
    profile = tmp_path / "profile.json"
    run_request("学习这个参考 PPT 的模板样式", sources=[template, roles], destination=profile)
    styled = tmp_path / "styled.pptx"
    meta = _ok(run_request("把模板样式套用到目标 PPT", sources=[profile, target], destination=styled))
    assert meta["report"]["mode"] == "apply" and meta["report"]["review"] == []
    assert styled.is_file()
    checked = tmp_path / "check.json"
    meta = _ok(run_request("检查目标 PPT 的母版是否兼容这个模板样式",
                           sources=[profile, target], destination=checked))
    assert meta["report"]["mode"] == "check" and meta["report"]["compatible"] is True
    assert json.loads(checked.read_text(encoding="utf-8"))["compatible"] is True
    assert json.loads(checked.read_text(encoding="utf-8"))["profile_source_sha256"]


def test_template_style_conflicts_need_explicit_overrides_and_write_nothing(tmp_path):
    template = _deck(tmp_path / "template.pptx", fonts=("Arial", "Calibri"))
    target = _deck(tmp_path / "target.pptx", fonts=("Calibri", "Calibri"))
    roles = _roles(tmp_path / "roles.json", fields=("font",))
    profile = tmp_path / "profile.json"
    run_request("学习这个参考 PPT 的模板样式", sources=[template, roles], destination=profile)
    assert json.loads(profile.read_text(encoding="utf-8"))["roles"][0]["conflicts"]
    out = tmp_path / "styled.pptx"
    meta = _ok(run_request("套用模板样式", sources=[profile, target], destination=out))
    assert meta["status"] == "inspected" and meta["report"]["review"][0]["reason"] == "approval_required"
    assert not out.exists()
    overrides = tmp_path / "overrides.json"
    overrides.write_text(json.dumps({"labels": {"font": "Times New Roman"}}), encoding="utf-8")
    meta = _ok(run_request("套用模板样式并批准冲突字段", sources=[profile, target, overrides],
                           destination=out))
    assert meta["review_required"] is True and out.is_file()
    run = Presentation(out).slides[0].shapes[0].text_frame.paragraphs[0].runs[0]
    assert run.font.name == "Times New Roman"


def test_template_style_requires_its_json_inputs_and_reports_what_is_missing(tmp_path):
    template = _deck(tmp_path / "template.pptx")
    target = _deck(tmp_path / "target.pptx")
    roles = _roles(tmp_path / "roles.json")
    state = run_request("学习这个参考 PPT 的模板样式", sources=[template], destination=tmp_path / "p.json")
    assert state["status"] == "needs_input"
    assert list(state["action_registry"]["missing_parameters"].values()) == [["rules"]]
    state = run_request("从模板学习并套用模板样式到目标 PPT", sources=[template, roles],
                        destination=tmp_path / "styled.pptx")
    assert state["status"] == "needs_input"
    assert list(state["action_registry"]["missing_parameters"].values()) == [["target"]]
    state = run_request("学习这个参考 PPT 的模板样式", destination=tmp_path / "p2.json")
    assert state["status"] == "needs_input"
    assert "roles JSON or profile JSON" in list(state["action_registry"]["missing_parameters"].values())[0]
    # Wrong destination type fails before any host starts.
    bad = run_request("学习这个参考 PPT 的模板样式", sources=[template, roles],
                      destination=tmp_path / "p3.pptx")
    assert bad["status"] == "failed" and ".json destination" in str(_errors(bad))


def test_template_style_reuse_master_is_the_only_host_mode(tmp_path, monkeypatch):
    template = tmp_path / "lab.potx"
    source = _deck(tmp_path / "source.pptx")
    _deck(template)
    events = []

    class FakePresentation:
        ReadOnly = False

        def ApplyTemplate(self, path):
            events.append(("template", Path(path).name))

        def SaveAs(self, path):
            events.append(("save", Path(path).name))
            Path(path).write_bytes(template.read_bytes())

        def Close(self):
            events.append(("close", None))

    class FakeApp:
        class Presentations:
            @staticmethod
            def Open(path, *args):
                events.append(("open", Path(path).name))
                return FakePresentation()

    @contextmanager
    def fake_session():
        yield FakeApp()

    monkeypatch.setattr("office_session.powerpoint_session", fake_session)
    out = tmp_path / "styled.pptx"
    missing = run_request("按参考母版复用母版样式", sources=[template, source], destination=out)
    assert missing["status"] == "needs_input"
    assert list(missing["action_registry"]["missing_parameters"].values()) == [["allow_host"]]
    assert not events and not out.exists()
    meta = _ok(run_request("按参考母版复用母版样式", sources=[template, source],
                           destination=out, allow_host=True))
    assert meta["host_started"] is True and meta["report"]["mode"] == "reuse-master"
    assert out.is_file() and meta["output"] == str(out.resolve())
    assert [event[0] for event in events] == ["open", "template", "save", "close"]


# ---------------------------------------------------------------------------
# paper_visual (C123)
# ---------------------------------------------------------------------------


def test_paper_visual_compares_two_decks_read_only(tmp_path):
    main = _deck(tmp_path / "main.pptx")
    si = _deck(tmp_path / "si.pptx", two=False)
    state = run_request("对比正文 PPT 和 SI 的图稿面板是否一致", sources=[main, si])
    meta = _ok(state)
    assert meta["route"] == "paper_visual" and meta["host_started"] is False
    report = meta["report"]
    assert report["slides"] == 2 and report["native"] is False and report["opened"] == 0
    assert report["counts"] == {} and report["review"] == []
    with pytest.raises(ValueError, match="read-only reports go to stdout"):
        run_request("对比正文 PPT 和 SI 的图稿面板是否一致", sources=[main, si],
                    destination=tmp_path / "out.json")


def test_paper_visual_dispatch_passes_revised_and_previous(tmp_path, monkeypatch):
    import paper_visual

    seen = {}

    def fake_review(paths, *, native=False, previous=None):
        seen.update(paths=[Path(p) for p in paths], native=native, previous=previous)
        return {"slides": 1, "native": native, "opened": 0, "counts": {}, "review": []}

    monkeypatch.setattr(paper_visual, "review", fake_review)
    main = tmp_path / "main.pptx"
    si = tmp_path / "si.pptx"
    previous = tmp_path / "measured.json"
    main.write_bytes(b"main")
    si.write_bytes(b"si")
    previous.write_text(json.dumps({"examples": []}), encoding="utf-8")
    meta = _ok(run_request("对比正文 PPT 和 SI 的图稿面板是否一致",
                           sources=[main, si, previous]))
    assert seen["paths"] == [main.resolve(), si.resolve()]
    assert seen["native"] is False and seen["previous"] == {"examples": []}
    assert meta["report"]["slides"] == 1
    notes = tmp_path / "notes.txt"
    notes.write_text("not a deck", encoding="utf-8")
    non_pptx = run_request("对比正文 PPT 和 SI 的图稿面板是否一致", sources=[main, notes])
    assert non_pptx["status"] == "failed" and "two PowerPoint decks" in str(_errors(non_pptx))


def test_paper_visual_native_probe_requires_host_and_request_text(tmp_path, monkeypatch):
    import paper_visual

    monkeypatch.setattr(paper_visual, "review", lambda paths, *, native=False, previous=None: {
        "slides": 2, "native": native, "opened": 0, "counts": {}, "review": []})
    main = _deck(tmp_path / "main.pptx")
    si = _deck(tmp_path / "si.pptx")
    text = "对比正文 PPT 和 SI 的图稿面板是否一致（原生测量文本框几何）"
    missing = run_request(text, sources=[main, si])
    assert missing["status"] == "failed"
    assert "native geometry probes" in str(_errors(missing))
    meta = _ok(run_request(text, sources=[main, si], allow_host=True))
    assert meta["report"]["native"] is True


def test_paper_visual_reports_off_slide_text_in_plain_review(tmp_path, monkeypatch):
    import paper_visual

    data = {"opened": 0, "examples": [{
        "deck": "main.pptx", "slide": 1, "size": [254, 142.8], "mixed": {}, "rows": [2],
        "panels": [
            {"id": "a", "box": [10, 10, 50, 30], "binding": "x", "role": None, "fonts": [
                {"font": "Arial", "weight": 0, "pt": 10, "runs": 3}], "frame": [10, 10, 50, 30],
                "native": {"layers": [{"layer": 0, "legend": {"review": "centered legend", "ink": 0.1}}]}},
            {"id": "b", "box": [10, 50, 50, 30], "binding": "y", "role": None, "fonts": [
                {"font": "Calibri", "weight": 1, "pt": 16, "runs": 2}], "frame": [10, 50, 50, 30],
                "native": {"layers": [{"layer": 0}]}},
        ],
    }]}
    monkeypatch.setattr("paper_visual.learn", lambda paths, *, trusted=False, previous=None: data)
    report = paper_visual.review([tmp_path / "a.pptx", tmp_path / "b.pptx"])
    assert report["counts"]
    assert any("centered legend" in str(row) for row in report["review"])
    assert any("dominant font or weight" in str(row) for row in report["review"])


# ---------------------------------------------------------------------------
# origin_decks (C017)
# ---------------------------------------------------------------------------


def test_origin_decks_reviews_embedded_panels_in_origin(tmp_path, monkeypatch):
    import origin_decks

    seen = {}

    def fake_review(config, output):
        seen["review"] = (Path(config), Path(output))
        output.write_text(json.dumps({
            "manifest": {"files": {"main": "sha"}, "targets": []},
            "summary": {"panels": 2, "different": 1, "warnings": 0, "selected": 0},
            "panels": {"main/Panel1": {}, "main/Panel2": {}},
        }), encoding="utf-8")

    monkeypatch.setattr(origin_decks, "review", fake_review)
    config = tmp_path / "decks.json"
    config.write_text(json.dumps({"decks": {"main": "main.pptx"}, "style": {}}), encoding="utf-8")
    out = tmp_path / "review.json"
    text = "用 Origin 审阅正文 PPT 里所有 Origin 图页的字体和线宽"
    missing = run_request(text, sources=[config], destination=out)
    assert missing["status"] == "needs_input"
    assert list(missing["action_registry"]["missing_parameters"].values()) == [["allow_host"]]
    assert not seen and not out.exists()
    meta = _ok(run_request(text, sources=[config], destination=out, allow_host=True))
    assert seen["review"] == (config.resolve(), out)
    assert meta["route"] == "origin_decks" and meta["host_started"] is True
    assert meta["bundle"] is False and meta["review_required"] is True
    assert meta["output"] == str(out.resolve())
    assert meta["report"]["mode"] == "review"
    assert meta["report"]["summary"]["different"] == 1
    assert meta["report"]["panels"] == ["main/Panel1", "main/Panel2"]
    bad = run_request(text, sources=[config], destination=tmp_path / "review2.txt", allow_host=True)
    assert bad["status"] == "failed" and ".json destination" in str(_errors(bad))


def test_origin_decks_restyles_from_a_review_report(tmp_path, monkeypatch):
    import origin_decks

    seen = {}

    def fake_restyle(config, report, folder):
        seen["restyle"] = (Path(config), Path(report), Path(folder))
        folder.mkdir(parents=True)
        (folder / "verified.json").write_text(json.dumps({
            "manifest": {"files": {"main": "sha"}}, "checked": {"main/Panel1": {}}}),
            encoding="utf-8")

    monkeypatch.setattr(origin_decks, "restyle", fake_restyle)
    config = tmp_path / "decks.json"
    config.write_text("{}", encoding="utf-8")
    report = tmp_path / "review.json"
    report.write_text("{}", encoding="utf-8")
    text = "把正文 PPT 里所有 Origin 图页的图例和线宽统一改成出版样式"
    missing = run_request(text, sources=[config], destination=tmp_path / "restyled", allow_host=True)
    assert missing["status"] == "needs_input"
    assert list(missing["action_registry"]["missing_parameters"].values()) == [["report"]]
    out = tmp_path / "restyled"
    meta = _ok(run_request(text, sources=[config, report], destination=out, allow_host=True))
    assert seen["restyle"] == (config.resolve(), report.resolve(), out)
    assert meta["report"] == {"mode": "restyle", "decks": ["main"], "checked": ["main/Panel1"],
                              "verified": "verified.json"}
    assert meta["output"] == str((out / "verified.json").resolve())


# ---------------------------------------------------------------------------
# origin_batch (C017)
# ---------------------------------------------------------------------------


@pytest.fixture
def origin_host(monkeypatch):
    """Replace only the Origin/PowerPoint desktop steps (same contract as test_origin_batch)."""
    calls = []

    class Fake:
        def new(self):
            pass

    app = Fake()

    @contextmanager
    def session():
        calls.append("open")
        try:
            yield app
        finally:
            calls.append("close")

    def build(op, panel, source, dest, style, defaults, *, native_only, print_width_mm):
        assert op is app and native_only
        calls.append(panel["id"])
        dest.write_bytes(source.read_bytes() + json.dumps(panel, sort_keys=True).encode())
        return panel["id"], {}

    def reopen(op, path, name):
        assert op is app and name is None
        calls.append("reopen " + path.stem)
        return path.stem

    def require(path, **kw):
        return {"sha256": sha256(path.read_bytes()).hexdigest()}

    def export(project, dest, formats, width, dpi, *, session, active_graph):
        assert session is app and active_graph == project.stem
        dest.mkdir()
        report = {}
        for fmt in formats:
            file = dest / ("figure." + fmt)
            file.write_bytes(project.read_bytes() + str((fmt, width, dpi)).encode())
            report[fmt] = require(file)
        (dest / "report.json").write_text(json.dumps(report), encoding="utf-8")

    monkeypatch.setattr("origin_session.origin_session", session)
    monkeypatch.setattr("origin_native.prepare", build)
    monkeypatch.setattr("origin_native.reopen", reopen)
    monkeypatch.setattr("origin_publication.export", export)
    monkeypatch.setattr("delivery_check.require", require)
    return calls


def _batch_config(folder):
    panels = []
    for key in ("a", "b"):
        (folder / (key + ".csv")).write_text("X,Y\n1,2\n2,3\n", encoding="utf-8")
        panels.append({"id": key, "source": key + ".csv", "kind": "line"})
    config = folder / "batch.json"
    config.write_text(json.dumps({"figures": [{"panels": panels}]}), encoding="utf-8")
    return config


def test_origin_batch_builds_projects_and_exports_each_panel(tmp_path, origin_host):
    config = _batch_config(tmp_path)
    out = tmp_path / "batch"
    text = "把 Origin 里所有图页批量导出 300 dpi 的 TIFF，85 mm 宽"
    missing = run_request(text, sources=[config], destination=out)
    assert missing["status"] == "needs_input"
    assert list(missing["action_registry"]["missing_parameters"].values()) == [["allow_host"]]
    assert not origin_host and not out.exists()
    meta = _ok(run_request(text, sources=[config], destination=out, allow_host=True))
    assert meta["route"] == "origin_batch" and meta["host_started"] is True
    assert meta["bundle"] is True and meta["review_required"] is True
    assert meta["output"] == str((out / "index.json").resolve())
    assert meta["report"]["summary"] == {"projects": 2, "reused_projects": 0, "exports": 2,
                                         "reused_exports": 0, "origin_sessions": 1}
    assert origin_host == ["open", "a", "b", "close"]
    assert sorted(p.name for p in (out / "projects").iterdir()) == ["a.opju", "b.opju"]
    assert (out / "exports" / "a" / "figure.tif").read_bytes().endswith(b"('tif', 85, 300)")
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    assert index["format"] == "origin-projects-1" and sorted(index["panels"]) == ["a", "b"]


def test_origin_batch_reuses_a_previous_output_and_rejects_widthless_exports(tmp_path, origin_host):
    config = _batch_config(tmp_path)
    first = tmp_path / "first"
    _ok(run_request("把 Origin 里的多个工程批量导出 85 mm 宽 PDF", sources=[config],
                    destination=first, allow_host=True))
    origin_host.clear()
    second = tmp_path / "second"
    state = run_request("用 Origin 批量导出所有图页 85 mm 宽 PDF",
                        sources=[config, first / "index.json"], destination=second, allow_host=True)
    meta = _ok(state)
    assert meta["report"]["summary"]["reused_projects"] == 2
    assert meta["report"]["summary"]["reused_exports"] == 2
    assert origin_host == []
    # Reuse must point at a previous output's index.json.
    notes = tmp_path / "other.json"
    notes.write_text("{}", encoding="utf-8")
    wrong = run_request("用 Origin 批量导出所有图页 85 mm 宽 PDF",
                        sources=[config, notes], destination=tmp_path / "wrong", allow_host=True)
    assert wrong["status"] == "failed" and "index.json" in str(_errors(wrong))
    bad = run_request("把 Origin 里所有图页批量导出 300 dpi 的 TIFF", sources=[config],
                      destination=tmp_path / "bad", allow_host=True)
    assert bad["status"] == "failed"
    assert "print width in mm" in str(_errors(bad))
    assert not (tmp_path / "bad").exists()


# ---------------------------------------------------------------------------
# document_audit (C118)
# ---------------------------------------------------------------------------


def _audit_files(folder):
    old_doc, new_doc = folder / "old.docx", folder / "new.docx"
    Document().save(old_doc)
    document = Document()
    document.add_paragraph("Changed")
    document.save(new_doc)
    old_ppt, new_ppt = folder / "old.pptx", folder / "new.pptx"
    old_deck = Presentation()
    old_deck.slides.add_slide(old_deck.slide_layouts[6])
    old_deck.save(old_ppt)
    new_deck = Presentation()
    new_deck.slides.add_slide(new_deck.slide_layouts[6])
    new_deck.slides.add_slide(new_deck.slide_layouts[6])
    new_deck.save(new_ppt)
    return old_doc, new_doc, old_ppt, new_ppt


def test_document_audit_combines_series_word_and_ppt_checks(tmp_path, monkeypatch):
    _audit_files(tmp_path)
    (tmp_path / "series.json").write_text("{}", encoding="utf-8")
    (tmp_path / "bindings.json").write_text("{}", encoding="utf-8")

    def fake_series(series, bindings, previous=None):
        assert Path(series).name == "series.json" and Path(bindings).name == "bindings.json"
        return {"review": [{"reason": "changed_data", "panel": "cold"}],
                "pending": {"1-2": {"panel": "cold", "reason": "changed_data"}}}

    monkeypatch.setattr("document_audit.audit_series", fake_series)
    request = tmp_path / "audit.json"
    request.write_text(json.dumps({
        "series": "series.json", "bindings": "bindings.json",
        "word": {"before": "old.docx", "after": "new.docx"},
        "ppt": {"before": "old.pptx", "after": "new.pptx"},
    }), encoding="utf-8")
    text = "合并系列绑定、Word 版本和 PPT 版本的论文级审计"
    state = run_request(text, sources=[request])
    meta = _ok(state)
    assert meta["route"] == "document_audit" and meta["host_started"] is False
    report = meta["report"]
    assert report["status"] == "review_required"
    assert set(report["checks"]) == {"series", "word", "ppt"}
    assert [row["source"] for row in report["review"]].count("series") == 1
    assert any(row["source"] == "series_pending" and row["id"] == "1-2" for row in report["review"])
    assert any(row["source"] == "Word" for row in report["review"])
    assert any(row["source"] == "PowerPoint" for row in report["review"])
    assert report["byte_identical"] == {"word": False, "ppt": False}
    with pytest.raises(ValueError, match="read-only reports go to stdout"):
        run_request(text, sources=[request], destination=tmp_path / "report.json")


def test_document_audit_rejects_an_empty_request_json(tmp_path):
    request = tmp_path / "audit.json"
    request.write_text("{}", encoding="utf-8")
    state = run_request("综合审计", sources=[request])
    assert state["status"] == "failed"
    assert "at least one" in str(_errors(state))


# ---------------------------------------------------------------------------
# manuscript_review (C126)
# ---------------------------------------------------------------------------


def _review_manifest(folder):
    (folder / "data.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    document = Document()
    document.add_paragraph("Yield is 50%.")
    document.save(folder / "main.docx")
    manifest = folder / "review.json"
    manifest.write_text(json.dumps({
        "sources": {"data": "data.csv"},
        "documents": {"main": {"source": "main.docx"}},
        "objects": {"obj": {"inputs": ["data"]}},
    }), encoding="utf-8")
    return manifest


def test_manuscript_review_runs_a_cross_file_manifest(tmp_path):
    manifest = _review_manifest(tmp_path)
    meta = _ok(run_request("把正文、SI 和 PPT 放在一起做联合审查", sources=[manifest]))
    assert meta["route"] == "manuscript_review" and meta["host_started"] is False
    report = meta["report"]
    assert report["sources"]["data"]["sha256"]
    assert report["objects"] and report["documents"] and "review" in report
    with pytest.raises(ValueError, match="read-only reports go to stdout"):
        run_request("把正文、SI 和 PPT 放在一起做联合审查", sources=[manifest],
                    destination=tmp_path / "review-out.json")


def test_manuscript_review_accepts_a_previous_report(tmp_path):
    manifest = _review_manifest(tmp_path)
    first = json.loads(json.dumps(_ok(run_request("联合审查正文和 SI", sources=[manifest]))["report"]))
    previous = tmp_path / "previous.json"
    previous.write_text(json.dumps(first, ensure_ascii=False), encoding="utf-8")
    meta = _ok(run_request("联合审查正文和 SI", sources=[manifest, previous]))
    assert meta["report"]["changed_sources"] == []
    (tmp_path / "data.csv").write_text("x,y\n1,3\n", encoding="utf-8")
    meta = _ok(run_request("联合审查正文和 SI", sources=[manifest, previous]))
    assert meta["report"]["changed_sources"] == ["data"]


# ---------------------------------------------------------------------------
# origin_delivery (C017)
# ---------------------------------------------------------------------------


def test_origin_delivery_validates_a_built_folder(tmp_path, monkeypatch):
    import origin_delivery

    folder = tmp_path / "delivery"
    folder.mkdir()
    (folder / "figures.pptx").write_bytes(b"deck")
    (folder / "source.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    (folder / "index.json").write_text(json.dumps({
        "source_base": ".",
        "figures": [{"panels": [{
            "id": "plot", "source": "source.csv",
            "source_sha256": origin_delivery.digest((folder / "source.csv").read_bytes()),
            "page_box_mm": [0, 0, 40, 30], "copy_fingerprint": {"contents_sha256": "abc"},
        }]}],
    }), encoding="utf-8")
    monkeypatch.setattr(origin_delivery, "audit", lambda path: {"review": []})
    monkeypatch.setattr(origin_delivery, "scan", lambda path: {
        "1/plot": {"contents_sha256": "abc", "ole": "ppt/embeddings/a.bin",
                   "emf": "ppt/media/a.emf", "box_mm": [0, 0, 40, 30]}})
    meta = _ok(run_request("校验 Origin 交付文件夹", sources=[folder / "figures.pptx"]))
    assert meta["route"] == "origin_delivery" and meta["host_started"] is False
    assert meta["report"]["ok"] is True
    assert meta["report"]["checks"]["source_provenance_checks"] == 1
    meta = _ok(run_request("检查交付文件夹是否完整", sources=[folder / "index.json"]))
    assert meta["report"]["ok"] is True
    other = run_request("校验 Origin 交付文件夹", sources=[folder / "source.csv"])
    assert other["status"] == "failed" and "figures.pptx or index.json" in str(_errors(other))


# ---------------------------------------------------------------------------
# figure_contract (C130) and iteration_preview (C129)
# ---------------------------------------------------------------------------


def test_figure_contract_freezes_scope_from_a_request_json(tmp_path):
    (tmp_path / "reference.pptx").write_bytes(b"reference-v1")
    request = tmp_path / "contract-request.json"
    request.write_text(json.dumps({
        "task": "重建催化剂机理 Scheme", "delivery_mode": "Hybrid", "verification": "scientific",
        "scope": {"include": ["scheme", "catalyst_surface"], "exclude": ["data_audit"]},
        "constraints": ["保留三维材质和深度关系", "避免整页图片"],
        "sources": ["reference.pptx"], "outputs": ["out/figure.pptx"],
        "panels": [{"id": "surface", "role": "catalyst_surface", "source": "reference.pptx",
                    "box_mm": [10, 20, 80, 50]}],
    }), encoding="utf-8")
    out = tmp_path / "frozen.json"
    meta = _ok(run_request("为这次图稿修改生成任务契约，锁定范围和视觉约束",
                           sources=[request], destination=out))
    assert meta["route"] == "figure_contract" and meta["host_started"] is False
    assert meta["output"] == str(out.resolve())
    assert meta["review_required"] is True
    assert meta["completion_claim"] == "contract_frozen_review_pending"
    contract = json.loads(out.read_text(encoding="utf-8"))
    assert contract["schema"] == "scientific-ppt-figure-task-v1"
    assert contract["scope"]["exclude"] == ["data_audit"]
    assert contract["sources"][0]["sha256"]
    from figure_task_contract import validate

    assert validate(out)["valid"] is True
    missing = run_request("为这次图稿修改生成任务契约", destination=tmp_path / "c2.json")
    assert missing["status"] == "needs_input"
    assert list(missing["action_registry"]["missing_parameters"].values()) == [["source"]]


def test_iteration_preview_renders_once_then_reuses_the_cache(tmp_path, monkeypatch):
    rendered = []

    def fake_preview_batch(config, output):
        rendered.append(Path(config))
        deck = Path(output) / "deck-01"
        deck.mkdir(parents=True, exist_ok=True)
        (deck / "page-1.png").write_bytes(b"preview")

    monkeypatch.setattr("figure_panels.preview_batch", fake_preview_batch)
    source = tmp_path / "candidate.pptx"
    source.write_bytes(b"pptx-v1")
    config = tmp_path / "decks.json"
    config.write_text(json.dumps({"decks": [{"source": source.name, "slides": [1]}]}), encoding="utf-8")
    text = "用缓存的预览批量检查修改后的图稿"
    missing = run_request(text, sources=[config], destination=tmp_path / "first")
    assert missing["status"] == "needs_input"
    assert list(missing["action_registry"]["missing_parameters"].values()) == [["allow_host"]]
    assert not rendered
    meta = _ok(run_request(text, sources=[config], destination=tmp_path / "first", allow_host=True))
    assert meta["route"] == "iteration_preview" and meta["host_started"] is True
    assert meta["bundle"] is True and meta["review_required"] is True
    assert meta["output"] == str((tmp_path / "first" / "preview.json").resolve())
    assert (meta["report"]["rendered_jobs"], meta["report"]["cache_hits"]) == (1, 0)
    assert meta["report"]["final_visual_review_deferred"] is True
    assert (tmp_path / "first" / "deck-01" / "page-1.png").read_bytes() == b"preview"
    meta = _ok(run_request(text, sources=[config], destination=tmp_path / "second", allow_host=True))
    assert (meta["report"]["rendered_jobs"], meta["report"]["cache_hits"]) == (0, 1)
    assert len(rendered) == 1
    assert (tmp_path / "second" / "deck-01" / "page-1.png").read_bytes() == b"preview"


# ---------------------------------------------------------------------------
# Consistency fixes in the declared routes
# ---------------------------------------------------------------------------


def test_vesta_batch_si_primary_is_the_executed_script():
    item = next(row for row in task_router.ROUTES if row["route"] == "vesta_batch_si")
    assert item["primary"] == "scripts/vesta_si.py"
    assert "scripts/vesta_plan.py" in item["secondary"]
    assert "scripts/vesta_revise.py" in item["secondary"]
    routed = task_router.route("我想把这批构型放进补充材料")
    assert routed["route"] == "vesta_batch_si" and routed["primary"] == "scripts/vesta_si.py"
    assert routed["iteration_route"] == "iteration_preview"


def test_reference_figure_reconstruction_declares_c128_and_the_executed_primary():
    item = next(row for row in task_router.ROUTES if row["route"] == "reference_figure_reconstruction")
    assert item["primary"] == "scripts/figure_reconstruction.py"
    assert set(item["capability_ids"]) == {"C041", "C128"}
    assert "scripts/reference_reconstruction.py" in item["secondary"]
    routed = task_router.route("重绘文章图标并整理图表，参考附件 PPT")
    assert routed["route"] == "reference_figure_reconstruction"
    assert routed["primary"] == "scripts/figure_reconstruction.py"
    assert set(routed["capability_ids"]) == {"C041", "C128"}
    # The executed module of the dispatch branch is the declared primary; the
    # reference_reconstruction CLI (C128) stays a secondary acceptance entry.
    source = (ROOT / "scripts" / "workflow_actions.py").read_text(encoding="utf-8")
    assert "from figure_reconstruction import reconstruct" in source
    assert (ROOT / "scripts" / "reference_reconstruction.py").is_file()


def test_research_talk_declares_c120_and_unmapped_primaries_reference_related_capabilities():
    declared = {item["route"]: item for item in task_router.ROUTES}
    assert declared["research_talk"]["capability_ids"] == ("C120",)
    assert declared["document_comparison"]["capability_ids"] == ("C118",)
    assert declared["entity_provenance"]["capability_ids"] == ("C125",)
    assert declared["native_scene"]["capability_ids"] == ("C113",)
    assert declared["review_response_mapping"]["capability_ids"] == ("C126",)
    assert set(declared["word_document_revision"]["capability_ids"]) == {"C016", "C126"}
    assert declared["publication_pdf_review"]["capability_ids"] == ("C075",)


# ---------------------------------------------------------------------------
# Real desktop verification (skips only when the software is not installed)
# ---------------------------------------------------------------------------


def powerpoint_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        return False
    if shutil.which("POWERPNT.EXE"):
        return True
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(variable)
        if root and any(Path(root).glob(pattern) for pattern in (
                "Microsoft Office/root/Office*/POWERPNT.EXE", "Microsoft Office/Office*/POWERPNT.EXE")):
            return True
    return False


def origin_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import originpro
        import win32api  # noqa: F401
        import win32event  # noqa: F401
        import win32process  # noqa: F401
    except ImportError:
        return False
    if not getattr(originpro, "oext", False):
        return False
    if shutil.which("Origin64.exe") or shutil.which("Origin.exe"):
        return True
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(variable)
        if root and any(Path(root).glob("OriginLab/*/Origin64.exe")):
            return True
    return False


requires_powerpoint = pytest.mark.skipif(not powerpoint_available(), reason="PowerPoint is not installed")
requires_origin = pytest.mark.skipif(
    not (os.environ.get("SPI_REAL_ORIGIN") == "1" and origin_available()),
    reason="set SPI_REAL_ORIGIN=1 with Origin automation installed")


@requires_powerpoint
def test_real_powerpoint_native_paper_visual_probe_finds_text_overlap(tmp_path):
    def overlap_deck(path, overlap):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        title = slide.shapes.add_textbox(Mm(20), Mm(20), Mm(60), Mm(12))
        title.name = "title"
        title.text_frame.text = "Overlap title"
        if overlap:
            note = slide.shapes.add_textbox(Mm(25), Mm(22), Mm(60), Mm(12))
            note.name = "note"
            note.text_frame.text = "Second box"
        deck.save(path)
        return path

    main = overlap_deck(tmp_path / "main.pptx", True)
    si = overlap_deck(tmp_path / "si.pptx", False)
    meta = _ok(run_request("对比正文 PPT 和 SI 的图稿面板是否一致（原生测量文本框几何）",
                           sources=[main, si], allow_host=True))
    report = meta["report"]
    assert report["native"] is True and meta["route"] == "paper_visual"
    assert report["counts"]["text overlap"] >= 1
    assert any(row[0] == "main.pptx" and row[2] == "text overlap" for row in report["review"])


@pytest.mark.skipif(not (os.environ.get("SPI_REAL_MASTER_TEMPLATE") and powerpoint_available()),
                    reason="set SPI_REAL_MASTER_TEMPLATE=1: saves a POTX and runs ApplyTemplate (~35 s)")
def test_real_powerpoint_reuse_master_through_template_style(tmp_path):
    from office_session import powerpoint_session

    template = _deck(tmp_path / "template.pptx")
    source = _deck(tmp_path / "source.pptx", fonts=("Calibri", "Calibri"), sizes=(12, 12))
    potx = tmp_path / "lab.potx"
    with powerpoint_session() as app:
        document = app.Presentations.Open(str(template.resolve()), False, False, False)
        try:
            document.SaveAs(str(potx.resolve()), 26)  # ppSaveAsOpenXMLTemplate
        finally:
            document.Close()
            document = None
    out = tmp_path / "reused.pptx"
    meta = _ok(run_request("按参考母版复用母版样式", sources=[potx, source],
                           destination=out, allow_host=True))
    assert meta["host_started"] is True and meta["report"]["mode"] == "reuse-master"
    assert meta["report"]["output_sha256"] and out.stat().st_size > 10_000
    assert meta["report"]["masters"]["masters"]


@requires_origin
def test_real_origin_batch_exports_each_panel_as_tiff(tmp_path):
    import numpy as np

    panels = []
    for key, amplitude in (("a", 1.0), ("b", 2.0)):
        x = np.linspace(0, 10, 21)
        np.savetxt(tmp_path / f"{key}.csv", np.column_stack([x, amplitude * np.sin(x / 3) + 0.1 * x]),
                   header="X,Y", comments="", delimiter=",", fmt="%.6g")
        panels.append({"id": key, "source": key + ".csv", "kind": "line",
                       "axes": ["Time (s)", "Signal (a.u.)"]})
    config = tmp_path / "batch.json"
    config.write_text(json.dumps({"figures": [{"panels": panels}]}), encoding="utf-8")
    out = tmp_path / "batch"
    meta = _ok(run_request("把 Origin 里所有图页批量导出 300 dpi 的 TIFF，85 mm 宽",
                           sources=[config], destination=out, allow_host=True))
    assert meta["route"] == "origin_batch" and meta["host_started"] is True
    assert meta["report"]["summary"]["origin_sessions"] == 1
    assert meta["report"]["summary"]["projects"] == 2
    assert meta["report"]["summary"]["exports"] == 2
    assert (out / "projects" / "a.opju").stat().st_size > 1_000
    assert (out / "exports" / "a" / "figure.tif").stat().st_size > 1_000
