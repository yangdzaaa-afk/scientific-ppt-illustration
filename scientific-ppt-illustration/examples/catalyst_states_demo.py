# SPDX-License-Identifier: MIT
"""Synthetic schematic with no claim of experimental structure or reactivity."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalyst_states import draw_site_sequence
from crystal_geometry import BasisSite, Lattice, Supercell, prepare_crystal
from pptx_primitives import Canvas
from spatial_geometry import Camera


def sample():
    return prepare_crystal(
        Lattice((1, 0, 0), (0.5, 0.8660254, 0), (0, 0, 1), "model units"),
        (
            BasisSite("M", "M", (0, 0, 0), "246775"),
            BasisSite("X", "X", (0.3333, 0.3333, 0), "BD6336"),
        ),
        Supercell((5, 5, 1)),
        Camera(azimuth=12, elevation=53, scale=61, origin=(400, 300)),
        reciprocal_two_pi=False,
    )


def example():
    c = Canvas()
    c.text("heading", "同一位点的三种吸附状态", 53, 40, 1000, 60, 27, "183E49")
    c.text(
        "scope",
        "模型示意图    /    M、X 代表示例位点，圆环标记同一个 M 位点",
        55,
        105,
        1080,
        44,
        14,
        "48636C",
    )
    draw_site_sequence(
        c,
        "Site states",
        sample(),
        site=("M", (2, 2, 0)),
        states=[("free", "*"), ("bound", "*A_2"), ("product", "*B")],
        source="Synthetic states, no experimental assignment",
        accent="134853",
        support="9EBFC3",
        box=(40, 180, 1120, 350),
        radius=98,
    )
    c.text(
        "note",
        "下方蜂窝轮廓表示多孔载体。箭头只表示示例顺序，未指定化学键或反应路径。",
        55,
        585,
        1090,
        48,
        14,
        "48636C",
    )
    return c


if __name__ == "__main__":
    example().save(Path(sys.argv[1]))
