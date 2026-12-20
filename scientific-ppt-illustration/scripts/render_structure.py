# SPDX-License-Identifier: MIT
"""Render a validated StructureData record with the optional PyVista backend."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from pptx_primitives import Canvas
from rendered_structure import RenderOptions, add_rendered_structure, render_structure_png
from structure_data import StructureData
from ball_stick_scene import BallStickCamera


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("structure", type=Path, help="StructureData JSON record")
    parser.add_argument("--out", type=Path, help="output PNG")
    parser.add_argument("--mode", default="rendered", choices=("native", "rendered", "hybrid"))
    parser.add_argument("--style", default="vesta", choices=("vesta", "jmol", "cpk", "chem3d", "soft_light"))
    parser.add_argument("--model", default="ball-stick", choices=("ball-stick", "licorice", "spacefill"))
    parser.add_argument("--width", default=1800, type=int)
    parser.add_argument("--height", default=1400, type=int)
    parser.add_argument("--background", default="FFFFFF")
    parser.add_argument("--transparent", action="store_true", help="use transparent background instead of the default white background")
    parser.add_argument("--pptx", type=Path, help="optional hybrid PPTX with rendered structure and editable native labels")
    parser.add_argument("--label", default="3D molecular structure")
    args = parser.parse_args(argv)
    if args.mode != "native" and args.out is None:
        parser.error("--mode rendered or hybrid requires --out PNG")
    structure = StructureData.from_record(json.loads(args.structure.read_text(encoding="utf-8")))
    if args.mode == "native":
        if not args.pptx:
            parser.error("--mode native requires --pptx")
        from cylinder_bonds import CylinderBondOptions, emit_cylinder_bonds, prepare_cylinder_bonds
        from structure_styles import atom_displays
        points = [atom.position for atom in structure.atoms]
        span = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))
        camera = BallStickCamera(azimuth=30, elevation=18, origin=(600, 337), scale=420 / max(span, .1))
        displays = atom_displays(structure, args.style)
        canvas = Canvas(1200, 675, portable=True)
        canvas.rect("Background", 0, 0, 1200, 675, args.background)
        plan = prepare_cylinder_bonds(structure, camera, displays,
            options=CylinderBondOptions(color="666666", light=(-.55, -.65, 1.)))
        emit_cylinder_bonds(canvas, "Native 3D structure", plan)
        canvas.text("Editable label", args.label, 60, 35, 720, 40, 22, "243A49")
        canvas.save(args.pptx)
        print(json.dumps({"mode": "native", "backend": "PowerPoint native geometry", "pptx": str(args.pptx.resolve()),
                          "atoms": len(structure.atoms), "bonds": len(structure.bonds),
                          "editable": "atoms, cylindrical bonds and label are separate PPT objects"}, ensure_ascii=False, indent=2))
        return 0
    options = RenderOptions(width=args.width, height=args.height, background=args.background,
                            transparent=args.transparent, style=args.style, model=args.model)
    result = render_structure_png(structure, args.out, options=options)
    if args.pptx or args.mode == "hybrid":
        if not args.pptx:
            parser.error("--mode hybrid requires --pptx")
        canvas = Canvas(1200, 675, portable=True)
        canvas.rect("Background", 0, 0, 1200, 675, args.background)
        add_rendered_structure(canvas, args.out, x=180, y=36, width=840, height=600,
                               name="Rendered 3D molecular structure")
        canvas.text("Editable label", args.label, 60, 35, 720, 40, 22, "243A49")
        canvas.save(args.pptx)
        result["pptx"] = str(args.pptx.resolve())
        result["pptx_editing"] = "The rendered molecular surface is one image object; label and surrounding PPT objects remain editable."
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
