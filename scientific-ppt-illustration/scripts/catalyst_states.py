# SPDX-License-Identifier: MIT
"""Editable site-centered views of author-declared states on a schematic support."""

from math import hypot, isfinite

from crystal_geometry import prepare_crystal
from edit_native import set_semantic_metadata
from material_architectures import hollow_hexagon_path, honeycomb_centers
from pptx_primitives import U


def draw_site_sequence(
    canvas,
    name,
    crystal,
    *,
    site,
    states,
    source,
    accent,
    support,
    box=(40, 100, 1120, 450),
    radius=100,
    zoom=1.0,
    active_sites=None,
):
    """Show 2–5 states of a supplied site. Radius and zoom operate in projection pixels.

    States are (id, native formula) in the declared order. No bonds, kinetics,
    occupations or spatial correspondence with the porous support are inferred.
    """
    states = tuple(states)
    if not 2 <= len(states) <= 5 or len({s[0] for s in states}) != len(states):
        raise ValueError("Provide two to five uniquely identified states")
    if any(
        not isinstance(t, str) or not t.strip()
        for t in (source, name, *[v for pair in states for v in pair])
    ):
        raise ValueError("Supply state IDs, formulas, name and provenance")
    x, y, w, h = box
    step = w / len(states)
    if (
        not all(isfinite(v) for v in (*box, zoom, radius))
        or min(x, y) < 0
        or h < 270
        or step < 205
        or min(zoom, radius) <= 0
        or (x + w) * U > canvas.presentation.slide_width
        or (y + h) * U > canvas.presentation.slide_height
    ):
        raise ValueError("Invalid view bounds")
    if radius * zoom > min(step * 0.36, (h - 150) * 0.5):
        raise ValueError("Site view will clip")
    c = prepare_crystal(
        crystal.lattice,
        crystal.basis,
        crystal.supercell,
        crystal.camera,
        reciprocal_two_pi=crystal.reciprocal_two_pi,
        style=crystal.style,
        budget=crystal.budget,
    )
    atoms = [a for a in c.atoms if (a.label, a.cell) == site]
    if len(atoms) != 1:
        raise ValueError("Unknown basis label or cell")
    anchor = atoms[0]
    selected = []
    for a in c.atoms:
        dx, dy = [(v - u) * zoom for u, v in zip(anchor.screen[:2], a.screen[:2])]
        if hypot(dx, dy) <= radius * zoom:
            if any(hypot(dx - px, dy - py) < 21 for _, px, py in selected):
                raise ValueError("Projected sites overlap. Change camera or zoom.")
            selected.append((a, dx, dy))
    if len(selected) > 80:
        raise ValueError("Too many sites for a local view")
    if active_sites is None:
        active_sites = {key: [site] for key, _ in states}
    if set(active_sites) != {key for key, _ in states}:
        raise ValueError("Declare active sites for each state")
    positions = {(a.label, a.cell): (dx, dy) for a, dx, dy in selected}
    marked = {}
    for key, sites in active_sites.items():
        ids = tuple((label, tuple(cell)) for label, cell in sites)
        if not ids or len(set(ids)) != len(ids) or not set(ids) <= positions.keys():
            raise ValueError("Require unique visible sites per state")
        for j, u in enumerate(ids):
            dx, dy = positions[u]
            if hypot(dx, dy) + 13 > min(step * 0.4, (h - 144) / 2) or any(
                hypot(dx - positions[v][0], dy - positions[v][1]) < 27 for v in ids[:j]
            ):
                raise ValueError(
                    "Highlights overlap or clip. Change projection or zoom."
                )
        marked[key] = ids
    tree = canvas.slide.shapes._spTree
    old = tuple(tree)
    try:
        parts = []
        cy = y + (h - 74) / 2
        for i, (key, formula) in enumerate(states):
            cx = x + (i + 0.5) * step
            if i:
                mx = cx - step / 2
                arrow = canvas.path(
                    f"{states[i - 1][0]} to {key}",
                    [
                        ("M", mx - 19, cy - 1),
                        ("L", mx + 9, cy - 1),
                        ("L", mx + 9, cy - 6),
                        ("L", mx + 20, cy),
                        ("L", mx + 9, cy + 6),
                        ("L", mx + 9, cy + 1),
                        ("L", mx - 19, cy + 1),
                        ("Z",),
                    ],
                    accent,
                )
                parts.append(arrow)
            group = []
            for j, (sx, sy) in enumerate(
                honeycomb_centers(
                    (5, 4), radius=18, origin=(cx - 36 * 3**0.5, y + h - 51)
                )
            ):
                group.append(
                    canvas.path(
                        f"{key} / pore {j}", hollow_hexagon_path(sx, sy, 18, 3), support
                    )
                )
            for atom, dx, dy in selected:
                active = (atom.label, atom.cell) in marked[key]
                r = 8 if active else 6
                dot = canvas.ellipse(
                    f"{key} / {atom.label} {atom.cell}",
                    cx + dx - r,
                    cy + dy - r,
                    2 * r,
                    2 * r,
                    atom.color,
                )
                set_semantic_metadata(
                    dot,
                    {
                        "role": "site",
                        "state": key,
                        "site": atom.label,
                        "cell": atom.cell,
                        "element": atom.element,
                        "fractional": atom.fractional,
                        "selected": active,
                    },
                )
                group.append(dot)
            for j, identity in enumerate(marked[key]):
                dx, dy = positions[identity]
                group.append(
                    canvas.ellipse(
                        f"{key} / selected {j + 1}",
                        cx + dx - 13,
                        cy + dy - 13,
                        26,
                        26,
                        None,
                        accent,
                        1.6,
                    )
                )
            text = canvas.formula_text(
                key + " / state",
                formula,
                cx - step * 0.44,
                y,
                step * 0.88,
                46,
                18,
                accent,
                auto_subscripts=False,
            )
            text.text_frame.paragraphs[0].alignment = 2
            group.append(text)
            state = canvas.group(key, group)
            set_semantic_metadata(
                state,
                {
                    "role": "declared_state",
                    "id": key,
                    "formula": formula,
                    "active_sites": marked[key],
                },
            )
            parts.append(state)
        result = canvas.group(name, parts)
        set_semantic_metadata(
            result,
            {
                "role": "declared_site_sequence",
                "source": source,
                "site": anchor.label,
                "cell": anchor.cell,
                "states": [k for k, _ in states],
                "support": "schematic porous section, not atomic registry",
                "radius_px": radius,
                "zoom": zoom,
            },
        )
        return result
    except Exception:
        for element in list(tree):
            if element not in old:
                tree.remove(element)
        raise
