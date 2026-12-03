# SPDX-License-Identifier: MIT
"""Build three complete native-vector material texture diagrams."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]

from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import Canvas
from procedural_texture import prepare_texture, emit_texture
from procedural_texture_cases import cases, assert_native_oracle


SOURCE_FILES = (
    "scripts/procedural_texture.py",
    "tests/test_procedural_texture.py",
    "examples/procedural_texture_cases.py",
    "examples/build_procedural_texture_benchmark.py",
    "references/procedural-textures.md",
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def domain_commands(region):
    commands = []
    for shell, holes in region.polygons:
        for ring in (shell, *holes):
            commands.extend((("M", *ring[0]), *(('L', *point) for point in ring[1:]), ("Z",)))
    return tuple(commands)


def build(case, out):
    canvas = Canvas(1200, 675)
    canvas.rect("Paper", 0, 0, 1200, 675, "F8FAFB")
    canvas.text("Title", case["title"], 52, 32, 1090, 50, 27, "263D49")
    canvas.text("Material class", case["name"].replace("-", " ").title() +
                "  /  concept appearance", 56, 88, 1060, 30, 16, "5D7581")
    canvas.path("Material domain / " + case["name"],
                domain_commands(case["region"]), case["base"], "354C59", 1.2)
    prepared = prepare_texture(case["region"], case["spec"])
    group = emit_texture(canvas, case["name"] + " / native texture", prepared)
    canvas.text("Feature label", case["label"], 765, 493, 330, 28, 16, "263D49")
    canvas.path("Feature leader", (("M", *case["leader"][0]), ("L", *case["leader"][1])),
                None, "314A58", 1.4)
    canvas.text("Concept note", case["note"], 90, 590, 1030, 30, 13, "5D7581")
    canvas.text("Scope note", "Schematic vector marks  |  no measured microstructure data",
                90, 628, 1030, 24, 11, "778B95")

    oracle = assert_native_oracle(group, prepared)
    path = out / f"{case['name']}.pptx"
    canvas.save(path)
    report = audit(path, require_native=True)
    if report["errors"] or report["warnings"] or report["media_files"]:
        raise AssertionError({"case": case["name"], "audit": report})
    restored = Presentation(path)
    if len(restored.slides) != 1:
        raise AssertionError("readback slide count differs")
    restored_group = next(shape for shape in restored.slides[0].shapes
                          if shape.name == group.name)
    if len(restored_group.shapes) != len(prepared.pieces):
        raise AssertionError("readback native piece count differs")
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise AssertionError("PPTX ZIP CRC failure")
    sidecar = {
        "schema": "procedural-texture-example-v1",
        "name": case["name"],
        "title": case["title"],
        "texture": {
            "kind": prepared.spec.kind,
            "seed": prepared.spec.seed,
            "color": prepared.spec.color,
            "angle_degrees": prepared.spec.angle_degrees,
            "spacing": prepared.spec.spacing,
            "line_width": prepared.spec.width,
            "candidate_segments": prepared.candidate_segments,
            "emitted_pieces": len(prepared.pieces),
            "shape_count_including_group": prepared.shape_count,
            "path_commands": prepared.path_commands,
        },
        "region": {
            "islands": prepared.region.island_count,
            "holes": prepared.region.hole_count,
            "vertices": prepared.region.vertex_count,
            "area": prepared.source_area,
        },
        "independent_native_oracle": oracle,
        "strict_native_audit": {"errors": 0, "warnings": 0, "media": 0},
        "PowerPoint_render": "not run",
        "PowerPoint_native_edit": "not run",
        "PowerPoint_save_reopen": "not run",
    }
    write_new(out / f"{case['name']}.scene.json", sidecar)
    return {
        "name": case["name"], "pptx": path.name, "pptx_sha256": sha256(path),
        "pptx_bytes": path.stat().st_size, "scene": f"{case['name']}.scene.json",
        "scene_sha256": sha256(out / f"{case['name']}.scene.json"),
        "native_objects_including_group": prepared.shape_count,
        "texture_pieces": len(prepared.pieces),
        "path_commands": prepared.path_commands,
        "candidate_segments": prepared.candidate_segments,
        "independent_native_oracle": oracle,
        "audit": {"errors": 0, "warnings": 0, "media": 0},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    records = [build(case, out) for case in cases()]
    sources = {relative: sha256(ROOT / relative) for relative in SOURCE_FILES}
    manifest = {
        "schema": "procedural-texture-benchmark-v1",
        "source_hashes": sources,
        "cases": records,
        "totals": {
            "cases": len(records),
            "native_objects_including_groups": sum(item["native_objects_including_group"] for item in records),
            "texture_pieces": sum(item["texture_pieces"] for item in records),
            "path_commands": sum(item["path_commands"] for item in records),
            "strict_audit_errors": sum(item["audit"]["errors"] for item in records),
            "strict_audit_warnings": sum(item["audit"]["warnings"] for item in records),
        },
        "claims": {
            "texture_scope": "concept appearance only; no measured pore, fibre, grain, optical, or microstructure statistics",
            "powerpoint_visual_validation": "not run",
            "output_media": 0,
        },
    }
    write_new(out / "benchmark-manifest.json", manifest)
    print(json.dumps(manifest["totals"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
