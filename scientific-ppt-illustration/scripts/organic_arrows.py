# SPDX-License-Identifier: MIT
"""Project declared electron movements onto the actual molecule previews."""

import numpy as np
from rdkit import Chem

from chemdraw_ole import shared, add_chemdraw
from organic_routes import PT, _text, _put, INK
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
    for sign in [side] if side in (-1, 1) else [1, -1]:
        for depth in (0.49, 0.74, 1, 1.35, 1.8, 2.4):
            offset = sign * normal * bond * depth
            for shift in (0, -0.28, 0.28):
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
                    + 20 * np.maximum(0, -gap / bond).sum()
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


def _movement(canvas, arrow, index, anchors, obstacles, box, bond, paths, color):
    def locate(ref):
        key, *indices = ref
        mol, coords = anchors[key]
        if len(indices) not in (1, 2) or any(
            type(i) != int or not 0 <= i < len(coords) for i in indices
        ):
            raise ValueError(
                "Use [id,atom] or [id,atom,neighbor] with zero-based input indices"
            )
        i = indices[0]
        if len(indices) == 2:
            j = indices[1]
            if i == j or mol.GetBondBetweenAtoms(i, j) is None:
                raise ValueError("Electron source or destination is not a bond")
            return (coords[i] + coords[j]) / 2, 0.1 * bond
        a = mol.GetAtomWithIdx(i)
        rad = 0.13 if a.GetAtomicNum() == 6 and not a.GetFormalCharge() else 0.31
        return coords[i], rad * bond

    n = arrow.get("electrons", 2)
    if n not in (1, 2):
        raise ValueError("Specify one or two electrons")
    u, p, q, v, pts = _curve(
        locate(arrow["from"]),
        locate(arrow["to"]),
        obstacles,
        box,
        bond,
        paths,
        arrow.get("side"),
    )
    paths.append(pts)
    commands = [("M", *u), ("C", *p, *q, *v)]
    if n == 1:
        tangent = (v - q) / np.linalg.norm(v - q)
        wing = np.array([-tangent[1], tangent[0]])
        commands.append(("L", *(v - 0.16 * bond * tangent + 0.08 * bond * wing)))
    shape = canvas.path(
        f"Electron flow {index}", commands, None, color, max(0.85, bond * 0.036)
    )
    if n == 2:
        shape._element.spPr.ln.append(
            el("tailEnd", type="triangle", w="med", len="med")
        )


def _row(step, page, scheme):
    sides = []
    for group in ("reactants", "products"):
        side = []
        for item in step[group]:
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
                block = _text(item["text"], 100, scheme.label_pt)
                side.append((item, block.width, block.height, block, None))
        if not side:
            raise ValueError("Provide both sides of the reaction")
        sides.append(side)
    caption = _text(step["label"], 132, 10, True, scheme.accent)
    note = _text(step.get("conditions", ""), 132, 9)
    span = max(caption.width, note.width, 82) + 30
    widths = [sum(e[1] for e in side) + 46 * (len(side) - 1) for side in sides]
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
        arrow = canvas.path(
            f"Step {j + 1}",
            [("M", ox + 8, cy), ("L", ox + span - 8, cy)],
            None,
            INK,
            1.4,
        )
        arrow._element.spPr.ln.append(el("tailEnd", type="triangle", w="med", len="lg"))
        _put(
            canvas,
            f"Step {j + 1} label",
            caption,
            ox + span / 2,
            cy - caption.height - 5,
        )
        _put(canvas, f"Step {j + 1} conditions", note, ox + span / 2, cy + 5)
        anchors, obstacles, paths = {}, [], []
        for side, xx in zip(sides, (ox - widths[0], ox + span)):
            for k, (item, width, height, d, opts) in enumerate(side):
                if k:
                    _put(
                        canvas,
                        f"Plus {j + 1} / {item['id']}",
                        _text("+", 30, 13),
                        xx + 23,
                        cy - 11,
                    )
                    obstacles.append((np.array([xx + 23, cy]), 10))
                    xx += 46
                key = item["id"]
                if key in anchors:
                    raise ValueError("Use unique molecule IDs within a step")
                name = f"Step {j + 1} / {key}"
                if opts:
                    origin = np.array([xx, cy - height / 2])
                    add_chemdraw(
                        canvas.slide,
                        name,
                        item["smiles"],
                        tuple(float(t * PT) for t in (*origin, width, height)),
                        **opts,
                    )
                    mol = Chem.MolFromSmiles(item["smiles"])
                    coords = origin + np.array(d.atoms) * bond / d.bond
                    anchors[key] = (mol, coords)
                    for a, p in zip(mol.GetAtoms(), coords):
                        obstacles.append(
                            (p, bond * (0.14 if a.GetAtomicNum() == 6 else 0.34))
                        )
                    for b in mol.GetBonds():
                        u, v = coords[b.GetBeginAtomIdx()], coords[b.GetEndAtomIdx()]
                        obstacles.extend(
                            (p, bond * 0.105) for p in np.linspace(u, v, 8)[1:-1]
                        )
                else:
                    _put(canvas, name, d, xx + width / 2, cy - height / 2)
                    obstacles.append((np.array([xx + width / 2, cy]), width / 2))
                xx += width
        obstacles.append((np.array([ox + span / 2, cy]), span / 2 - 5))
        for i, arrow in enumerate(step.get("arrows", [])):
            _movement(
                canvas,
                arrow,
                f"{j + 1}.{i + 1}",
                anchors,
                obstacles,
                (x, top, w, pitch),
                bond,
                paths,
                scheme.accent,
            )
