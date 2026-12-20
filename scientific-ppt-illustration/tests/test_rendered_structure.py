import sys
import tempfile
import unittest
import math
from pathlib import Path
from math import cos, sin, pi
from itertools import groupby

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from rendered_structure import RenderOptions, render_structure_png
from structure_data import parse_xyz
from bond_layout import bond_offsets, bond_order_counts, ring_path, screen_perpendicular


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
            self.assertEqual(result["bond_order_counts"], {"1": 2})
            self.assertEqual(result["rendered_bond_primitives"], 2)
            self.assertEqual(result["atom_render_actors"], 2)
            self.assertIn(Image.open(output).mode, ("RGB", "RGBA"))

    def test_spacefill_allows_overlapping_display_spheres_and_omits_bonds(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "spacefill.png"
            result = render_structure_png(self.structure, output,
                options=RenderOptions(width=400, height=300, model="spacefill", style="cpk", ssao=False))
            self.assertEqual(result["model"], "spacefill")
            self.assertEqual(result["bonds"], 2)
            self.assertEqual(result["rendered_bond_primitives"], 0)
            radii = result["atom_display_radii"]
            self.assertAlmostEqual(radii["1"], 1.52)  # ASE van der Waals O radius
            self.assertAlmostEqual(radii["2"], 1.20)  # ASE van der Waals H radius
            self.assertGreater(radii["1"] + radii["2"], 0.96)  # overlap across the explicit O–H distance
            self.assertTrue(output.is_file())
            self.assertIn(Image.open(output).mode, ("RGB", "RGBA"))

    def test_spacefill_refuses_missing_van_der_waals_radii(self):
        from structure_styles import atom_display_radius
        with self.assertRaisesRegex(ValueError, "van der Waals"):
            atom_display_radius("Fe", "vesta", model="spacefill")

    def test_rendered_and_native_share_palette_and_ballstick_radius(self):
        from structure_styles import atom_color, atom_display_radius, atom_displays
        for style in ("vesta", "jmol", "cpk", "chem3d", "soft_light"):
            displays = atom_displays(self.structure, style)
            carbon = next(atom for atom in self.structure.atoms if atom.element == "O")
            display = next(row for row in displays if row.identity == carbon.index)
            self.assertEqual(display.color, atom_color("O", style))
            self.assertAlmostEqual(display.radius * 1.35,
                                   atom_display_radius("O", style, model="ball-stick"))

    def test_options_reject_unknown_model(self):
        with self.assertRaises(ValueError):
            RenderOptions(model="ribbon")

    def test_all_registered_molecular_styles_are_available_to_rendered_backend(self):
        from structure_styles import available_styles
        for name in ("vesta", "jmol", "cpk", "chem3d", "licorice", "spacefill", "soft_light"):
            self.assertIn(name, available_styles())
            self.assertEqual(RenderOptions(style=name).style, name)

    def ring(self, rotation=0, alternating=True):
        angles = [rotation + k * pi/3 for k in range(6)]
        points = [f"C {1.4*cos(a)} {1.4*sin(a)} 0" for a in angles]
        return parse_xyz(
            "6\nexplicit ring skeleton\n" + "\n".join(points) + "\n", length_unit="angstrom",
            bonds={"schema": "structure-bonds-v1", "index_base": 1, "bonds": [
                {"a": i+1, "b": (i+1)%6+1, "order": 2 if alternating and i%2 == 0 else 1}
                for i in range(6)]})

    def test_ring_double_bond_layout_uses_explicit_order_without_aromaticity_inference(self):
        structure = self.ring()
        self.assertEqual(bond_order_counts(structure), {"1": 3, "2": 3})
        edge = structure.bonds[0]
        path = ring_path(structure, edge)
        self.assertEqual(path[0], 1)
        self.assertEqual(path[-1], 2)
        self.assertEqual(set(path), {1, 2, 3, 4, 5, 6})
        from bond_layout import ring_centroid
        for value in ring_centroid(structure, edge):
            self.assertAlmostEqual(value, 0.)
        side = (-cos(pi/6), -sin(pi/6), 0.)
        offsets, is_ring = bond_offsets(structure, edge, .05, 1.35, side)
        self.assertTrue(is_ring)
        self.assertEqual(offsets[0], 0.0)
        self.assertEqual(len(offsets), 2)
        # The two rendered cylinders have a visible clearance.  A smaller
        # offset is geometrically valid but rasterizes as one thick rod.
        self.assertGreater(abs(offsets[1]), 2 * .05)

        for factor in (1.05, 1.35, 1.6):
            pair, _ = bond_offsets(structure, edge, .05, factor, side, endpoint_radius=.14)
            self.assertGreater(pair[1] - pair[0], .1)
            self.assertLess(max(map(abs, pair)) + .05, .14)
            self.assertGreater(sum(pair), 0.)

    def test_native_cylinders_keep_each_edge_order(self):
        from render_structure import native_plan
        from collections import Counter
        for alternating in (True, False):
            structure = self.ring(.43, alternating)
            snapshot = structure.record()
            plan = native_plan(structure)
            self.assertEqual(Counter(r.bond_identity for r in plan.cylinders if r.visible_area > 0),
                             {b.index:b.order for b in structure.bonds})
            self.assertEqual(snapshot, structure.record())

    def test_png_has_distinct_strands_on_each_edge(self):
        # Count ink runs across each mid-bond normal on the actual image.
        # A projected doublet with no clear gap fails even with correct metadata.
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            for rotation, model in ((0., "ball-stick"), (.31, "ball-stick"), (.61, "licorice")):
                structure = self.ring(rotation)
                path = Path(tmp)/"ring.png"
                options = RenderOptions(width=640, height=640, auto_orient=False, camera_azimuth=0.,
                                        camera_elevation=0., model=model, transparent=True, ssao=False)
                result = render_structure_png(structure, path, options=options)
                self.assertEqual(result["rendered_bond_primitives"], 9)
                with Image.open(path) as img:
                    alpha = img.getchannel("A")
                for i, bond in enumerate(structure.bonds):
                    angle = rotation + (i+.5)*pi/3
                    samples = [alpha.getpixel((round(319.5+d*cos(angle)),round(319.5-d*sin(angle)))) > 127
                               for d in range(80, 240)]
                    runs = sum(ink for ink, group in groupby(samples))
                    self.assertEqual(runs, bond.order, (model, rotation, i))

    def test_large_explicit_ring_does_not_allocate_dense_atom_square(self):
        from bond_layout import automatic_view
        count = 512
        rows = [f"C {10*cos(i*2*pi/count)} {10*sin(i*2*pi/count)} {sin(i*0.17)}"
                for i in range(count)]
        structure = parse_xyz(
            f"{count}\nlarge explicit ring\n" + "\n".join(rows) + "\n",
            length_unit="angstrom",
            bonds={"schema":"structure-bonds-v1", "index_base":1,
                   "bonds":[{"a":i+1, "b":(i+1)%count+1,
                             "order":2 if i%2 == 0 else 1} for i in range(count)]})
        azimuth, elevation = automatic_view(structure)
        self.assertTrue(math.isfinite(azimuth))
        self.assertTrue(math.isfinite(elevation))

    def test_end_on_multiple_bond_stops_before_screenshot(self):
        structure = parse_xyz("2\nN2\nN 0 0 0\nN 0 0 1.1\n", length_unit="angstrom",
                              bonds={"schema":"structure-bonds-v1", "index_base":1,
                                     "bonds":[{"a":1,"b":2,"order":3}]})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"end.png"
            with self.assertRaisesRegex(ValueError, "obscured"):
                render_structure_png(structure, path, options=RenderOptions(
                    auto_orient=False, camera_azimuth=0., camera_elevation=0.))
            self.assertFalse(path.exists())
            meta = render_structure_png(structure, path, options=RenderOptions(width=480, height=320))
            self.assertEqual(meta["rendered_bond_primitives"], 3)

    def test_non_ring_multiple_bonds_keep_declared_order(self):
        structure = parse_xyz(
            "4\nexplicit multiple bonds\nC 0 0 0\nC 1.34 0 0\nC 2.06 1.24 0\nN 2.64 2.24 0\n",
            length_unit="angstrom",
            bonds={"schema": "structure-bonds-v1", "index_base": 1, "bonds": [
                {"a": 1, "b": 2, "order": 2},
                {"a": 2, "b": 3, "order": 1},
                {"a": 3, "b": 4, "order": 3},
            ]},
        )
        self.assertEqual(bond_order_counts(structure), {"1": 1, "2": 1, "3": 1})
        self.assertEqual(bond_offsets(structure, structure.bonds[0], .05, 1.35, (0, 1, 0))[0],
                         (-.0675, .0675))
        self.assertEqual(bond_offsets(structure, structure.bonds[2], .05, 1.35, (0, 1, 0))[0],
                         (-.135, 0.0, .135))

    def test_multiple_bond_offsets_remain_visible_across_camera_views(self):
        from math import cos, radians, sin
        axes = ((1, 0, 0), (0, 1, 0), (1, 1, 0), (1, -2, 3))
        for azimuth in (0, 30, 90, 180, 270):
            for elevation in (0, 20, 60):
                az, el = radians(azimuth), radians(elevation)
                viewer = (cos(el) * sin(az), sin(el), cos(el) * cos(az))
                for axis in axes:
                    with self.subTest(azimuth=azimuth, elevation=elevation, axis=axis):
                        side = screen_perpendicular(axis, viewer)
                        norm = sum(value * value for value in side)
                        self.assertAlmostEqual(norm, 1.0)
                        self.assertAlmostEqual(sum(a * b for a, b in zip(side, viewer)), 0.0)
                        self.assertAlmostEqual(sum(a * b for a, b in zip(side, axis)), 0.0)


if __name__ == "__main__":
    unittest.main()
