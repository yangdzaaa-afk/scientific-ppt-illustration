# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from origin_figures import apply_template
from origin_layout import resolve
from publication_styles import apply, load, names


def test_registry_has_stable_names_and_physical_widths():
    assert names() == ("angew", "compact", "jacs", "nature")
    assert load("nature", "single")["request"]["width"] == pytest.approx(89.0)
    assert load("nature", "double")["request"]["width"] == pytest.approx(183.0)


def test_style_merge_preserves_explicit_request_and_journal_values():
    cfg = {
        "publication_style": "jacs",
        "publication_column": "single",
        "journal": {"axis_pt": 1.7},
        "request": {"width": 120, "columns": 2},
        "figures": [{"panels": [{"id": "p", "source": "data.csv"}]}],
    }
    apply(cfg)
    assert cfg["request"]["width"] == 120
    assert cfg["request"]["columns"] == 2
    assert cfg["journal"]["axis_pt"] == 1.7
    assert cfg["journal"]["tick_pt"] == pytest.approx(7.5)
    assert cfg["layout_defaults"]["label_pt"] == pytest.approx(8.0)


def test_explicit_page_replaces_preset_width_when_width_is_omitted():
    cfg = {
        "publication_style": "nature",
        "request": {"page": [210, 150]},
        "figures": [{"panels": [{"id": "p", "source": "data.csv"}]}],
    }
    apply(cfg)
    assert cfg["request"] == {"page": [210, 150]}


def test_string_journal_alias_is_normalized_by_template():
    cfg, _ = apply_template(
        {
            "journal": "nature",
            "figures": [{"panels": [{"id": "p", "source": "data.csv"}]}],
        },
        {},
    )
    assert isinstance(cfg["journal"], dict)
    assert cfg["publication_style"] == "nature"
    opts, _ = resolve(
        {k: cfg.get(k, {}) for k in ("layout_defaults", "project", "profile", "journal", "request")}
    )
    assert opts["font"] == "Arial"
    assert opts["width"] == pytest.approx(183.0)


def test_unknown_style_fails_before_build():
    with pytest.raises(ValueError, match="Unknown publication style"):
        apply({"publication_style": "unknown", "figures": []})
