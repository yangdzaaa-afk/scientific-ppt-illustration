# SPDX-License-Identifier: MIT
"""Compose a mixed article figure from the maintained public gallery inputs.

The inputs include a COD rutile crystal, a periodic native slide, an explicit
adsorption render, a native molecular composition and a Cube-derived scalar
field. Their scientific provenance and editability boundaries stay visible in
the generated request file.
"""

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


def request():
    gallery = ROOT / "docs" / "gallery" / "3d-structures"
    native_molecule = gallery / "benzaldehyde-native.pptx"
    panels = [
        {"id": "a", "image": str(gallery / "tio2-rutile-cod9004141-vtk.png"), "box_mm": [6, 6, 55, 55], "label": "a"},
        {"id": "b", "native": str(native_molecule), "slide": 1, "box_mm": [65, 6, 55, 55], "label": "b"},
        {"id": "c", "image": str(gallery / "adsorption-typed-vtk.png"), "box_mm": [124, 6, 53, 55], "label": "c"},
        {"id": "d", "image": str(gallery / "coordination-polyhedron-vtk.png"), "box_mm": [6, 67, 84, 57], "label": "d"},
        {"id": "e", "image": str(gallery / "mixed-structure-scalar-field.png"), "box_mm": [96, 67, 81, 57], "label": "e"},
    ]
    return {
        "purpose": "paper",
        "publication_style": "nature",
        "publication_column": "double",
        "request": {"page": [183, 130], "labels": True},
        "metadata": {
            "scientific_scope": "Mixed public gallery inputs for backend and layout integration review",
            "provenance": "See docs/gallery/3d-structures/manifest.json and source gallery records",
            "editable_boundary": "Native panels retain PPT objects. Rendered panels are single PNG objects.",
        },
        "figures": [{"panels": panels}],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    config = out / "request.json"
    config.write_text(json.dumps(request(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.path.insert(0, str(ROOT / "scripts"))
    from origin_figures import build

    build(config, out / "figure")
    print(json.dumps({"request": str(config), "output": str(out / "figure/figures.pptx")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
