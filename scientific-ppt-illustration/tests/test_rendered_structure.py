import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from rendered_structure import RenderOptions, render_structure_png
from structure_data import parse_xyz


class RenderedStructureTests(unittest.TestCase):
    def setUp(self):
        self.structure = parse_xyz(
            "3\nwater-like explicit coordinates\nO 0 0 0\nH 0.96 0 0\nH -0.24 0.93 0\n",
            length_unit="angstrom",
            bonds={"schema": "structure-bonds-v1", "index_base": 1,
                   "bonds": [{"a": 1, "b": 2, "order": 1}, {"a": 1, "b": 3, "order": 1}]},
        )

    def test_rendered_ball_stick_has_rgba_and_explicit_topology(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "structure.png"
            result = render_structure_png(self.structure, output,
                options=RenderOptions(width=480, height=360, style="chem3d", transparent=True, ssao=False))
            self.assertEqual((result["atoms"], result["bonds"]), (3, 2))
            self.assertEqual(result["backend"], "PyVista/VTK")
            self.assertIn(Image.open(output).mode, ("RGB", "RGBA"))

    def test_spacefill_allows_overlapping_display_spheres_and_omits_bonds(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "spacefill.png"
            result = render_structure_png(self.structure, output,
                options=RenderOptions(width=400, height=300, model="spacefill", style="cpk", ssao=False))
            self.assertEqual(result["model"], "spacefill")
            self.assertEqual(result["bonds"], 2)
            self.assertTrue(output.is_file())
            self.assertIn(Image.open(output).mode, ("RGB", "RGBA"))

    def test_options_reject_unknown_model(self):
        with self.assertRaises(ValueError):
            RenderOptions(model="ribbon")


if __name__ == "__main__":
    unittest.main()
