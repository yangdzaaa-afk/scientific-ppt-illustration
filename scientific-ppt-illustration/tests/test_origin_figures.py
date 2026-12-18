# SPDX-License-Identifier: MIT
"""Portable tests. No Office process or proprietary sample is needed."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_figures import apply_template, compare, fit_template, options
from origin_layout import place, plan, resolve
from origin_package import A, P, R, repair_preview_ids, replace, scan


def item(name, right=10, **kw):
    return dict(
        id=name,
        size=[180, 120],
        frame=[30, 10, 130, 110],
        ink=[15, 8, 130 + right, 118],
        layer_mm=[50, 50],
        **kw,
    )


class CuAgTests(unittest.TestCase):
    def test_no_implicit_palette_or_global_template(self):
        preset = {
            "style": {"fontFace": "Arial"},
            "colors": {"themePalette": ["#000000"]},
        }
        cfg = {"figures": [{"panels": [item("F2a")]}]}
        self.assertEqual(apply_template(cfg, preset), (cfg, preset))
        cfg["layout_template"] = "cuag"
        active, style = apply_template(cfg, preset)
        self.assertEqual(style, {"style": preset["style"]})
        self.assertIn("colors", preset)
        page = active["figures"][0]
        v, s = options(active, page, page["panels"])
        self.assertNotIn("colors", v)
        self.assertEqual(v["page"], [210, 297])
        self.assertEqual(v["columns"], 1)
        self.assertEqual(s["frame_height"], "layout_defaults")
        self.assertNotIn("layout_defaults", cfg["figures"][0])

    def test_asymmetric_columns_and_spans(self):
        panels = [item("F5" + letter, right=1) for letter in "abcdefg"]
        cfg, _ = apply_template(
            {"layout_template": "cuag", "figures": [{"panels": panels}]}, {}
        )
        p = cfg["figures"][0]
        v, _ = options(cfg, p, p["panels"])
        r = plan(p["panels"], v)
        self.assertEqual(r["gaps"], [12.5, 16.85])
        self.assertEqual(r["row_pitches"], [47.6, 47.6])
        self.assertEqual(r["frames"]["F5a"][2:], [101, 35.65])
        self.assertEqual(r["frames"]["F5g"][2:], [105.35, 35.65])

    def test_journal_and_user_override(self):
        cfg, _ = apply_template(
            {
                "layout_template": "cuag",
                "journal": {"width": 84},
                "request": {"columns": 2, "labels": False, "colors": ["#123456"]},
                "figures": [{"panels": [item("S1a"), item("S1b")]}],
            },
            {},
        )
        p = cfg["figures"][0]
        p["options"], p["decision_sources"] = options(cfg, p, p["panels"])
        fit_template(p)
        self.assertEqual(p["relaxed_defaults"]["frame_width"], 44.25)
        self.assertEqual(p["options"]["colors"], ["#123456"])
        self.assertEqual(p["options"]["width"], 84)
        self.assertEqual(p["options"]["columns"], 2)
        self.assertFalse(p["options"]["labels"])

    def test_keep_user_order_and_explicit_gap(self):
        panels = [item("F2" + letter) for letter in "abcdef"]
        cfg, _ = apply_template(
            {
                "layout_template": "cuag",
                "request": {"gap": 17},
                "figures": [{"panels": panels}, {"panels": panels[::-1]}],
            },
            {},
        )
        for fig in cfg["figures"]:
            self.assertNotIn("column_gaps", fig["layout_defaults"])
        self.assertEqual(cfg["figures"][1]["panels"], panels[::-1])


class LayoutTests(unittest.TestCase):
    def test_per_field_priority(self):
        cfg = dict(
            profile=dict(columns=3, labels=True, margin=1),
            journal=dict(width=160, page=[210, 230], columns=2),
            request=dict(labels=False, margin=0, columns=1),
        )
        v, s = options(cfg, {}, [item("a")])
        self.assertEqual((v["columns"], v["margin"], v["labels"]), (1, 0, False))
        self.assertEqual((s["page"], s["columns"]), ("journal", "request"))
        self.assertEqual(
            options(cfg, {"request": {"width": 105}}, [item("a")])[0]["width"], 105
        )

    def test_infer_without_journal(self):
        a = item("a")
        v, s = options({}, {}, [a])
        self.assertEqual(s["page"], "measured")
        self.assertEqual(v["page"], [90, 60])
        self.assertEqual(plan([a], v)["columns"], 1)

    def test_shift_must_fit_both_outer_margins(self):
        graph = item("a")
        graph["frame"] = [30, 5, 130, 95]
        graph["ink"] = graph["frame"]
        result = plan([graph], {"page": [180, 100], "labels": False})
        x, y, w, h = place(graph, result["frames"]["a"])
        self.assertTrue(0 <= y and y + h <= 100 and 0 <= x and x + w <= 180)

    def test_frame_not_page(self):
        a, b = item("a"), item("b")
        b["size"][0] += 100
        p = plan([a, b], dict(page=[170, 90], columns=2))
        self.assertEqual(p["frames"]["a"][2:], p["frames"]["b"][2:])
        self.assertNotEqual(
            place(a, p["frames"]["a"])[2], place(b, p["frames"]["b"])[2]
        )

    def test_spans_and_asymmetric_gaps(self):
        p = plan(
            [item("a", 40), item("b"), item("c"), item("d", span=2), item("e")],
            dict(page=[240, 210], columns=3, frame_height=40, clearance=2),
        )
        self.assertGreater(*p["gaps"])
        self.assertAlmostEqual(p["frames"]["d"][2], 80 + p["gaps"][0])
        self.assertEqual(p["frames"]["c"][0], p["frames"]["e"][0])

    def test_conflicts_do_not_silently_shrink_or_stretch(self):
        for config in [
            dict(frame_width=300),
            dict(gap=1, clearance=2),
            dict(columns=1),
        ]:
            with self.assertRaises(ValueError):
                plan([item("a", span=2), item("b")], dict(page=[80, 80]) | config)
        with self.assertRaises(ValueError):
            place(item("a"), [0, 0, 80, 20])
        for k in [{"columns": 2.5}, {"frame_width": float("nan")}, {"bogus": 1}]:
            with self.assertRaises(ValueError):
                resolve({"request": k})

    def test_single_axis_adjacent_and_break(self):
        r = plan(
            [item("a"), item("b", break_before=True)], dict(page=[100, 120], columns=2)
        )
        self.assertGreater(r["frames"]["b"][1], r["frames"]["a"][1])


def deck(path, payload, width=30, shared=False, linked=False):
    ns = f'xmlns:p="{P[1:-1]}" xmlns:a="{A[1:-1]}" xmlns:r="{R[1:-1]}"'
    with ZipFile(path, "w") as z:
        z.writestr(
            "ppt/presentation.xml",
            f'<p:presentation {ns}><p:sldIdLst><p:sldId r:id="s"/></p:sldIdLst><p:sldSz cx="1" cy="2"/></p:presentation>',
        )
        z.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<r><x Id="s" Type="x/slide" Target="slides/slide1.xml"/></r>',
        )
        z.writestr(
            "ppt/slides/_rels/slide1.xml.rels",
            '<r><x Id="b" Type="x/oleObject" Target="../embeddings/a.bin"/><x Id="e" Type="x/image" Target="../media/a.emf"/></r>',
        )

        def panel(name):
            return f'''<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{ord(name)}" name="{name}"/></p:nvGraphicFramePr>
            <p:xfrm><a:off x="0" y="1"/><a:ext cx="{width}" cy="40"/></p:xfrm>
            <p:oleObj progId="Origin95.Graph" r:id="b"><p:embed/></p:oleObj>
            <p:oleObj progId="Origin95.Graph" r:id="b"><p:{"link" if linked else "embed"}/>
            <p:pic><p:cNvPr id="0"/><a:blip r:embed="e"/></p:pic></p:oleObj></p:graphicFrame>'''

        z.writestr(
            "ppt/slides/slide1.xml",
            f"<p:spTree {ns}>"
            + panel("A")
            + (panel("B") if shared else "")
            + "</p:spTree>",
        )
        z.writestr("ppt/embeddings/a.bin", payload)
        z.writestr("ppt/media/a.emf", bytes(40) + b" EMF" + payload)
        z.writestr("keep", b"untouched")
    return path


@patch("origin_package.contents", lambda b: b)
class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = deck(self.root / "a", b"before")
        self.fresh = deck(self.root / "b", b"after")
        self.out = self.root / "out"
        self.map = {"1/A": "1/A"}

    def test_repair_only_preview_ids(self):
        deck(self.base, b"old", shared=True)
        before = scan(self.base)
        repair_preview_ids(self.base)
        self.assertEqual(before, scan(self.base))
        with ZipFile(self.base) as z:
            self.assertNotIn(b'id="0"', z.read("ppt/slides/slide1.xml"))

    def test_pair_round_trip(self):
        self.assertEqual(len(scan(self.base)), 1)
        replace(self.base, self.fresh, self.map, self.out)
        self.assertEqual(
            set(compare(self.base, self.out)["1/A"]),
            {"ole_sha256", "emf_sha256", "contents_sha256"},
        )
        with ZipFile(self.out) as z:
            self.assertEqual(z.read("keep"), b"untouched")
        with self.assertRaises(FileExistsError):
            replace(self.base, self.fresh, self.map, self.out)

    def test_reject_shared_or_external(self):
        for kw in [{"shared": True}, {"linked": True}]:
            deck(self.base, b"old", **kw)
            with self.assertRaises(ValueError):
                replace(self.base, self.fresh, self.map, self.out)
            self.assertFalse(self.out.exists())

    def test_reflow_requires_explicit_geometry(self):
        deck(self.fresh, b"new", width=45)
        with self.assertRaises(ValueError):
            replace(self.base, self.fresh, self.map, self.out)
        replace(self.base, self.fresh, self.map, self.out, donor_box=True)
        self.assertIn("box_mm", compare(self.base, self.out)["1/A"])
