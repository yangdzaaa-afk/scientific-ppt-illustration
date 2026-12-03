# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Verify the six-page native example through PowerPoint's macOS document API.

Uses isolated copies, reversible edits, a separate reopen, native PDF export,
and semantic PPTX comparisons. No UI scripting or alternate renderer is used.
Visual inspection remains a separate human/agent task after this runner.
"""
import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_pptx import audit
from render_powerpoint import _default_stage_root, _open_task_copy
from render_pptx import _executable
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
PROBE = Path(__file__).with_name("verify_native_scene_edits.applescript")


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree(node):
    """Namespace-prefix-independent geometry, excluding empty/default wrappers."""
    tag = node.tag.rsplit("}", 1)[-1]
    attributes = dict(node.attrib)
    # PowerPoint may explicitly serialize these path defaults.
    if tag == "path":
        for key, default in (("fill", "norm"), ("stroke", "1"),
                             ("extrusionOk", "1")):
            if attributes.get(key) == default:
                del attributes[key]
    return [tag, attributes, [_tree(child) for child in node]]


def structural_snapshot(path):
    """Read actual groups, editable paths, text and explicit 3-D keys via python-pptx."""
    presentation = Presentation(path)
    result = {}

    def visit(shapes, prefix):
        for index, shape in enumerate(shapes):
            key = f"{prefix}/{index}:{shape.name}"
            group = shape.shape_type == MSO_SHAPE_TYPE.GROUP
            props = shape._element.find("p:grpSpPr" if group else "p:spPr", NS)
            item = {"name": shape.name, "group": group,
                    "bounds": [shape.left, shape.top, shape.width, shape.height],
                    "text": shape.text if shape.has_text_frame else None}
            if props is not None:
                geometry = props.find("a:custGeom", NS)
                if geometry is not None:
                    item["paths"] = [_tree(node) for node in geometry.findall("a:pathLst/a:path", NS)]
                scene = props.find("a:scene3d", NS)
                if scene is not None:
                    camera = scene.find("a:camera", NS)
                    light = scene.find("a:lightRig", NS)
                    item["scene"] = {"camera": dict(camera.attrib), "light": dict(light.attrib)}
                    for name, node in (("camera_rotation", camera), ("light_rotation", light)):
                        rotation = node.find("a:rot", NS)
                        item["scene"][name] = dict(rotation.attrib) if rotation is not None else None
                sp3d = props.find("a:sp3d", NS)
                if sp3d is not None:
                    item["3d"] = {key: sp3d.get(key, default) for key, default in
                                  (("extrusionH", "0"), ("z", "0"), ("prstMaterial", "warmMatte"))}
                    for tag in ("bevelT", "bevelB"):
                        bevel = sp3d.find("a:" + tag, NS)
                        item["3d"][tag] = ({"w": bevel.get("w", "76200"),
                            "h": bevel.get("h", "76200"), "prst": bevel.get("prst", "circle")}
                            if bevel is not None else None)
            result[key] = item
            if group:
                visit(shape.shapes, key)

    for index, slide in enumerate(presentation.slides, 1):
        visit(slide.shapes, f"slide{index}")
    return result


def compare_structure(before, after):
    if before.keys() != after.keys():
        raise RuntimeError("Shape names, order or group hierarchy changed during save/reopen")
    normalizations = []
    for key, original in before.items():
        saved = after[key]
        for field in ("name", "group", "text", "paths", "3d"):
            if original.get(field) != saved.get(field):
                raise RuntimeError(f"Saved structure differs: {key} / {field}")
        if any(abs(a-b) > 2 for a, b in zip(original["bounds"], saved["bounds"])):
            raise RuntimeError(f"Saved shape/group bounds differ: {key}")
        a, b = original.get("scene"), saved.get("scene")
        # Editing rotation via the native API expands a preset's implicit camera
        # rotation. Native baseline/reopened reads below verify restored behavior.
        if original["name"] == "Base / machined plate" and key.startswith("slide1/") and a and b:
            a, b = dict(a), dict(b)
            prior = a.pop("camera_rotation")
            current = b.pop("camera_rotation")
            if prior != current:
                if prior is not None or current is None:
                    raise RuntimeError(f"Unexpected saved camera rotation change: {key}")
                normalizations.append({"shape": key, "camera_rotation_before": prior,
                                       "camera_rotation_saved": current})
        if a != b:
            raise RuntimeError(f"Saved camera/light settings differ: {key}")
    return normalizations


def _read_state(stdout):
    values = dict(line.split("\t", 1) for line in stdout.strip().splitlines())
    for name in ("group_left", "label_width", "label_height", "plate_depth",
                 "bevel_top_inset", "bevel_top_depth", "rotation_x", "rotation_y", "rotation_z"):
        values[name] = float(values[name])
    values["slide_count"] = int(values["slide_count"])
    values["potentiostat_rgb"] = [float(value) for value in values["potentiostat_rgb"].split(",")]
    if values["slide_count"] != 6:
        raise ValueError("This runner supports only the six-page build_native_scenes.py example")
    return values


def _compare_state(before, after):
    if before.keys() != after.keys():
        raise RuntimeError("Native reopened state has different fields")
    for key, value in before.items():
        actual = after[key]
        same = (math.isclose(value, actual, rel_tol=0, abs_tol=.001)
                if isinstance(value, (int, float)) else value == actual)
        if not same:
            raise RuntimeError(f"Native state not restored after independent reopen: {key}: {value!r} != {actual!r}")


def verify(pptx, out_dir, dpi=130, pdftoppm=None):
    source = Path(pptx).expanduser().resolve()
    destination = Path(out_dir).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".pptx":
        raise ValueError("Input must be an existing PPTX")
    if destination.exists():
        raise ValueError("Refusing to overwrite an existing output directory: " + str(destination))
    if isinstance(dpi, bool) or not isinstance(dpi, int) or dpi <= 0:
        raise ValueError("dpi must be a positive integer")
    osascript = _executable(None, ("osascript",))
    ppm = _executable(pdftoppm, ("pdftoppm",))
    source_hash = _digest(source)
    input_audit = audit(source, require_native=True)
    if input_audit["errors"] or len(input_audit["slides"]) != 6:
        raise ValueError("Input failed six-page native example preflight: " + repr(input_audit["errors"]))
    original = structural_snapshot(source)
    # Refuse incompatible examples before launching PowerPoint.
    for slide, name in ((1, "Base / machined plate"), (3, "Three-electrode cell"),
                        (3, "Potentiostat"), (3, "Potentiostat label")):
        if not any(key.startswith(f"slide{slide}/") and value["name"] == name
                   for key, value in original.items()):
            raise ValueError("Missing required native example component: " + name)
    # PowerPoint reads and writes only its own sandbox. Python publishes the
    # finished artifacts to the requested output after the native probes pass.
    stage_pages = _default_stage_root().resolve() / "pages"
    if (stage_pages == destination or stage_pages.is_relative_to(destination)
            or destination.is_relative_to(stage_pages)):
        raise ValueError("Verification output and PowerPoint staging must not overlap")
    stage_pages.mkdir(parents=True, exist_ok=True)
    destination.mkdir(parents=True, exist_ok=False)
    run_id = uuid.uuid4().hex
    task_copy = stage_pages / ("edit-task-" + run_id + ".pptx")
    local_copy = stage_pages / ("local-task-" + run_id + ".pptx")
    saved = stage_pages / ("native-edits-restored-" + run_id + ".pptx")
    pdf = stage_pages / ("verification-export-" + run_id + ".pdf")
    published = False

    def open_copy(path):
        _open_task_copy(osascript, path)

    def probe(mode, path, save_to=""):
        return subprocess.run([osascript, str(PROBE), mode, str(path), str(save_to), path.name],
                              check=True, timeout=100, capture_output=True, text=True).stdout.strip()

    try:
        shutil.copy2(source, task_copy)
        open_copy(task_copy)
        baseline = _read_state(probe("read", task_copy))
        edit_result = probe("edit", task_copy, saved)
        if not edit_result.startswith("PASS:") or not saved.is_file():
            raise RuntimeError("Native reversible edit/save did not finish")

        # This is a genuinely independent reopen of the newly saved path.
        open_copy(saved)
        reopened = _read_state(probe("read", saved))
        _compare_state(baseline, reopened)
        export = subprocess.run([osascript, str(SCRIPTS / "export_powerpoint.applescript"),
            str(saved), str(pdf), "", saved.name], check=True, timeout=190,
            capture_output=True, text=True).stdout.strip().splitlines()
        if len(export) != 2 or export[0] != "6" or not pdf.is_file():
            raise RuntimeError("PowerPoint PDF export did not return six pages")
        saved_audit = audit(saved, require_native=True)
        if saved_audit["errors"]:
            raise RuntimeError("Saved native package audit failed: " + repr(saved_audit["errors"]))
        normalizations = compare_structure(original, structural_snapshot(saved))

        # Test a local editable region without altering the grouped roundtrip.
        shutil.copy2(source, local_copy)
        local_hash = _digest(local_copy)
        open_copy(local_copy)
        local_result = probe("local", local_copy)
        if not local_result.startswith("PASS:") or _digest(local_copy) != local_hash:
            raise RuntimeError("Disposable local recolor probe changed its on-disk input")

        subprocess.run([ppm, "-r", str(dpi), "-png", str(pdf), str(destination / "slide")],
                       check=True, timeout=120, capture_output=True, text=True)
        pages = sorted((int(match[1]), path.name) for path in destination.iterdir()
                       if (match := re.fullmatch(r"slide-(\d+)\.png", path.name))
                       and path.is_file() and path.stat().st_size)
        if [number for number, _ in pages] != list(range(1, 7)):
            raise RuntimeError("PowerPoint preview page count differs from native document")
        if _digest(source) != source_hash:
            raise RuntimeError("Source SHA256 changed during verification")
        for artifact in (task_copy, local_copy, saved):
            shutil.copy2(artifact, destination / artifact.name)
        shutil.copy2(pdf, destination / "powerpoint-export.pdf")
        report = {"source": str(source), "source_sha256": source_hash,
            "source_unchanged": True, "saved_pptx": saved.name,
            "powerpoint_version": baseline["powerpoint_version"],
            "native_api_edit_probe": edit_result, "independent_reopen_restored_state": "PASS",
            "baseline_native_state": baseline, "reopened_native_state": reopened,
            "local_recolor_probe": local_result, "local_probe_disk_copy_unchanged": True,
            "structural_comparison": "PASS: groups, names, bounds, text, custom paths and key 3D settings",
            "camera_serialization_normalizations": normalizations,
            "structural_audit": "PASS (selected DrawingML checks; not full schema validation)",
            "powerpoint_exported": True, "preview_dpi": dpi,
            "pages": [name for _, name in pages], "visual_inspection": "pending",
            "ui_group_entry_and_edit": "not performed; local recolor used ungroup in an unsaved disposable copy"}
        for name, data in (("verification-report.json", report), ("input-audit.json", input_audit),
                           ("saved-audit.json", saved_audit)):
            with (destination / name).open("x", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
        published = True
        return report
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        raise RuntimeError("PowerPoint verification incomplete. Native task files retained in "
                           + str(stage_pages) + "\nTask copy: " + str(task_copy)
                           + "\nLocal copy: " + str(local_copy) + "\nSaved copy: " + str(saved)
                           + "\nPDF: " + str(pdf) + "\nOther verification evidence: "
                           + str(destination) + "\n" + str(detail).strip()) from error
    finally:
        if _digest(source) != source_hash:
            raise RuntimeError("Source SHA256 changed; inspect retained verification files")
        if published:
            for artifact in (task_copy, local_copy, saved, pdf):
                artifact.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx", help="Six-page PPTX built by build_native_scenes.py")
    parser.add_argument("--out-dir", required=True, help="A new directory; must not exist")
    parser.add_argument("--dpi", type=int, default=130)
    parser.add_argument("--pdftoppm")
    args = parser.parse_args(argv)
    try:
        result = verify(args.pptx, args.out_dir, args.dpi, args.pdftoppm)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, str(error) + "\n")
    print(f"PowerPoint {result['powerpoint_version']}: reversible edits, reopen, structure and six-page export PASS; visual inspection pending -> {args.out_dir}")


if __name__ == "__main__":
    main()
