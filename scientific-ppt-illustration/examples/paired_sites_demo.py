# SPDX-License-Identifier: MIT
"""Synthetic paired site and a separate schematic view of a porous wall."""

from pathlib import Path
import sys

from catalyst_states_demo import sample
from catalyst_states import draw_site_sequence
from pptx_primitives import Canvas
from porous_shell import porous_shell
from spatial_geometry import Camera, MeshLayer, draw_mesh_scene


def example():
    c = Canvas()
    ink = "143B48"
    sub = "496976"
    c.text("title", "双位点协同的三种候选状态", 48, 36, 1110, 58, 26, ink)
    c.text(
        "description",
        "M 和 X 为示例位点，圆环标记各状态涉及的原子。三个视图使用同一晶格投影。",
        50,
        100,
        1110,
        46,
        14,
        sub,
    )
    c.rect("rule", 52, 161, 1090, 1, "CBDBDE")
    a = ("M", (2, 2, 0))
    b = ("X", (2, 2, 0))
    draw_site_sequence(
        c,
        "Paired site",
        sample(),
        site=a,
        states=[("single", "M–A"), ("pair", "M–A–X"), ("transfer", "X–A")],
        active_sites={"single": [a], "pair": [a, b], "transfer": [b]},
        box=(368, 198, 802, 342),
        radius=85,
        accent=ink,
        support="9EBFC3",
        source="Illustrative sequence, synthetic lattice",
    )
    c.text("pore", "孔壁剖面", 138, 197, 230, 46, 17, ink)
    shell = porous_shell(
        [(-1, 0.55, 1.05), (-0.3, 0.49, 1), (0.36, 0.45, 0.97), (1, 0.65, 1.07)],
        start_deg=98,
        sweep_deg=276,
    )
    draw_mesh_scene(
        c,
        "Pore section",
        [MeshLayer("wall", shell, "58A8AC")],
        Camera(origin=(185, 398), scale=102, elevation=26, azimuth=24),
        light=(-1, 2, 1),
        ambient=0.37,
        seam_width=0.3,
    )
    c.ellipse("M marker", 410, 546, 12, 12, "246775")
    c.ellipse("X marker", 604, 546, 12, 12, "BD6336")
    c.text("M legend", "M 位点", 430, 534, 130, 36, 14, sub)
    c.text("X legend", "X 位点", 624, 534, 130, 36, 14, sub)
    c.text(
        "scope",
        "孔壁剖面与晶格投影采用不同尺度。箭头仅表示示意顺序，具体构型和反应路径有待验证。",
        50,
        587,
        1100,
        48,
        14,
        sub,
    )
    return c


if __name__ == "__main__":
    example().save(Path(sys.argv[1]))
