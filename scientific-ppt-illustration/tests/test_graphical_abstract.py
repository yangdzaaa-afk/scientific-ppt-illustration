# SPDX-License-Identifier: MIT

import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from graphical_abstract import build  # noqa: E402


class GraphicalAbstractTests(unittest.TestCase):
    def test_builds_mixed_panels_with_native_text_and_arrow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new("RGB", (800, 500), (220, 240, 245)).save(root / "source.png")

            donor = Presentation()
            donor.slide_width = Mm(100)
            donor.slide_height = Mm(70)
            slide = donor.slides.add_slide(donor.slide_layouts[6])
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Mm(20), Mm(15), Mm(60), Mm(35)
            )
            shape.name = "Native panel"
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor(30, 120, 150)
            donor.save(root / "native.pptx")

            config = {
                "page_mm": [180, 100],
                "title": "CO₂ reduction",
                "subtitle": "Supplied panels only",
                "panels": [
                    {
                        "id": "data",
                        "source": "source.png",
                        "kind": "image",
                        "box_mm": [8, 28, 78, 55],
                        "caption": "NO_{3}*",
                    },
                    {
                        "id": "model",
                        "source": "native.pptx",
                        "kind": "native",
                        "slide": 1,
                        "box_mm": [94, 28, 78, 55],
                        "caption": "Cu_{1} site",
                    },
                ],
                "arrows": [
                    {"from": "data", "to": "model", "label": "H^{+}", "width_pt": 1.2}
                ],
            }
            (root / "config.json").write_text(
                json.dumps(config, ensure_ascii=False), encoding="utf-8"
            )
            output = root / "abstract.pptx"
            result = build(root / "config.json", output)

            self.assertEqual(result["panels"], 2)
            self.assertEqual(result["native_panels"], 1)
            self.assertEqual(result["arrows"], 1)
            self.assertEqual(set(result["timing_ms"]), {"validate", "assemble", "decorate", "save", "total"})
            self.assertGreaterEqual(result["timing_ms"]["total"], 0)
            self.assertGreaterEqual(result["timing_ms"]["total"], result["timing_ms"]["save"])
            self.assertTrue(output.exists())
            deck = Presentation(output)
            self.assertEqual(len(deck.slides), 1)
            names = [shape.name for shape in deck.slides[0].shapes]
            self.assertIn("data", names)
            self.assertTrue(any(name.startswith("model") for name in names))
            self.assertIn("Graphical abstract title", names)
            self.assertIn("Graphical abstract subtitle", names)
            self.assertIn("Graphical abstract arrow 1", names)
            self.assertIn("data caption", names)
            self.assertIn("model caption", names)
            title = next(shape for shape in deck.slides[0].shapes if shape.name == "Graphical abstract title")
            title_runs = title.text_frame.paragraphs[0].runs
            self.assertEqual([run.text for run in title_runs], ["CO", "2", " reduction"])
            self.assertEqual(title_runs[1]._r.get_or_add_rPr().get("baseline"), "-25000")
            self.assertTrue(title_runs[0].font.bold)

    def test_removes_partial_output_when_decoration_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new("RGB", (20, 20), (220, 240, 245)).save(root / "source.png")
            config = {
                "panels": [{"id": "x", "source": "source.png", "box_mm": [5, 5, 20, 20]}],
                "title": "CO₂",
            }
            (root / "config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            output = root / "partial.pptx"
            with patch("graphical_abstract._scientific_text", side_effect=RuntimeError("decoration")):
                with self.assertRaisesRegex(RuntimeError, "decoration"):
                    build(root / "config.json", output)
            self.assertFalse(output.exists())

    def test_grid_layout_assigns_non_overlapping_panel_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new("RGB", (20, 20), (220, 240, 245)).save(root / "source.png")
            config = {
                "page_mm": [180, 100],
                "layout": {"mode": "grid", "columns": 2, "gap_mm": 4},
                "panels": [
                    {"id": "a", "source": "source.png"},
                    {"id": "b", "source": "source.png"},
                    {"id": "c", "source": "source.png"},
                ],
            }
            (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
            output = root / "grid.pptx"
            build(root / "config.json", output)
            deck = Presentation(output)
            panels = [shape for shape in deck.slides[0].shapes if shape.name in {"a", "b", "c"}]
            assert len(panels) == 3
            boxes = [(shape.left, shape.top, shape.width, shape.height) for shape in panels]
            for index, first in enumerate(boxes):
                for second in boxes[index + 1 :]:
                    assert first[0] + first[2] <= second[0] or second[0] + second[2] <= first[0] or first[1] + first[3] <= second[1] or second[1] + second[3] <= first[1]

    def test_rejects_panel_outside_request_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root.parent / "outside-ga.png"
            Image.new("RGB", (10, 10)).save(outside)
            try:
                config = {
                    "panels": [
                        {"id": "x", "source": "../" + outside.name, "box_mm": [0, 0, 10, 10]}
                    ]
                }
                (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
                with self.assertRaises(ValueError):
                    build(root / "config.json", root / "out.pptx")
            finally:
                outside.unlink(missing_ok=True)

    def test_rejects_invalid_page_styles_and_caption_overflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new("RGB", (10, 10)).save(root / "source.png")
            base = {
                "page_mm": [100, 60],
                "panels": [{"id": "x", "source": "source.png", "box_mm": [5, 5, 20, 20]}],
            }
            for key, value in (
                ("title_box_mm", [90, 55, 20, 10]),
                ("subtitle_box_mm", [-1, 2, 10, 5]),
                ("title_pt", 0),
                ("arrow", [{"from": "x", "to": "x", "width_pt": 0}]),
                ("arrow_color", [{"from": "x", "to": "x", "color": "GGGGGG"}]),
            ):
                config = dict(base)
                if key in {"title_box_mm", "subtitle_box_mm", "title_pt"}:
                    config[key] = value
                else:
                    config["arrows"] = value
                path = root / f"{key}.json"
                path.write_text(json.dumps(config), encoding="utf-8")
                with self.subTest(key=key), self.assertRaises(ValueError):
                    build(path, root / f"{key}.pptx")


if __name__ == "__main__":
    unittest.main()
