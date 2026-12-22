# SPDX-License-Identifier: MIT
import struct
import sys
from pathlib import Path

import pytest
from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from figure_reflow import _origin_text
from origin_emf import preview, tick_scale
from origin_layout import plan
from origin_profiles import paging
from panel_flow import balanced


def _emf(numbers=5):
    header = bytearray(88)
    struct.pack_into("<II", header, 0, 1, len(header))
    struct.pack_into("<i", header, 20, 999)
    header[40:44] = b" EMF"

    def font(idx, h):
        record = bytearray(112)
        struct.pack_into("<IIIi", record, 0, 82, len(record), idx, -h)
        struct.pack_into("<i", record, 28, 400)
        record[40:50] = "Arial".encode("utf-16le")
        return bytes(record) + struct.pack("<III", 37, 12, idx)

    def label(s):
        t = s.encode("utf-16le")
        t += b"\0" * ((-len(t)) % 4)
        return struct.pack("<II36xII24x", 84, len(t) + 76, len(s), 76) + t

    return (
        bytes(header)
        + font(1, 80)
        + label("Sample 1") * 10
        + font(2, 40)
        + b"".join(label(s) for s in ("0", "1", "2.0", "\u22120.5", "1e-3")[:numbers])
        + font(3, 18)
        + label("2")
    )


def test_numeric_type_from_device_inclusive_bounds():
    data = _emf()
    result = preview(data, 63.5)
    assert result["estimated_fonts"][0]["pt"] == 14.4
    assert result["numeric_fonts"][0]["pt"] == 7.2
    metric = tick_scale(data)
    assert metric["font"] == "Arial" and metric["numeric_runs"] == 5
    assert metric["pt_per_mm"] * 63.5 == pytest.approx(7.2, abs=0.003)
    assert tick_scale(_emf(2)) is None
    assert tick_scale(data[:-1]) is None
    assert tick_scale(b"") is None


def test_reflow_only_measures_selected_origin_emf():
    from origin_package import A, P, R

    node = etree.fromstring(
        f'<p:graphicFrame xmlns:p="{P[1:-1]}" xmlns:a="{A[1:-1]}" xmlns:r="{R[1:-1]}"><p:oleObj progId="Origin.Graph"><a:blip r:embed="r4"/></p:oleObj></p:graphicFrame>'
    )
    rels = b'<Relationships><Relationship Id="r4" Type="a/image" Target="../media/p.emf"/></Relationships>'
    package = (
        "ppt/slides/slide1.xml",
        {"ppt/slides/_rels/slide1.xml.rels": rels, "ppt/media/p.emf": _emf()},
    )
    item = {
        "box": [0, 0, 150, 150],
        "members": [({"bounds_emu": [0, 0, 150, 100], "shape_id": 7}, node)],
    }
    _origin_text([item], package, 7.2)
    assert item["min_height"] == pytest.approx(63.5 * 36000 * 1.5, rel=0.001)
    assert item["ticks"][7]["numeric_runs"] == 5


def test_tick_size_reflows_and_paginates():
    panels = [
        {
            "id": str(i),
            "size": [140, 100],
            "frame": [0, 0, 140, 100],
            "ink": [0, 0, 140, 100],
            "embedded_panel": f"1/source{i}",
            "preview_tick": {"pt_per_mm": 0.12},
        }
        for i in range(6)
    ]
    opts = {
        "flow": "balanced",
        "page": [180, 195],
        "gap": 2,
        "row_gap": 2,
        "min_tick_pt": 7,
        "label_pt": 8,
    }
    layout = plan(panels, opts)
    assert layout["row_counts"] == [2, 2, 2]
    assert min(frame[3] * 0.12 for frame in layout["frames"].values()) >= 7
    opts["page"] = [180, 110]
    with pytest.raises(ValueError, match="No fit"):
        plan(panels, opts)
    pages = paging(
        {"paginate": True},
        [{"options": opts, "panels": panels, "decision_sources": {}}],
    )
    assert [len(page["panels"]) for page in pages] == [2, 2, 2]
    assert [p["label"] for page in pages for p in page["panels"]] == list("abcdef")


def test_optional_rounding_allowance_does_not_reject_an_exact_fit():
    counts, slots = balanced([{"aspect": 1, "min_height": 10}], (0, 0, 10, 10), 0, 0, 0)
    assert counts == [1] and slots[0][0] == [0, 0, 10, 10]


def test_page_balance_keeps_order_and_breaks():
    items = [
        {
            "id": str(i),
            "size": [140, 100],
            "frame": [0, 0, 140, 100],
            "ink": [0, 0, 140, 100],
            "image": "view.png",
        }
        for i in range(11)
    ]
    opts = {"flow": "balanced", "page": [180, 170]}
    cfg = {"max_panels": 5}
    spec = {"options": opts, "panels": items, "decision_sources": {}}
    pages = paging(cfg, [spec])
    assert [len(p["panels"]) for p in pages] == [4, 4, 3]
    assert [item["id"] for p in pages for item in p["panels"]] == [
        str(i) for i in range(11)
    ]
    items[10]["break_before"] = True
    assert [len(p["panels"]) for p in paging(cfg, [spec])] == [5, 5, 1]
    opts["flow"] = "grid"
    items[10].pop("break_before")
    assert [len(p["panels"]) for p in paging(cfg, [spec])] == [5, 5, 1]
