# SPDX-License-Identifier: MIT
"""Illustrative pair, declared contacts and a separate material section."""

import sys
from pathlib import Path
from catalyst_states_demo import sample
from catalyst_states import draw_site_sequence, site_fill
from pptx_primitives import Canvas
from porous_shell import porous_shell, shell_layers
from spatial_geometry import Camera, draw_mesh_scene


def example():
    c = Canvas()
    ink = "123F49"
    sub = "43636C"

    def heading(key, s, x, y, w, size):
        t = c.text(key, s, x, y, w, 50, size, ink)
        t.text_frame.paragraphs[0].runs[0].font.bold = True

    heading("title", "双位点上吸附物 A 的三种候选构型", 45, 26, 1110, 27)
    c.text(
        "guide",
        "上排圆环标出参与吸附的位点，下排放大显示 A 与位点的接触关系。",
        46,
        88,
        1110,
        42,
        15,
        sub,
    )
    c.rect("rule", 53, 146, 1094, 1, "BBD4D5")
    c.rect("divider", 321, 178, 1, 384, "D6E4E6")
    c.text("pore", "孔壁剖面", 127, 174, 177, 44, 17, ink)
    shell = porous_shell(
        [
            (-1, 0.52, 1.05),
            (-0.48, 0.49, 1.0),
            (0.05, 0.45, 0.97),
            (0.47, 0.48, 0.98),
            (1, 0.65, 1.07),
        ],
        start_deg=100,
        sweep_deg=268,
        segments=52,
    )
    draw_mesh_scene(
        c,
        "Pore section",
        shell_layers(shell, outer="48979D", inner="265566", section="ADDACF"),
        Camera(origin=(177, 376), scale=108, elevation=29, azimuth=19),
        light=(-1, 2, 1),
        ambient=0.43,
        seam_width=0.32,
    )
    a = ("M", (2, 2, 0))
    b = ("X", (2, 2, 0))
    draw_site_sequence(
        c,
        "Paired site",
        sample(),
        site=a,
        states=[("single", "M–A"), ("pair", "M–A–X"), ("transfer", "X–A")],
        active_sites={"single": [a], "pair": [a, b], "transfer": [b]},
        contact_pair=(a, b),
        adsorbate="A",
        box=(339, 173, 836, 386),
        radius=79,
        zoom=1.14,
        accent=ink,
        support="9EBFC3",
        source="Illustrative sequence, synthetic lattice",
    )
    for i, (label, color) in enumerate([("M", "246775"), ("X", "BD6336")]):
        x = 84 + i * 100
        c.ellipse(label + " marker", x, 532, 19, 19, site_fill(color))
        c.text(label + " legend", label + " 位点", x + 17, 521, 94, 38, 13, sub)
    c.rect("footer rule", 53, 584, 1094, 1, "D6E4E6")
    c.text(
        "scope",
        "孔壁与晶格采用不同尺度。箭头仅表示示意顺序，连线不指定键级，实际反应路径有待验证。",
        46,
        601,
        1110,
        45,
        14,
        sub,
    )
    return c


if __name__ == "__main__":
    example().save(Path(sys.argv[1]))
