# SPDX-License-Identifier: MIT
"""Render a validated StructureData record with the optional PyVista backend."""
import argparse
import json
from dataclasses import replace
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from pptx_primitives import Canvas
from rendered_structure import RenderOptions, add_rendered_structure, render_structure_png, style_color
from bond_layout import automatic_view, bond_order_counts
from structure_data import StructureData
from structure_styles import atom_color
from ball_stick_scene import BallStickCamera


def native_plan(structure, style="vesta", *, x=60, y=94, width=1080, height=540):
    """Fit editable native cylinders in a panel using the raster camera convention."""
    from cylinder_bonds import CylinderBondOptions, prepare_cylinder_bonds
    from structure_styles import atom_displays, bond_display_radius
    displays = tuple(replace(d, color=atom_color(atom.element, style),
                             radius=d.radius * 1.35)
                     for atom, d in zip(structure.atoms, atom_displays(structure, style)))
    angles = automatic_view(structure)
    unit = BallStickCamera(*angles, scale=1., screen_y_sign=-1)
    points = [(unit.project(atom.position), d.radius) for atom, d in zip(structure.atoms, displays)]
    bounds = [(min(p[i]-r for p, r in points), max(p[i]+r for p, r in points)) for i in (0, 1)]
    scale = min(size / (hi-lo) for size, (lo, hi) in zip((width, height), bounds))
    origin = tuple(c - scale * (lo+hi)/2 for c, (lo, hi) in zip((x+width/2, y+height/2), bounds))
    camera = replace(unit, scale=scale, origin=origin)
    plan = prepare_cylinder_bonds(structure, camera, displays,
        options=CylinderBondOptions(radius=bond_display_radius(style), multiple_spacing=1.6, color=style_color(style),
                                    light=tuple(z-.55*x-.65*y for x,y,z in zip(*camera.basis))))
    if any(not rod.commands for rod in plan.cylinders):
        raise ValueError("native view fully hides a bond strand; change camera")
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("structure", type=Path, help="StructureData JSON record")
    parser.add_argument("--out", type=Path, help="output PNG")
    parser.add_argument("--mode", default="rendered", choices=("native", "rendered", "hybrid"))
    parser.add_argument("--style", default="vesta", choices=("vesta", "jmol", "cpk", "chem3d", "licorice", "spacefill", "soft_light"))
    parser.add_argument("--model", default="ball-stick", choices=("ball-stick", "licorice", "spacefill"))
    parser.add_argument("--chemistry", choices=("organic", "coordination", "periodic"),
                        help="Apply the existing chemistry gate before either backend")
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
    if args.chemistry:
        from structure_chemistry import assert_valid_structure
        report = assert_valid_structure(structure, mode=args.chemistry)
        for warning in report.warnings:
            print(warning, file=sys.stderr)
    if args.mode == "native":
        if args.model != "ball-stick":
            parser.error("native cylinder output only supports ball-stick")
        if not args.pptx:
            parser.error("--mode native requires --pptx")
        from cylinder_bonds import emit_cylinder_bonds
        canvas = Canvas(1200, 675, portable=True)
        canvas.rect("Background", 0, 0, 1200, 675, args.background)
        plan = native_plan(structure, args.style)
        angles = (plan.camera.azimuth, plan.camera.elevation)
        emit_cylinder_bonds(canvas, "Native 3D structure", plan)
        canvas.text("Editable label", args.label, 60, 35, 720, 40, 22, "243A49")
        canvas.save(args.pptx)
        print(json.dumps({"mode": "native", "backend": "PowerPoint native geometry", "pptx": str(args.pptx.resolve()),
                          "atoms": len(structure.atoms), "bonds": len(structure.bonds),
                          "bond_order_counts": bond_order_counts(structure),
                          "rendered_bond_primitives": len(plan.cylinders), "camera_angles": angles,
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
        fit = min(1100 / options.width, 590 / options.height)
        w, h = options.width * fit, options.height * fit
        add_rendered_structure(canvas, args.out, x=(1200-w)/2, y=375-h/2, width=w, height=h,
                               name="Rendered 3D molecular structure")
        canvas.text("Editable label", args.label, 60, 35, 720, 40, 22, "243A49")
        canvas.save(args.pptx)
        result["pptx"] = str(args.pptx.resolve())
        result["pptx_editing"] = "The rendered molecular surface is one image object; label and surrounding PPT objects remain editable."
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
