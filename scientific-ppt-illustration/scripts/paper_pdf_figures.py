# SPDX-License-Identifier: MIT
"""Match bookmark-bound Word figures against visible PDF image placements."""

from hashlib import sha256
from io import BytesIO
import math

from PIL import Image, ImageChops, ImageStat

from manuscript_objects import MAIN, PICTURE, _structure
from native_scripts import W
from origin_package import R, relationships


def _rules(figures):
    if not isinstance(figures, dict) or not figures:
        raise ValueError("Map Word image bookmarks to placement rules")
    for key, spec in figures.items():
        if (
            not isinstance(key, str)
            or not key.strip()
            or not isinstance(spec, dict)
            or spec.keys() - {"page", "box_pt", "tolerance_pt"}
        ):
            raise ValueError(
                "Expected a bookmark and optional page, box_pt and tolerance_pt"
            )
        if "page" in spec and (type(spec["page"]) is not int or spec["page"] < 1):
            raise ValueError("Use a positive one-based page number")
        box = spec.get("box_pt", [])
        tol = spec.get("tolerance_pt", 1)
        if (
            not isinstance(box, list)
            or any(
                type(n) not in (int, float) or not math.isfinite(n) for n in [tol, *box]
            )
            or tol < 0
            or ("tolerance_pt" in spec and "box_pt" not in spec)
            or (
                "box_pt" in spec
                and (
                    len(box) != 4
                    or "page" not in spec
                    or box[2] <= box[0]
                    or box[3] <= box[1]
                )
            )
        ):
            raise ValueError(
                "Use page and [left,top,right,bottom] coordinates in points"
            )


def _compare(doc, placed, src):
    from paper_pdf_restore import _pixels

    xref = placed["xref"]
    if not xref or any(
        doc.xref_get_key(xref, k)[0] != "null"
        for k in ("Mask", "SMask", "ImageMask", "OC")
    ):
        return {"content": "unavailable"}
    try:
        target = _pixels(doc, xref)
    except (ValueError, OSError, RuntimeError):
        return {"content": "unavailable"}
    delta = ImageChops.difference(
        target, src.resize(target.size, Image.Resampling.LANCZOS)
    )
    rms = max(ImageStat.Stat(delta).rms)
    exact = src.size == target.size and delta.getbbox() is None
    return dict(
        content="identical_rgb" if exact else "similar" if rms <= 12 else "different",
        max_channel_rms=round(rms, 4),
    )


def _find(doc, images, src, rule, report, min_ppi):
    tol = rule.get("tolerance_pt", 1)
    box = rule.get("box_pt")
    cache = {}

    def result(i):
        if i["xref"] not in cache:
            cache[i["xref"]] = _compare(doc, i, src)
        return cache[i["xref"]]

    def possible(i):
        return result(i)["content"] in ("identical_rgb", "similar")

    def position(i):
        return rule.get("page", i["page"]) == i["page"] and (
            not box or max(abs(a - b) for a, b in zip(box, i["box_pt"])) <= tol
        )

    selected = [i for i in images if position(i)]
    issues = report["issues"]
    if len(selected) != 1:
        matches = [i for i in selected if possible(i)]
        if not matches and ("page" in rule):
            matches = [i for i in images if possible(i)]
        if len(matches) != 1:
            report["candidates"] = matches
            issues.append("ambiguous_placement" if matches else "missing_or_different")
            return
        selected = matches
    image = selected[0]
    report.update(placement=image, **result(image))
    if image["xref"]:
        report["pdf_filter"] = doc.xref_get_key(image["xref"], "Filter")[1]
    if not position(image):
        issues.append("position_changed")
    if report["content"] != "identical_rgb":
        issues.append(
            {
                "different": "content_mismatch",
                "similar": "check_compression_or_edits",
                "unavailable": "unreadable_image",
            }[report["content"]]
        )
        other = [i for i in images if i is not image and possible(i)]
        if other:
            report["alternate_placements"] = other
    if min(a / b for a, b in zip(image["pixels"], src.size)) < 1:
        issues.append("downsampled")
    a, b, c, d, *_ = image["transform"]
    if a <= 0 or d <= 0 or b or c:
        issues.append("transformed")
    if "word_size_pt" in report and any(
        abs(expected - actual) > 1
        for expected, actual in zip(
            report["word_size_pt"], (math.hypot(a, b), math.hypot(c, d))
        )
    ):
        issues.append("physical_size_changed")
    if None in image["ppi"] or (min_ppi and min(image["ppi"]) < min_ppi):
        issues.append("image_resolution")


def check_figures(archive, root, doc, report, figures):
    _rules(figures)
    nodes, _, _, bookmarks = _structure(root)
    rels = relationships(archive, MAIN)
    images = [
        dict(page=p["page"], **img) for p in report["pages"] for img in p["images"]
    ]
    results = []
    for key, rule in figures.items():
        record = dict(bookmark=key, expected=rule, issues=[])
        results.append(record)
        entry = bookmarks.get(key.casefold())
        if not entry:
            record["issues"].append("missing_or_ambiguous_bookmark")
            continue
        pictures = [n for n in nodes[entry[1] + 1 : entry[2]] if n.tag == PICTURE]
        part, role = (
            rels.get(pictures[0].get(R + "embed"), (None, None))
            if len(pictures) == 1
            else (None, None)
        )
        if role != "image" or part not in archive.namelist():
            record["issues"].append("missing_or_ambiguous_image")
            continue
        payload = archive.read(part)
        record.update(part=part, image_sha256=sha256(payload).hexdigest())
        drawing = next(pictures[0].iterancestors(W + "drawing"), None)
        if drawing is not None:
            extent = drawing.find(
                ".//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"
            )
            if extent is not None:
                record["word_size_pt"] = [
                    round(int(extent.get(k)) / 12700, 3) for k in ("cx", "cy")
                ]
            if any(n.attrib for n in drawing.findall(".//{*}srcRect")):
                record["issues"].append("check_word_crop")
        try:
            with Image.open(BytesIO(payload)) as src:
                if src.mode not in {"RGB", "L"} or "transparency" in src.info:
                    record["issues"].append("check_color_or_transparency")
                record.update(word_pixels=list(src.size), word_format=src.format)
                image = src.convert("RGB")
        except (OSError, ValueError):
            record["issues"].append("unsupported_word_image")
            continue
        _find(doc, images, image, rule, record, report["min_ppi"])
    return results
