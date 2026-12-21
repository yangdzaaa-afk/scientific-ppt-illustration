# SPDX-License-Identifier: MIT
"""Native orthographic space-filling views with explicit contacts and depth clipping."""

from dataclasses import dataclass
from math import atan2, degrees, hypot, isfinite, sqrt

from apparatus_detail import evidence_arrow
from edit_native import set_semantic_metadata
from pptx_primitives import gradient, project, radial_gradient


@dataclass(frozen=True)
class Atom:
    key: str
    xyz: tuple
    radius: float
    color: str
    role: str


@dataclass(frozen=True)
class SiteView:
    group: object
    circles: tuple
    positions: dict


def tint(color, target, fraction):
    return "".join(
        f"{round(c * (1 - fraction) + target * fraction):02X}"
        for c in bytes.fromhex(color)
    )


def sphere(color, fade=0, *, matte=False):
    base = tint(color, 255, fade)
    if matte:
        return radial_gradient(
            [
                (0, tint(base, 255, 0.23), 100),
                (42, base, 100),
                (92, tint(base, 0, 0.20), 100),
                (100, tint(base, 0, 0.16), 100),
            ],
            focus=(0.36, 0.30),
        )
    return radial_gradient(
        [
            (0, tint(base, 255, 0.91), 100),
            (12, tint(base, 255, 0.68), 100),
            (32, tint(base, 255, 0.18), 100),
            (50, base, 100),
            (87, tint(base, 0, 0.42), 100),
            (100, tint(base, 0, 0.24), 100),
        ],
        focus=(0.31, 0.25),
    )


def visible_segments(a, b, discs, halfwidth):
    """Clip a stick centerline against nearer disks; depth varies along the stick.

    The two endpoints are trimmed to their visible rims. Interior occluders
    receive half the stick width as a guard band. No fragments are inferred.
    """
    x, y, z = a
    dx, dy, dz = (v - u for u, v in zip(a, b))
    d2 = dx * dx + dy * dy
    if d2 < 1e-8:
        return []
    ranges = [(0.0, 1.0)]
    for cx, cy, cz, r in discs:
        endpoint = (cx, cy, cz) in (a, b)
        radius = r - 0.3 if endpoint else r + halfwidth
        t = ((cx - x) * dx + (cy - y) * dy) / d2
        h2 = radius**2 - (cx - x - t * dx) ** 2 - (cy - y - t * dy) ** 2
        if h2 <= 0:
            continue
        lo, hi = t - sqrt(h2 / d2), t + sqrt(h2 / d2)
        if not endpoint:
            # The stick is hidden behind the disk if it is behind the
            # sphere center or inside the sphere's front cap.
            A = d2 + dz * dz
            middle = (t * d2 + (cz - z) * dz) / A
            sq = radius**2 - sum(
                (u + v * middle - w) ** 2
                for u, v, w in zip(a, (dx, dy, dz), (cx, cy, cz))
            )
            front = []
            if sq > 0:
                front.append((middle - sqrt(sq / A), middle + sqrt(sq / A)))
            if dz > 0:
                front.append((lo, min(hi, (cz - z) / dz)))
            elif dz < 0:
                front.append((max(lo, (cz - z) / dz), hi))
            elif z <= cz:
                front.append((lo, hi))
            front = [(u, v) for u, v in front if u < v]
            if not front:
                continue
            lo = min(q[0] for q in front)
            hi = max(q[1] for q in front)
        ranges = [
            r
            for s, e in ranges
            for r in ((s, min(e, lo)), (max(s, hi), e))
            if r[1] > r[0]
        ]
    return [(u, v) for u, v in ranges if (v - u) * sqrt(d2) > 0.4]


def draw_adsorption(
    c,
    name,
    atoms,
    connections,
    *,
    origin,
    scale,
    source,
    azimuth=12,
    elevation=27,
    matte=False,
):
    """Connections are explicit typed links between atoms.

    ``bond`` and ``contact`` remain compatible with earlier scenes. The
    additional ``surface_bond``, ``coordination``, ``weak_contact`` and
    ``interaction`` kinds retain the same native editable representation while
    making their display semantics visible in metadata.
    """
    atoms = tuple(atoms)
    connections = tuple(connections)
    if not 0 < len(atoms) <= 500 or not 0 < scale < 1e5 or not source.strip():
        raise ValueError("Specify a source, scale and 1 to 500 atoms")
    placed = {}
    for atom in atoms:
        if (
            not atom.key
            or atom.key in placed
            or atom.role not in {"support", "site", "adsorbate"}
            or len(atom.xyz) != 3
            or not all(isfinite(a) for a in atom.xyz)
            or len(atom.color) != 6
            or len(bytes.fromhex(atom.color)) != 3
            or not 1 <= scale * atom.radius < 1e4
        ):
            raise ValueError("Invalid or duplicate atom")
        x, y, z = project(atom.xyz, azimuth, elevation, origin, scale)
        placed[atom.key] = (x, y, z * scale, scale * atom.radius)
    seen = set()
    for u, v, kind in connections:
        pair = frozenset([u, v])
        if (
            pair in seen
            or len(pair) != 2
            or not pair <= placed.keys()
            or kind not in {"contact", "bond", "surface_bond", "coordination", "weak_contact", "interaction"}
        ):
            raise ValueError("Unknown, duplicate or ambiguous contact")
        seen.add(pair)
    ordered = sorted(atoms, key=lambda a: placed[a.key][2])
    front = placed[ordered[-1].key][2]
    depth = max(1, front - placed[ordered[0].key][2])
    shapes = []
    for atom in ordered:
        x, y, z, r = placed[atom.key]
        fade = (front - z) / depth * 0.40 if atom.role == "support" else 0
        obj = c.ellipse(
            f"{name} / {atom.key}",
            x - r,
            y - r,
            r * 2,
            r * 2,
            sphere(atom.color, fade, matte=matte),
        )
        if atom.role != "support":
            set_semantic_metadata(
                obj, {"role": atom.role, "atom": atom.key, "xyz": atom.xyz}
            )
        shapes.append(obj)
    # Sticks follow all atoms. Hidden intervals already incorporate atom depth.
    for u, v, kind in sorted(
        connections, key=lambda q: placed[q[0]][2] + placed[q[1]][2]
    ):
        a, b = placed[u][:3], placed[v][:3]
        x, y, _ = a
        dx, dy = b[0] - x, b[1] - y
        norm = hypot(dx, dy)
        dashed = kind in {"contact", "weak_contact", "interaction"}
        hw_factor = {"contact": .22, "weak_contact": .18, "interaction": .16,
                     "coordination": .27, "surface_bond": .34, "bond": .33}[kind]
        hw = min(placed[u][-1], placed[v][-1]) * hw_factor
        for i, (s, t) in enumerate(visible_segments(a, b, placed.values(), hw)):
            if dashed:
                n = max(1, round((t - s) * norm / (2.8 * hw)))
                intervals = [
                    (s + (t - s) * (j + (0.12 if kind == "interaction" else .1)) / n,
                     s + (t - s) * (j + (0.56 if kind == "interaction" else .82)) / n)
                    for j in range(n)
                ]
            else:
                intervals = [(s, t)]
            commands = []
            for left, right in intervals:
                for k, (at, side) in enumerate(
                    ((left, -1), (right, -1), (right, 1), (left, 1))
                ):
                    commands.append(
                        (
                            "L" if k else "M",
                            x + at * dx - side * hw * dy / norm,
                            y + at * dy + side * hw * dx / norm,
                        )
                    )
                commands.append(("Z",))
            body = gradient(
                {
                    "bond": [(0, "243545", 100), (34, "AEC1C9", 100), (85, "425866", 100), (100, "2C3944", 100)],
                    "surface_bond": [(0, "263C4A", 100), (34, "8FB2C2", 100), (85, "3A657A", 100), (100, "203744", 100)],
                    "coordination": [(0, "68451D", 100), (34, "E0A84E", 100), (85, "9A6321", 100), (100, "523412", 100)],
                    "contact": [(0, "4C5962", 100), (34, "B7C3C9", 100), (85, "71808A", 100), (100, "39464E", 100)],
                    "weak_contact": [(0, "4C5962", 100), (34, "B7C3C9", 100), (85, "71808A", 100), (100, "39464E", 100)],
                    "interaction": [(0, "4E3C65", 100), (34, "B89BD3", 100), (85, "76539A", 100), (100, "3E2D53", 100)],
                }[kind],
                degrees(atan2(dx, -dy)),
            )
            shapes.append(c.path(f"{name} / {kind} {u} {v} {i}", commands, body))
    group = c.group(name, shapes)
    set_semantic_metadata(
        group,
        {
            "source": source,
            "azimuth": azimuth,
            "elevation": elevation,
            "scale": scale,
            "role": "adsorption drawing",
            "connection_kinds": {kind: sum(1 for _, _, current in connections if current == kind)
                                 for kind in sorted({current for _, _, current in connections})},
        },
    )
    return SiteView(group, tuple((x, y, r) for x, y, _, r in placed.values()), placed)


def transition(
    c,
    name,
    start,
    end,
    y,
    views,
    *,
    kind="proposed",
    reference=None,
    bounds=50,
    exclusions=(),
):
    """Route through a clear horizontal lane; reserved boxes are (left,top,right,bottom)."""
    if not 0 < start < end or end - start < 35 or not 0 <= bounds <= 400:
        raise ValueError("Invalid transition corridor")
    discs = [disc for view in views for disc in view.circles]
    for step in range(int(bounds) + 1):
        for baseline in {y - step, y + step} if step == 0 else (y - step, y + step):
            if any(
                t - 10 <= baseline <= b + 10 and l - 10 < end and r + 10 > start
                for l, t, r, b in exclusions
            ):
                continue
            if any(
                hypot(x - min(end, max(start, x)), baseline - v) < r + 10
                for x, v, r in discs
            ):
                continue
            return evidence_arrow(
                c,
                name,
                [(start, baseline), (end, baseline)],
                kind=kind,
                reference=reference,
            )
    raise ValueError("No clear lane for the reaction arrow")
