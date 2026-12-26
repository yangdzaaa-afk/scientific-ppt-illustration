# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from powerpoint_visual_review import review  # noqa: E402


def test_missing_file_is_reported_without_fake_pass(tmp_path):
    result = review(tmp_path / "missing.pptx")
    assert result["powerpoint_reopen"] == "not_run"
    assert result["visual_inspection"] == "manual_required"
    assert "error" in result


def test_reopen_survives_pdf_failure_but_review_fails(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from PIL import Image
    import office_session
    import powerpoint_visual_review as host

    def export(app, source, saved, folder, result):
        assert source != pptx and source.read_bytes() == pptx.read_bytes()
        result.update(powerpoint_reopen="pass", visual_export="pass", pdf_export="fail")
        Image.new("RGB", (32, 24)).save(folder / "page-1.png")
        raise RuntimeError("export error")

    monkeypatch.setattr(office_session, "powerpoint_session", lambda: nullcontext(None))
    monkeypatch.setattr(host, "_roundtrip", export)
    pptx = tmp_path / "deck.pptx"
    pptx.write_bytes(b"test")
    result = review(pptx)
    assert result["powerpoint_reopen"] == "pass"
    assert result["pdf_export"] == "fail"
    assert result["visual_inspection"] == "manual_required"
    assert (tmp_path / "deck-review/page-1.png").is_file()
    assert host.main([str(pptx), "--output-dir", str(tmp_path / "other")]) == 1
    assert "error" in review(pptx)


def test_selected_pages_skip_unrelated_png_and_full_pdf(tmp_path, monkeypatch):
    # In-process stand-in for PowerPoint object calls, not a native render.
    from types import SimpleNamespace
    from PIL import Image
    import powerpoint_visual_review as host

    exported, formats = [], []
    class Pages:
        def __call__(self, i):
            def export(p, fmt, w, h):
                exported.append(i)
                Image.new("RGB", (w,h)).save(p)
            return SimpleNamespace(Export=export)
    class Deck:
        Slides = Pages()
        PageSetup = SimpleNamespace(SlideWidth=4,SlideHeight=3)
        def SaveCopyAs(self, p, fmt):
            formats.append(fmt)
        def Close(self):
            pass
    app = SimpleNamespace(Version="stand-in",Presentations=SimpleNamespace(Open=lambda *args: Deck()))
    monkeypatch.setattr(host,"_snapshot",lambda deck:[{"shape_count":1}]*3)
    state={"_widths":{2:100},"pages":[]}
    host._roundtrip(app,tmp_path/"in.pptx",tmp_path/"saved.pptx",tmp_path,state)
    assert exported==[2] and formats==[24] and state["pdf_export"]=="not_requested"
    assert state["pages"]==["page-2.png"] and {p.name for p in tmp_path.iterdir()}=={"page-2.png"}
