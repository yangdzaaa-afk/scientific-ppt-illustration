# SPDX-License-Identifier: MIT
"""Build three material classes, each with two concept Voronoi boundary variants."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]
from audit_pptx import audit
from grain_texture import emit_grain, prepare_grain
from grain_texture_cases import assert_oracle, cases
from pptx import Presentation
from pptx_primitives import Canvas

SOURCE_FILES = ("scripts/grain_texture.py", "tests/test_grain_texture.py",
                "examples/grain_texture_cases.py", "examples/build_grain_texture_benchmark.py",
                "references/grain-texture.md")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def build(case, out):
    canvas = Canvas(1200, 675)
    canvas.rect("Paper", 0, 0, 1200, 675, "F8FAFB")
    canvas.text("Title", case["title"], 45, 28, 1120, 55, 25, "273F4C")
    canvas.text("Variant", case["name"] + "  |  seeded concept boundary network", 50, 88, 1100, 35, 16, "617782")
    commands = []
    for shell, holes in case["region"].polygons:
        for ring in (shell, *holes):
            commands.extend((("M", *ring[0]), *(("L", *p) for p in ring[1:]), ("Z",)))
    canvas.path("Material body", commands, case["base"], "415965", 1.3)
    plan = prepare_grain(case["region"], case["spec"])
    group = emit_grain(canvas, case["name"] + " / Grain boundaries", plan)
    p0, p1 = case["arrow"]
    canvas.path(case["relation"] + " / direction", (("M", *p0), ("L", *p1)), None, "B7793D", 2)
    canvas.path(case["relation"] + " / head", (("M", p1[0], p1[1]),
                ("L", p1[0]-12, p1[1]-6), ("L", p1[0]-12, p1[1]+6), ("Z",)), "B7793D")
    if case["name"].startswith("active"):
        canvas.text("Transfer label", case["relation"], 400, 475, 350, 30, 16, "8D5D32")
    else:
        canvas.text("Transfer label", case["relation"], 245, 540, 350, 30, 16, "8D5D32")
    label_x, label_y = case["label"]
    canvas.text("Feature label", case["feature"], label_x, label_y, 340, 30, 16, "314C59")
    canvas.path("Feature leader", (("M", *case["target"]), ("L", label_x+20, label_y-10)), None, "526A77", 1.2)
    canvas.text("Scope", "Concept geometry only: spacing and seed are art controls; no measured grain-size statistics.",
                70, 608, 1090, 28, 13, "667B86")
    oracle = assert_oracle(group, plan)
    target = out / (case["name"] + ".pptx")
    canvas.save(target)
    restored = Presentation(target)
    restored_group = next(shape for shape in restored.slides[0].shapes if shape.name == group.name)
    if assert_oracle(restored_group, plan) != oracle:
        raise AssertionError("native readback oracle changed")
    report = audit(target, require_native=True)
    if report["errors"] or report["warnings"] or report["media_files"]:
        raise AssertionError(report)
    with ZipFile(target) as archive:
        if archive.testzip() is not None:
            raise AssertionError("PPTX CRC failure")
        for name in archive.namelist():
            if name.endswith((".xml", ".rels")):
                from lxml import etree
                etree.fromstring(archive.read(name))
    sidecar = dict(schema="grain-texture-concept-v1", name=case["name"],
                   region=asdict(plan.region), spec=asdict(plan.spec),
                   budget=asdict(plan.budget), sites=plan.sites,
                   source_digest=plan.source_digest,
                   boundaries=[dict(edge_index=p.edge_index, site_pair=p.site_pair,
                                    name=f"{group.name} / boundary {p.site_pair[0]:03d}-{p.site_pair[1]:03d}",
                                    provenance=asdict(p.region)) for p in plan.pieces],
                   oracle=oracle, PowerPoint_render="not run", PowerPoint_edit="not run",
                   PowerPoint_save_reopen="not run")
    scene = out / (case["name"] + ".scene.json")
    write_new(scene, sidecar)
    first = group.shapes[len(group.shapes)//2].name
    return dict(name=case["name"], pptx=target.name, pptx_sha256=sha(target),
                scene=scene.name, scene_sha256=sha(scene), mother_points=len(plan.sites),
                pair_candidates=plan.pair_candidates, bisector_checks_reserved=plan.bisector_check_reservation,
                finite_edges=len(plan.edges), emitted_boundaries=len(plan.pieces),
                texture_shapes_including_group=plan.shape_count, texture_commands=plan.path_commands,
                total_slide_objects=len(canvas.slide.shapes)+len(plan.pieces),
                clip_input_vertices_reserved=plan.clip_work_vertex_reservation,
                source_area=plan.source_area, oracle=oracle,
                audit=dict(errors=0, warnings=0, media=0),
                powerpoint_review=dict(root_group=group.name, boundary_leaf=first,
                    actions="render; move root 12/-6 px; independently recolor leaf; save a new copy; reopen",
                    checks="holes, concave edge and islands remain empty; grain junctions; width; independent edit"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    records = [build(case, args.out_dir) for case in cases()]
    manifest = dict(schema="grain-texture-benchmark-v1", cases=records,
                    source_hashes={name: sha(ROOT/name) for name in SOURCE_FILES},
                    generation_seconds=perf_counter()-started,
                    totals=dict(cases=len(records), native_boundaries=sum(r["emitted_boundaries"] for r in records),
                        texture_shapes=sum(r["texture_shapes_including_group"] for r in records),
                        texture_commands=sum(r["texture_commands"] for r in records), audit_errors=0, audit_warnings=0, media=0),
                    scope="finite concept Voronoi boundary ink; no measured microstructure or grain statistics",
                    powerpoint_render="not run", powerpoint_edit="not run", powerpoint_save_reopen="not run")
    write_new(args.out_dir / "benchmark-manifest.json", manifest)
    print(json.dumps(manifest["totals"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
