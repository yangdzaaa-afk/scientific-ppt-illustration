# SPDX-License-Identifier: MIT
"""Three illustrative configurations on the same model surface."""

import sys
from math import sqrt
from pathlib import Path

from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from adsorption_scene import Atom, draw_adsorption, sphere, transition
from pptx_primitives import Canvas, radial_gradient

INK = "16384B"
BLUE = "058F99"
GOLD = "E3902A"
CARBON = "485966"
OXYGEN = "D84F47"


def model(offset):
    # An illustrative close-packed layer with two exposed neighboring sites.
    atoms = []
    for layer in (0, 1):
        for j in range(-2, 2):
            for i in range(-3, 3):
                a = i + 0.5 + (j % 2) * 0.5 - layer * 0.5
                z = sqrt(3) / 2 * j + layer * sqrt(3) / 6
                if layer == 0 and j == 0 and i in (-1, 0):
                    n = "A" if i == -1 else "B"
                    atoms.append(
                        Atom(n, (a, 0.23, z), 0.505, BLUE if i == -1 else GOLD, "site")
                    )
                else:
                    atoms.append(
                        Atom(
                            f"support-{layer}-{j}-{i}",
                            (a, -sqrt(2 / 3) * layer, z),
                            0.495,
                            "A0B2BF" if not layer else "8398AC",
                            "support",
                        )
                    )
    atoms.extend(
        [
            Atom("C", (offset, 1.69, 0), 0.364, CARBON, "adsorbate"),
            Atom("O", (offset, 2.79, 0), 0.426, OXYGEN, "adsorbate"),
        ]
    )
    links = [("C", "O", "bond")]
    if offset <= 0:
        links.append(("A", "C", "contact"))
    if offset >= 0:
        links.append(("B", "C", "contact"))
    return atoms, links


def example():
    c = Canvas()

    def label(name, s, x, y, w, h, size, color=INK, bold=False, center=True):
        shape = c.text(name, s, x, y, w, h, size, color)
        tf = shape.text_frame
        tf.margin_left = tf.margin_top = tf.margin_right = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.word_wrap = False
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER if center else PP_ALIGN.LEFT
        tf.paragraphs[0].runs[0].font.bold = bold
        return shape

    label(
        "title",
        "CO migration between adjacent sites",
        45,
        25,
        1060,
        57,
        29,
        bold=True,
        center=False,
    )
    label(
        "subtitle",
        "Proposed pathway on a model catalyst surface",
        46,
        86,
        1060,
        36,
        16,
        "587081",
        center=False,
    )
    views = []
    for n, (cx, offset, caption) in enumerate(
        zip((211, 596, 981), (-0.5, 0, 0.5), ("Atop A", "Bridge A–B", "Atop B")), 1
    ):
        shade = radial_gradient(
            [
                (0, "183749", 20),
                (32, "19384B", 4),
                (54, "183749", 0),
                (100, "183749", 0),
            ],
            (0.5, 0.5),
        )
        c.ellipse(f"Ambient shadow {n}", cx - 159, 386, 330, 104, shade)
        atoms, links = model(offset)
        views.append(
            draw_adsorption(
                c,
                f"State {n}",
                atoms,
                links,
                origin=(cx, 348),
                scale=51,
                source="Illustrative geometry",
                azimuth=12,
                elevation=29,
            )
        )
        label(f"Caption {n}", caption, cx - 155, 492, 310, 46, 19, bold=True)
    for i, left in enumerate((330, 715)):
        transition(c, f"Proposed step {i + 1}", left, left + 142, 222, views)
    c.rect("Guide line", 46, 562, 1108, 1, "DBE6EB")
    for x, name, color in (
        (60, "Site A", BLUE),
        (211, "Site B", GOLD),
        (362, "C", CARBON),
        (448, "O", OXYGEN),
    ):
        c.ellipse(f"Key {name}", x, 602, 24, 24, sphere(color))
        label(f"Key label {name}", name, x + 34, 594, 84, 40, 15, center=False)
    label(
        "scope",
        "Dashed contacts are schematic. Distances are not to scale.",
        548,
        593,
        650,
        43,
        14,
        "536F80",
        center=False,
    )
    return c


if __name__ == "__main__":
    example().save(Path(sys.argv[1]))
