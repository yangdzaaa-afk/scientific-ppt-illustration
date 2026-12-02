# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
from unittest import TestCase

from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from chemistry import formula_runs
from pptx_primitives import Canvas


class FormulaTests(TestCase):
    def test_automatic_subscripts_and_explicit_charges(self):
        self.assertEqual([(r.text, r.baseline) for r in formula_runs('CO2')], [('CO', None), ('2', -25000)])
        self.assertEqual([(r.text, r.baseline) for r in formula_runs('SO_4^2-')],
                         [('SO', None), ('4', -25000), ('2-', 30000)])
        self.assertEqual([(r.text, r.baseline) for r in formula_runs('*N(CH_3)_2')],
                         [('*N(CH', None), ('3', -25000), (')', None), ('2', -25000)])

    def test_formula_text_writes_native_baseline_runs(self):
        canvas = Canvas(400, 180)
        shape = canvas.formula_text('CO2 label', 'CO2', 20, 20, 140, 40, size=18)
        runs = list(shape.text_frame.paragraphs[0].runs)
        self.assertEqual([run.text for run in runs], ['CO', '2'])
        self.assertIsNone(runs[0]._r.get_or_add_rPr().get('baseline'))
        self.assertEqual(runs[1]._r.get_or_add_rPr().get('baseline'), '-25000')
