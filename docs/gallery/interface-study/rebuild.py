# SPDX-License-Identifier: MIT
"""Reproduce a schematic interface with two views and an editable process panel."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[3] / "scientific-ppt-illustration" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from edit_native import patch_pptx
from origin_figures import build as assemble
from reference_reconstruction import build, inspect_reference
from rendered_scientific_3d import render_scientific_3d_png


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return path


def view(output, shell):
    # Dimensionless geometric model, with no assignment of an element or field magnitude.
    support = [{"xyz": [x + (y % 2)*.5 - .25, y*.866, 0],
                "radius": .495, "color": "758C9E"}
               for y in range(-2, 3) for x in range(-3, 4)]
    cluster = [{"xyz": [x, y, z], "radius": .52, "color": "D08248"}
               for x, y, z in [(-.53, -.31, .83), (.53, -.31, .83),
                               (0, .61, .83), (0, 0, 1.69)]]
    layers = [
        {"kind": "atoms", "atoms": support, "material": "ceramic"},
        {"kind": "atoms", "atoms": cluster, "material": {"metallic": .69, "roughness": .34}},
        {"kind": "atoms", "material": "polymer", "atoms": [
            {"xyz": [0, 0, 2.54], "key": "base", "radius": .3, "color": "343F4C"},
            {"xyz": [.18, 0, 3.27], "key": "tip", "radius": .34, "color": "BE5756"}]},
        {"kind": "connections", "material": "brushed",
         "connections": [{"a": "base", "b": "tip", "radius": .12, "color": "526373"}]},
    ]
    if shell:
        layers.append({"kind": "atoms", "material": "liquid", "atoms": [
            {"xyz": [0, 0, 1.72], "radius": 1.96, "color": "63B9C2", "opacity": .24}]})
    camera = {"position": [5.32, -13, 8.73], "focal_point": [-.18, 0, .94],
              "up": [0, 0, 1], "parallel_scale": 3.08}
    return render_scientific_3d_png(layers, output, width=1550, height=1020, camera=camera,
                                    lighting={"key": 1.52, "environment": 1.14})


def mechanism(folder):
    # The white frame defines coordinates only. Never copy it into the slide.
    frame = folder / "bounds.png"
    Image.new("RGB", (960, 510), "white").save(frame)
    nodes = [
        ("feed", "solution", [74, 211, 72, 72], "258E9E", "Reactant"),
        ("site", "active_site", [427.5, 194.5, 105, 105], "C77839", "Active site"),
        ("bulk", "solution", [814, 211, 72, 72], "258E9E", "Product"),
        ("electron", "electron_donor", [192.5, 387.5, 55, 55], "6B71AF", "e⁻"),
        ("proton", "proton_donor", [712.5, 387.5, 55, 55], "AC5775", "H⁺"),
    ]
    objects = [dict(id=key, kind="sphere", role=role, box_px=box, fill=color, appearance="auto")
               for key, role, box, color, _ in nodes]
    objects.extend(dict(id=key+"-name", kind="label", anchor_id=key, text=text, bold=True, size_pt=10)
                   for key, _, _, _, text in nodes)
    objects.extend(dict(id=key+"-name", kind="label", anchor_id=key, relation_field="condition",
                        size_pt=9, color="294F61") for key in ("inbound", "outbound"))
    relations = [
        dict(id="inbound", type="adsorption", source="feed", target="site", step="A", species="R",
             condition="Adsorption", stroke="197C8A", bend=-.42,
             trail={"mode": "flow", "width_px": 28, "opacity": 64}),
        dict(id="outbound", type="desorption", source="site", target="bulk", step="C", species="P",
             condition="Desorption", stroke="197C8A", bend=-.42,
             trail={"mode": "diffusion", "width_px": 32, "opacity": 65}),
        dict(id="e-in", type="electron_transfer", source="electron", target="site", species="e⁻",
             step="B", stroke="6B71AF", bend=.23),
        dict(id="p-in", type="proton_transfer", source="proton", target="site", species="H⁺",
             step="B", stroke="AC5775", bend=-.23),
    ]
    cfg = dict(source=frame.name, sha256=inspect_reference(frame)["sha256"], width_mm=178,
               visual_review=False, light_from=[-1, -1.4], objects=objects, relations=relations)
    return build(save(folder/"request.json", cfg), folder/"mechanism")


def plate(folder):
    views = {name: view(folder/(name+".png"), shell) for name, shell in (("bare", False), ("shell", True))}
    diagram = mechanism(folder)
    panels = [
        dict(id="bare", image="bare.png", label="a   Supported cluster"),
        dict(id="shell", image="shell.png", label="b   Transparent shell"),
        dict(id="transfer", native="mechanism/figure.pptx", label="c   Interfacial transfer scheme"),
    ]
    request = dict(flow="balanced", page=[178, 149], margin=4, gap=3, label_pt=8, font="Arial")
    assemble(save(folder/"assembly.json", dict(request=request, figures=[dict(panels=panels)])),
             folder/"assembled")
    evidence = dict(primary=["bare"], columns=2, panels=[
        dict(id="bare", role="structure", paired_with="shell", shared_axis="view"),
        dict(id="transfer", role="mechanism", weight=1.8),
        dict(id="shell", role="control", shared_axis="view")])
    reflow = dict(flow="publication", print_width_mm=178, region_mm=[4, 3, 170, 143],
                  gap_mm=3, label_pt=8, min_native_pt=5.5, label_height_mm=4.8, relabel=True,
                  panels=[dict(name="bare", label="bare_label"), dict(name="shell", label="shell_label"),
                          dict(name="transfer", label="transfer_label", compact_native=True, span=2)],
                  evidence_layout=evidence)
    ops = [dict(slide=1, reflow=reflow)]
    result = patch_pptx(folder/"assembled/figures.pptx", folder/"interface.pptx", ops)
    save(folder/"layout.json", ops)
    return {"lighting": {k: v["lighting"] for k, v in views.items()},
            "native_panel": diagram["delivery_boundary"], "layout": result["changes"]}


def revise(folder):
    """Move one endpoint and replace the native group in the assembled plate."""
    from zipfile import ZipFile
    from panel_refresh import inventory
    from reference_update import refresh

    source = folder/"mechanism"
    changes = {"move_px": {"site": [14, -9]}, "relations": {"inbound": {"condition": "Adsorption step"}}}
    updated = refresh(source/"figure.pptx", source/"reconstruction.json", changes, folder/"revised")
    native = folder/"revised/figure.pptx"
    base = folder/"interface.pptx"
    target = folder/"updated.pptx"
    panel, = (row for row in inventory(base, 1).values() if row["name"] == "transfer")
    replace = dict(native=str(native), source_sha256=updated["figure_sha256"],
                   expected_sha256=panel["expected_sha256"], compact_native=True)
    result = patch_pptx(base, target, [dict(slide=1, name="transfer", replace_panel=replace)])
    # No hidden regeneration of the two expensive views.
    with ZipFile(base) as old, ZipFile(target) as new:
        changed = [p for p in old.namelist() if old.read(p) != new.read(p)]
        if (set(old.namelist()) != set(new.namelist()) or new.testzip()
                or changed != ["ppt/slides/slide1.xml"]):
            raise ValueError("Expected a slide-only patch")
    return {"operations": changes, "changed_parts": changed, "replacement": result["changes"]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--revise", action="store_true", help="Refresh only the native panel in a second PPTX")
    cli.add_argument("--review", action="store_true", help="Reopen and export using Windows PowerPoint")
    args = cli.parse_args()
    dest = args.destination.resolve()
    if dest.exists() or args.destination.is_symlink():
        raise FileExistsError(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp:
        folder = Path(temp) / "result"
        folder.mkdir()
        records = plate(folder)
        if args.revise:
            records["revision"] = revise(folder)
        if args.review:
            from powerpoint_visual_review import review
            host = review(folder/"interface.pptx", folder/"preview")
            if any(host[key] != "pass" for key in ("powerpoint_reopen", "visual_export", "pdf_export", "cleanup")):
                raise RuntimeError(host.get("error", "unverified PowerPoint export"))
            records["host"] = {k: host[k] for k in ("powerpoint_version", "powerpoint_reopen",
                                                    "visual_export", "pdf_export", "cleanup")}
        save(folder/"report.json", records)
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        folder.rename(dest)


if __name__ == "__main__":
    main()
