# SPDX-License-Identifier: MIT
"""Project declared electron movements onto the actual molecule previews."""

import numpy as np
from chemdraw_ole import add_chemdraw, shared
from organic_links import attach, record
from organic_routes import PT, _arrow, _put, _text
from organic_sites import Sites
from organic_synthesis import _header, _next, _options
from pptx_primitives import el


def _curve(start, end, obstacles, bounds, bond, other, side):
    """Sample competing cubic arcs, clipping ends along their tangents."""
    a, r = start
    b, s = end
    delta = b - a
    distance = np.linalg.norm(delta)
    if distance < 1:
        raise ValueError("Electron arrows require distinct anchors")
    normal = np.array([-delta[1], delta[0]]) / distance
    t = np.linspace(0, 1, 39)[:, None]
    centers = np.array([p for p, _ in obstacles])
    margins = np.array([rad for _, rad in obstacles])
    x, y, w, h = bounds
    best, choice = np.inf, None
    if side is not None and side not in (1, -1):
        raise ValueError("Choose arrow side 1 or -1")
    for sign in [side] if side in (-1, 1) else [1, -1]:
        for depth in (0.49, 0.74, 1, 1.35, 1.8, 2.4, 3.1):
            offset = sign * normal * bond * depth
            for shift in (0, -0.28, 0.28, -0.55, 0.55):
                p, q = (
                    a + delta * (0.2 + shift) + offset,
                    b + delta * (shift - 0.2) + offset,
                )
                u = a + r * (p - a) / np.linalg.norm(p - a)
                v = b + s * (q - b) / np.linalg.norm(q - b)
                if np.linalg.norm(p - a) <= r + 1 or np.linalg.norm(q - b) <= s + 1:
                    continue
                pts = (
                    (1 - t) ** 3 * u
                    + 3 * (1 - t) ** 2 * t * p
                    + 3 * (1 - t) * t**2 * q
                    + t**3 * v
                )
                if (pts.min(axis=0) < (x, y)).any() or (
                    pts.max(axis=0) > (x + w, y + h)
                ).any():
                    continue
                gap = np.linalg.norm(pts[:, None] - centers, axis=-1) - margins
                cost = (
                    abs(depth - (0.75 if distance < bond else 1.15))
                    + abs(shift)
                    + 26 * np.maximum(0, 0.04 - gap / bond).sum()
                )
                for path in other:
                    sep = np.linalg.norm(pts[:, None] - path, axis=-1)
                    cost += 10 * np.maximum(0, 0.14 - sep / bond).sum()
                if cost < best:
                    best, choice = cost, (u, p, q, v, pts)
    if choice is None:
        raise ValueError(
            "No room for electron arrow. Increase the row height or change rotation"
        )
    return choice


def paint_step(canvas, recipe):
    sites = Sites(
        canvas,
        **{
            k: recipe[k]
            for k in (
                "records",
                "bounds",
                "obstacles",
                "bond",
                "label",
                "color",
                "prefix",
            )
        },
    )
    paths = []
    for i, contact in enumerate(recipe["contacts"]):
        sites.contact(contact, i + 1)
    if recipe["transition_state"]:
        ids = recipe["transition_state"]
        chosen = recipe["records"]
        if ids is not True:
            if not isinstance(ids, list) or not ids:
                raise ValueError("Supply the IDs of transition state molecules")
            chosen = [r for r in chosen if r["id"] in ids]
            if len(chosen) != len(ids):
                raise ValueError("Unknown or duplicate transition state molecule")
        sites.bracket(chosen)
    for i, arrow in enumerate(recipe["arrows"]):
        _movement(canvas, arrow, f"{sites.prefix}.{i + 1}", sites, paths)


def _movement(canvas, arrow, index, sites, paths):
    proton = arrow.get("kind") == "proton"
    if proton and "electrons" in arrow:
        raise ValueError("A proton displacement is not an electron arrow")
    n = arrow.get("electrons", 2)
    if type(n) is not int or n not in (1, 2):
        raise ValueError("Specify one or two electrons")
    bond = sites.bond
    color = arrow.get("color", "006A80" if proton else sites.color)
    u, p, q, v, pts = _curve(
        sites.locate(arrow["from"], not proton, 0 if proton else n),
        sites.locate(arrow["to"], False, 0 if proton else n),
        sites.obstacles,
        sites.bounds,
        bond,
        paths,
        arrow.get("side"),
    )
    paths.append(pts)
    commands = [("M", *u), ("C", *p, *q, *v)]
    if n == 1:
        if arrow.get("wing", 1) not in (-1, 1):
            raise ValueError("Choose fishhook wing 1 or -1")
        tangent = (v - q) / np.linalg.norm(v - q)
        wing = np.array([-tangent[1], tangent[0]])
        commands.append(
            (
                "L",
                *(
                    v
                    - max(5, 0.24 * bond) * tangent
                    + max(2.8, 0.13 * bond) * wing * arrow.get("wing", 1)
                ),
            )
        )
    role = "Proton transfer" if proton else "Electron flow"
    shape = canvas.path(
        f"{role} {index}",
        commands,
        None,
        color,
        max(1.12 if n == 1 else 0.85, bond * 0.036),
    )
    if proton:
        shape._element.spPr.ln.append(el("prstDash", val="dash"))
        shape._element.spPr.ln.append(el("tailEnd", type="arrow", w="med", len="med"))
    elif n == 2:
        shape._element.spPr.ln.append(
            el("tailEnd", type="triangle", w="med", len="med")
        )


def _row(step, page, scheme):
    sides = []
    seen = set()
    for group in ("reactants", "products"):
        side = []
        for item in step[group]:
            if item["id"] in seen:
                raise ValueError("Use unique molecule IDs within a step")
            seen.add(item["id"])
            if "smiles" in item:
                opts = _options(item, page, scheme, item.get("core", page.get("core")))
                if opts["abbreviations"]:
                    raise ValueError(
                        "Use expanded structures for atom-anchored electron movement"
                    )
                d = shared(item["smiles"], **opts)
                f = scheme.bond_pt / d.bond / PT
                side.append((item, d.width * f, d.height * f, d, opts))
            else:
                text = "e^{−}" if item.get("particle") == "electron" else item["text"]
                block = _text(text, 100, scheme.label_pt)
                side.append((item, block.width, block.height, block, None))
        if not side:
            raise ValueError("Provide both sides of the reaction")
        sides.append(side)
    gap = step.get("gap", 46)
    if (
        type(gap) not in (int, float)
        or not np.isfinite(gap)
        or gap < (0 if step.get("complex") else 24)
    ):
        raise ValueError("Allow sufficient space for the plus sign or set complex")
    caption = _text(step["label"], 132, 10, True, scheme.accent)
    conditions = step.get("conditions", "")
    event_labels = step.get("event_labels", [])
    if event_labels:
        suffix = " · ".join(str(label) for label in event_labels)
        conditions = f"{conditions} · {suffix}" if conditions else suffix
    note = _text(conditions, 132, 9)
    span = max(caption.width, note.width, 82) + 30
    if step.get("transition_state"):
        span += 64
    widths = [
        sum(e[1] for e in side) + step.get("gap", 46) * (len(side) - 1)
        for side in sides
    ]
    ht = max(
        max(e[2] for side in sides for e in side),
        2 * max(caption.height, note.height) + 12,
    )
    return sides, caption, note, span, widths, ht


def render_mechanism(canvas, page, scheme):
    x, y, w, h = _header(canvas, page, 0, 0)
    bond = scheme.bond_pt / PT
    rows = [_row(step, page, scheme) for step in page["steps"]]
    if not rows:
        raise ValueError("Empty mechanism")
    left, right = [max(row[4][i] for row in rows) for i in (0, 1)]
    span = max(row[3] for row in rows)
    if left + span + right > w:
        raise ValueError(
            "Increase slide width or reduce scheme scale to fit this reaction"
        )
    ox = x + (w - left - span - right) / 2 + left
    row_h = max(row[5] for row in rows) + bond * 1.6
    count = int(h / row_h)
    if not count:
        raise ValueError("Increase slide height to fit one reaction")
    total = (len(rows) + count - 1) // count
    for j, (step, (sides, caption, note, _, widths, _)) in enumerate(
        zip(page["steps"], rows)
    ):
        if j % count == 0:
            if j:
                _next(canvas)
            _header(canvas, page, j // count + 1, total)
            pitch = h / min(count, len(rows) - j)
        top = y + (j % count) * pitch
        cy = top + pitch / 2
        if step.get("relation", "reaction") not in (
            "reaction",
            "equilibrium",
            "resonance",
            "retro",
            "SET",
        ):
            raise ValueError("Specify a known reaction relation")
        inset = 38 if step.get("transition_state") else 8
        _arrow(
            canvas,
            j + 1,
            [("M", ox + inset, cy), ("L", ox + span - inset, cy)],
            step,
            scheme,
        )
        _put(
            canvas,
            f"Step {j + 1} label",
            caption,
            ox + span / 2,
            cy - caption.height - 5,
        )
        _put(canvas, f"Step {j + 1} conditions", note, ox + span / 2, cy + 5)
        records, obstacles = [], []
        gap = step.get("gap", 46)
        for side_index, (side, xx) in enumerate(
            zip(sides, (ox - widths[0], ox + span))
        ):
            for k, (item, width, height, d, opts) in enumerate(side):
                if k and (
                    not step.get("complex") or (side_index and step.get("product_plus"))
                ):
                    _put(
                        canvas,
                        f"Plus {j + 1} / {item['id']}",
                        _text("+", 30, 13),
                        xx + gap / 2,
                        cy - 11,
                    )
                    obstacles.append(([xx + gap / 2, cy], 10))
                if k:
                    xx += gap
                key = item["id"]
                name = f"Step {j + 1} / {key}"
                if opts:
                    origin = np.array([xx, cy - height / 2])
                    shape = add_chemdraw(
                        canvas.slide,
                        name,
                        item["smiles"],
                        tuple(float(t * PT) for t in (*origin, width, height)),
                        **opts,
                    )
                    records.append(record(shape, item, d))
                else:
                    _put(canvas, name, d, xx + width / 2, cy - height / 2)
                    obstacles.append(([xx + width / 2, cy], width / 2))
                xx += width
        obstacles.append(([ox + span / 2, cy], span / 2 - 5))
        attach(canvas, records, step, (x, top, w, pitch), obstacles, scheme, str(j + 1))
