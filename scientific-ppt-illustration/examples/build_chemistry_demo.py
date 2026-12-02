# SPDX-License-Identifier: MIT
"""Original chemistry typography and coordinate-driven molecule demo."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from molecules import Atom, Bond, MoleculeModel, draw_ball_stick
from pptx_primitives import Canvas


def build():
    canvas = Canvas(960, 540)
    canvas.formula_text('CO2 formula', 'CO2', 60, 45, 180, 45, size=24, bold=True)
    canvas.formula_text('sulfate formula', 'SO_4^2-', 60, 105, 220, 45, size=24, bold=True)
    model = MoleculeModel(
        (Atom('O', -1.16, 0, 0, 0), Atom('C', 0, 0, 0, 1), Atom('O', 1.16, 0, 0, 2)),
        (Bond(0, 1, 2), Bond(1, 2, 2)), 'CO2 / explicit coordinates',
    )
    draw_ball_stick(canvas, model, name='CO2 / coordinate-driven', origin=(440, 285), scale=95,
                    azimuth=35, elevation=20, native_atoms=True)
    canvas.formula_text('model source', 'CO2; coordinates + bond order supplied', 585, 465, 320, 35, size=13)
    return canvas


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    build().save(args.out)
