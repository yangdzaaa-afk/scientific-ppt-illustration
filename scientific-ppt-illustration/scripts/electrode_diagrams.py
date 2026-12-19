# SPDX-License-Identifier: MIT
"""Three-electrode cutaway and formal oxygen reduction routes, in native shapes."""

from math import isfinite

from native_diagrams import INK, MUTED, group, leader, stroke, text, wash
from pptx_primitives import el, gradient


def section(c, spec):
    """Schematic front section. Heights follow the adjustable solution level."""
    surface = spec.get("level", 280)
    depth = spec.get("immersion", 66)
    if (
        not all(type(v) in (int, float) and isfinite(v) for v in (surface, depth))
        or not 234 <= surface <= 324
        or not 36 <= depth <= 103
    ):
        raise ValueError(
            "Use a liquid surface from 234 to 324 and disk depth from 36 to 103 drawing units"
        )
    disk = surface + depth
    glass, edge = "BFD8E4", "547380"
    primary = spec.get("accent", "126E78")
    water = spec.get("liquid", "C7E5EB")
    shadow = gradient(
        [
            (0, "AABAC0", 100),
            (23, "EDF3F3", 100),
            (80, "839AA3", 100),
            (100, "687F88", 100),
        ],
        0,
    )
    with group(c, "Glass cell", role="cutaway", source=spec["source"]):
        wall = [
            ("M", 71, 169),
            ("L", 71, 500),
            ("Q", 71, 555, 126, 555),
            ("L", 714, 555),
            ("Q", 769, 555, 769, 500),
            ("L", 769, 169),
        ]
        c.path("Outer wall", wall, None, edge, 3)
        c.path(
            "Inner wall",
            [
                ("M", 81, 169),
                ("L", 81, 496),
                ("Q", 81, 544, 129, 544),
                ("L", 711, 544),
                ("Q", 759, 544, 759, 496),
                ("L", 759, 169),
            ],
            None,
            glass,
            5,
        )
        c.path(
            "Electrolyte",
            [
                ("M", 82, surface - 6),
                ("Q", 88, surface, 107, surface),
                ("L", 736, surface),
                ("Q", 754, surface, 758, surface - 6),
                ("L", 758, 496),
                ("Q", 758, 543, 711, 543),
                ("L", 129, 543),
                ("Q", 82, 543, 82, 496),
                ("Z",),
            ],
            wash(water, 90, 0.68, 0.01),
        )
        stroke(c, "Liquid level", [(85, surface), (757, surface)], "75B3BF", 2)
        for x in (71, 769):
            c.rect(f"Glass lip {x}", x - 13, 162, 26, 10, glass, edge, True)
    with group(c, "Reference electrode", role="reference"):
        c.cylinder("Probe", 182, 110, 60, 280, 12, shadow, "B6CBD1", edge)
        c.cylinder("Sleeve", 174, 115, 76, 67, 11, wash("415967"), "738791", INK)
        c.cylinder("Contact", 193, 84, 38, 30, 8, shadow, "C3D2D6", edge)
        c.cylinder("Junction", 194, 389, 36, 20, 6, wash("DADBDD"), None, edge)
        text(c, "Reference name", spec["reference"], 212, 42, 266, 27, INK, True)
    with group(c, "Isolated counter", role="counter electrode"):
        c.rect(
            "Glass tube",
            614,
            159,
            100,
            255,
            gradient([(0, glass, 78), (31, "FFFFFF", 42), (100, "D8E8EB", 91)], 0),
            edge,
        )
        c.rect("Inner electrolyte", 618, surface, 92, 406 - surface, (water, 58))
        stroke(
            c,
            "Counter",
            [
                (664, 83),
                (664, 250),
                (666, 280),
                (640, 298),
                (688, 314),
                (640, 330),
                (688, 346),
                (640, 362),
                (665, 378),
            ],
            "344D5E",
            6,
            radius=9,
        )
        c.rect("Frit", 614, 407, 100, 16, "CAD3CD", edge)
        for j in range(10):
            c.ellipse(f"Frit pore {j + 1}", 620 + 9 * j, 412 + (j % 2) * 4, 4, 4, edge)
        text(c, "Counter name", spec["counter"], 664, 42, 282, 27, INK, True)
        text(c, "Separator", spec.get("separator", "Frit"), 708, 486, 118, 24)
        leader(c, "Separator guide", [(703, 465), (703, 440), (688, 416)])
    with group(c, "Rotating disk", role="working electrode", depth=depth):
        c.cylinder("Shaft", 393, 81, 54, 116, 12, shadow, "D1DFE0", edge)
        c.cylinder(
            "Insulator",
            354,
            183,
            132,
            disk - 183,
            20,
            wash("374C57", 0, 0.42, 0.35),
            "718792",
            INK,
        )
        c.cylinder("Metal core", 399, 190, 42, disk - 184, 7, shadow, "A6B7B8", edge)
        c.ellipse("Disk contact", 380, disk - 1, 80, 16, primary, INK, 1.5)
        rotor = c.path(
            "Rotation",
            [("M", 377, 110), ("C", 278, 145, 536, 161, 482, 116)],
            None,
            primary,
            5,
        )
        rotor._element.spPr.ln.append(
            el("tailEnd", type="triangle", w="med", len="med")
        )
        text(c, "Disk name", spec["working"], 420, 42, 223, 27, primary, True)
        text(c, "Disk specification", spec["disk"], 418, 456, 334, 26, INK, True)
        leader(c, "Disk guide", [(419, 431), (419, disk + 8)])
    text(c, "Electrolyte name", spec["electrolyte"], 420, 512, 410, 25, primary, True)
    text(c, "Cell conditions", spec["conditions"], 420, 593, 808, 25, MUTED)


def routes(c, spec):
    """Explicit acid half-reactions, with no assignment of measured selectivity."""
    from chemdraw_ole import SchemeScale, add_chemdraw
    from reaction_plate import electrode

    four, two = spec.get("colors", ["146E78", "9B4C27"])
    electrode(c, 68, 389, 4, 42, "6A828D")
    scale = SchemeScale(39, 27, 2.5)
    for n, yy, color, suffix in ((4, 157, four, "water"), (2, 409, two, "peroxide")):
        with group(
            c, suffix.capitalize() + " branch", role="formal half-reaction", electrons=n
        ):
            path = c.path(
                suffix + " arrow",
                [
                    ("M", 229, 278 + (yy - 278) * 0.13),
                    ("C", 312, 278 + (yy - 278) * 0.25, 291, yy, 361, yy),
                    ("L", 570, yy),
                ],
                None,
                color,
                4.7,
            )
            path._element.spPr.ln.append(el("tailEnd", type="triangle"))
            text(
                c,
                suffix + " equivalents",
                f"{n}H^{{+}} + {n}e^{{−}}",
                441,
                yy - 55,
                273,
                28,
                color,
                True,
            )
            text(
                c,
                suffix + " route",
                spec.get(suffix, suffix.capitalize()),
                682,
                yy + 75,
                270,
                26,
                INK,
                True,
            )
    text(c, "Water formula", "2H_{2}O", 682, 151, 229, 32, INK, True)
    text(c, "Interface", spec.get("surface", "Pt disk"), 133, 493, 224, 26, INK, True)
    text(c, "Reactant", "Oxygen", 133, 185, 228, 26, INK, True)
    stroke(c, "Boundary", [(34, 540), (806, 540)], "B9CBD1", 1.7)
    text(c, "Scope", spec["scope"], 420, 585, 816, 25, MUTED)
    for name, smiles, box in (
        ("Dioxygen", "O=O", (48, 227, 166, 89)),
        ("Hydrogen peroxide", "OO", (572, 358, 225, 88)),
    ):
        add_chemdraw(c.slide, name, smiles, [v * 0.8 for v in box], scheme=scale)


def draw(c, spec, width, height):
    if (width, height) != (840, 620) or not spec.get("source"):
        raise ValueError("Use an 840 × 620 section canvas and cite the supplied method")
    {"rde_section": section, "orr_routes": routes}[spec["diagram"]](c, spec)
