# SPDX-License-Identifier: MIT
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]


class SourceTests(unittest.TestCase):
    def setUp(self):
        from origin_figures_demo import example

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name) / "synthetic"
        example(self.d)

    def test_matrix_direction_preserved(self):
        from origin_native import table

        _, z = table(self.d / "mat.csv", dict(kind="contour", xymap=[0, 5, 0, 4]))
        self.assertEqual(z.shape, (5, 6))
        self.assertEqual((z[2, 0], z[0, 2]), (3, 2))

    def test_ambiguous_or_invalid_rejected(self):
        from origin_native import table

        with self.assertRaises(ValueError):
            table(self.d / "mat.csv", dict(kind="contour"))
        for bad in ["NaN", "inf", ""]:
            (self.d / "x.csv").write_text(f"A,B\n1,2\n3,{bad}\n")
            with self.assertRaises(ValueError):
                table(self.d / "x.csv", {})

    def test_worksheet_selection(self):
        from openpyxl import Workbook
        from origin_native import table

        f = self.d / "sample.xlsx"
        book = Workbook()
        sheet = book.create_sheet("measured")
        for row in [("x", "y"), (1, 5), (2, 4)]:
            sheet.append(row)
        book.save(f)
        book.close()
        with self.assertRaises(ValueError):
            table(f, {})
        headers, values = table(f, {"sheet": "measured"})
        self.assertEqual(headers, ["x", "y"])
        self.assertEqual(values.tolist(), [[1, 5], [2, 4]])

    def test_scientific_notation(self):
        from origin_native import origin_text

        self.assertEqual(origin_text("CO₂ (cm⁻¹)"), r"CO\-(2) (cm\+(−1))")
