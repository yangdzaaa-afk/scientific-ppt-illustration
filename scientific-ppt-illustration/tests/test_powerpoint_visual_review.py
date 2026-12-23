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
