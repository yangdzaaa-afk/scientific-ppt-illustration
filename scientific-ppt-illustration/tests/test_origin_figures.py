# SPDX-License-Identifier: MIT
"""Portable tests. No Office process or proprietary sample is needed."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_figures import (
    _origin_content_match,
    _request,
    apply_template,
    compare,
    fit_template,
    options,
)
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


class DefaultLayoutTests(unittest.TestCase):
    def settings(self, panels, **fields):
        preset = {
            "style": {"fontFace": "Arial"},
            "colors": {"themePalette": ["#000000"]},
        }
        cfg, style = apply_template(
            dict(figures=[{"panels": panels}], **fields), preset
        )
        self.assertNotIn("colors", style)
        self.assertIn("colors", preset)
        sheet = cfg["figures"][0]
        sheet["options"], sheet["decision_sources"] = options(cfg, sheet, panels)
        fit_template(sheet)
        return sheet["options"], plan(panels, sheet["options"])

    def test_data_alone(self):
        v, r = self.settings([item("a", source="data.csv")])
        self.assertEqual(r["frames"]["a"][2:], [44.25, 35.65])
        self.assertFalse(v["labels"])
        self.assertLess(v["page"][0], 100)
        self.assertLess(v["page"][1], 100)
        self.assertNotIn("colors", v)

    def test_identifier_never_selects_a_layout(self):
        panels = [item("F5" + letter, source="data.xlsx") for letter in "abcdefg"]
        v, r = self.settings(panels)
        self.assertEqual(v["columns"], 3)
        self.assertTrue(v["labels"])
        self.assertEqual(list(r["frames"]), [p["id"] for p in panels])
        self.assertTrue(all(b[2:] == [44.25, 35.65] for b in r["frames"].values()))

    def test_presentation_uses_the_canvas(self):
        v, r = self.settings([item("a", source="data.csv")], purpose="presentation")
        self.assertAlmostEqual(v["page"][0] / v["page"][1], 16 / 9)
        self.assertGreater(r["layer_height"], 80)
        self.assertAlmostEqual(r["frames"]["a"][2] / r["layer_height"], 44.25 / 35.65)
        self.assertNotIn("width", v)

    def test_explicit_wide_page_alone_uses_presentation_scale(self):
        v, r = self.settings(
            [item("a", source="data.csv")], request={"page": [320, 180]}
        )
        self.assertEqual(v["page"], [320, 180])
        self.assertGreater(r["layer_height"], 80)

    def test_presentation_can_be_overridden(self):
        v, _ = self.settings(
            [item("a", source="data.csv")],
            purpose="presentation",
            request={"page": [240, 180], "labels": True, "colors": ["#123456"]},
        )
        self.assertEqual(v["page"], [240, 180])
        self.assertEqual(v["colors"], ["#123456"])
        self.assertTrue(v["labels"])

    def test_journal_narrower_than_two_panels(self):
        v, r = self.settings(
            [item("a", source="a.tsv"), item("b", source="b.txt")],
            journal={"width": 84},
        )
        self.assertEqual(v["width"], 84)
        self.assertEqual(r["columns"], 1)
        self.assertEqual(r["layer_height"], 35.65)

    def test_preserve_existing_graphs_and_templates(self):
        for graph in [
            item("a", source="source.opju"),
            item("a", source="raw.csv", template="Custom"),
        ]:
            v, r = self.settings([graph])
            self.assertNotIn("frame_height", v)
            self.assertNotIn("font", v)

    def test_origin_copy_fingerprint_requires_exact_contents(self):
        source = {"contents_sha256": "abc"}
        _origin_content_match(source, {"contents_sha256": "abc"}, "1/a")
        with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
            _origin_content_match(source, {"contents_sha256": "def"}, "1/a")
        with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
            _origin_content_match({}, {"contents_sha256": "abc"}, "1/a")

    def test_request_resolves_semantic_palette_relative_to_recipe(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "palette.json").write_text(
                '{"schema":"scientific-ppt-semantic-palette-v1",'
                '"colors":{"Cu":"#00585B"},"entities":[{"id":"Cu"}]}',
                encoding="utf8",
            )
            recipe = root / "request.json"
            recipe.write_text(
                '{"semantic_palette":"palette.json",'
                '"figures":[{"panels":[{"id":"p","source":"data.csv",'
                '"series":["Cu"]}]}]}',
                encoding="utf8",
            )
            cfg, _defaults, _style = _request(recipe)
            self.assertEqual(cfg["series_colors"], {"Cu": "#00585B"})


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


def deck(path, payload, width=30, shared=False, linked=False, canvas=(1, 2)):
    ns = f'xmlns:p="{P[1:-1]}" xmlns:a="{A[1:-1]}" xmlns:r="{R[1:-1]}"'
    with ZipFile(path, "w") as z:
        z.writestr(
            "ppt/presentation.xml",
            f'<p:presentation {ns}><p:sldIdLst><p:sldId r:id="s"/></p:sldIdLst><p:sldSz cx="{canvas[0]}" cy="{canvas[1]}"/></p:presentation>',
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


def test_manuscript_revision_refreshes_pinned_panel_and_word_preview(tmp_path, monkeypatch):
    import json

    import pytest
    from docx import Document
    from docx.shared import Inches
    from PIL import Image

    import figure_panels
    from figure_revision import revise
    from origin_package import digest

    base = deck(tmp_path / "base.pptx", b"before")
    donor = deck(tmp_path / "donor.pptx", b"after")
    monkeypatch.setattr("origin_package.contents", lambda data: data)
    source = tmp_path / "source.docx"
    original = tmp_path / "original.png"
    Image.new("RGB", (20, 10), "red").save(original)
    doc = Document()
    doc.add_paragraph("Figure 1. Original")
    doc.add_picture(str(original), width=Inches(2))
    doc.save(source)
    si = tmp_path / "si.docx"
    doc = Document()
    doc.add_paragraph("25 mV")
    doc.save(si)
    source_bytes = {path: path.read_bytes() for path in (base, donor, source, si)}

    def render(figure, output, *, width, slides):
        assert scan(figure)["1/A"]["contents_sha256"] == digest(b"after")
        assert width == 2400 and slides == [1]
        output.mkdir()
        Image.new("RGB", (20, 10), "blue").save(output / "page-1.png")
        return {"renderer": "test"}

    monkeypatch.setattr(figure_panels, "preview", render)
    request = {
        "base": base.name,
        "donor": donor.name,
        "panels": {"1/A": "1/A"},
        "pins": {"1/A": digest(b"before")},
        "preview_slide": 1,
        "documents": {
            "manuscript.docx": {
                "source": source.name,
                "image": {
                    "part": "word/media/image1.png",
                    "expected_sha256": digest(original.read_bytes()),
                },
                "replacements": [
                    {"find": "Figure 1. Original", "replace": "Figure 1. Updated", "expected": 1}
                ],
            },
            "SI.docx": {"source": si.name, "review": [{"find": "10 mV", "expected": 1}]},
        },
    }
    config = tmp_path / "request.json"
    config.write_text(json.dumps(request), encoding="utf-8")
    output = tmp_path / "revision"
    report = revise(config, output)
    assert report["panels"]["1/A"] == {"before": digest(b"before"), "after": digest(b"after")}
    assert report["documents"]["SI.docx"]["review"] == [
        {"text": "10 mV", "expected": 1, "observed": 0}
    ]
    assert not (output / "SI.docx").exists()
    final = Document(output / "manuscript.docx")
    assert final.paragraphs[0].text == "Figure 1. Updated"
    assert final.inline_shapes[0].width == Inches(2)
    with ZipFile(output / "manuscript.docx") as archive:
        assert archive.read("word/media/image1.png") == (output / "figure.png").read_bytes()
    assert all(path.read_bytes() == saved for path, saved in source_bytes.items())

    request["documents"]["manuscript.docx"]["replacements"][0]["expected"] = 2
    config.write_text(json.dumps(request), encoding="utf-8")
    rejected = tmp_path / "rejected"
    with pytest.raises(ValueError, match="expected 2 matches"):
        revise(config, rejected)
    assert not rejected.exists()
    assert not list(tmp_path.glob(".figure-revision-*"))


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
        repair_preview_ids(self.base, page_mm=[183, 89.1])
        self.assertEqual(before, scan(self.base))
        with ZipFile(self.base) as z:
            self.assertNotIn(b'id="0"', z.read("ppt/slides/slide1.xml"))
            self.assertIn(b'cx="6588000" cy="3207600"', z.read("ppt/presentation.xml"))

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

    def test_align_plot_and_repeat_on_already_replaced_object(self):
        deck(self.base, b"old", canvas=(3600000, 3600000))
        deck(self.fresh, b"after", width=60)
        patch = {
            "1/A": {
                "donor": "1/A",
                "donor_plot": [0.2, 0.25, 0.6, 0.5],
                "target_plot_mm": [30, 35, 40, 10],
            }
        }
        result = replace(self.base, self.fresh, patch, self.out)
        self.assertEqual(result["1/A"]["box_mm"], [35, 30, 30, 20])
        repeated = self.root / "repeat"
        self.assertEqual(replace(self.out, self.fresh, patch, repeated), result)
        with self.assertRaisesRegex(ValueError, "too wide"):
            patch["1/A"]["target_plot_mm"][2] = 3
            replace(self.base, self.fresh, patch, self.root / "unfit")

    def test_revision_keeps_checks_advisory_and_refuses_stale_origin_pin(self):
        import json

        from docx import Document
        from figure_revision import revise

        base = self.base.rename(self.root / "base.pptx")
        donor = self.fresh.rename(self.root / "donor.pptx")
        docx = self.root / "text.docx"
        document = Document()
        document.add_paragraph("Figure legend")
        document.save(docx)
        config = self.root / "revision.json"
        old = base.read_bytes(), donor.read_bytes(), docx.read_bytes()
        request = {
            "base": base.name,
            "donor": donor.name,
            "panels": self.map,
            "pins": {"1/A": "outdated"},
            "documents": {"SI.docx": {"source": docx.name, "review": [
                {"find": "86.8%", "expected": 1}
            ]}},
        }
        config.write_text(json.dumps(request), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "original Origin graph changed"):
            revise(config, self.out)
        self.assertFalse(self.out.exists())
        request["pins"]["1/A"] = scan(base)["1/A"]["contents_sha256"]
        config.write_text(json.dumps(request), encoding="utf-8")
        result = revise(config, self.out)
        self.assertTrue((self.out / "figure.pptx").is_file())
        self.assertEqual(result["documents"]["SI.docx"]["review"][0]["observed"], 0)
        self.assertFalse((self.out / "SI.docx").exists())
        self.assertEqual((base.read_bytes(), donor.read_bytes(), docx.read_bytes()), old)



def test_revision_builds_donor_and_keeps_native_project(tmp_path, monkeypatch):
    import json

    from figure_revision import revise
    from origin_package import digest

    base = deck(tmp_path / "base.pptx", b"before")
    raw = tmp_path / "input.csv"
    raw.write_text("E,I\n0,1\n", encoding="utf-8")
    recipe = tmp_path / "build.json"
    recipe.write_text(json.dumps({"figures": [{"panels": [{"source": "input.csv"}]}]}), encoding="utf-8")
    monkeypatch.setattr("origin_package.contents", lambda data: data)

    def build(config, folder):
        assert config == recipe
        folder.mkdir()
        deck(folder / "figures.pptx", b"after")
        (folder / "projects").mkdir()
        (folder / "projects" / "panel.opju").write_bytes(b"native project")

    monkeypatch.setattr("origin_figures.build", build)
    request = tmp_path / "revision.json"
    request.write_text(json.dumps({
        "base": base.name,
        "panels": {"1/A": "1/A"},
        "origin_build": {"config": recipe.name, "keep_projects": True},
    }), encoding="utf-8")
    output = tmp_path / "output"
    report = revise(request, output)
    assert report["source_sha256"][str(raw)] == digest(raw.read_bytes())
    assert report["origin_build"]["projects"] == ["origin-projects/panel.opju"]
    assert (output / "origin-projects/panel.opju").read_bytes() == b"native project"
    assert scan(output / "figure.pptx")["1/A"]["contents_sha256"] == digest(b"after")
    assert not list(tmp_path.glob(".figure-revision-*"))
