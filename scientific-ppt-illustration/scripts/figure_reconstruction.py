# SPDX-License-Identifier: MIT
"""Reconstruct an annotated raster schematic as editable, source-bound shapes."""

import argparse
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_pptx import audit, validate_delivery_mode
from drawingml import finite_numbers
from edit_native import EMU_PER_MM, _rgb, read_inventory, set_semantic_metadata
from native_scripts import scientific_segments
from PIL import Image
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Pt
from pptx_primitives import Canvas, U, el, paint, transform_path


def describe(data):
    with Image.open(BytesIO(data)) as image:
        if (
            image.format not in {"PNG", "JPEG"}
            or getattr(image, "n_frames", 1) != 1
            or image.getexif().get(274, 1) != 1
        ):
            raise ValueError("Use one upright PNG or JPEG frame")
        width, height = image.size
        image.load()
    return {"sha256": sha256(data).hexdigest(), "size_px": [width, height]}


def _box(box, limit):
    if not isinstance(box, list) or len(box) != 4:
        raise ValueError("Give left, top, width, height in source pixels")
    finite_numbers(box, "box_px")
    x, y, w, h = box
    l, t, width, height = limit
    if min(w, h) <= 0 or x < l or y < t or x + w > l + width or y + h > t + height:
        raise ValueError("Box outside source region")
    return box


def _points(commands, region):
    if (
        not isinstance(commands, list)
        or len(commands) < 2
        or any(
            not isinstance(c, list) or not c or not isinstance(c[0], str)
            for c in commands
        )
    ):
        raise ValueError("Supply path_px with M and at least one segment")
    transform_path(commands)
    points = [
        pair
        for _, *values in commands
        for pair in zip(values[::2], values[1::2], strict=True)
    ]
    if len(set(points)) < 2 or not any(c[0] in ("L", "C", "Q") for c in commands):
        raise ValueError("Empty path")
    x, y = zip(*points, strict=True)
    l, t, w, h = region
    if min(x) < l or max(x) > l + w or min(y) < t or max(y) > t + h:
        raise ValueError("Path outside source region")
    return [min(x), min(y), max(x) - min(x), max(y) - min(y)]


def _text(canvas, item, box):
    text, pt = item.get("text"), item.get("size_pt")
    finite_numbers([pt], "size_pt")
    if (
        not isinstance(text, str)
        or not text.strip()
        or any(ord(c) < 32 for c in text)
        or not 1 <= pt <= 4000
        or type(item.get("bold", False)) is not bool
        or any("{" in part or "}" in part for part, _ in scientific_segments(text))
    ):
        raise ValueError(
            "Give a single-line label with valid native script markers and size_pt"
        )
    shape = canvas.text(
        item["id"], text, *box, pt, _rgb(item.get("color", "203946"), "color")
    )
    tf = shape.text_frame
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    for paragraph in tf.paragraphs:
        paragraph.alignment = PP_ALIGN.CENTER
        for run in paragraph.runs:
            run.font.bold = item.get("bold", False)
    return shape


def _draw(canvas, item, region, scale, source):
    if not isinstance(item, dict) or any(
        not isinstance(item.get(k), str) or not item[k].strip() for k in ("id", "kind")
    ):
        raise ValueError("Each object needs an id and kind")
    kind, name = item["kind"], item["id"]
    if kind not in {"label", "path", "rect", "ellipse"}:
        raise ValueError("Choose label, path, rect or ellipse for schematic artwork")
    allowed = {"id", "kind", "role"}
    if kind == "label":
        allowed.update({"box_px", "text", "size_pt", "color", "bold"})
    else:
        allowed.update({"fill", "stroke", "width_pt"})
        allowed.update({"path_px", "arrow"} if kind == "path" else {"box_px"})
    role = item.get("role", kind)
    if item.keys() - allowed or not isinstance(role, str) or not role.strip():
        raise ValueError(f"{name}: invalid {kind} fields")
    if kind == "path":
        src = _points(item.get("path_px"), region)
    else:
        src = _box(item.get("box_px"), region)
    box = [
        (src[0] - region[0]) * scale,
        (src[1] - region[1]) * scale,
        src[2] * scale,
        src[3] * scale,
    ]
    if kind == "label":
        shape = _text(canvas, item, box)
    else:
        fill = _rgb(item["fill"], "fill") if "fill" in item else None
        stroke = _rgb(item["stroke"], "stroke") if "stroke" in item else None
        pt = item.get("width_pt", 1)
        finite_numbers([pt], "width_pt")
        arrow = item.get("arrow", False)
        if (
            not (fill or stroke)
            or not 0 < pt <= 1584
            or type(arrow) is not bool
            or (not stroke and (arrow or "width_pt" in item))
        ):
            raise ValueError("Supply fill or stroke and a positive stroke width")
        width = Pt(pt) / U
        if kind == "path":
            path = transform_path(
                item["path_px"],
                scale=scale,
                origin=(-region[0] * scale, -region[1] * scale),
            )
            if (fill and path[-1][0] != "Z") or (arrow and path[-1][0] == "Z"):
                raise ValueError("Close filled paths and keep arrows open")
            shape = canvas.path(name, path, fill, stroke, width)
            if arrow:
                shape._element.spPr.ln.append(el("tailEnd", type="triangle"))
        elif kind == "ellipse":
            shape = canvas.ellipse(name, *box, fill, stroke, width)
        else:
            shape = paint(canvas.rect(name, *box, fill), fill, stroke, width)
    set_semantic_metadata(
        shape, {"id": name, "role": role, "source_sha256": source, "source_box_px": src}
    )
    return {"annotation": item, "shape_id": shape.shape_id, "source_box_px": src}


def reconstruct(config, output):
    config, output = Path(config), Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    spec = json.loads(config.read_text("utf-8-sig"))
    if (
        not isinstance(spec, dict)
        or set(spec)
        - {"source", "sha256", "width_mm", "objects", "region_px", "embed_reference",
           "delivery_mode", "require_split", "visual_review"}
        or not isinstance(spec.get("source"), str)
        or not isinstance(spec.get("objects"), list)
        or not spec["objects"]
        or type(spec.get("embed_reference", False)) is not bool
    ):
        raise ValueError(
            "Provide a source image, its sha256, width_mm and approved schematic objects"
        )
    requested_mode = spec.get("delivery_mode")
    if requested_mode is not None and requested_mode not in {"Native", "Hybrid", "Rendered"}:
        raise ValueError("delivery_mode must be Native, Hybrid or Rendered")
    if type(spec.get("require_split", False)) is not bool:
        raise ValueError("require_split must be boolean")
    if type(spec.get("visual_review", False)) is not bool:
        raise ValueError("visual_review must be boolean")
    path = config.parent / spec["source"]
    data = path.read_bytes()
    info = describe(data)
    if info["sha256"] != spec.get("sha256"):
        raise ValueError("Confirm annotations against this exact image sha256")
    full = [0, 0, *info["size_px"]]
    region = _box(spec.get("region_px", full), full)
    width = spec.get("width_mm")
    finite_numbers([width], "width_mm")
    if width <= 0:
        raise ValueError("width_mm must be positive")
    scale = width * EMU_PER_MM / U / region[2]
    canvas = Canvas(region[2] * scale, region[3] * scale, portable=True)
    records = []
    seen = set()
    for item in spec["objects"]:
        records.append(_draw(canvas, item, region, scale, info["sha256"]))
        if item["id"] in seen:
            raise ValueError("Choose distinct object IDs")
        seen.add(item["id"])
    deck = canvas.presentation
    if spec.get("embed_reference"):
        page = deck.slides.add_slide(deck.slide_layouts[6])
        page._element.set("show", "0")
        picture = page.shapes.add_picture(
            BytesIO(data), 0, 0, deck.slide_width, deck.slide_height
        )
        picture.name = "Original reference"
        x, y, w, h = region
        picture.crop_left = x / full[2]
        picture.crop_top = y / full[3]
        picture.crop_right = max(0, 1 - (x + w) / full[2])
        picture.crop_bottom = max(0, 1 - (y + h) / full[3])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        target = stage / "figure.pptx"
        canvas.save(target)
        mode = requested_mode or ("Hybrid" if spec.get("embed_reference") else "Native")
        errors = validate_delivery_mode(target, mode,
                                        require_split=spec.get("require_split", False))["errors"]
        if errors:
            raise ValueError(f"Invalid reconstruction: {errors}")
        index = read_inventory(target, slide=1)
        for record, row in zip(records, index["slides"][0]["shapes"], strict=True):
            if (
                row["shape_id"] != record["shape_id"]
                or row["metadata"].get("id") != record["annotation"]["id"]
            ):
                raise ValueError("Lost shape identity")
            record["bounds_emu"] = row["bounds_emu"]
        host_review = None
        if spec.get("visual_review"):
            from powerpoint_visual_review import review as review_powerpoint
            host_review = review_powerpoint(target)
        report = {
            "source": spec["source"],
            **info,
            "region_px": region,
            "width_mm": width,
            "figure_sha256": index["source_sha256"],
            "reference_slide": 2 if spec.get("embed_reference") else None,
            "delivery_mode": mode,
            "native_editability": {
                "text": "editable",
                "paths": "editable",
                "arrows": "editable",
                "reference_image": "embedded" if spec.get("embed_reference") else "none",
            },
            "rendered_components": ["reference_image"] if spec.get("embed_reference") else [],
            "reference_image_used": bool(spec.get("embed_reference")),
            "split_editable": not bool(spec.get("embed_reference")),
            "powerpoint_validation": (
                host_review.get("powerpoint_reopen", "not_run") if host_review else "not_run"
            ),
            "powerpoint_review": host_review,
            "review_required": (["Human visual inspection of exported PowerPoint/PDF"]
                                 if spec.get("visual_review") else []),
            "quality_gate": {
                "semantic_decomposition": "explicit_object_plan",
                "reference_visual_comparison": "not_run",
                "scientific_fidelity": "requires_human_review",
                "unsupported_features": [
                    "automatic 3D/material reconstruction",
                    "automatic gradient, transparency, glow and texture recovery",
                    "pixel-level similarity validation",
                ],
            },
            "objects": records,
        }
        (stage / "reconstruction.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf-8"
        )
        if sha256(path.read_bytes()).hexdigest() != info["sha256"]:
            raise ValueError("Source changed during reconstruction")
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("inspect").add_argument("image", type=Path)
    build = commands.add_parser("build")
    build.add_argument("request", type=Path)
    build.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "inspect":
        print(json.dumps(describe(args.image.read_bytes())))
    else:
        result = reconstruct(args.request, args.output)
        print(
            json.dumps(
                {
                    "figure_sha256": result["figure_sha256"],
                    "objects": len(result["objects"]),
                }
            )
        )


if __name__ == "__main__":
    main()
