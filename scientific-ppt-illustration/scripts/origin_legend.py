# SPDX-License-Identifier: MIT
"""Place an Origin legend against actual curve ink, including symbols and error bars."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageChops


def policy(spec):
    if not isinstance(spec, dict) or spec.keys() - {
        "corner",
        "regions",
        "edge_only",
        "columns",
        "order",
    }:
        raise ValueError("Invalid legend_policy")
    corner = spec.get("corner", "top-right")
    if corner not in ("top-left", "top-right", "bottom-left", "bottom-right"):
        raise ValueError("Specify a legend corner")
    if type(spec.get("edge_only", True)) is not bool:
        raise ValueError("edge_only must be boolean")
    columns = spec.get("columns", "auto")
    if columns != "auto" and (type(columns) is not int or not 1 <= columns <= 12):
        raise ValueError("Use auto or 1..12 legend columns")
    order = spec.get("order", "series")
    if order not in ("series", "reverse") and not (
        isinstance(order, list)
        and order
        and all(isinstance(v, str) and v for v in order)
        and len(set(order)) == len(order)
    ):
        raise ValueError("Use series, reverse or a permutation of series identities")
    regions = spec.get("regions", [])
    if not isinstance(regions, list):
        raise TypeError("Specify a list of reserved legend regions")
    for region in regions:
        if (
            not isinstance(region, dict)
            or set(region) != {"role", "box"}
            or region["role"]
            not in ("peak", "event", "label", "inset", "scale", "reaction", "sample")
        ):
            raise ValueError("Indicate why the region must stay clear")
        box = region["box"]
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(type(n) in (int, float) and 0 <= n <= 1 for n in box)
            or box[0] >= box[2]
            or box[1] >= box[3]
        ):
            raise ValueError("Supply normalized left, top, right, bottom")
    return spec


def legend_rows(item, text):
    """Read only linked Origin rows. Exclude error plots from the legend."""
    plots = item.get("xy_plots", [])
    ids = [row["index"] + 1 for row in plots]
    spec = item.get("legend_policy", {})
    order = spec.get("order", "series")
    columns = spec.get("columns", "auto")
    required = columns != "auto" or order != "series"
    matches = re.findall(r"\\[lL]\((\d+)\)\s+%\(\1\)", text)
    plain = re.sub(r"\\[lL]\((\d+)\)\s+%\(\1\)", "", text).strip()
    if (
        not ids
        or item.get("template")
        or item.get("drawing")
        or plain
        or sorted(map(int, matches)) != ids
    ):
        if required:
            raise ValueError(
                "Legend columns and order require standard linked XY entries"
            )
        return None
    if isinstance(order, list):
        names = item.get("series", [])
        if (
            len(names) != len(ids)
            or len(names) != len(order)
            or set(names) != set(order)
        ):
            raise ValueError(
                "Legend order must list every distinct series exactly once"
            )
        lookup = dict(zip(names, ids, strict=True))
        ids = [lookup[k] for k in order]
    elif order == "reverse":
        ids.reverse()
    if columns != "auto" and columns > len(ids):
        raise ValueError("More legend columns than series")
    return [rf"\l({i}) %({i})" for i in ids]


def legend_text(rows, count):
    return "\n".join(
        "    ".join(rows[i : i + count]) for i in range(0, len(rows), count)
    )


def ink_mask(image):
    """Keep pale traces as obstacles on a light, nearly solid background."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    # Sample the interior sparsely to avoid a large sort for repeated probes.
    bg = np.median(rgb[::8, ::8], axis=(0, 1))
    return np.abs(rgb - bg).max(axis=2) > 1


def best_position(mask, width, height, *, rules=None):
    h, w = mask.shape
    pad = max(2, round(min(w, h) * 0.016))
    if width <= 0 or height <= 0 or width + 4 * pad > w or height + 4 * pad > h:
        return None
    spec = policy(rules) if rules is not None else {}
    avoid = [
        (r["box"][0] * w, r["box"][1] * h, r["box"][2] * w, r["box"][3] * h)
        for r in spec.get("regions", [])
    ]
    corner = spec.get("corner", "top-right")
    edge_only = spec.get("edge_only", rules is not None)
    integral = np.pad(mask.astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))

    def score(x, y):
        a, b = x - pad, y - pad
        c, d = x + width + pad, y + height + pad
        if any(
            a < r and l < c and b < bottom and top < d for l, top, r, bottom in avoid
        ):
            return None
        hits = integral[d, c] - integral[d, a] - integral[b, c] + integral[b, a]
        # Prefer top corners, then the remaining edges, when ink counts tie.
        dx = min(x, w - width - x) / w
        dy = min(y, h - height - y) / h
        if edge_only and min(dx, dy) > 0.10:
            return None
        bias_x = (w - x - width if corner.endswith("right") else x) / w
        bias_y = (h - y - height if corner.startswith("bottom") else y) / h
        return int(hits), dx + dy + 0.02 * bias_y + 0.001 * bias_x, x, y

    candidates = (
        score(int(x), int(y))
        for x in np.linspace(2 * pad, w - width - 2 * pad, 21)
        for y in np.linspace(2 * pad, h - height - 2 * pad, 21)
    )
    choice = min((s for s in candidates if s is not None), default=None)
    if choice is None:
        return None
    hits, _, left, top = choice
    return left, top, hits


def _clear(mask, box, rules):
    h, w = mask.shape
    x, y, r, b = box
    if not 0 <= x < r <= w or not 0 <= y < b <= h:
        return False
    pad = max(2, round(min(w, h) * 0.016))
    if rules is not None and rules.get("edge_only", True) and min(x/w, y/h, 1-r/w, 1-b/h) > 0.1:
        return False
    for region in (rules or {}).get("regions", []):
        l, t, right, bottom = region["box"]
        if x-pad < right*w and r+pad > l*w and y-pad < bottom*h and b+pad > t*h:
            return False
    return not mask[max(0, y-pad):b+pad, max(0, x-pad):r+pad].any()


def _footprint(hidden, shown, rect, left, top):
    """Union the rendered glyphs with the native rectangle, including blank gaps."""
    if hidden.size != shown.size:
        raise ValueError("Page moved during Origin legend measurement")
    changed = ImageChops.difference(hidden, shown).getbbox()
    if not changed:
        return None
    return (min(changed[0], rect[0])-left, min(changed[1], rect[1])-top,
            max(changed[2], rect[2])-left, max(changed[3], rect[3])-top)


def _move(op, x, y):
    # The first assignment can detach an automatic corner anchor.
    for _ in range(2):
        op.lt_exec(f"legend.left={x};legend.top={y};doc -uw;")
        if abs(op.lt_float("legend.left")-x) <= 3 and abs(op.lt_float("legend.top")-y) <= 3:
            return True
    return False


def _layouts(item, original, rows):
    rules = item.get("legend_policy", {})
    columns = rules.get("columns", "auto")
    if not rows:
        yield original, None
        return
    if columns != "auto":
        yield legend_text(rows, columns), columns
        return
    if "order" not in rules:
        # Preserve an existing wrap/order whenever it fits, including after a reframe.
        yield original, max(len(re.findall(r"\\[lL]\(", line)) for line in original.splitlines())
        rows = [rf"\l({i}) %({i})" for i in re.findall(r"\\[lL]\((\d+)\)", original)]
    for count in range(1, min(4, len(rows))+1):
        text = legend_text(rows, count)
        if text != original or "order" in rules:
            yield text, count


def _probe(op, graph, item, folder):
    from math import ceil, floor

    n = op.lt_float
    legend = graph[0].label("Legend")
    original = legend.text.replace("\r\n", "\n")
    rows = legend_rows(item, original)
    rules = item.get("legend_policy")
    if rules is not None:
        policy(rules)
    pt = legend.get_float("fsize")
    old = int(n("layer.unit"))
    op.lt_exec("layer.unit=1;doc -uw;")
    x, y, w, h = [n("layer." + k) / 100 for k in ("left", "top", "width", "height")]
    pw, ph = n("page.width"), n("page.height")
    if min(w, h, pw, ph, pt) <= 0:
        raise ValueError("Invalid legend geometry")

    def render(key):
        path = folder / f"{key}.png"
        graph.save_fig(str(path), width=1600)
        with Image.open(path) as im:
            return im.convert("RGB")

    op.lt_exec("legend.show=0;doc -uw;")
    hidden = render("hidden")
    op.lt_exec(f"legend.show=1;layer.unit={old};doc -uw;")
    sx, sy = hidden.width / pw, hidden.height / ph
    left, top = round(hidden.width*x), round(hidden.height*y)
    mask = ink_mask(hidden.crop((left, top, round(hidden.width*(x+w)), round(hidden.height*(y+h)))))

    def geometry():
        a, b, width, height = [n("legend."+k) for k in ("left", "top", "width", "height")]
        if min(width, height) <= 0:
            raise ValueError("Invalid legend dimensions")
        return floor(a*sx), floor(b*sy), ceil((a+width)*sx), ceil((b+height)*sy)

    def verify(key):
        shown = render(key)
        box = _footprint(hidden, shown, geometry(), left, top)
        return box if box and _clear(mask, box, rules) else None

    attempts = 0
    for text, columns in _layouts(item, original, rows):
        if legend.text.replace("\r\n", "\n") != text:
            legend.text = text
            op.lt_exec("doc -uw;")
        if not attempts and text == original and "corner" not in (rules or {}):
            box = verify("original")
            if box:
                return text, columns, pt, None, box, attempts
        attempts += 1
        a, b, r, bottom = geometry()
        pos = best_position(mask, r-a, bottom-b, rules=rules)
        if not pos or pos[2]:
            continue
        target = round((left+pos[0])/sx), round((top+pos[1])/sy)
        if _move(op, *target):
            box = verify(attempts)
            if box:
                return text, columns, pt, target, box, attempts
    return None, None, pt, None, None, attempts


def arrange(op, graph, item, project):
    """Probe on unsaved state, then replay only a verified clear placement."""
    from origin_native import reopen

    graph.activate()
    graph[0].activate()
    if not graph[0].label("Legend") or op.lt_float("legend.show") != 1:
        return graph
    name = graph.name
    if not op.save(str(project)):
        raise ValueError("Cannot save graph before legend measurement")
    # expGraph records temporary filenames. Always discard every probe, even on failure.
    try:
        with TemporaryDirectory(dir=project.parent) as folder:
            text, columns, pt, target, box, attempts = _probe(op, graph, item, Path(folder))
    finally:
        graph = reopen(op, project, name)
    legend = graph[0].label("Legend")
    if not box:
        item["legend_check"] = {"status": "no clear position, original retained for review",
                                "attempts": attempts}
        return graph
    if legend.text.replace("\r\n", "\n") != text:
        legend.text = text
        op.lt_exec("doc -uw;")
    if target and not _move(op, *target):
        raise ValueError("Origin refused legend position")
    if legend.text.replace("\r\n", "\n") != text or not abs(legend.get_float("fsize")-pt) <= .01:
        raise ValueError("Legend links or font size changed")
    if columns is not None:
        item.update(legend_tokens=text, legend_columns=columns)
    item["legend_check"] = {
        "status": "clear", "ink_pixels": 0, "attempts": attempts,
        "left": op.lt_float("legend.left"), "top": op.lt_float("legend.top"),
        "rendered_box_px": list(box), "legend_pt": pt,
    }
    return graph
