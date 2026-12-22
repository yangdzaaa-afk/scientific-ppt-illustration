# SPDX-License-Identifier: MIT
"""Create the public VESTA and native Word example from illustrative coordinates."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scientific-ppt-illustration/scripts"))
from manuscript_objects import apply
from vesta_si import build


def reproduce(vesta, output):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        panels = []
        for index, (x, y, label) in enumerate(
            [(0.40, 0.48, "CO* / A"), (0.50, 0.55, "CO* / B"), (0.60, 0.48, "CO* / C")]
        ):
            name = f"view-{index + 1}.vasp"
            (root / name).write_text(
                "Illustrative Cu slab\n1\n9 0 0\n0 9 0\n0 0 16\nCu C O\n9 1 1\nDirect\n"
                + "".join(
                    f"{a} {b} 0.25\n"
                    for a in (0.22, 0.50, 0.78)
                    for b in (0.22, 0.50, 0.78)
                )
                + f"{x} {y} 0.37\n{x} {y} 0.44\n",
                encoding="ascii",
            )
            panels.append({"file": name, "label": label})
        job = root / "job.json"
        job.write_text(
            json.dumps(
                {
                    "vesta": str(vesta.resolve(strict=True)),
                    "source": ".",
                    "width_angstrom": 16,
                    "rotate_zx": [-15, -55],
                    "scale": 4,
                    "hide_axes": False,
                    "pages": [
                        {
                            "figure": "S1",
                            "caption": "Illustrative CO positions on a Cu model.",
                            "panels": panels,
                        }
                    ],
                }
            ),
            encoding="utf8",
        )
        build(job, output, renderer="direct", width_px=1800)
        document = Document(output / "SI.docx")
        document.add_heading("Notation", level=2)
        document.add_paragraph("Current density and accumulated charge")
        document.add_paragraph("[[equation]]")
        draft = root / "draft.docx"
        document.save(draft)
        apply(
            draft,
            {
                "equations": [
                    {
                        "anchor": "[[equation]]",
                        "id": "current",
                        "display": "center",
                        "expression": {
                            "aligned": [
                                ["j = ", {"frac": ["I", "A"]}],
                                ["Q = ", {"nary": ["∫", "0", "t", "I(t') dt'"]}],
                            ]
                        },
                    }
                ]
            },
            output / "SI-with-equations.docx",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vesta", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    reproduce(args.vesta, args.output.resolve())
