# SPDX-License-Identifier: MIT
"""Bind native slide scale bars to a calibrated embedded micrograph and its crop."""

import argparse
import json
import os
from io import BytesIO
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit_pptx import audit
from edit_native import (
    EMU_PER_MM,
    N,
    _identity,
    _load,
    _number,
    _rgb,
    _shapes,
    set_semantic_metadata,
)
from figure_geometry import _target
from figure_panels import _set_box
from office_output import serialize
from origin_package import A, P, R, digest, relationships
from PIL import Image
from pptx import Presentation
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Pt
from pptx_primitives import Canvas, U, paint

UNIT_NM = {"pm": 0.001, "Å": 0.1, "nm": 1, "μm": 1000, "µm": 1000, "mm": 1e6}


def _scale(node):
    factors = [1.0, 1.0]
    for shape in [node, *node.iterancestors(P + "grpSp")]:
        if _identity(shape).get("hidden") in {"true", "1"}:
            raise ValueError("Hidden object or group")
        group = shape.tag == P + "grpSp"
        xf = shape.find(("p:grpSpPr" if group else "p:spPr") + "/a:xfrm", N)
        if xf is None or any(
            xf.get(k, "0") not in ("0", "false") for k in ("flipH", "flipV", "rot")
        ):
            raise ValueError("Use explicit unrotated and unflipped geometry")
        if group:
            for i, k in enumerate(("cx", "cy")):
                ext = xf.find(A + "ext")
                inner = xf.find(A + "chExt")
                if (
                    ext is None
                    or inner is None
                    or min(int(ext.get(k, 0)), int(inner.get(k, 0))) <= 0
                ):
                    raise ValueError("Unmeasured group transform")
                factors[i] *= int(ext.get(k)) / int(inner.get(k))
    return factors


def _image(row, node, rels, members):
    box = row["bounds_emu"]
    if row["type"] != "pic" or not box or min(box[2:]) <= 0:
        raise ValueError("Select one native picture with explicit bounds")
    sx, sy = _scale(node)
    blip = node.find("p:blipFill/a:blip", N)
    stretch = node.find("p:blipFill/a:stretch", N)
    geom = node.find("p:spPr/a:prstGeom", N)
    if (
        blip is None
        or blip.get(R + "link")
        or stretch is None
        or any(child.attrib for child in stretch)
        or geom is None
        or geom.get("prst") != "rect"
        or node.xpath(
            ".//a:videoFile|.//a:audioFile|.//p:ph|.//*[local-name()='svgBlip']",
            namespaces=N,
        )
    ):
        raise ValueError(
            "Use a rectangular embedded static image with ordinary stretch"
        )
    part, kind = rels.get(blip.get(R + "embed"), (None, None))
    if kind != "image" or part not in members:
        raise ValueError("Missing embedded image")
    data = members[part]
    with Image.open(BytesIO(data)) as im:
        if (
            im.format not in {"PNG", "JPEG", "TIFF", "BMP"}
            or getattr(im, "n_frames", 1) != 1
            or im.getexif().get(274, 1) != 1
        ):
            raise ValueError("Use a single upright raster")
        width, height = im.size
    crop = node.find("p:blipFill/a:srcRect", N)
    l, t, r, b = [
        int(crop.get(k, 0)) / 100000 if crop is not None else 0 for k in "ltrb"
    ]
    if min(l, t, r, b) < 0 or max(l + r, t + b) >= 1:
        raise ValueError("Invalid or padded image crop")
    roi = [l * width, t * height, (1 - l - r) * width, (1 - t - b) * height]
    px_x = box[2] * sx / roi[2]
    px_y = box[3] * sy / roi[3]
    return {
        "name": row["name"],
        "shape_id": row["shape_id"],
        "sha256": digest(data),
        "part": part,
        "size_px": [width, height],
        "roi_px": roi,
        "stretched": not isclose(px_x, px_y, rel_tol=0.001),
        "box_emu": box,
        "parent_scale": [sx, sy],
    }


def _roi(field, detail):
    if field["sha256"] != detail["sha256"] or field["stretched"]:
        raise ValueError("Overview must show the same undistorted image")
    l, t, w, h = field["roi_px"]
    u, v, r, s = detail["roi_px"]
    x, y, bw, bh = field["box_emu"]
    if (
        u < l - 1e-6
        or v < t - 1e-6
        or u + r > l + w + 1e-6
        or v + s > t + h + 1e-6
        or isclose(r * s, w * h)
    ):
        raise ValueError(
            "Detail must be inside the visible overview and smaller than it"
        )
    return [x + (u - l) * bw / w, y + (v - t) * bh / h, r * bw / w, s * bh / h]


def _settings(spec):
    required = {"slide", "image", "id", "sha256", "step", "unit", "bar"}
    if (
        not isinstance(spec, dict)
        or not required
        <= spec.keys()
        <= required
        | {"overview", "color", "corner", "font_pt", "frame_color", "existing"}
        or type(spec["slide"]) is not int
        or spec["slide"] < 1
        or not isinstance(spec["id"], str)
        or not spec["id"].strip()
        or not isinstance(spec["sha256"], str)
        or not isinstance(spec["unit"], str)
        or spec["unit"] not in UNIT_NM
        or spec.get("corner", "br") not in ("tl", "tr", "bl", "br")
        or min(_number(spec[k], k) for k in ("bar", "step")) <= 0
        or not 1 <= _number(spec.get("font_pt", 8), "font_pt") <= 100
    ):
        raise ValueError(
            "Choose a calibrated field with positive step and bar in the same physical unit"
        )
    if "existing" in spec and (
        not isinstance(spec["existing"], dict)
        or set(spec["existing"])
        != ({"bar", "label", "frame"} if "overview" in spec else {"bar", "label"})
        or any(
            not isinstance(entry, dict) or not entry
            for entry in spec["existing"].values()
        )
    ):
        raise ValueError("Identify the existing bar and label")
    if not isinstance(spec["image"], dict) or not spec["image"]:
        raise ValueError("Supply an image selector")


def _layout(spec, image):
    x, y, w, h = image["box_emu"]
    sx, sy = image["parent_scale"]
    width = w * spec["bar"] / spec["step"] / image["roi_px"][2]
    pt = spec.get("font_pt", 8)
    length = f"{spec['bar']:.12g} {spec['unit']}"
    if "existing" in spec:
        return {"bar": [0, 0, width, 0], "label": []}, length
    label_width = max(width, Pt(pt * 0.68 * (len(length) + 1)) / sx)
    label_height = Pt(pt * 1.45) / sy
    pad_x = Pt(4) / sx
    pad_y = Pt(4) / sy
    thickness = Pt(1.6) / sy
    if (
        width < 1
        or label_width + pad_x * 2 > w
        or label_height + thickness + 2.5 * pad_y > h
    ):
        raise ValueError("Choose a bar and label size fitting this image")
    corner = spec.get("corner", "br")
    center = (
        x + pad_x + label_width / 2
        if corner[1] == "l"
        else x + w - pad_x - label_width / 2
    )
    bottom = (
        y + pad_y + label_height + pad_y / 2 + thickness
        if corner[0] == "t"
        else y + h - pad_y
    )
    return {
        "bar": [center - width / 2, bottom - thickness, width, thickness],
        "label": [
            center - label_width / 2,
            bottom - thickness - pad_y / 2 - label_height,
            label_width,
            label_height,
        ],
    }, length


def _attach(c, root, parent, spec, image, role, box, text):
    if min(round(n) for n in box[2:]) <= 0:
        raise ValueError("Scale feature below native precision")
    name = spec["id"] + "." + role
    color = _rgb(spec.get("color", "FFFFFF"), "color")
    if role == "label":
        obj = c.text(name, text, 0, 0, 100, 20, spec.get("font_pt", 8), color)
        frame = obj.text_frame
        frame.word_wrap = False
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        frame.margin_left = frame.margin_right = 0
        frame.margin_top = frame.margin_bottom = 0
        frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    else:
        obj = c.rect(name, 0, 0, 100, 20, color)
        if role == "frame":
            paint(
                obj,
                None,
                _rgb(spec.get("frame_color", "FFC349"), "frame_color"),
                Pt(1) / U,
            )
    node = obj._element
    _set_box(node.find("p:spPr/a:xfrm", N), box)
    _identity(node).set(
        "id", str(1 + max(int(n.get("id")) for n in root.iter(P + "cNvPr")))
    )
    set_semantic_metadata(
        node,
        {
            "id": name,
            "role": "micrograph_" + role,
            "image_id": image["shape_id"],
            "source_sha256": image["sha256"],
            "roi_px": image["roi_px"],
            "step": spec["step"],
            "unit": spec["unit"],
            "bar": spec["bar"],
        },
    )
    end = parent.find(P + "extLst")
    if end is None:
        parent.append(node)
    else:
        end.addprevious(node)


def _process(root, rels, members, spec, create):
    page = spec["slide"]
    rows = list(_shapes(root))
    row, node = _target(rows, spec["image"], page)
    image = _image(row, node, rels, members)
    if image["sha256"] != spec["sha256"]:
        raise ValueError("Embedded source fingerprint mismatch")
    if image["stretched"]:
        raise ValueError("Image is stretched or the group changed its aspect ratio")
    boxes, text = _layout(spec, image)
    parents = {"bar": node.getparent(), "label": node.getparent()}
    if "overview" in spec:
        whole, picture = _target(rows, spec["overview"], page)
        boxes["frame"] = _roi(_image(whole, picture, rels, members), image)
        parents["frame"] = picture.getparent()
    if create:
        if "existing" in spec:
            raise ValueError("Existing annotations are read-only")
        canvas = Canvas(portable=True)
        for role, box in boxes.items():
            name = spec["id"] + "." + role
            if any(
                r["name"] == name or r["metadata"].get("id") == name for r, _ in rows
            ):
                raise ValueError("Scale identity already exists")
            _attach(canvas, root, parents[role], spec, image, role, box, text)
        rows = list(_shapes(root))
    errors = []
    result = {
        "slide": page,
        "id": spec["id"],
        "image": image,
        "label": text,
        "expected_mm": boxes["bar"][2] * image["parent_scale"][0] / EMU_PER_MM,
        "issues": errors,
    }
    for role, box in boxes.items():
        custom = spec.get("existing", {}).get(role)
        target = custom if custom is not None else {"name": spec["id"] + "." + role}
        try:
            current, shape = _target(rows, target, page)
        except ValueError:
            errors.append(role + "_missing_or_ambiguous")
            continue
        bounds = current["bounds_emu"]
        if (
            current["type"] != "sp"
            or not bounds
            or shape.getparent() is not parents[role]
        ):
            errors.append(role + "_unsupported_geometry")
            continue
        _scale(shape)
        if role in ("frame", "bar"):
            rect = shape.find("p:spPr/a:prstGeom", N)
            if rect is None or rect.get("prst") != "rect":
                errors.append(role + "_not_rectangle")
        if custom is None:
            meta = current["metadata"]
            if (
                meta.get("source_sha256") != image["sha256"]
                or meta.get("image_id") != image["shape_id"]
                or meta.get("roi_px") != image["roi_px"]
                or meta.get("step") != spec["step"]
                or meta.get("unit") != spec["unit"]
                or meta.get("bar") != spec["bar"]
            ):
                errors.append(role + "_binding_changed")
        if (custom is None or role == "frame") and any(
            abs(a - b) > 2 for a, b in zip(bounds, box, strict=True)
        ):
            errors.append(role + "_geometry_changed")
        if role == "bar":
            if shape.xpath(
                "./p:spPr/a:noFill|./p:spPr/a:solidFill/*/a:alpha[@val='0']",
                namespaces=N,
            ):
                errors.append("invisible_bar")
            result["observed_length"] = (
                bounds[2] / image["box_emu"][2] * image["roi_px"][2] * spec["step"]
            )
            if abs(bounds[2] - box[2]) > 1:
                errors.append("incorrect_length")
        if role == "label" and (current["text"] or "").strip() != text:
            errors.append("incorrect_label")
    return result


def run(source, specs=None, output=None):
    source = Path(source)
    creating = output is not None
    if creating:
        output = Path(output)
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        if output.suffix.lower() != ".pptx" or specs is None:
            raise ValueError("Provide scale specifications and a new PPTX path")
    data, infos, members, comment, slides = _load(source)
    if creating and any(k.lower().startswith("_xmlsignatures/") for k in members):
        raise ValueError("Use an unsigned presentation")
    report = {"source_sha256": digest(data), "panels": [], "review": []}
    changed = {}
    with ZipFile(BytesIO(data)) as z:
        by_page = {i: (part, root, relationships(z, part)) for i, part, root in slides}
    if specs is None:
        for i, (_, root, rels) in by_page.items():
            for row, node in _shapes(root):
                if row["type"] == "pic":
                    try:
                        report["panels"].append(
                            dict(slide=i, **_image(row, node, rels, members))
                        )
                    except (ValueError, OSError) as error:
                        report["review"].append(
                            {"slide": i, "name": row["name"], "reason": str(error)}
                        )
        return report
    if not isinstance(specs, list) or not specs:
        raise ValueError("Supply a nonempty panel list")
    pitches = {}
    chosen = set()
    for spec in specs:
        _settings(spec)
        try:
            pitch = spec["step"] * UNIT_NM[spec["unit"]]
            if not isclose(
                pitches.setdefault(spec["sha256"], pitch), pitch, rel_tol=1e-9
            ):
                raise ValueError("Conflicting calibration for the same embedded source")
            if spec["slide"] not in by_page:
                raise ValueError("Missing slide")
            part, root, rels = by_page[spec["slide"]]
            result = _process(root, rels, members, spec, creating)
            if creating:
                key = part, result["image"]["shape_id"]
                if key in chosen:
                    raise ValueError("Image selected twice")
                chosen.add(key)
                changed[part] = root
        except (ValueError, OSError) as error:
            if creating:
                raise
            result = {"id": spec["id"], "slide": spec["slide"], "issues": [str(error)]}
        report["panels"].append(result)
        if result["issues"]:
            report["review"].append(
                {
                    "id": result["id"],
                    "slide": result["slide"],
                    "issues": result["issues"],
                }
            )
    if creating:
        if report["review"]:
            raise ValueError("Generated scale did not match source")
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent) as td:
            candidate = Path(td) / "scales.pptx"
            with ZipFile(candidate, "w") as package:
                package.comment = comment
                for info in infos:
                    k = info.filename
                    package.writestr(
                        info, serialize(changed[k]) if k in changed else members[k]
                    )
            if audit(candidate)["errors"]:
                raise ValueError("Structural validation failed")
            Presentation(candidate)
            if digest(source.read_bytes()) != report["source_sha256"]:
                raise ValueError("Source changed")
            report["output_sha256"] = digest(candidate.read_bytes())
            os.link(candidate, output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for action in ("inspect", "apply", "review"):
        cmd = sub.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action != "inspect":
            cmd.add_argument("config", type=Path)
        if action == "apply":
            cmd.add_argument("output", type=Path)
    args = parser.parse_args()
    specs = (
        json.loads(args.config.read_text("utf-8-sig"))
        if args.command != "inspect"
        else None
    )
    print(
        json.dumps(
            run(args.source, specs, getattr(args, "output", None)),
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
