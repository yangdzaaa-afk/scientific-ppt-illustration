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
