# SPDX-License-Identifier: MIT
"""Reconstruct an annotated raster schematic as editable, source-bound shapes."""

import argparse
import json
import re
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_pptx import validate_delivery_mode
from drawingml import finite_numbers
from native_scripts import scientific_segments
from PIL import Image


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


def flat_objects(source):
    """Recover only exact, separated solid primitives on opaque white."""
    from PIL import ImageChops, ImageDraw

    data = source.read_bytes()
    with Image.open(BytesIO(data)) as image:
        if image.format != "PNG" or image.is_animated or image.width * image.height > 8_000_000:
            raise ValueError("Use an annotated plan for large, animated or non-PNG artwork")
        rgb = image.convert("RGB")
        if len(rgb.getcolors(65) or []) not in range(2, 66):
            raise ValueError("Use an annotated plan for textured or empty artwork")
        if image.convert("RGBA").getchannel("A").getextrema() != (255, 255):
            raise ValueError("Use an annotated plan for transparency")
    info = describe(data)
    if any(rgb.getpixel(pt) != (255, 255, 255) for pt in
           [(0, 0), (0, rgb.height-1), (rgb.width-1, 0), (rgb.width-1, rgb.height-1)]):
        raise ValueError("Automatic reconstruction requires a white background")
    # Use connected components so repeated fills can still be edited separately.
    import numpy as np
    from scipy.ndimage import label, find_objects

    pixels = np.asarray(rgb)
    labels, count = label(np.any(pixels != 255, axis=2), structure=np.ones((3, 3)))
    if not 1 <= count <= 256:
        raise ValueError("Use an annotated plan for empty or complex artwork")
    objects = []
    for index, (ys, xs) in enumerate(find_objects(labels), 1):
        w, h = xs.stop - xs.start, ys.stop - ys.start
        crop = rgb.crop((xs.start, ys.start, xs.stop, ys.stop))
        color = crop.getpixel((w // 2, h // 2))
        if min(w, h) < 6 or color == (255, 255, 255):
            raise ValueError("Small or hollow components require annotation")
        expected = Image.new("RGB", crop.size, color)
        kind = "rect"
        if ImageChops.difference(crop, expected).getbbox():
            expected = Image.new("RGB", crop.size, "white")
            ImageDraw.Draw(expected).ellipse((0, 0, w-1, h-1), fill=color)
            if ImageChops.difference(crop, expected).getbbox():
                raise ValueError("Unrecognized pixels require an annotated object plan")
            kind = "ellipse"
        objects.append({"kind": kind, "id": f"component-{index}",
                        "box_px": [xs.start, ys.start, w, h], "fill": bytes(color).hex().upper()})
    return {"source": source.name, "sha256": info["sha256"], "width_mm": 160,
            "objects": objects}


def _box(box, limit):
    if not isinstance(box, list) or len(box) != 4:
        raise ValueError("Give left, top, width, height in source pixels")
    finite_numbers(box, "box_px")
    x, y, w, h = box
    l, t, width, height = limit
    if min(w, h) <= 0 or x < l or y < t or x + w > l + width or y + h > t + height:
        raise ValueError("Box outside source region")
    return box


def _bounded_path(commands, region):
    from pptx_primitives import transform_path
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
    l, t, w, h = region

    def inside(p):
        return l <= p[0] <= l+w and t <= p[1] <= t+h

    def split(op, pts, depth=0):
        # de Casteljau subdivision preserves the curve and its tangents. Only
        # emit subcurves whose entire control hull fits the source region.
        if not inside(pts[0]) or not inside(pts[-1]):
            raise ValueError("Path outside source region")
        if all(map(inside, pts[1:-1])):
            return [[op, *(v for pair in pts[1:] for v in pair)]]
        if depth >= 12:
            raise ValueError("Path outside source region or unresolved boundary")
        left, right = [pts[0]], [pts[-1]]
        while len(pts) > 1:
            pts = [((a+c)/2, (b+d)/2) for (a,b), (c,d) in zip(pts, pts[1:])]
            left.append(pts[0])
            right.append(pts[-1])
        return split(op, left, depth+1) + split(op, right[::-1], depth+1)

    bounded = []
    start = current = None
    for command in commands:
        op, *coords = command
        if op == "Z":
            current = start
            bounded.append(command)
            continue
        pts = list(zip(coords[::2], coords[1::2], strict=True))
        if op == "M":
            start = pts[0]
        if op in ("Q", "C") and current is not None and not all(map(inside, pts)):
            bounded.extend(split(op, [current, *pts]))
        else:
            bounded.append(command)
        current = pts[-1]
    points = [
        pair
        for _, *values in bounded
        for pair in zip(values[::2], values[1::2], strict=True)
    ]
    if len(set(points)) < 2 or not any(c[0] in ("L", "C", "Q") for c in commands):
        raise ValueError("Empty path")
    x, y = zip(*points, strict=True)
    if min(x) < l or max(x) > l + w or min(y) < t or max(y) > t + h:
        raise ValueError("Path outside source region")
    return bounded, [min(x), min(y), max(x) - min(x), max(y) - min(y)]


def _points(commands, region):
    return _bounded_path(commands, region)[1]


def _surface(item):
    """Bilinear placement on a convex, author-defined screen patch, back to front."""
    keys = {"id", "role", "kind", "corners_px", "diameters_px", "colors", "appearance"}
    corners, sizes, colors = (item.get(k) for k in ("corners_px", "diameters_px", "colors"))
    if (item.keys() - keys or not isinstance(item.get("id"), str) or not item["id"].strip()
            or not isinstance(corners, list) or len(corners) != 4
            or not all(isinstance(pt, list) and len(pt) == 2 for pt in corners)
            or not isinstance(sizes, list) or len(sizes) != 2
            or not isinstance(colors, list) or len(colors) < 2
            or not all(isinstance(row, list) and len(row) >= 2 for row in colors)):
        raise ValueError("surface requires four corners, two diameters and explicit rows of RGB colors")
    finite_numbers([v for pt in corners for v in pt] + sizes, "surface")
    turns = []
    for i, (x, y) in enumerate(corners):
        a, b = corners[i-1]
        c, d = corners[(i+1) % 4]
        turns.append((x-a)*(d-y) - (y-b)*(c-x))
    if min(sizes) <= 0 or min(turns) <= 0 <= max(turns):
        raise ValueError("Use positive diameters and a convex surface in perimeter order")
    # Corners are the outermost sphere centers, not the silhouette of a substrate.
    for r, row in enumerate(colors):
        v = r / (len(colors)-1)
        diameter = (1-v)*sizes[0] + v*sizes[1]
        for c, rgb in enumerate(row):
            u = c / (len(row)-1)
            weights = ((1-u)*(1-v), u*(1-v), u*v, (1-u)*v)
            xy = [sum(pt[k]*w for pt, w in zip(corners, weights)) for k in (0, 1)]
            yield {"id": f"{item['id']}/{r}/{c}", "role": item.get("role", "surface_site"),
                   "kind": "sphere", "fill": rgb, "appearance": item.get("appearance", "polished_surface"),
                   "box_px": [xy[0]-diameter/2, xy[1]-diameter/2, diameter, diameter]}


def expand_objects(objects):
    for item in objects:
        if isinstance(item, dict) and item.get("kind") == "surface":
            yield from _surface(item)
        else:
            yield item


def _fill(value):
    from edit_native import _rgb
    from pptx_primitives import gradient
    if not isinstance(value, dict):
        return _rgb(value, "fill")
    stops, angle = value.get("stops"), value.get("angle", 0)
    if (value.keys() - {"stops", "angle"} or not isinstance(stops, list) or len(stops) < 2
            or not all(isinstance(stop, list) and len(stop) == 3 for stop in stops)):
        raise ValueError("Provide gradient stops [position %, RGB, opacity %]")
    finite_numbers([angle] + [x for pos, _, alpha in stops for x in (pos, alpha)], "gradient")
    if not any(alpha > 0 for _, _, alpha in stops):
        raise ValueError("Entirely invisible fill")
    return gradient([(pos, _rgb(rgb, "stop"), alpha) for pos, rgb, alpha in stops], angle)


def _text(canvas, item, box):
    from edit_native import _rgb
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    text, pt = item.get("text"), item.get("size_pt")
    finite_numbers([pt], "size_pt")
    if (
        not isinstance(text, str)
        or not text.strip()
        or any(ord(c) < 32 for c in text)
        or not 1 <= pt <= 4000
        or type(item.get("bold", False)) is not bool
        or type(item.get("italic", False)) is not bool
        or any("{" in part or "}" in part for part, _ in scientific_segments(text))
    ):
        raise ValueError(
            "Give a single-line label with valid native script markers and size_pt"
        )
    family = item.get("font_name")
    if "font_name" in item and (
        not isinstance(family, str) or not family.strip() or family != family.strip()
        or len(family) > 255 or any(ord(c) < 32 or ord(c) == 127 for c in family)
    ):
        raise ValueError("A supplied label font_name must be a nonempty font family name")
    if item.get("role") == "equation":
        text = re.sub(r"(?<![A-Za-z0-9])([A-Za-z])_([a-zA-Z0-9])(?![A-Za-z0-9])",
                      lambda m: m[1] + "_{" + m[2] + "}", text)
    shape = canvas.text(
        item["id"], text, *box, pt, _rgb(item.get("color", "203946"), "color"),
        text_rotation=item.get("rotation", 0), italic=item.get("italic", False), font_name=family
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


def _draw(canvas, item, region, scale, source, folder, binding=None, light_from=None):
    from edit_native import _rgb, set_semantic_metadata
    from pptx.util import Pt
    from pptx_primitives import U, el, paint, transform_path
    if not isinstance(item, dict) or any(
        not isinstance(item.get(k), str) or not item[k].strip() for k in ("id", "kind")
    ):
        raise ValueError("Each object needs an id and kind")
    kind, name = item["kind"], item["id"]
    if kind not in {"label", "path", "rect", "ellipse", "sphere", "image"}:
        raise ValueError("Choose label, path, rect, ellipse, sphere, surface or image for schematic artwork")
    allowed = {"id", "kind", "role"}
    if kind == "label":
        allowed.update({"box_px", "text", "size_pt", "color", "bold", "rotation", "italic", "font_name"})
    elif kind == "sphere":
        allowed.update({"box_px", "fill", "appearance"})
    elif kind == "image":
        allowed.update({"box_px", "asset", "sha256"})
    else:
        allowed.update({"fill", "stroke", "width_pt"})
        allowed.update({"path_px", "arrow", "dash", "line_join"} if kind == "path" else {"box_px"})
    role = item.get("role", kind)
    if item.keys() - allowed or not isinstance(role, str) or not role.strip():
        raise ValueError(f"{name}: invalid {kind} fields")
    if kind == "path":
        commands, src = _bounded_path(item.get("path_px"), region)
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
    elif kind == "sphere":
        from projected_illustration import sphere
        x, y, w, h = box
        if w != h:
            raise ValueError("Use a square box for a sphere")
        if item.get("appearance")=="flat":
            shape=canvas.ellipse(name,x,y,w,h,_rgb(item.get("fill"),"sphere"))
        else:
            shape = sphere(canvas, name, x+w/2, y+h/2, w/2, _rgb(item.get("fill"), "sphere"),
                       gloss=False, appearance=item.get("appearance", "atom"), light_from=light_from)
        shape.name = name
    elif kind == "image":
        if not isinstance(item.get("asset"), str) or not item["asset"].strip():
            raise ValueError("Supply a local rendered component asset")
        data = (folder / item["asset"]).read_bytes()
        info = describe(data)
        if info["sha256"] != item.get("sha256") or info["sha256"] == source:
            raise ValueError("Use a distinct, fingerprinted local render")
        w, h = info["size_px"]
        if abs(box[2]*h / (box[3]*w) - 1) > .01:
            raise ValueError("Rendered component would be distorted")
        shape = canvas.slide.shapes.add_picture(BytesIO(data), *(round(v*U) for v in box))
        shape.name = name
    else:
        fill = _fill(item["fill"]) if "fill" in item else None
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
                commands,
                scale=scale,
                origin=(-region[0] * scale, -region[1] * scale),
            )
            if (fill and path[-1][0] != "Z") or (arrow and path[-1][0] == "Z"):
                raise ValueError("Close filled paths and keep arrows open")
            shape = canvas.path(name, path, fill, stroke, width)
            if "dash" in item:
                if not stroke or item["dash"] not in ("dash", "dot", "dashDot", "lgDash"):
                    raise ValueError("Invalid stroked path dash")
                shape._element.spPr.ln.append(el("prstDash", val=item["dash"]))
            if "line_join" in item:
                join = item["line_join"]
                if not stroke or join not in ("miter", "round", "bevel"):
                    raise ValueError("line_join requires a stroke and miter, round or bevel")
                shape._element.spPr.ln.append(el(join, **({"lim": 400000} if join == "miter" else {})))
            if arrow:
                shape._element.spPr.ln.append(el("tailEnd", type="triangle"))
        elif kind == "ellipse":
            shape = canvas.ellipse(name, *box, fill, stroke, width)
        else:
            shape = paint(canvas.rect(name, *box, fill), fill, stroke, width)
    set_semantic_metadata(
        shape, {"id": name, "role": role, "source_sha256": source, "source_box_px": src, **(binding or {})}
    )
    return {"annotation": item, "shape_id": shape.shape_id, "source_box_px": src}


def visual_risks(items):
    """Review prompts, never a conclusion about chemistry or an aesthetics score."""
    from collections import Counter
    risks = []
    flat = Counter(tuple(obj["box_px"][2:]) for obj in items
                   if obj.get("kind") == "ellipse" and obj.get("box_px") and isinstance(obj.get("fill"), str))
    repeated = sum(count for count in flat.values() if count >= 12)
    if repeated:
        risks.append({"risk": "repeated_flat_ellipses", "count": repeated,
                      "check": "Compare with the reference: preserve flat symbols when already flat; only reproduce depth or shading visibly present in the source."})
    for item in items:
        if item.get("kind") == "label" and item.get("role") != "equation" and re.search(
                r"(?<!\w)[a-zA-Z]_[a-zA-Z0-9](?!\w)", item.get("text", "")):
            risks.append({"risk": "literal_script_marker", "id": item["id"],
                          "check": "Review as an identifier or use explicit braced scientific indices."})
    # Only compare named schematic layers. A free particle need not be on a face.
    for layer in items:
        commands = layer.get("path_px", [])
        if (layer.get("kind") != "path" or not commands or commands[-1][0] != "Z"
                or not all(cmd[0] in ("M", "L") for cmd in commands[:-1])):
            continue
        prefix = re.fullmatch(r"(.+)[_/](plane|substrate|surface)", layer["id"])
        if not prefix:
            continue
        points = [cmd[1:] for cmd in commands[:-1]]
        edges = list(zip(points, points[1:] + points[:1]))
        outside = []
        sites = re.compile(re.escape(prefix[1]) + r"[_/](?:ball|site|bead)[_/]")
        for site in items:
            if site.get("kind") not in ("ellipse", "sphere") or not sites.match(site.get("id", "")):
                continue
            x, y, w, h = site["box_px"]
            x, y = x+w/2, y+h/2
            if any(min(a,c) <= x <= max(a,c) and min(b,d) <= y <= max(b,d)
                   and abs((x-a)*(d-b)-(y-b)*(c-a)) < 1e-6 for (a,b),(c,d) in edges):
                continue
            hits = sum((b > y) != (d > y) and x < a + (y-b)*(c-a)/(d-b)
                       for (a,b),(c,d) in edges)
            if hits % 2 == 0:
                outside.append(site["id"])
        if outside:
            risks.append({"risk": "site_centers_outside_face", "id": layer["id"],
                          "count": len(outside), "examples": outside[:4]})
    # Compare translated multi-label motifs. Shared controls can be intentional.
    panels = {}
    for item in items:
        if item.get("kind") != "label" or not item.get("box_px"):
            continue
        prefix = re.fullmatch(r"(.+)[_/][0-9]+", item["id"])
        if prefix:
            panels.setdefault(prefix[1], []).append(item)
    signatures = {}
    for name, labels in panels.items():
        if len(labels) < 4:
            continue
        x0 = min(item["box_px"][0] for item in labels)
        y0 = min(item["box_px"][1] for item in labels)
        key = tuple(sorted((o["text"], o["box_px"][0]-x0, o["box_px"][1]-y0) for o in labels))
        if key in signatures:
            risks.append({"risk": "repeated_label_layout", "panels": [signatures[key], name],
                          "check": "Verify intentional controls and independent reaction paths."})
        signatures[key] = name
    return risks


def _visible_tone(source_rgb, preview_rgb, background):
    """Use one source-defined mask on both already registered native-resolution crops."""
    from PIL import ImageChops, ImageStat

    bg=tuple(bytes.fromhex(background))
    delta=ImageChops.difference(source_rgb,Image.new("RGB",source_rgb.size,bg))
    r,g,b=delta.split()
    # Fixed display-code tolerance treats near-paper antialiasing as background.
    mask=ImageChops.lighter(ImageChops.lighter(r,g),b).point([0]*13+[255]*243)
    measured=mask.histogram()[255]
    total=source_rgb.width*source_rgb.height
    observation={"status":"observed" if measured else "no_source_pixels_above_threshold",
                 "mask":"source max-channel distance from declared background > 12; same source pixels in preview",
                 "background_rgb":background,"region_pixels":total,"sample_pixels":measured,
                 "excluded_pixels":total-measured}
    if measured:
        before=ImageStat.Stat(source_rgb,mask).mean
        after=ImageStat.Stat(preview_rgb,mask).mean
        observation.update(source_mean_rgb=[round(c,2) for c in before],
                           preview_mean_rgb=[round(c,2) for c in after],
                           preview_minus_source_mean_rgb=[round(b-a,2) for a,b in zip(before,after)])
    return observation


def compare_regions(source, preview, region, regions=None, *, tone_regions=None, _on_region=None):
    """Locate missing or displaced visual mass on aligned images. No automatic acceptance."""
    from PIL import ImageChops, ImageStat
    from reference_scene import compare_composition
    if tone_regions is not None:
        if not isinstance(tone_regions,dict) or not 1<=len(tone_regions)<=64 or not regions:
            raise ValueError("Select 1..64 existing named review regions with explicit background RGB")
        if any(k not in regions or not isinstance(v,str) or not re.fullmatch(r"[0-9a-fA-F]{6}",v)
               for k,v in tone_regions.items()):
            raise ValueError("Unknown tone review region or invalid six-digit background RGB")
        x0,y0=region[:2];work=0
        for key in tone_regions:
            l,t,w,h=_box(regions[key],region)
            cols=round(l-x0+w)-round(l-x0);rows=round(t-y0+h)-round(t-y0)
            if cols<1 or rows<1:raise ValueError("Requested tone region has no registered pixels")
            work+=cols*rows
            if work>16_777_216:raise ValueError("Selected tone regions exceed the 16,777,216 registered-pixel budget")
    with Image.open(source) as ref, Image.open(preview) as png:
        x, y, w, h = region
        _box(region, [0, 0, *ref.size])
        if abs(png.width*h/(png.height*w)-1) > .01:
            raise ValueError("Preview aspect differs from source region")
        from compare_reference import white_rgb
        size = (max(1, round(w)), max(1, round(h)))
        original = white_rgb(ref.crop((x, y, x+w, y+h))).resize(size)
        rendered = white_rgb(png).resize(size, Image.Resampling.LANCZOS)
    if not regions:
        regions = {f"row{r+1}-col{c+1}": [x+c*w/4, y+r*h/4, w/4, h/4]
                   for r in range(4) for c in range(4)}
    rows = []
    for key, box in regions.items():
        l, t, width, height = _box(box, region)
        bounds = tuple(round(v) for v in (l-x, t-y, l-x+width, t-y+height))
        if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
            continue
        a, b = original.crop(bounds), rendered.crop(bounds)
        diff = sum(ImageStat.Stat(ImageChops.difference(a, b)).mean)/3
        contrast, actual = [ImageStat.Stat(im.convert("L")).stddev[0] for im in (a, b)]
        rows.append({"region": key, "box_px": box, "mean_abs_rgb_0_255": round(diff, 2),
                     "source_luma_sd": round(contrast, 2), "preview_luma_sd": round(actual, 2),
                     "composition": compare_composition(a, b),
                     "possible_detail_loss": contrast >= 10 and actual < .5 * contrast})
        if _on_region is not None:
            _on_region(key,box,a,b)
        if tone_regions and key in tone_regions:
            rows[-1]["visible_tone"]=_visible_tone(a,b,tone_regions[key].upper())
    return sorted(rows, key=lambda row: -row["mean_abs_rgb_0_255"])


def component_operations(items, groups):
    """Translate approved basic object IDs to existing native edit operations."""
    if not isinstance(groups, list):
        raise ValueError("component_groups must be a list")
    positions = {item["id"]: i for i, item in enumerate(items)}
    used, names, operations = set(), set(), []
    for group in groups:
        if not isinstance(group, dict) or set(group) != {"name", "members"}:
            raise ValueError("Supply a group name and explicit member IDs")
        name, members = group["name"], group["members"]
        if (not isinstance(name, str) or not name.strip() or name != name.strip()
                or name in names or name in positions):
            raise ValueError("Use a unique component group name")
        if (not isinstance(members, list) or len(members) < 2
                or any(not isinstance(k, str) or k not in positions for k in members)
                or len(set(members)) != len(members) or used.intersection(members)):
            raise ValueError("Use distinct, existing component members in one group only")
        indices = [positions[k] for k in members]
        if max(indices) - min(indices) + 1 != len(indices):
            raise ValueError("Component members must be contiguous in stacking order")
        used.update(members)
        names.add(name)
        operations.append({"slide": 1, "group": {"name": name, "members": [
            {"name": key, "semantic_id": key} for key in members]}})
    return operations


def checked_label_map(required, *, scene=False):
    if not isinstance(required,dict) or not required or any(
        not isinstance(s,str) or not s.strip() for pair in required.items() for s in pair
    ):
        raise ValueError("required_labels must map object IDs to exact nonempty native text")
    if scene and (len(required)>128 or any(len(k)>128 or len(v)>2048 for k,v in required.items())
                  or sum(map(len,required.values()))>8192):
        raise ValueError("Reviewed Scene IR label list exceeds its bounded scope")
    return required


def verify_required_labels(deck, required, source_hash, *, scene=False):
    """Verify actual saved text; neither IDs nor this check prove visibility."""
    from edit_native import read_inventory
    checked_label_map(required,scene=scene)
    return verify_saved_label_rows(read_inventory(deck,slide=1)["slides"][0]["shapes"],required,source_hash,scene=scene)


def verify_saved_label_rows(rows,required,source_hash,*,scene=False):
    checked_label_map(required,scene=scene)
    if scene and (not isinstance(source_hash,str) or len(source_hash)!=64
                  or any(c not in '0123456789abcdef' for c in source_hash)):
        raise ValueError('A Scene IR label check needs the exact saved scene digest')
    key_field='scene_id' if scene else 'id';by_id={k:[] for k in required}
    for row in rows:
        key=row['metadata'].get(key_field)
        if isinstance(key,str) and key in by_id:by_id[key].append(row)
    for key,text in required.items():
        hits=by_id[key]
        if (len(hits)!=1 or hits[0]["group"] or hits[0]["text"]!=text
                or hits[0]["metadata"].get("source_sha256")!=source_hash
                or (scene and (hits[0]['type']!='sp' or hits[0]['metadata'].get('scene_type')!='text'))):
            raise ValueError(f"Required native label missing, ambiguous or changed: {key}")
    return {"verified_ids":list(required),"visibility":"requires_visual_review",
            **({'identity':'source_bound_scene_text'} if scene else {})}


def reconstruct(config, output, *, spec=None, scene=None, candidates=None, _get_review_app=None):
    from edit_native import EMU_PER_MM, read_inventory
    from pptx_primitives import Canvas, U
    config, output = Path(config), Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if spec is None:
        spec = json.loads(config.read_text("utf-8-sig"))
    if (
        not isinstance(spec, dict)
        or set(spec)
        - {"source", "sha256", "width_mm", "objects", "region_px", "embed_reference",
           "delivery_mode", "require_split", "visual_review", "review_regions", "preview_layout", "style_policy",
           "component_groups", "required_labels"}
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
    if "preview_layout" in spec and type(spec["preview_layout"]) is not bool:
        raise ValueError("preview_layout must be boolean")
    if requested_mode == "Rendered":
        raise ValueError("Rendered-only delivery is not a reconstruction")
    path = config.parent / spec["source"]
    data = path.read_bytes()
    info = describe(data)
    if info["sha256"] != spec.get("sha256"):
        raise ValueError("Confirm annotations against this exact image sha256")
    full = [0, 0, *info["size_px"]]
    region = _box(spec.get("region_px", full), full)
    regions = spec.get("review_regions", {})
    if not isinstance(regions, dict):
        raise ValueError("review_regions must map names to source boxes")
    for box in regions.values():
        _box(box, region)
    width = spec.get("width_mm")
    finite_numbers([width], "width_mm")
    if width <= 0:
        raise ValueError("width_mm must be positive")
    scale = width * EMU_PER_MM / U / region[2]
    from reference_style import resolve_objects, source_style, inspect_native_paint
    if scene is None:
        spec,scene=resolve_objects(spec,path,info['size_px'])
    style=scene.get('style_policy') or source_style(path,spec.get('style_policy'))
    canvas = Canvas(region[2] * scale, region[3] * scale, portable=True)
    bindings = {key: {"anchor_id": node} for key, node in scene.get("anchors", {}).items()}
    for field in scene.get("particle_fields", []):
        field_id = field["id"]
        for i in range(field["count"]):
            bindings[f"{field_id}/{i}"] = {"particle_field": field_id, "schematic": True}
    for name, edge_id in scene.get("trail_links", {}).items():
        bindings[name] = {"trail_for": edge_id, "schematic": True}
    for name, field in scene.get("linked_labels", {}).items():
        bindings[name]["relation_field"] = field
    for edge in scene.get("relations", []):
        bindings[edge["id"]] = {"relation": {k: edge[k] for k in ("source", "target", "type", "condition", "species", "step")
                                             if k in edge}}
    records = []
    seen = set()
    canvas.slide.shapes.turbo_add_enabled = True
    for item in expand_objects(spec["objects"]):
        records.append(_draw(canvas, item, region, scale, info["sha256"], config.parent,
                             bindings.get(item["id"]), scene.get("light_from")))
        if item["id"] in seen:
            raise ValueError("Choose distinct object IDs")
        seen.add(item["id"])
    items = [row["annotation"] for row in records]
    operations = component_operations(items, spec.get("component_groups", []))
    images = [obj["id"] for obj in items if obj["kind"] == "image"]
    mode = "Hybrid" if images else "Native"
    if images and (requested_mode != "Hybrid" or len(images) == len(items)):
        raise ValueError("A hybrid figure needs explicit Hybrid mode and editable components")
    if requested_mode and requested_mode != mode:
        raise ValueError("Hybrid requires an actual local rendered component")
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
        if operations:
            from edit_native import patch_pptx
            original = Path(temp) / "ungrouped.pptx"
            canvas.save(original)
            patch_pptx(original, target, operations)
        else:
            canvas.save(target)
        native_paint=inspect_native_paint(target,style)
        gate = validate_delivery_mode(target, mode, require_split=spec.get("require_split", False) or bool(images))
        errors = gate["errors"]
        if errors:
            raise ValueError(f"Invalid reconstruction: {errors}")
        index = read_inventory(target, slide=1)
        leaves = (row for row in index["slides"][0]["shapes"] if not row["group"])
        for record, row in zip(records, leaves, strict=True):
            if (
                row["shape_id"] != record["shape_id"]
                or row["metadata"].get("id") != record["annotation"]["id"]
            ):
                raise ValueError("Lost shape identity")
            record["bounds_emu"] = row["bounds_emu"]
        from reference_feedback import local_risks
        risks = visual_risks(items) + scene.get("risks", [])
        feedback = {"status": "not_run"}
        comparison = None
        host_review = None
        if spec.get("visual_review"):
            from preview_layout import review_drawing
            context = any(o.get("role") in ("decoration", "background") and
                          (o["kind"] != "rect" or isinstance(o.get("fill"), dict)) for o in items)
            drawing = {"region_px": region, "width_mm": width, "scene": scene,
                       "objects": records, "sha256": info["sha256"]}
            host_review = review_drawing(target, drawing, feedback,
                                         check_layout=spec.get("preview_layout", context),
                                         get_app=_get_review_app)
            if feedback["status"] == "applied":
                scene, records = drawing["scene"], drawing["objects"]
                items = [row["annotation"] for row in records]
                index["source_sha256"] = host_review["source_sha256"]
                risks = visual_risks(items) + scene.get("risks", [])
            if host_review.get("output_dir"):
                comparison = compare_regions(BytesIO(data), stage / "review/page-1.png", region, regions)
        if host_review is not None:native_paint=inspect_native_paint(target,style)
        layout = feedback.get("layout", {})
        if layout.get("before") and layout.get("status") != "applied":
            layout["status"] = "review"
            risks.append({"risk": "preview_occlusion", "objects": layout["before"]})
        sampled = feedback.get("candidate" if feedback["status"] == "applied" else "before", [])
        risks.extend(local_risks(items, sampled))
        for row in comparison or []:
            if row["composition"]["review"]:
                risks.append({"risk": "composition", "region": row["region"],
                              "check": row["composition"]["review"]})
        report = {
            "source": spec["source"],
            **info,
            "region_px": region,
            "review_regions": regions,
            "scene": scene,
            "scene_candidates": candidates,
            "style_policy":style,"native_style_gate":native_paint,
            "width_mm": width,
            "figure_sha256": index["source_sha256"],
            "reference_slide": 2 if spec.get("embed_reference") else None,
            "delivery_mode": mode,
            "workflow": "reference_figure_reconstruction",
            "delivery_status": "draft_pending_visual_review",
            "delivery_boundary": {"mode": mode, "native_objects": len(items)-len(images),
                                  "rendered_components": images, "reference_image_used": bool(spec.get("embed_reference"))},
            "native_editability": {
                "text": "editable" if any(o["kind"] == "label" for o in items) else "absent",
                "paths": "editable" if any(o["kind"] == "path" for o in items) else "absent",
                "arrows": "editable" if any(o.get("arrow") for o in items) else "absent",
                "reference_image": "embedded" if spec.get("embed_reference") else "none",
            },
            "rendered_components": images,
            "reference_image_used": bool(spec.get("embed_reference")),
            "split_editable": len(items) > 1 and not images,
            "powerpoint_validation": (
                host_review.get("powerpoint_reopen", "not_run") if host_review else "not_run"
            ),
            "powerpoint_review": host_review,
            "review_required": ["Compare exported slide with reference, panel by panel"],
            "quality_gate": {
                "semantic_decomposition": "explicit_object_plan",
                "reference_visual_comparison": "measured" if comparison else "not_run",
                "region_differences": comparison,
                "label_feedback": feedback,
                "visual_risks": risks,
                "scientific_fidelity": "requires_human_review",
                "unsupported_features": [
                    "automatic 3D/material reconstruction",
                    "automatic gradient, transparency, glow and texture recovery",
                    "automatic scientific or aesthetic acceptance",
                ],
            },
            "objects": records,
        }
        if operations:
            report["component_groups"] = spec["component_groups"]
        if "required_labels" in spec:
            report["required_labels"] = spec["required_labels"]
            report["quality_gate"]["native_labels"] = verify_required_labels(
                target, spec["required_labels"], info["sha256"])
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
                    "delivery_mode": result["delivery_mode"],
                    "delivery_status": result["delivery_status"],
                    "figure_sha256": result["figure_sha256"],
                    "objects": len(result["objects"]),
                }
            )
        )


if __name__ == "__main__":
    main()
