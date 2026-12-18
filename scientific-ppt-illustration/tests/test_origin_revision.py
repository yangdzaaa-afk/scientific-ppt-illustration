# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_revision import check_render_change, scope
from origin_typography import target_style


def test_protect_and_pin():
    rows = {"a": {"contents_sha256": "abc"}, "b": {}}
    blocked = set()
    scope(
        {"states": {"a": "approved", "b": "pending"}, "pins": {"a": "abc"}},
        rows,
        set(rows),
        blocked,
    )
    assert blocked == set(rows)
    with pytest.raises(ValueError, match="authoritative"):
        scope({"pins": {"a": "zzz"}}, rows, set(), set())
    with pytest.raises(ValueError, match="publication"):
        scope({"mode": "final", "states": {"b": "pending"}}, rows, set(), set())
    with pytest.raises(ValueError, match="Separate"):
        scope(
            {"edits": {"a": {"x": {"range": [0, 1]}}}, "style": {"font": "Arial"}},
            rows,
            {"a"},
            set(),
        )
    for name in ("legend", "spectrum", "formula", "title", "tick", "panel"):
        style = {name + "_font": "Arial", name + "_pt": 21, name + "_bold": True}
        assert target_style(style) == style


def test_protect_geometry():
    old = {
        "runs": 2,
        "count": 3,
        "text": "a",
        "geometry": "path",
        "estimated_fonts": [1],
    }
    patch = {"plots": [{"index": 1, "color": "#123456"}]}
    check_render_change(old, old, patch)
    for new in (
        {"text": "b"},
        {"geometry": "other"},
        {"estimated_fonts": [2]},
        {"count": 0},
    ):
        with pytest.raises(ValueError):
            check_render_change(old, old | new, patch)
