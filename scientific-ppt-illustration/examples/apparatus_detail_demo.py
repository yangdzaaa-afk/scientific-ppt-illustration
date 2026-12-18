# SPDX-License-Identifier: MIT
"""Synthetic illustration of native material details and reference links."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from apparatus_detail import evidence_arrow, liquid_glass, quartz_furnace, titanium_mesh
from pptx_primitives import Canvas


def example():
    c = Canvas()
    ink = "233F4A"

    def title(key, text, x, y, w, size):
        t = c.text(key, text, x, y, w, 52, size, ink)
        t.text_frame.paragraphs[0].runs[0].font.bold = True

    title("title", "材料与装置的局部结构", 40, 23, 970, 27)
    c.rect("top rule", 48, 95, 1104, 1, "A9C3C8")
    titanium_mesh(c, "钛网", 63, 173, columns=16, rows=12, pitch=12, gauge=3.8)
    liquid_glass(c, "烧杯", 396, 145, 157, 195, level=0.59)
    quartz_furnace(c, "管式炉", 661, 157, 458, 189)
    for i, (x, s) in enumerate(
        (
            (63, "a   钛丝交错编织"),
            (375, "b   玻璃壁与液面"),
            (670, "c   石英管、加热元件与样品舟"),
        )
    ):
        title("label " + str(i), s, x, 375, 454 if i == 2 else 280, 16)
    c.rect("lower rule", 48, 444, 1104, 1, "A9C3C8")
    title("route", "反应路径的证据标记", 40, 461, 340, 18)
    c.text(
        "scope",
        "下图仅演示证据索引，路径与来源编号均为虚构。",
        421,
        466,
        710,
        40,
        14,
        "536A73",
    )
    for i, (x, text) in enumerate(((57, "A"), (391, "B"), (724, "C"), (1094, "D"))):
        title("state " + str(i), text, x, 568, 60, 21)
    for i, (left, right, kind, label, ref, color) in enumerate(
        [
            (114, 361, "experiment", "实验记录 E1", "E1", "126967"),
            (448, 695, "calculation", "计算构型 C1", "C1", "AC5629"),
            (781, 1065, "proposed", "待验证路径", None, "677883"),
        ]
    ):
        evidence_arrow(
            c,
            "path " + str(i),
            [(left, 590), (right, 590)],
            kind=kind,
            reference=ref,
            secondary=i == 2,
        )
        c.text("evidence " + str(i), label, left + 59, 542, 205, 38, 14, color)
    return c


if __name__ == "__main__":
    example().save(Path(sys.argv[1]))
