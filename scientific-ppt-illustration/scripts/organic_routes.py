# SPDX-License-Identifier: MIT
"""Plan editable synthetic routes and cycles at a fixed ChemDraw bond scale.

All geometry uses Canvas logical pixels. Only the ChemDraw boundary uses points.
Chemical identities, step directions and experimental annotations are supplied.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from functools import cache, lru_cache
from math import cos, isfinite, pi, sin, tan
from unicodedata import east_asian_width

from chemdraw_ole import add_chemdraw, shared
from font_metrics import resolve_font
from native_scripts import scientific_segments
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx_primitives import U, el

PT = 0.8
INK = "15191C"
MUTED = "41494E"


def _value(obj, key):
    value = obj.get(key, "")
    if not isinstance(value, str):
        raise TypeError(f"{key} must be text")
    return value.strip()


@lru_cache(maxsize=2)
def _font(bold):
    from PIL import ImageFont

    face = resolve_font(
        "Arial",
        fallback_families=("Liberation Sans", "DejaVu Sans"),
        style="Bold" if bold else "Regular",
    )
    return ImageFont.truetype(face.path, 100, index=face.index)


@lru_cache(maxsize=2048)
def _width(text, pt, bold):
    # Reserve full ems for CJK and full nominal advances for script runs.
    normal = "".join(t for t, _ in scientific_segments(text))
    latin = "".join(c for c in normal if east_asian_width(c) not in "WF")
    em = _font(bold).getlength(latin) / 100 + len(normal) - len(latin)
    return 4 + 1.07 * em * pt / PT


@dataclass(frozen=True)
class _Text:
    lines: tuple
    width: float
    pt: float
    bold: bool
    color: str
    formula: bool = False

    @property
    def height(self):
        return len(self.lines) * 1.4 * self.pt / PT


def _text(value, limit, pt, bold=False, color=INK, *, formula=False):
    lines = []
    for para in value.splitlines():
        # Break at words or CJK boundaries, never split a reagent, locant or index.
        line = ""
        for word in re.findall(r"\s+|[\u3000-\u9fff]|[^\s\u3000-\u9fff]+", para):
            new = line + word
            if line.strip() and _width(new.rstrip(), pt, bold) > limit:
                lines.append(line.strip())
                line = word.lstrip()
            else:
                line = new
        if line.strip():
            lines.append(line.strip())
    width = max((_width(s, pt, bold) for s in lines), default=0)
    return _Text(tuple(lines), width, pt, bold, color, formula)


def _put(canvas, name, block, x, top, left=False):
    for i, line in enumerate(block.lines):
        h = block.height / len(block.lines)
        make_text = canvas.formula_text if block.formula else canvas.text
        shape = make_text(
            f"{name}.{i + 1}",
            line,
            x if left else x - block.width / 2,
            top + i * h,
            block.width,
            h,
            block.pt,
            block.color,
        )
        frame = shape.text_frame
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        frame.margin_top = frame.margin_bottom = frame.margin_left = (
            frame.margin_right
        ) = 0
        frame.word_wrap = False
        for p in frame.paragraphs:
            p.alignment = PP_ALIGN.LEFT if left else PP_ALIGN.CENTER
            p.space_before = p.space_after = 0
            for r in p.runs:
                r.font.bold = block.bold


@dataclass(frozen=True)
class _Node:
    smiles: str
    kwargs: dict
    label: _Text
    w: float
    h: float
    padding: float
    text: _Text
    item: dict

    @property
    def width(self):
        return max(self.w + 2 * self.padding, self.label.width)

    @property
    def below(self):
        return self.h / 2 + (5 + self.label.height if self.label.lines else 0)


@dataclass
class _Plan:
    nodes: dict = field(default_factory=dict)
    arrows: dict = field(default_factory=dict)
    labels: list = field(default_factory=list)


def highlight_scheme(item, page, scheme):
    if "highlight_entity" not in item:
        return scheme
    entity = item["highlight_entity"]
    colors = page.get("_palette_colors", {})
    if not isinstance(entity, str) or entity not in colors:
        raise ValueError(f"Unknown highlight_entity {entity}")
    if not item.get("smiles") or not item.get("highlight"):
        raise ValueError("highlight_entity needs SMILES and explicit highlight atoms")
    return replace(scheme, accent=colors[entity][1:])


def _prepare(page, scheme):
    nodes = {}
    default_core = page.get("core")
    if default_core == "auto":
        from chemical_layout import common_core

        default_core = common_core(
            [
                item["smiles"]
                for item in page["nodes"]
                if "core" not in item and item.get("smiles")
            ]
        )
    for item in page["nodes"]:
        key = _value(item, "id")
        if not key or key in nodes:
            raise ValueError("Provide unique nonempty node ids")
        smiles = _value(item, "smiles")
        core = item.get("core", default_core)
        kwargs = {"scheme": highlight_scheme(item, page, scheme)}
        if core is not None:
            kwargs["core"] = core
        kwargs.update(
            hydrogens=tuple(item.get("hydrogens", ())),
            circled=tuple(item.get("circled", ())),
            near=tuple(item.get("near", ())),
            square_planar=tuple(item.get("square_planar", ())),
            rotation=item.get("rotation", page.get("rotation", 0)),
            abbreviations=tuple(
                item.get("abbreviations", page.get("abbreviations", []))
            ),
            highlight=tuple(item.get("highlight", [])),
            layout=item.get("layout", page.get("layout", "auto")),
        )
        content = _value(item, "text")
        if bool(content) == bool(smiles):
            raise ValueError(f"{key}: supply exactly one of text or smiles")
        padding = item.get("padding", 0)
        if type(padding) not in (int, float) or not isfinite(padding) or padding < 0:
            raise ValueError("Use finite non-negative padding in logical px")
        text = _text(content, 150, max(11, scheme.label_pt))
        if smiles:
            drawing = shared(smiles, **kwargs)
            scale = scheme.bond_pt / drawing.bond / PT
            width, height = drawing.width * scale, drawing.height * scale
        else:
            if item.get("sites") or item.get("arrows"):
                raise ValueError("Local atom annotations require smiles")
            width, height = text.width, text.height
        label = _text(_value(item, "label"), max(110, width), 10, True)
        nodes[key] = _Node(
            smiles, kwargs, label, width, height + 2 * padding, padding, text, item
        )
    return nodes


def _topology(page, nodes):
    edges = page["edges"]
    outgoing = defaultdict(list)
    degree = dict.fromkeys(nodes, 0)
    for i, e in enumerate(edges):
        a, b = e["source"], e["target"]
        if a not in nodes or b not in nodes or a == b:
            raise ValueError("Each step must join two distinct declared nodes")
        if e.get("relation", "reaction") not in (
            "reaction",
            "retro",
            "resonance",
            "equilibrium",
            "SET",
            "set",
        ):
            raise ValueError("Use reaction, retro, resonance, equilibrium or SET")
        degree[b] += 1
        outgoing[a].append(i)
    if not edges or any(not degree[k] and not outgoing[k] for k in nodes):
        raise ValueError("Provide a connected step for each node")

    if page["kind"] == "network":
        return list(range(len(edges))), {}, {}
    if page["kind"] == "cycle":
        if any(degree[k] != 1 or len(outgoing[k]) != 1 for k in nodes):
            raise ValueError(
                "A cycle requires one incoming and one outgoing step per node"
            )
        start = key = next(iter(nodes))
        order = []
        while True:
            i = outgoing[key][0]
            order.append(i)
            key = edges[i]["target"]
            if key == start:
                break
        if len(order) != len(edges):
            raise ValueError("Specify one closed cycle per page")
        return order, {}, {}

    items = {_value(n, "id"): n for n in page["nodes"]}
    queue = [k for k in nodes if not degree[k]]
    stages = {}
    branches = {}
    minimum = {}
    for key in queue:
        item = items[key]
        step = item.get("stage", minimum.get(key, 0))
        row = item.get("branch", 0)
        if (
            type(step) != int
            or type(row) != int
            or (key in minimum and step < minimum[key])
        ):
            raise ValueError(
                "Use integer branches and increasing stages along each step"
            )
        stages[key] = step
        branches[key] = row
        for i in outgoing[key]:
            end = edges[i]["target"]
            minimum[end] = max(minimum.get(end, step + 1), step + 1)
            degree[end] -= 1
            if not degree[end]:
                queue.append(end)
    if len(queue) != len(nodes):
        raise ValueError("A directed loop requires kind cycle")
    # Right-align shorter precursor paths at the join, preserving explicit stages.
    for key in reversed(queue):
        if outgoing[key] and "stage" not in items[key]:
            stages[key] = min(stages[edges[i]["target"]] for i in outgoing[key]) - 1
    # For columns without an explicit order, follow the precursor positions.
    # This avoids gratuitous crossings on parallel synthetic pathways.
    incoming = defaultdict(list)
    columns = defaultdict(list)
    for edge in edges:
        incoming[edge["target"]].append(edge["source"])
    for key in nodes:
        columns[stages[key]].append(key)
    positions = {}
    for level in sorted(columns):
        column = columns[level]
        if all("branch" not in items[k] for k in column):
            for key in column:
                parents = incoming[key]
                if parents:
                    branches[key] = sum(positions[k] for k in parents) / len(parents)
        for i, k in enumerate(sorted(column, key=branches.get)):
            positions[k] = _row(i, len(column))
    return (
        sorted(range(len(edges)), key=lambda i: stages[edges[i]["source"]]),
        stages,
        branches,
    )


def _annotation(e, limit):
    def join(*keys):
        return "\n".join(filter(None, (_value(e, k) for k in keys)))

    label = join("label", "conditions")
    if e.get("relation", "").upper() == "SET" and not _value(e, "label"):
        label = ("SET\n" + label).strip()
    # Conditions are chemical text.  ``formula_text`` keeps the text editable
    # while auto-subscripted formula digits such as CH2Cl2, BF3 and H2O use
    # PowerPoint's native baseline attribute.  Ordinary step numbers and
    # temperatures remain unchanged because they follow whitespace or symbols.
    top = _text(label, limit, 9.5, formula=True)
    bottom = _text(
        join("yield_text", "selectivity_text", "footnote"), limit, 9, False, MUTED
    )
    return top, bottom


def _row(i, n):
    return i - (n - 1) / 2


def _port(edges, group, i, role):
    """Fan the endpoints of converging and diverging steps."""
    siblings = [u for u in group if edges[u][role] == edges[i][role]]
    return _row(siblings.index(i), len(siblings)) * min(10, 40 / len(siblings))


def _transition(commands, x0, y0, x1, y1):
    # Begin any vertical excursion only after clearing the widest node.
    mid = (x0 + x1) / 2
    commands.extend([("L", x0, y0), ("C", mid, y0, mid, y1, x1, y1)])


def _layered(nodes, edges, ids, stages, branches, area, limit):
    left, top, w, h = area
    used = {edges[i][side] for i in ids for side in ("source", "target")}
    levels = sorted({stages[k] for k in used})
    cols = [
        sorted((k for k in nodes if k in used and stages[k] == level), key=branches.get)
        for level in levels
    ]
    widths = [max(nodes[k].width for k in col) for col in cols]
    groups = [[] for _ in cols[:-1]]
    rank = {k: i for col in cols for i, k in enumerate(col)}
    index = {k: i for i, col in enumerate(cols) for k in col}
    for i in ids:
        a, b = edges[i]["source"], edges[i]["target"]
        if index[b] != index[a] + 1:
            return
        groups[index[a]].append(i)
    text = {i: _annotation(edges[i], limit) for i in ids}
    gaps = []
    sides = []
    above = max(nodes[k].h / 2 for k in used)
    below = max(nodes[k].below for k in used)
    for j, group in enumerate(groups):
        # Keep each edge's horizontal label shelf between its two turning zones.
        group.sort(key=lambda i: (rank[edges[i]["source"]], rank[edges[i]["target"]]))
        targets = [rank[edges[i]["target"]] for i in group]
        if targets != sorted(targets):
            return
        bend = [
            42
            if len(cols[j + offset]) != len(group)
            or len({edges[i][side] for i in group}) != len(group)
            else 0
            for offset, side in enumerate(("source", "target"))
        ]
        sides.append(bend)
        span = max((block.width for i in group for block in text[i]), default=0)
        gaps.append(max(58, span + 10) + sum(bend) + 22)
        for i in group:
            above = max(above, text[i][0].height + 7)
            below = max(below, text[i][1].height + 7)
    spare = w - sum(widths) - sum(gaps)
    count = max(map(len, cols + groups))
    if spare < 0 or (above + below) * count + 15 * (count - 1) > h:
        return
    extra = min(spare / len(gaps), 100)
    start = left + (spare - extra * len(gaps)) / 2
    pitch = min(max(165, above + below + 15), (h - above - below) / max(1, count - 1))
    cy = top + (h + above - below) / 2
    plan = _Plan()
    centers = []
    for col, width in zip(cols, widths):
        cx = start + width / 2
        for r, k in enumerate(col):
            plan.nodes[k] = (cx, cy + pitch * _row(r, len(col)))
        centers.append(cx)
        start += width
        if len(centers) <= len(gaps):
            start += gaps[len(centers) - 1] + extra
    for j, group in enumerate(groups):
        x1 = centers[j] + widths[j] / 2 + 11 + sides[j][0]
        x2 = centers[j + 1] - widths[j + 1] / 2 - 11 - sides[j][1]
        for r, i in enumerate(group):
            y = cy + pitch * _row(r, len(group))
            a, b = edges[i]["source"], edges[i]["target"]
            xa, ya = plan.nodes[a]
            xb, yb = plan.nodes[b]
            xa += nodes[a].width / 2 + 9
            xb -= nodes[b].width / 2 + 9

            ya += _port(edges, group, i, "source")
            yb += _port(edges, group, i, "target")
            commands = [("M", xa, ya)]
            if abs(ya - y) > 0.01:
                _transition(commands, x1 - sides[j][0], ya, x1, y)
            if abs(yb - y) > 0.01:
                _transition(commands, x2, y, x2 + sides[j][1], yb)
            commands.append(("L", xb, yb))
            plan.arrows[i] = commands
            upper, lower = text[i]
            middle = (x1 + x2) / 2
            plan.labels.extend(
                [
                    (f"Step {i + 1}", upper, middle, y - 6 - upper.height),
                    (f"Outcome {i + 1}", lower, middle, y + 6),
                ]
            )
    return plan


def _inside(point, box, pad=0):
    x, y = point
    l, t, r, b = box
    return l - pad <= x <= r + pad and t - pad <= y <= b + pad


def _overlap(a, b, gap=5):
    return not (
        a[2] + gap < b[0] or b[2] + gap < a[0] or a[3] + gap < b[1] or b[3] + gap < a[1]
    )


def _circular(nodes, edges, ids, area, center, aspect, shift):
    left, top, w, h = area
    n = len(ids)
    cx = left + w / 2
    cy = (
        top
        + (
            h
            + max(v.h / 2 for v in nodes.values())
            - max(v.below for v in nodes.values())
        )
        / 2
    )
    rx = w * aspect
    ry = (
        min(
            cy - top - max(v.h / 2 for v in nodes.values()),
            top + h - cy - max(v.below for v in nodes.values()),
        )
        - 6
    )
    if ry <= 0:
        return
    step = 2 * pi / n
    start = shift * step + (-pi if n == 2 else -pi / 2)

    def point(a):
        return cx + rx * cos(a), cy + ry * sin(a)

    def in_frame(box):
        return (
            left <= box[0]
            and top <= box[1]
            and box[2] <= left + w
            and box[3] <= top + h
        )

    plan = _Plan()
    boxes = {}
    for j, i in enumerate(ids):
        k = edges[i]["source"]
        node = nodes[k]
        x, y = point(start + step * j)
        box = x - node.width / 2, y - node.h / 2, x + node.width / 2, y + node.below
        if not in_frame(box) or any(_overlap(box, b, 18) for b in boxes.values()):
            return
        plan.nodes[k] = (x, y)
        boxes[k] = box

    occupied = list(boxes.values())
    if center.lines:
        box = (
            cx - center.width / 2,
            cy - center.height / 2,
            cx + center.width / 2,
            cy + center.height / 2,
        )
        if not in_frame(box) or any(_overlap(box, b) for b in occupied):
            return
        plan.labels.append(("Cycle", center, cx, box[1]))
        occupied.append(box)

    # Clip each elliptical arc to the actual molecule + caption extents.
    # Split long spans at 90 degrees for a close cubic approximation.
    samples = []
    anchors = {}
    for j, i in enumerate(ids):
        a = start + j * step
        b = a + step

        def trim(origin, delta, box):
            low, high = 0, 1
            for _ in range(18):
                t = (low + high) / 2
                if _inside(point(origin + delta * t), box, 10):
                    low = t
                else:
                    high = t
            return origin + delta * high

        lo = trim(a, step, boxes[edges[i]["source"]])
        hi = trim(b, -step, boxes[edges[i]["target"]])
        if (hi - lo) * min(rx, ry) < 18:
            return
        for t in range(81):
            p = point(lo + (hi - lo) * t / 80)
            if any(_inside(p, box, 6) for box in occupied):
                return
            samples.append(p)
        commands = [("M", *point(lo))]
        theta = lo
        while theta < hi - 1e-8:
            end = min(hi, theta + pi / 2)
            f = 4 / 3 * tan((end - theta) / 4)
            x, y = point(theta)
            u, v = point(end)
            commands.append(
                (
                    "C",
                    x - f * rx * sin(theta),
                    y + f * ry * cos(theta),
                    u + f * rx * sin(end),
                    v - f * ry * cos(end),
                    u,
                    v,
                )
            )
            theta = end
        plan.arrows[i] = commands
        anchors[i] = (lo, hi)

    for i in ids:
        blocks = _annotation(edges[i], min(165, w * 0.22))
        tw = max(b.width for b in blocks)
        if not tw:
            continue
        th = sum(b.height for b in blocks)
        lo, hi = anchors[i]
        # Choose the nearest collision-free position on either side of the arc.
        candidates = []
        for frac in (0.5, 0.38, 0.62, 0.27, 0.73):
            angle = lo + (hi - lo) * frac
            x, y = point(angle)
            nx, ny = cos(angle) / rx, sin(angle) / ry
            norm = (nx * nx + ny * ny) ** 0.5
            nx, ny = nx / norm, ny / norm
            for side in (1, -1):
                d = (abs(nx) * tw + abs(ny) * th) / 2 + 10
                for extra in (0, 10, 20):
                    tx = x + nx * (d + extra) * side
                    ty = y + ny * (d + extra) * side
                    box = tx - tw / 2, ty - th / 2, tx + tw / 2, ty + th / 2
                    if not in_frame(box) or any(_overlap(box, b) for b in occupied):
                        continue
                    if any(_inside(p, box, 6) for p in samples):
                        continue
                    candidates.append(
                        (abs(frac - 0.5) * 60 + extra + (side < 0) * 4, tx, box)
                    )
                    break
        if not candidates:
            return
        _, tx, box = min(candidates)
        occupied.append(box)
        plan.labels.extend(
            [
                (f"Step {i + 1}", blocks[0], tx, box[1]),
                (f"Outcome {i + 1}", blocks[1], tx, box[1] + blocks[0].height),
            ]
        )
    return plan


def _fold(nodes, edges, order, area):
    """Fold a single chain like a boustrophedon. Never duplicate a node on one page."""
    left, top, w, h = area
    chain = [edges[order[0]]["source"], *(edges[i]["target"] for i in order)]
    if len(set(chain)) != len(nodes) or len(chain) != len(nodes):
        return
    if any(edges[i]["source"] != chain[j] for j, i in enumerate(order)):
        return

    @cache
    def annotation(index, limit):
        return _annotation(edges[index], limit)

    def row(a, b, limit):
        # Same inset at both page turns keeps vertical arrows straight.
        items = [nodes[k] for k in chain[a : b + 1]]
        above = max(item.h / 2 for item in items)
        below = max(item.below for item in items)
        spans = []
        groups = []
        for i in order[a:b]:
            up, down = annotation(i, limit)
            groups.append((up, down))
            spans.append(max(up.width, down.width, 42) + 25)
            above = max(above, up.height + 7)
            below = max(below, down.height + 7)
        dx = w - 2 * inset
        distances = [
            items[j].width / 2 + span + items[j + 1].width / 2
            for j, span in enumerate(spans)
        ]
        spare = dx - sum(distances)
        if spare < 0:
            return
        xs = [left + inset]
        for distance in distances:
            xs.append(xs[-1] + distance + spare / len(distances))
        return above, below, xs, groups, (spare / dx) ** 2

    def drop(i):
        # Keep conditions and outcome beside the vertical reaction arrow.
        up, down = annotation(i, w * 0.45)
        if max(up.width, down.width) > w - inset * 2 - 20:
            return None
        return max(40, up.height + down.height + 12), up, down

    if len(order) < 3:
        return
    inset = max(v.width for v in nodes.values()) / 2
    if w < 2 * inset + 65:
        return

    # A few units saved vertically should not force a nearly empty row.
    # Keep the height / unused-width Pareto frontier for each prefix. Rows
    # ending at a given cut have the same continuation cost and turn bounds.
    paths = {0: [(0, 0, [])]}
    for a in range(len(order)):
        if a not in paths:
            continue
        turn = drop(order[a - 1]) if a else None
        if a and not turn:
            continue
        for b in range(a + 1, len(chain)):
            fits = [r for limit in (170, 120, 85, 240) if (r := row(a, b, limit))]
            if not fits:
                break
            layout = min(fits, key=lambda r: (r[0] + r[1], r[4]))
            for prev, cost, rows in paths[a]:
                height = prev + layout[0] + layout[1] + (turn[0] if turn else 0)
                if height > h:
                    continue
                score = cost + layout[4] + 1
                frontier = paths.setdefault(b + 1, [])
                if any(v <= height and c <= score for v, c, _ in frontier):
                    continue
                frontier[:] = [p for p in frontier if p[0] < height or p[1] < score]
                frontier.append((height, score, [*rows, (a, b, layout[:4], turn)]))
    if len(paths) < 2:
        return
    height, _, rows = min(paths[max(paths)], key=lambda p: (p[1], p[0]))
    plan = _Plan()
    extra = min(35, (h - height) / max(1, len(rows) - 1))
    y = top + (h - height - extra * (len(rows) - 1)) / 2
    for idx, (a, b, (above, below, xs, groups), turn) in enumerate(rows):
        if idx % 2:
            xs = [2 * left + w - x for x in xs]
        if turn:
            space, up, down = turn
            space += extra
            i = order[a - 1]
            x = xs[0]
            prev = nodes[chain[a - 1]]
            nxt = nodes[chain[a]]
            start = plan.nodes[chain[a - 1]][1] + prev.below + 7
            stop = y + space + above - nxt.h / 2 - 7
            plan.arrows[i] = [("M", x, start), ("L", x, stop)]
            tx = x + (-1 if idx % 2 else 1) * (12 + max(up.width, down.width) / 2)
            ty = y + (space - up.height - down.height) / 2
            plan.labels.extend(
                [
                    (f"Step {i + 1}", up, tx, ty),
                    (f"Outcome {i + 1}", down, tx, ty + up.height),
                ]
            )
            y += space
        cy = y + above
        for k, x in zip(chain[a : b + 1], xs, strict=True):
            plan.nodes[k] = (x, cy)
        for j, i in enumerate(order[a:b]):
            up, down = groups[j]
            sign = -1 if idx % 2 else 1
            start = xs[j] + sign * (nodes[chain[a + j]].width / 2 + 8)
            stop = xs[j + 1] - sign * (nodes[chain[a + j + 1]].width / 2 + 8)
            plan.arrows[i] = [("M", start, cy), ("L", stop, cy)]
            cx = (start + stop) / 2
            plan.labels.extend(
                [
                    (f"Step {i + 1}", up, cx, cy - 6 - up.height),
                    (f"Outcome {i + 1}", down, cx, cy + 6),
                ]
            )
        y += above + below
    return plan


def _plans(page, nodes, area):
    order, stages, branches = _topology(page, nodes)
    edges = page["edges"]
    if page["kind"] == "network":
        from organic_network import network

        return [network(page, nodes, area)]
    if page["kind"] == "cycle":
        center = _text(_value(page, "center"), area[2] * 0.32, 12, True)
        for aspect in (0.28, 0.24, 0.31, 0.20):
            for shift in (0, 0.5):
                plan = _circular(nodes, edges, order, area, center, aspect, shift)
                if plan:
                    return [plan]
        # A crowded ring is printed as an ordered sequence with the starting
        # structure repeated at the end. No edge or annotation is inferred.
        stages = {edges[i]["source"]: j for j, i in enumerate(order)}
        branches = dict.fromkeys(nodes, 0)
        if center.width > area[2]:
            raise ValueError("Cycle caption exceeds the page width")
        if center.lines:
            area = (
                area[0],
                area[1] + center.height + 8,
                area[2],
                area[3] - center.height - 8,
            )

    plans = []
    while order:
        best = None
        for n in range(1, len(order) + 1):
            ids = order[:n]
            levels = stages
            if page["kind"] == "cycle":
                if n == len(edges):
                    break
                levels = {edges[i]["source"]: j for j, i in enumerate(ids)}
                levels[edges[ids[-1]]["target"]] = n
            for limit in (175, 120, 85, 270, 440):
                plan = _layered(nodes, edges, ids, levels, branches, area, limit)
                if plan:
                    break
            if not plan:
                break
            best = plan
        if (
            page["kind"] == "route"
            and page.get("wrap", True)
            and best
            and len(best.arrows) < len(order)
        ):
            remaining = {edges[i][side] for i in order for side in ("source", "target")}
            folded = _fold({k: nodes[k] for k in remaining}, edges, order, area)
            if folded and len(folded.arrows) > len(best.arrows):
                best = folded
        if best is None:
            raise ValueError(
                f"Step {order[0] + 1} does not fit at this bond scale. Enlarge the canvas or shorten annotations."
            )
        if page["kind"] == "cycle" and center.lines:
            best.labels.append(
                ("Cycle", center, area[0] + area[2] / 2, area[1] - center.height - 8)
            )
        plans.append(best)
        order = order[len(best.arrows) :]
    return plans


def _arrow(canvas, number, commands, edge, scheme):
    relation = edge.get("relation", "reaction")
    color = scheme.accent if edge.get("highlight") else INK
    shape = _shaft(canvas, number, commands, relation, color)
    attrs = {
        key: edge[key]
        for key in (
            "source",
            "target",
            "label",
            "conditions",
            "yield_text",
            "selectivity_text",
            "footnote",
            "highlight",
        )
        if key in edge
    }
    attrs["relation"] = relation
    shape._element.xpath("./p:nvSpPr/p:cNvPr")[0].set(
        "descr", json.dumps(attrs, ensure_ascii=False)
    )


def _shaft(canvas, number, commands, relation, color):
    name = f"Step {number} / arrow"
    if relation == "equilibrium":
        from organic_network import harpoons

        return canvas.path(name, harpoons(commands), None, color, 1.15)
    if relation == "retro":
        # A single editable outlined double shaft and open chevron.
        # The final tangent follows the last control point even on a cycle.
        from math import hypot

        end = commands[-1]
        x, y = end[-2:]
        a, b = end[-4:-2] if end[0] == "C" else commands[-2][-2:]
        size = hypot(x - a, y - b)
        ux, uy = (x - a) / size, (y - b) / size
        paths = []
        for sign in (-1, 1):
            dx, dy = -uy * sign * 1.65, ux * sign * 1.65
            for op, *v in commands:
                pts = [t + (dx if j % 2 == 0 else dy) for j, t in enumerate(v)]
                paths.append((op, *pts))
            op, *v = paths[-1]
            v[-2] -= 2.5 * ux
            v[-1] -= 2.5 * uy
            paths[-1] = (op, *v)
        paths.extend(
            [
                ("M", x - 8 * ux + 5.5 * uy, y - 8 * uy - 5.5 * ux),
                ("L", x, y),
                ("L", x - 8 * ux - 5.5 * uy, y - 8 * uy + 5.5 * ux),
            ]
        )
        return canvas.path(name, paths, None, color, 1.15)
    shape = canvas.path(name, commands, None, color, 1.35)
    if relation == "resonance":
        shape._element.spPr.ln.append(el("headEnd", type="triangle", w="med", len="lg"))
    if relation in ("SET", "set"):
        shape._element.spPr.ln.append(el("prstDash", val="dash"))
    shape._element.spPr.ln.append(el("tailEnd", type="triangle", w="med", len="lg"))
    return shape


def render_routes(canvas, page, scheme, *, band=None, node_overlay=None):
    """Render into the current blank slide and append continuations as necessary.

    Route edges run source to target, with increasing stage and top-down branch.
    Shorter precursor paths align to a join unless stages are supplied.
    A cycle follows the links from the first declared node.
    Returned edge indices are zero-based.
    """
    if page["kind"] not in ("route", "cycle", "network"):
        raise ValueError("Use route, cycle or network")
    prs = canvas.presentation
    w, h = prs.slide_width / U, prs.slide_height / U
    offset, h = band or (0, h)
    margin = min(28, w * 0.04)
    title = _text(_value(page, "title"), w - 2 * margin - 62, 18, True)
    note = _text(_value(page, "note"), w - 2 * margin, 9, False, MUTED)
    top = 18 + max(title.height, 16) + 12
    bottom = h - 17 - note.height - (10 if note.lines else 0)
    if (
        title.width > w - 2 * margin - 62
        or note.width > w - 2 * margin
        or bottom <= top
    ):
        raise ValueError("Title or note exceeds the available page area")
    nodes = _prepare(page, scheme)
    plans = _plans(page, nodes, (margin, top + offset, w - 2 * margin, bottom - top))
    if band and len(plans) > 1:
        raise ValueError(
            "A panel must fit inside one band. Use separate pages for long sequences"
        )
    result = []
    for j, plan in enumerate(plans):
        if j:
            canvas.slide = prs.slides.add_slide(prs.slide_layouts[6])
        _put(canvas, "Title", title, margin, offset + 18, True)
        _put(canvas, "Note", note, margin, offset + h - 17 - note.height, True)
        if len(plans) > 1:
            count = _text(f"{j + 1} / {len(plans)}", 62, 9, False, MUTED)
            _put(canvas, "Page", count, w - margin - count.width / 2, 18)
        for i, commands in plan.arrows.items():
            _arrow(canvas, i + 1, commands, page["edges"][i], scheme)
        for args in plan.labels:
            _put(canvas, *args)
        for key, (x, y) in plan.nodes.items():
            node = nodes[key]
            box = (
                x - node.w / 2,
                y - node.h / 2 + node.padding,
                node.w,
                node.h - 2 * node.padding,
            )
            name = f"Compound {key}"
            if node.smiles:
                add_chemdraw(
                    canvas.slide,
                    name,
                    node.smiles,
                    tuple(v * PT for v in box),
                    **node.kwargs,
                )
                if node_overlay:
                    node_overlay(
                        canvas,
                        node.item,
                        shared(node.smiles, **node.kwargs),
                        box,
                        scheme,
                        name,
                    )
            else:
                _put(canvas, name, node.text, x, box[1])
            _put(canvas, f"Label {key}", node.label, x, y + node.h / 2 + 5)
        result.append(
            {
                "nodes": list(plan.nodes),
                "edges": list(plan.arrows),
                "slide": prs.slides.index(canvas.slide) + 1,
            }
        )
    return result
