# SPDX-License-Identifier: MIT
"""Portable checks for publication-scale typography mapping."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from origin_publication import ppt_type, targets


def test_ppt_type_uses_repeated_axis_text_and_title_ratio():
    sizes, family = ppt_type(
        [
            {
                "fonts": [
                    {"font": "Arial", "pt": 6.0, "runs": 80},
                    {"font": "Arial", "pt": 8.0, "runs": 30},
                    {"font": "Times New Roman", "pt": 12.0, "runs": 4},
                ]
            },
            {
                "fonts": [
                    {"font": "Arial", "pt": 6.0, "runs": 40},
                    {"font": "Arial", "pt": 8.0, "runs": 15},
                ]
            },
        ]
    )
    assert sizes == {"tick_pt": 6.0, "title_pt": 8.0}
    assert family == "Arial"


def test_explicit_scopes_override_inferred_publication_targets():
    config = {
        "publication_pt": {"tick_pt": 5.5, "title_pt": 6.5},
    }
    sheet = {"request": {"line_pt": 2}}
    item = {"kind": "curve", "publication_pt": {"tick_pt": 7}}
    assert targets(config, sheet, item) == {"tick_pt": 7, "title_pt": 6.5}


def test_targets_skip_embedded_and_image_panels():
    config = {"publication_pt": {"tick_pt": 5.5}}
    assert targets(config, {}, {"kind": "curve", "image": "photo.tif"}) == {}
    assert targets(config, {}, {"kind": "curve", "embedded_panel": "A"}) == {}
