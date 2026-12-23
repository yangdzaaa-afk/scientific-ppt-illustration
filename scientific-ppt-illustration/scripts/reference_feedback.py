# SPDX-License-Identifier: MIT
"""Conservative feedback from rendered labels in a newly staged reconstruction."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256

from PIL import Image, ImageChops

from semantic_palette import contrast_ratio


def inspect_labels(preview, items, region):
    """Sample each text box in the first visible export, including crop offsets."""
    x0, y0, w, h = region
    rows = []
    with Image.open(preview) as im:
        image = im.convert("RGB")
    sx, sy = image.width/w, image.height/h
    if abs(sx/sy-1) > .01:
        raise ValueError("Preview does not match the annotation region")
    for label in items:
        if label["kind"] != "label":
            continue
        x, y, width, height = label["box_px"]
        bounds = [round((x-x0)*sx), round((y-y0)*sy),
                  round((x+width-x0)*sx), round((y+height-y0)*sy)]
        row = {"id": label["id"], "preview_ltrb": bounds, "status": "review"}
        rows.append(row)
        if label.get("rotation") or bounds[2]-bounds[0] < 10 or bounds[3]-bounds[1] < 7:
            row["reason"] = "rotated or too small to sample"
            continue
        patch = image.crop(bounds)
        patch.thumbnail((160, 80), Image.Resampling.NEAREST)
        pixels = list(patch.get_flattened_data() if hasattr(patch, "get_flattened_data") else patch.getdata())
        bg, count = Counter(pixels).most_common(1)[0]
        # Require a dominant flat color across the box and on all four edges.
        if count < .60*len(pixels) or any(
                side.count(bg) < .7*len(side) for side in
                (pixels[:patch.width], pixels[-patch.width:], pixels[::patch.width],
                 pixels[patch.width-1::patch.width])):
            row["reason"] = "mixed background or tight frame"
            continue
        background = "#%02X%02X%02X" % bg
        color = "#"+label.get("color", "203946").lstrip("#")
        ratio = contrast_ratio(background, color)
        row.update(background=background, contrast=round(ratio, 3), color=color,
                   status="clear" if ratio >= 4.5 else "low_contrast")
        if ratio < 4.5 and "color" not in label:
            best = max(("#FFFFFF", "#101820", "#000000"), key=lambda c: contrast_ratio(background, c))
            if contrast_ratio(background, best) >= max(4.5, ratio+1):
                row["suggested_rgb"] = best[1:]
    return rows


def local_risks(items, sampled):
    from reference_scene import label_risks
    measured = {row["id"] for row in sampled if "contrast" in row}
    risks = [r for r in label_risks(items) if r.get("id") not in measured]
    risks.extend({"risk": "low_local_contrast", "id": row["id"], "ratio": row["contrast"]}
                 for row in sampled if row["status"] == "low_contrast")
    return risks


def verify_change(before, after, changes):
    """Require visible new ink in each target box and pixel identity elsewhere."""
    with Image.open(before) as a, Image.open(after) as b:
        if a.size != b.size:
            return False
        a, b = a.convert("RGB"), b.convert("RGB")
    delta = ImageChops.difference(a, b)
    for item in changes:
        rect = tuple(item["preview_ltrb"])
        color = bytes.fromhex(item["suggested_rgb"])
        target = Image.new("RGB", (rect[2]-rect[0], rect[3]-rect[1]), tuple(color))
        diff = ImageChops.difference(b.crop(rect), target)
        r, g, blue = diff.split()
        near = ImageChops.lighter(ImageChops.lighter(r, g), blue).point(lambda v: 255 if v < 20 else 0)
        changed = delta.crop(rect).convert("L").point(lambda v: 255 if v > 30 else 0)
        if ImageChops.darker(near, changed).histogram()[255] < 4:
            return False
        delta.paste((0, 0, 0), rect)
    return delta.getbbox() is None


def refine_labels(source, first, candidate, render, items, region, report):
    """One bounded batch. The caller owns the disposable staging directory."""
    from edit_native import patch_pptx

    rows = inspect_labels(first, items, region)
    report.update(before=rows, status="unchanged")
    changes = [row for row in rows if "suggested_rgb" in row]
    if not changes:
        return False
    report["status"] = "retained_original"
    operations = [{"slide": 1, "semantic_id": row["id"], "style": {"text_rgb": row["suggested_rgb"]}}
                  for row in changes]
    patch = patch_pptx(source, candidate, operations, expected_sha256=sha256(source.read_bytes()).hexdigest())
    second = render(candidate)
    updates = {row["id"]: row["suggested_rgb"] for row in changes}
    proposed = [dict(o, color=updates[o["id"]]) if o["id"] in updates else o for o in items]
    revised = inspect_labels(second, proposed, region)
    report["candidate"] = revised
    if (not all(row["status"] == "clear" for row in revised if row["id"] in updates)
            or not verify_change(first, second, changes)):
        report["reason"] = "contrast, visible glyphs or unchanged surroundings unconfirmed"
        return False
    report.update(status="verified", updates=updates, changed_parts=patch["changed_parts"])
    return True
