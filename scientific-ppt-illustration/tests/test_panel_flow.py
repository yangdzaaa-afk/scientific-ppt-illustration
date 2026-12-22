# SPDX-License-Identifier: MIT
import json
import math
import random
import sys
from itertools import combinations
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx
from origin_figures import build
from origin_layout import place, plan, resolve
from panel_flow import balanced


def _optimum(items, w, h):
    # Brute force the row breaks on small plates, independently of the DP.
    best = 0
    for mask in range(1 << (len(items) - 1)):
        groups = [[]]
        for i, p in enumerate(items):
            if i and mask & (1 << (i - 1)):
                groups.append([])
            groups[-1].append(p)
        weights = [
            max(math.sqrt(p["span"] / p["aspect"]) for p in row) for row in groups
        ]
        horizontal = min(
            (w - 2 * (len(r) - 1)) / sum(p["aspect"] for p in r) / s
            for r, s in zip(groups, weights)
        )
        vertical = (h - 5 * len(groups) - 3 * (len(groups) - 1)) / sum(weights)
        best = max(best, min(horizontal, vertical))
    return best**2


def test_balanced_small_plates_are_optimal_and_disjoint():
    rng = random.Random(38)
    for n in range(1, 9):
        for _ in range(6):
            items = [
                {"aspect": rng.uniform(0.45, 3.8), "span": rng.choice([1, 1, 1, 2])}
                for i in range(n)
            ]
            counts, slots = balanced(items, (5, 7, 169, 111), 2, 3, 5)
            assert sum(counts) == n
            assert min(
                b[2] * b[3] / p["span"] for p, (b, _) in zip(items, slots)
            ) == pytest.approx(_optimum(items, 169, 111), rel=1e-8)
            rects = []
            for p, ((x, y, w, h), label) in zip(items, slots):
                assert w / h == pytest.approx(p["aspect"])
                assert (
                    x >= 5 - 1e-8
                    and y >= 12 - 1e-8
                    and x + w <= 174 + 1e-8
                    and y + h <= 118 + 1e-8
                )
                assert label == pytest.approx([x, y - 5, w, 5])
                rects.append((x, y - 5, x + w, y + h))
            for (x, y, r, b), (u, v, a, z) in combinations(rects, 2):
                assert max(x - a, u - r) >= 2 - 1e-7 or max(y - z, v - b) >= 3 - 1e-7


def test_repeated_aspect_and_breaks():
    items = [{"aspect": 1.2} for _ in range(5)]
    counts, slots = balanced(items, (0, 0, 180, 150), 2, 3, 4, 2)
    assert counts == [2, 2, 1]
    assert len({body[2] for body, _ in slots}) == 1
    x, _, w, _ = slots[-1][0]
    assert x * 2 + w == pytest.approx(180)
    items[2]["break_before"] = True
    items[2]["span"] = 3
    counts, _ = balanced(items, (0, 0, 180, 180), 2, 3, 4, 3)
    assert counts == [2, 1, 2]
    with pytest.raises(ValueError):
        balanced(items, (0, 0, 180, 180), 2, 3, 4, 2)
    with pytest.raises(ValueError, match="No fit"):
        balanced(items, (0, 0, 180, 3), 2, 3, 4)


def test_full_ink_and_label_placement():
    opts, _ = resolve(
        {"request": {"flow": "balanced", "page": [180, 145], "margin": 5}}
    )
    items = [
        {
            "id": str(i),
            "size": [w, 90],
            "frame": [13, 2, w - 1, 85],
            "ink": [0, 0, w, 90],
        }
        for i, w in enumerate((180, 90, 90, 75))
    ]
    layout = plan(items, opts)
    for item in items:
        k = item["id"]
        x, y, w, h = place(item, layout["frames"][k])
        box = layout["label_boxes_mm"][k]
        assert [x, y, w] == pytest.approx([box[0], box[1] + box[3], box[2]])
        assert w / h == pytest.approx(item["size"][0] / 90)
    with pytest.raises(ValueError, match="grid"):
        plan(items, dict(opts, frame_height=17))
    with pytest.raises(ValueError):
        resolve({"request": {"flow": "other"}})


def test_same_flow_when_composing_reordering_and_nesting(tmp_path):
    rows = []
    for i, w in enumerate([320, 140, 140, 110, 80, 170]):
        p = tmp_path / f"image{i}.png"
        Image.new("RGB", (w, 100), (i * 30, 80, 60)).save(p)
        rows.append({"image": p.name, "id": f"fig{i}"})
    cfg = {
        "request": {
            "flow": "balanced",
            "page": [180, 138],
            "gap": 2,
            "row_gap": 2,
            "label_pt": 9,
        },
        "figures": [{"panels": rows}],
    }
    job = tmp_path / "job.json"
    job.write_text(json.dumps(cfg))
    build(job, tmp_path / "figures")
    deck = tmp_path / "figures/figures.pptx"
    slide = Presentation(deck).slides[0]
    flow = {
        "flow": "balanced",
        "gap_mm": 2,
        "row_gap_mm": 2,
        "label_height_mm": 9 * 1.4 * 25.4 / 72,
        "panels": [{"name": p["id"], "label": p["id"] + "_label"} for p in rows],
    }
    path = tmp_path / "moved.pptx"
    report = patch_pptx(deck, path, [{"slide": 1, "reflow": flow}])
    assert report["changes"][0]["row_counts"] == [1, 3, 2]
    for a, b in zip(slide.shapes, Presentation(path).slides[0].shapes, strict=True):
        assert a.name == b.name
        for dim in ("width", "height", "left", "top"):
            assert abs(getattr(a, dim) - getattr(b, dim)) < 5
    panels = flow["panels"]
    flow.update(
        panels=[panels[3], {"nested": panels[:3], "columns": 1}, *panels[4:]],
        relabel=True,
    )
    report = patch_pptx(deck, tmp_path / "nested.pptx", [{"slide": 1, "reflow": flow}])
    assert [p["label"]["mark"] for p in report["changes"][0]["panels"]] == list(
        "abcdef"
    )
    with pytest.raises(ValueError, match="column_weights"):
        patch_pptx(
            deck,
            tmp_path / "bad.pptx",
            [{"slide": 1, "reflow": dict(flow, column_weights=[1, 1])}],
        )
