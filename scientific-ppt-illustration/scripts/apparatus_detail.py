# SPDX-License-Identifier: MIT
"""Original native vector details for apparatus and evidence-linked reaction schemes."""

import itertools

from edit_native import set_semantic_metadata
from pptx_primitives import MATERIALS, A, el, finite_numbers, gradient
from scientific_components import Component, polygon, polyline


def titanium_mesh(
    c, name, x, y, *, columns=15, rows=11, pitch=12, gauge=3.2, skew=0.25
):
    """Dark matte plain weave. Batch all like paths to limit editing overhead."""
    finite_numbers((x, y, pitch, gauge, skew), "weave")
    if (
        not all(type(v) is int and 2 <= v <= 60 for v in (columns, rows))
        or columns * rows > 1200
    ):
        raise ValueError(
            "mesh requires 2–60 strands per axis and at most 1200 crossings"
        )
    if not 0 < gauge < pitch * 0.46 or not -0.6 <= skew <= 0.6:
        raise ValueError("invalid gauge, pitch or skew")
    w, h = columns * pitch, rows * pitch

    def point(u, v):
        return x + u + skew * (h - v), y + v + 0.13 * u

    parts = []
    for vertical in (True, False):
        strands = []
        for i in range(columns if vertical else rows):
            a = (i + 0.5) * pitch
            strands.extend(
                [("M", *point(a, 0)), ("L", *point(a, h))]
                if vertical
                else [("M", *point(0, a)), ("L", *point(w, a))]
            )
        for label, color, width in (
            ("edge", "20272E", 1),
            ("body", "49535B", 0.78),
            ("sheen", "778089", 0.28),
        ):
            parts.append(
                c.path(
                    f"{name} / {'warp' if vertical else 'weft'} {label}",
                    strands,
                    None,
                    color,
                    width * gauge,
                )
            )
    # Weft is above warp until these alternate bridges are laid over it.
    bridges = []
    for i in range(columns):
        for j in range(i % 2, rows, 2):
            u, v = (i + 0.5) * pitch, (j + 0.5) * pitch
            d = pitch * 0.32
            bridges.extend([("M", *point(u, v - d)), ("L", *point(u, v + d))])
    for label, color, width in (
        ("occlusion", "20272E", 1.08),
        ("crest", "545F69", 0.8),
        ("reflection", "879098", 0.27),
    ):
        parts.append(c.path(f"{name} / {label}", bridges, None, color, gauge * width))
    group = c.group(name, parts)
    set_semantic_metadata(
        group,
        {
            "role": "plain weave",
            "columns": columns,
            "rows": rows,
            "pitch": pitch,
            "gauge": gauge,
        },
    )
    return Component(group, {"center": point(w / 2, h / 2), "corner": point(0, 0)})


def liquid_glass(c, name, x, y, w, h, *, level=0.56, tint="378E9D"):
    """Cylindrical glass. Level is geometric height, without volume calibration."""
    finite_numbers((x, y, w, h, level), "glass")
    if w < 50 or h < w * 0.8 or not 0.12 <= level <= 0.86:
        raise ValueError("invalid vessel or fill")
    r = w * 0.088
    surface = y + h * (1 - level)
    body = c.cylinder(
        name + " / rear wall",
        x,
        y,
        w,
        h,
        2 * r,
        MATERIALS["glass"],
        ("DFEEF1", 30),
        "8BAAB1",
    )
    body += c.cylinder(
        name + " / liquid",
        x + 4,
        surface,
        w - 8,
        h * level - 4,
        1.85 * r,
        gradient([(0, tint, 82), (26, tint, 51), (65, tint, 62), (100, tint, 88)]),
        gradient([(0, tint, 82), (63, "CCF3F4", 80), (100, tint, 77)], 80),
        tint,
    )
    body += c.cylinder(
        name + " / front wall",
        x,
        y,
        w,
        h,
        2 * r,
        MATERIALS["glass"],
        None,
        ("658592", 60),
    )
    for label, line, offset, color in (
        ("rim", y, 0, "4D737F"),
        ("meniscus", surface, 4, tint),
        ("base", y + h, 0, "668693"),
    ):
        l = x + offset
        right = x + w - offset
        body.append(
            c.path(
                name + " / " + label,
                [
                    ("M", l, line),
                    ("C", l, line + r * 1.32, right, line + r * 1.32, right, line),
                ],
                None,
                color,
                1.4,
            )
        )
    for i, (offset, opacity, width) in enumerate(
        ((0.11, 83, 0.038), (0.17, 64, 0.012), (0.89, 60, 0.02))
    ):
        body.append(
            c.rect(
                f"{name} / gloss {i}",
                x + offset * w,
                y + r * 1.5,
                w * width,
                h - 2.1 * r,
                ("FFFFFF", opacity),
                rounded=True,
            )
        )
    return Component(
        c.group(name, body), {"surface": (x + w / 2, surface), "mouth": (x + w / 2, y)}
    )


def quartz_furnace(c, name, x, y, w, h):
    """Longitudinal cutaway with transparent tube, ceramic insulation and heater."""
    finite_numbers((x, y, w, h), "furnace")
    if w < 240 or h < 80 or not 2 <= w / h <= 4:
        raise ValueError("invalid furnace aspect")
    parts = []

    def rect(label, u, v, a, b, fill, rounded=False):
        parts.append(
            c.rect(
                name + " / " + label,
                x + u * w,
                y + v * h,
                a * w,
                b * h,
                fill,
                rounded=rounded,
            )
        )

    def band(*colors):
        return gradient(
            [
                (100 * i / (len(colors) - 1), color, 100)
                for i, color in enumerate(colors)
            ],
            90,
        )

    def ring(label, u, a, b, fill, stroke):
        parts.append(
            c.ellipse(
                name + " / " + label,
                x + (u - a / 2) * w,
                y + (0.5 - b / 2) * h,
                a * w,
                b * h,
                fill,
                stroke,
                0.9,
            )
        )

    for i, u in enumerate((0.25, 0.68)):
        rect(f"support {i}", u, 0.86, 0.07, 0.14, "364952", True)
    rect(
        "housing",
        0.16,
        0.04,
        0.68,
        0.92,
        band("6C838B", "CAD5D7", "84979D", "394F59"),
        True,
    )
    rect("ceramic cut", 0.16, 0.145, 0.68, 0.71, band("DDCFB5", "FFFBEB", "BDA786"))
    rect(
        "cavity", 0.16, 0.278, 0.68, 0.444, band("784029", "C86D39", "ECAE65", "723A28")
    )
    for side, v in enumerate((0.249, 0.677)):
        heater = []
        for i in range(17):
            a = x + (0.205 + i * 0.035) * w
            b = y + v * h
            heater.extend(
                polygon(
                    (
                        (a, b),
                        (a + 0.017 * w, b),
                        (a + 0.022 * w, b + 0.074 * h),
                        (a + 0.005 * w, b + 0.074 * h),
                    )
                )
            )
        parts.append(
            c.path(
                f"{name} / heater section {side}",
                heater,
                band("AE5228", "FFCB76", "D86A36"),
                "924729",
                0.6,
            )
        )
    for i, u in enumerate((0.16, 0.84)):
        rect(f"collar {i}", u - 0.022, 0.145, 0.044, 0.71, MATERIALS["ptfe"])
        rect(f"seal {i}", u - 0.022, 0.32, 0.044, 0.36, "506169")
    tube = gradient(
        [
            (0, "67919D", 84),
            (11, "FFFFFF", 81),
            (45, "CDE9EA", 16),
            (76, "CEE9EE", 38),
            (100, "638893", 90),
        ],
        90,
    )
    rect("tube rear", 0, 0.351, 1, 0.298, tube)
    ring("distal rim", 1, 0.032, 0.298, ("D4EDF1", 40), "7899A4")
    rect("specimen", 0.437, 0.523, 0.126, 0.046, MATERIALS["carbon"], True)
    parts.append(
        c.path(
            name + " / boat",
            polygon(
                [
                    (x + u * w, y + v * h)
                    for u, v in (
                        (0.394, 0.554),
                        (0.606, 0.554),
                        (0.58, 0.613),
                        (0.42, 0.613),
                    )
                ]
            ),
            "FAF4E7",
            "917E66",
            0.7,
        )
    )
    rect("quartz front", 0, 0.351, 1, 0.298, tube)
    rect("axial highlight", 0.014, 0.396, 0.967, 0.012, ("FFFFFF", 81))
    ring("near lip", 0, 0.032, 0.298, ("E3F3F5", 50), "527787")
    ring("bore", 0, 0.022, 0.252, ("ACCAD2", 32), "91AEB3")
    return Component(
        c.group(name, parts),
        {
            "inlet": (x, y + h * 0.5),
            "outlet": (x + w, y + h * 0.5),
            "boat": (x + w * 0.5, y + h * 0.55),
        },
    )


def evidence_arrow(c, name, points, *, kind, reference=None, secondary=False):
    """Style the pathway by support and attach a retrievable source locator."""
    styles = {
        "experiment": ("126967", None),
        "calculation": ("AC5629", "dash"),
        "proposed": ("677883", "sysDot"),
    }
    if kind not in styles or (
        kind != "proposed" and not (isinstance(reference, str) and reference.strip())
    ):
        raise ValueError("experimental and computational claims require a reference")
    points = tuple(points)
    if len(points) < 2 or any(a == b for a, b in itertools.pairwise(points)):
        raise ValueError("path requires distinct consecutive points")
    color, dash = styles[kind]
    shape = polyline(c, name, points, color, 1.9 if secondary else 3.3, arrow=True)
    if dash:
        shape._element.spPr.find("{" + A + "}ln").insert(1, el("prstDash", val=dash))
    set_semantic_metadata(
        shape,
        {
            "role": "reaction path",
            "kind": kind,
            "reference": reference,
            "secondary": secondary,
        },
    )
    shape._element.xpath(".//p:cNvPr")[0].set(
        "descr", kind + " · " + (reference or "unverified")
    )
    return shape
