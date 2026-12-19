# SPDX-License-Identifier: MIT
"""Draw a NaCl cell and supercell from the public COD 1000041 structure."""

import argparse
import sys
from itertools import product
from pathlib import Path

from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

ROOT = Path(__file__).resolve().parents[2] / "scientific-ppt-illustration"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]

from crystal_geometry import CrystalStyle, Supercell
from periodic_solid import emit_periodic_solid
from periodic_solid_cases import cases, prepare_case
from pptx_primitives import Canvas
from spatial_geometry import Camera


def caption(canvas, label, x, y, width, size, bold=False):
    shape = canvas.text(label, label, x, y, width, 46, size, "254055")
    shape.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = shape.text_frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    paragraph.runs[0].font.bold = bold


def view(canvas, case, name, n, center, scale):
    camera = Camera(azimuth=26, elevation=19, scale=scale)
    midpoint = case["expanded"].periodic.lattice_geometry.world((n / 2,) * 3)
    dx, dy, _ = camera.project(midpoint)
    camera = Camera(
        azimuth=26, elevation=19, scale=scale, origin=(center[0] - dx, center[1] - dy)
    )
    # Only draw the crystallographic sites. Radii are for display.
    plan = prepare_case(
        dict(
            case,
            cells=tuple(product(range(n), repeat=3)),
            bonds=(),
            planes=(),
            camera=camera,
            supercell=Supercell((n, n, n)),
            style=CrystalStyle(edge_color="7695A6", edge_width_pt=1.18),
            displays=(
                ("Na", 0.73, "DC813B", "ceramic"),
                ("Cl", 0.98, "188985", "matte-polymer"),
            ),
        )
    )
    if len(plan.selection.finite.structure.atoms) != 8 * n**3:
        raise ValueError("Unexpected number of NaCl sites")
    emit_periodic_solid(canvas, name, plan)


def render(output):
    case = next(row for row in cases() if row["name"] == "nacl-1")
    canvas = Canvas(1200, 675, portable=True)
    view(canvas, case, "NaCl cell", 1, (279, 272), 48)
    view(canvas, case, "NaCl supercell", 2, (857, 280), 30)
    caption(canvas, "Unit cell", 33, 540, 470, 24, bold=True)
    caption(canvas, "2 × 2 × 2 supercell", 540, 540, 620, 24, bold=True)
    for label, x, color in (("Na", 500, "DC813B"), ("Cl", 618, "188985")):
        canvas.ellipse(label + " key", x, 608, 22, 22, color)
        caption(canvas, label, x + 23, 596, 62, 20)
    output.mkdir(parents=True, exist_ok=False)
    canvas.save(output / "nacl.pptx")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for nacl.pptx")
    render(parser.parse_args().output)
