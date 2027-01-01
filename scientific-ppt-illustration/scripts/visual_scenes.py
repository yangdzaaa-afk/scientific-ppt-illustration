# SPDX-License-Identifier: MIT
"""Native grouped concept illustrations, independent of any solver."""

import json
from math import atan2, cos, hypot, pi, sin, sqrt, tan
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from apparatus_detail import quartz_furnace, titanium_mesh
from drawingml import finite_numbers
from edit_native import set_semantic_metadata
from material_architectures import core_shell_section_paths, honeycomb_centers
from pptx_primitives import (
    MATERIALS,
    Canvas,
    U,
    el,
    gradient,
    project,
    radial_gradient,
    transform_path,
)
from scientific_components import (
    ellipse_path,
    plate_profile,
    polygon,
    polyline,
    transparent_vessel,
)

DARK = "374D5C"
TEAL = "287F85"
GOLD = "D78A46"
LIGHT = "D0E1E6"


def shade(rgb, k):
    return "".join(
        f"{round(v * (1 - abs(k)) + 255 * max(k, 0)):02X}" for v in bytes.fromhex(rgb)
    )


def satin(rgb, angle=65):
    return gradient(
        [(0, shade(rgb, 0.48), 100), (43, rgb, 100), (100, shade(rgb, -0.32), 100)],
        angle,
    )


def pearl(rgb):
    return radial_gradient(
        [
            (0, shade(rgb, 0.77), 100),
            (43, rgb, 100),
            (85, shade(rgb, -0.43), 100),
            (100, shade(rgb, -0.29), 100),
        ]
    )


def dot(c, name, x, y, r, rgb):
    return c.ellipse(name, x - r, y - r, 2 * r, 2 * r, pearl(rgb))


def count(o, key, n, limit=10):
    value = o.get(key, n)
    if type(value) != int or not 1 <= value <= limit:
        raise ValueError(f"{key} must be 1..{limit}")
    return value


def portion(o, key, default, lo, hi):
    v = o.get(key, default)
    if not lo <= v <= hi:
        raise ValueError(f"{key} must be {lo}..{hi}")
    return v


def rounded_path(points, radius):
    """One open centerline. Trim each bend at most halfway to either neighbour."""
    finite_numbers((radius,), "bend radius")
    if radius < 0:
        raise ValueError("bend radius must be nonnegative")
    pts = []
    for p in points:
        if len(p) != 2:
            raise ValueError("expected a pair of coordinates")
        finite_numbers(p, "route")
        if not pts or tuple(p) != pts[-1]:
            pts.append(tuple(p))
    if len(pts) < 2:
        raise ValueError("route needs at least two distinct points")
    path = [("M", *pts[0])]
    for a, (x, y), b in zip(pts, pts[1:], pts[2:]):
        dx, dy = x - a[0], y - a[1]
        ex, ey = b[0] - x, b[1] - y
        turn = atan2(abs(dx * ey - dy * ex), dx * ex + dy * ey)
        if not radius or turn < 1e-8:
            path.append(("L", x, y))
            continue
        if pi - turn < 1e-8:
            raise ValueError("A U-turn needs two separated corners")
        u, v = hypot(dx, dy), hypot(ex, ey)
        trim = min(radius * tan(turn / 2), u / 2, v / 2)
        # Cubic circular-arc approximation, with tangent control handles.
        handle = 4 / 3 * trim * tan(turn / 4) / tan(turn / 2)
        p = x - trim * dx / u, y - trim * dy / u
        q = x + trim * ex / v, y + trim * ey / v
        if hypot(p[0] - path[-1][-2], p[1] - path[-1][-1]) > 1e-8:
            path.append(("L", *p))
        path.append(
            (
                "C",
                p[0] + handle * dx / u,
                p[1] + handle * dy / u,
                q[0] - handle * ex / v,
                q[1] - handle * ey / v,
                *q,
            )
        )
    return [*path, ("L", *pts[-1])]


def particle(c, k, o, body, accent):
    r = portion(o, "radius", 110, 10, 450)
    if k == "flower":
        n = count(o, "petals", 13, 50)
        for ring in range(2):
            for i in range(n):
                petal = [
                    ("M", 0, 0),
                    ("C", 0.55, -0.29, 0.82, -0.17, 1, 0),
                    ("C", 0.64, 0.32, 0.29, 0.16, 0, 0),
                    ("Z",),
                ]
                a = (i + ring * 0.5) * 360 / n
                c.path(
                    f"Petal {ring}.{i}",
                    transform_path(petal, scale=r * (1 - 0.35 * ring), rotation=a),
                    satin(body if not ring else accent, 90 + a),
                    "FFFFFF",
                    0.55,
                )
        dot(c, "Center", 0, 0, r * 0.18, body)
    elif k in ("polyhedron", "cage"):
        # Orthographic projection of a regular prism with an adjustable basal facet.
        n = count(o, "facets", 6, 24)
        if n < 3:
            raise ValueError("facets must be >= 3")
        ring = [(cos(2 * pi * i / n), sin(2 * pi * i / n)) for i in range(n)]
        f = lambda x, y, z: project(
            (x, y, z), o.get("azimuth", 21), o.get("elevation", 28), scale=r
        )
        faces = [[f(x, h, z) for x, z in ring] for h in (-0.7, 0.7)]
        faces += [
            [faces[j][p] for j, p in [(0, i - 1), (1, i - 1), (1, i), (0, i)]]
            for i in range(n)
        ]
        for i, pts in enumerate(
            sorted(faces, key=lambda ps: sum(p[2] for p in ps) / len(ps))
        ):
            d = sum(p[2] for p in pts) / len(pts)
            path = polygon(p[:2] for p in pts)
            if k == "cage":
                c.path(
                    f"Frame {i}",
                    path,
                    None,
                    body if d >= 0 else shade(body, 0.6),
                    r * 0.05,
                )
            elif d > 1e-7:
                c.path(
                    f"Facet {i}",
                    path,
                    satin(
                        shade(
                            body, -0.32 * sum((x + y) / r for x, y, _ in pts) / len(pts)
                        )
                    ),
                    shade(body, 0.55),
                    0.8,
                )
    else:
        n = count(o, "layers", 2)
        ratio = portion(o, "core_fraction", 0.55, 0.12, 0.9)
        if k == "core_shell":
            dot(c, "Core", 0, 0, r * ratio, accent)
        for i in range(n):
            rad = r * (1 - i * (1 - ratio) / n)
            section = core_shell_section_paths(
                0,
                0,
                rad,
                rad - r * (1 - ratio) / n,
                start_deg=o.get("start_deg", 0),
                sweep_deg=portion(o, "sweep_deg", 289, 30, 360),
            )
            col = shade(body, 0.5 * i / n)
            c.path(
                f"Shell {i + 1}", section["shell"], pearl(col), shade(col, 0.66), 0.9
            )


def filament(c, k, o, body, accent):
    n = count(o, "count", 3, 24)
    r = portion(o, "radius", 24, 3, 90)
    h = portion(o, "length", 225, 20, 900)
    for i in range(n):
        x = i * r * 2.35
        if k == "fiber":
            cmd = [("M", x, 0), ("C", x + 3 * r, h * 0.34, x - 3 * r, h * 0.67, x, h)]
            c.path(f"Fiber {i}", cmd, None, body, r * 0.75)
            c.path(f"Highlight {i}", cmd, None, shade(body, 0.44), r * 0.22)
        else:
            material = o.get("material")
            side = (
                MATERIALS[material]
                if material
                else gradient(
                    [
                        (0, shade(body, -0.30), 100),
                        (26, shade(body, 0.48), 100),
                        (58, body, 100),
                        (100, shade(body, -0.42), 100),
                    ]
                )
            )
            # Match the cut face and inner reflections to the stock material.
            tone = side["stops"][len(side["stops"]) // 2][1]
            face = satin(shade(tone, 0.24), 42)
            c.cylinder(
                f"Shaft {i}",
                x,
                0,
                2 * r,
                h,
                0.8 * r,
                side,
                face if k == "rod" else None,
            )
            if k == "tube":
                b = r * portion(o, "bore", 0.73, 0.1, 0.95)
                c.ellipse(
                    f"Lumen {i}",
                    x + r - b,
                    -0.4 * b,
                    2 * b,
                    0.8 * b,
                    gradient(
                        [
                            (0, shade(tone, -0.76), 100),
                            (72, shade(tone, -0.35), 100),
                            (100, shade(tone, -0.15), 100),
                        ],
                        65,
                    ),
                )
                c.path(
                    f"Rim {i}",
                    ellipse_path(x + r, 0, r, 0.4 * r)
                    + ellipse_path(x + r, 0, b, 0.4 * b, clockwise=False),
                    face,
                )


def network(c, k, o, body, accent):
    n = count(o, "columns", 5, 12)
    m = count(o, "rows", 4, 12)
    layers = count(o, "layers", 2 if k == "heterojunction" else 1, 6)
    pitch = portion(o, "pitch", 25, 4, 100)
    strain = portion(o, "strain", 0, -0.4, 0.4)
    vac = {tuple(p) for p in o.get("vacancies", [])}
    sites = {tuple(p) for p in o.get("sites", [])}
    if sites & vac:
        raise ValueError("vacant site cannot be occupied")
    seen = set()
    if n * m * layers > 220:
        raise ValueError("Reduce rows, columns or layers for native editing")
    # The underside view reverses which sheets occlude the others.
    above = sin(o.get("elevation", 36) * pi / 180) >= 0
    order = range(layers) if above else reversed(range(layers))
    for rank, layer in enumerate(order):
        color = (
            body
            if k != "heterojunction" or layer < layers / 2
            else o.get("second", "709BB5")
        )
        if layers > 1:
            color = shade(color.lstrip("#"), 0.32 * (1 - rank / (layers - 1)))
        hexagonal = k in ("honeycomb", "heterojunction", "cof")
        mesh = set()
        if hexagonal:
            for x, z in honeycomb_centers([n] * m, radius=1):
                corners = [
                    (
                        round((x + sin(i * pi / 3)) * 2 / sqrt(3)),
                        round((z + cos(i * pi / 3)) * 2),
                    )
                    for i in range(6)
                ]
                mesh.update(
                    tuple(sorted((corners[i - 1], q))) for i, q in enumerate(corners)
                )
            nodes = sorted({p for edge in mesh for p in edge})
        else:
            nodes = [(i, j) for i in range(n) for j in range(m)]
            mesh = {
                ((i, j), (i + di, j + dj))
                for i, j in nodes
                for di, dj in [(1, 0), (0, 1)]
                if (i + di, j + dj) in nodes
            }
        coords = {}
        for i, j in nodes:
            key = (layer, i, j)
            seen.add(key)
            if key in vac:
                continue
            x, z = (i * sqrt(3) / 2, j / 2) if hexagonal else (i, j)
            if o.get("twin") and j >= m // 2 and not hexagonal:
                x += 0.39 * (j - m // 2)
            elif o.get("twin") and not hexagonal:
                x -= 0.39 * (j - m // 2)
            coords[i, j] = project(
                (x * (1 + strain), layer * 1.75, z),
                o.get("azimuth", 23),
                o.get("elevation", 36),
                scale=pitch,
            )
        paths = []
        for a, b in sorted(mesh):
            if a in coords and b in coords:
                paths.extend([("M", *coords[a][:2]), ("L", *coords[b][:2])])
        if paths:
            c.path(
                f"Layer {layer} / linkers",
                paths,
                None,
                shade(color, 0.13),
                pitch * (0.16 if k == "cof" else 0.097),
            )
        for (i, j), (x, y, _) in sorted(coords.items(), key=lambda pair: pair[1][2]):
            selected = (layer, i, j) in sites
            radius = 0.39 if selected else 0.16 if hexagonal else 0.31
            dot(
                c,
                f"{'Active site' if selected else 'Node'} {layer}.{i}.{j}",
                x,
                y,
                pitch * radius,
                accent if selected else color,
            )
    if not (vac | sites) <= seen:
        raise ValueError("Unknown site index")


def porous(c, k, o, body, accent):
    rng = Random(o.get("seed", 39))
    rad = portion(o, "pore_radius", 16, 3, 18)
    if k == "foam":
        from scipy.spatial import Voronoi

        pts = [
            (i * 40 + rng.uniform(-13, 13), j * 40 + rng.uniform(-13, 13))
            for i in range(-1, 10)
            for j in range(-1, 7)
        ]
        v = Voronoi(pts)
        edges = []
        for a, b in v.ridge_vertices:
            if min(a, b) >= 0 and all(
                -20 < x < 340 and -20 < y < 220 for x, y in v.vertices[[a, b]]
            ):
                edges += [("M", *v.vertices[a]), ("L", *v.vertices[b])]
        for intensity, w in ((-0.47, 1), (0.03, 0.8), (0.52, 0.22)):
            c.path(
                "Open-cell ligaments",
                edges,
                None,
                shade(body, intensity),
                w * (40 - 2 * rad),
            )
    else:
        holes = [(30 + 45 * i, 30 + 45 * j, rad) for i in range(7) for j in range(4)]
        c.path(
            "Porous side",
            polygon(
                [(0, 195), (330, 195), (355, 173), (355, 224), (330, 249), (0, 249)]
            ),
            satin(shade(body, -0.35)),
        )
        for x, y, r in holes:
            c.ellipse(
                "Pore wall", x - r, y - r, 2 * r, 2 * r, satin(shade(body, -0.45), 270)
            )
        c.path(
            "Porous top",
            plate_profile(330, 195, round_holes=holes),
            satin(body),
            shade(body, 0.54),
            0.7,
        )
        c.path(
            "Edge",
            polygon([(330, 0), (355, -22), (355, 224), (330, 249)]),
            satin(shade(body, -0.32)),
        )
        c.path(
            "Rear edge",
            polygon([(0, 0), (25, -22), (355, -22), (330, 0)]),
            satin(shade(body, 0.3)),
        )


def interface(c, k, o, body, accent):
    if k == "solvation":
        dot(c, "Ion", 0, 0, 35, accent)
        n = count(o, "count", 6, 14)
        for i in range(n):
            angle = 2 * pi * i / n
            x, y = 92 * cos(angle), 92 * sin(angle)
            dot(c, "Solvent center", x, y, 17, body)
            for d in (-0.87, 0.87):
                dot(
                    c,
                    "Ligand",
                    x + 18 * cos(angle + d),
                    y + 18 * sin(angle + d),
                    9,
                    LIGHT,
                )
    elif k == "double_layer":
        c.rect(
            "Electrolyte",
            0,
            0,
            390,
            206,
            gradient([(0, "FFFFFF", 0), (100, body, 19)], 90),
        )
        c.rect("Electrode", 0, 206, 390, 44, satin(DARK))
        for i in range(9):
            x = 19 + i * 44
            polyline(
                c, "Negative surface charge", [(x - 7, 228), (x + 7, 228)], "FFFFFF", 3
            )
            dot(c, "Compact layer", x, 182, 14, accent)
            polyline(c, "Counterion sign", [(x - 6, 182), (x + 6, 182)], "FFFFFF", 2)
            polyline(c, "Counterion sign", [(x, 176), (x, 188)], "FFFFFF", 2)
        for j in range(3):
            for i in range(6 - j):
                dot(
                    c,
                    "Diffuse layer",
                    28 + 55 * i + 21 * j,
                    135 - 47 * j,
                    11,
                    body if (i + j) % 3 == 0 else accent,
                )
    else:
        n = count(o, "chains", 3, 8)
        for j in range(n):
            points = [(27 * i, 60 * j + 15 * (i % 2)) for i in range(14)]
            polyline(c, "Backbone", points, body, 5)
            for i, (x, y) in enumerate(points):
                if j and i % 5 == 2:
                    polyline(c, "Crosslink", [(x, y - 60), (x, y)], accent, 4)
                dot(c, "Unit", x, y, 9, body)


def plates(c, k, o, body, accent):
    parts = [
        ("Diffusion medium", DARK, 8),
        ("Catalyst A", accent, 5),
        ("Membrane", LIGHT, 9),
        ("Catalyst B", body, 5),
        ("Diffusion medium", DARK, 8),
    ]
    if k == "flow_cell":
        parts = [("Flow field A", "648694", 22), *parts, ("Flow field B", "648694", 22)]
    gap = portion(o, "gap", 64, 0, 200)
    x = 0
    # Sheets advance rightward. The two flow paths face the membrane.
    for idx, (name, rgb, t) in enumerate(parts):
        start = len(c.slide.shapes)
        if name == "Membrane":
            t = portion(o, "membrane", 9, 1, 55)

        def skew(cmds, offset=x + t):
            return [
                (
                    op,
                    *(
                        v + (offset if j % 2 == 0 else -q[j - 1] * 0.42)
                        for j, v in enumerate(q)
                    ),
                )
                for op, *q in cmds
            ]

        c.path(
            name + " / cut",
            polygon([(x, 0), (x + t, 0), (x + t, 204), (x, 204)]),
            satin(shade(rgb, -0.46)),
        )
        c.path(
            name + " / top",
            polygon([(x, 0), (x + 90, -37.8), (x + t + 90, -37.8), (x + t, 0)]),
            shade(rgb, 0.4),
        )
        x += t
        cut = plate_profile(
            90,
            204,
            round_holes=[(a, b, 4) for a in [10, 80] for b in [11, 193]]
            if name.startswith("Flow")
            else (),
        )
        c.path(name, skew(cut), satin(rgb), shade(rgb, -0.36), 0.75)
        if name.startswith("Flow"):
            pts = [(0, 27)]
            for i in range(8):
                u, v = (16, 74) if i % 2 == 0 else (74, 16)
                pts.extend([(u, 27 + 21 * i), (v, 27 + 21 * i)])
            pts.append((0, 174))
            path = rounded_path(pts, 9)
            if name == "Flow field A":
                for tone, w in [(DARK, 9), ("90CFCE", 4)]:
                    c.path(name + " / channel", skew(path), None, tone, w)
            else:
                # Through-wall projection of the inward-facing, hidden groove.
                hidden = c.path(
                    name + " / rear channel", skew(path, x - t), None, "C5E7E7", 3
                )
                hidden._element.spPr.ln.append(el("prstDash", val="dash"))
        if name.startswith("Diffusion"):
            mesh = []
            for j in range(5, 204, 9):
                mesh.extend([("M", 1, j), ("L", 89, j)])
            for i in range(5, 90, 9):
                mesh.extend([("M", i, 1), ("L", i, 203)])
            c.path(name + " / weave", skew(mesh), None, (LIGHT, 48), 1.3)
        c.group(f"{idx + 1} {name}", list(c.slide.shapes)[start:])
        x += gap


def cell(c, k, o, body, accent):
    level = portion(o, "level", 0.65, 0.4, 0.87)
    working = ("Working", 0.31, 24, 70, 158, MATERIALS["carbon"])
    ref = ("Reference", 0.55, 14, 66, 134, MATERIALS["glass"])
    counter = ("Counter", 0.78, 13, 70, 161, MATERIALS["steel"])
    if k == "h_cell" and level < 0.47:
        raise ValueError("Both liquid levels must cover the bridge")
    if k == "h_cell":
        c.rect("Bridge", 157, 116, 116, 55, MATERIALS["glass"], DARK)
        c.rect("Electrolyte", 158, 118, 114, 51, (body, 42))
        c.rect("Separator", 211, 110, 8, 66, satin(accent))
        left = transparent_vessel(
            c,
            "Working chamber",
            0,
            0,
            165,
            202,
            level=level,
            electrodes=[working, ref],
            liquid=body,
        )
        right = transparent_vessel(
            c,
            "Counter chamber",
            265,
            0,
            165,
            202,
            level=level,
            electrodes=[counter],
            liquid=o.get("second", "87AEC6"),
        )
        return {
            "working": left.point("Working"),
            "reference": left.point("Reference"),
            "counter": right.point("Counter"),
        }
    elif k in ("rde", "rrde"):
        c.cylinder(
            "Drive shaft", 72, -105, 50, 112, 12, MATERIALS["steel"], LIGHT, DARK
        )
        c.cylinder("Insulator", 0, 0, 194, 180, 54, MATERIALS["ptfe"], "D4DDE1", DARK)
        c.ellipse("Face", 0, 153, 194, 54, "EEF2F2", DARK)
        if k == "rrde":
            c.path(
                "Ring",
                ellipse_path(97, 180, 76, 21)
                + ellipse_path(97, 180, 58, 16, clockwise=False),
                satin(accent),
                DARK,
                0.7,
            )
        c.ellipse("Disk", 54, 168, 86, 24, MATERIALS["carbon"], DARK)
    else:
        bath = transparent_vessel(
            c,
            "Bath",
            0,
            0,
            238,
            202,
            level=level,
            electrodes=[working, ref, counter],
            liquid=body,
        )
        if k == "raman":
            c.rect("Window", 0, 126, 13, 54, MATERIALS["glass"], body)
            c.cylinder(
                "Objective mount", -112, 113, 48, 80, 9, MATERIALS["carbon"], LIGHT
            )
            c.ellipse("Objective", -80, 111, 17, 84, MATERIALS["glass"], DARK)
            c.path(
                "Illumination cone",
                polygon([(-72, 142), (-72, 164), (62, 153)]),
                (accent, 27),
            )
            polyline(c, "Excitation", [(-185, 153), (62, 153)], accent, 2.6, arrow=True)
            polyline(
                c,
                "Collection",
                [(62, 153), (-72, 163), (-145, 163), (-145, 222)],
                body,
                2,
                arrow=True,
            )
        if k == "xas":
            c.rect("Incident port", 0, 125, 10, 43, MATERIALS["glass"], body)
            c.rect("Fluorescence port", 0, 76, 10, 39, MATERIALS["glass"], body)
            polyline(c, "Incident", [(-182, 148), (62, 148)], accent, 3.4, arrow=True)
            polyline(c, "Fluorescence", [(62, 148), (-95, 23)], body, 2.7, arrow=True)
            c.rect("Fluorescence detector", -160, -30, 72, 58, MATERIALS["steel"], DARK)
        if k == "atr":
            c.path(
                "ATR prism",
                polygon([(30, 202), (208, 202), (253, 247), (-15, 247)]),
                satin("B6CFDA"),
                DARK,
            )
            polyline(
                c,
                "Infrared path",
                [
                    (-36, 293),
                    (59, 203),
                    (105, 246),
                    (152, 203),
                    (247, 293),
                ],
                accent,
                3,
                arrow=True,
            )
        return {
            key.lower(): bath.point(key) for key in ("Working", "Reference", "Counter")
        }


def industry(c, k, o, body, accent):
    if k == "furnace":
        return quartz_furnace(c, "Heated section", 0, 0, 510, 168).anchors
    elif k == "mesh":
        titanium_mesh(
            c,
            "Mesh",
            0,
            0,
            columns=o.get("columns", 15),
            rows=o.get("rows", 11),
            pitch=o.get("pitch", 12),
            gauge=o.get("gauge", 3.2),
        )
    elif k == "microfluidic":
        c.rect("Substrate edge", 0, 5, 430, 200, satin("A1B9BF"), "90ABA9", True)
        c.rect("Substrate", 0, 0, 430, 200, satin("E2EFF2"), "90ABA9", True)
        route = [(112, 100), (146, 100), (146, 42)]
        for i in range(6):
            route.extend(
                [
                    (171 + 38 * i, 42 if i % 2 == 0 else 158),
                    (171 + 38 * i, 158 if i % 2 == 0 else 42),
                ]
            )
        route.extend([(392, 42), (392, 100), (418, 100)])
        paths = {
            "inlet_a": ([(12, 44), (58, 44), (112, 100)], body),
            "inlet_b": ([(12, 156), (58, 156), (112, 100)], accent),
            "outlet": (route, DARK),
        }
        for width, label in [(16, "Wall"), (10, "Channel")]:
            for name, (pts, rgb) in paths.items():
                line = c.path(
                    f"{label} / {name}",
                    rounded_path(pts, 17),
                    None,
                    "FFFFFF" if width == 16 else rgb,
                    width,
                )
                line._element.spPr.ln.set("cap", "rnd")
        ports = {}
        for name, (pts, rgb) in paths.items():
            x, y = ports[name] = pts[-1 if name == "outlet" else 0]
            c.ellipse(
                f"Seat / {name}", x - 11, y - 11, 22, 22, satin("B8CCCF"), "91ACB1"
            )
            c.ellipse(f"Bore / {name}", x - 7, y - 7, 14, 14, satin(rgb, 235))
        return ports
    elif k == "valve":
        for x in (0, 144):
            c.path(
                "Valve body", polygon([(x, -38), (72, 0), (x, 38)]), satin(body), DARK
            )
        c.rect("Stem", 68, -54, 8, 54, MATERIALS["steel"])
        c.rect("Handle", 31, -65, 82, 12, satin(accent), rounded=True)
        return {"inlet": (0, 0), "outlet": (144, 0)}
    elif k == "pump":
        c.path(
            "Support", polygon([(9, 71), (91, 71), (116, 111), (-16, 111)]), satin(DARK)
        )
        c.rect("Couplings", -16, 43, 132, 14, dict(MATERIALS["steel"], angle=90), DARK)
        c.ellipse("Housing", 0, 0, 100, 100, satin(body), DARK)
        c.path("Direction", polygon([(26, 20), (82, 50), (26, 80)]), "F4F8F9")
        return {"inlet": (-16, 50), "outlet": (116, 50)}
    elif k == "autoclave":
        c.cylinder(
            "Pressure vessel", 0, 0, 208, 252, 49, MATERIALS["steel"], LIGHT, DARK
        )
        c.rect("Cutaway", 56, 29, 96, 208, MATERIALS["ptfe"], DARK)
        c.rect("Liner interior", 68, 45, 72, 179, "E1EBEC")
        c.rect("Charge", 68, 103, 72, 121, satin(body))
        c.cylinder("Closure", -14, -47, 236, 48, 51, MATERIALS["steel"], LIGHT, DARK)
        for x in (14, 88, 162):
            c.cylinder("Bolt", x, -58, 32, 21, 8, MATERIALS["carbon"], "778D96")
    elif k == "sputter":
        c.rect("Vacuum chamber", 0, 0, 254, 292, MATERIALS["glass"], DARK, True)
        for i in range(3):
            c.rect("Magnet", 48 + 61 * i, 19, 36, 30, satin(body if i != 1 else accent))
        c.rect("Target", 32, 50, 190, 19, MATERIALS["steel"], DARK)
        c.rect("Substrate", 32, 250, 190, 18, MATERIALS["carbon"])
        c.rect("Film", 38, 244, 178, 6, accent)
        for j in range(7):
            polyline(
                c,
                "Ejection",
                [(82 + 15 * j, 70), (50 + j * 26, 235)],
                (accent, 79),
                2,
                arrow=True,
            )
    else:
        level = portion(o, "level", 0.46, 0.18, 0.75)
        ports = {"inlet": (-52, 136), "drain": (90, 303)}
        c.rect("Feed line", -52, 129, 56, 14, dict(MATERIALS["steel"], angle=90), DARK)
        c.rect("Bottom outlet", 80, 240, 20, 63, MATERIALS["steel"], DARK)
        c.cylinder("Chamber", 0, 0, 180, 241, 38, "EDF4F6", MATERIALS["steel"], DARK)
        surface = 241 * (1 - level)
        if k == "separator":
            ports["gas"] = (90, -52)
            c.cylinder(
                "Head outlet", 80, -52, 20, 52, 5, MATERIALS["steel"], DARK, DARK
            )
            c.rect("Demister", 6, 27, 168, 10, MATERIALS["carbon"])
            for i in range(6):
                dot(
                    c,
                    "Droplet",
                    27 + 24 * i,
                    37 + (surface - 37) * (0.25 + 0.25 * (i % 2)),
                    min(5, (surface - 37) * 0.14),
                    body,
                )
        else:
            c.rect("Shaft", 85, -83, 10, 302, MATERIALS["steel"])
            c.cylinder("Seal", 74, -12, 32, 12, 7, MATERIALS["carbon"], LIGHT, DARK)
            c.rect("Motor", 53, -111, 74, 58, satin(DARK), rounded=True)
            # Fixed blade below even the lowest permitted liquid level.
            c.path(
                "Impeller",
                polygon(
                    [(27, 206), (90, 212), (152, 220), (152, 230), (90, 222), (27, 216)]
                ),
                satin(accent),
            )
            c.cylinder("Hub", 80, 211, 20, 12, 5, MATERIALS["steel"], LIGHT)
        # Tint only the immersed section of the shaft and impeller.
        c.cylinder(
            "Liquid",
            4,
            surface,
            172,
            241 * level - 3,
            36,
            gradient([(0, body, 68), (38, body, 40), (100, shade(body, -0.22), 74)]),
            (shade(body, 0.18), 55),
        )
        c.cylinder("Front glass", 0, 0, 180, 241, 38, MATERIALS["glass"], None, DARK)
        return ports


BUILDERS = {
    particle: "core_shell hollow flower polyhedron cage",
    filament: "rod tube fiber",
    network: "honeycomb lattice heterojunction cof",
    porous: "foam mesoporous",
    interface: "solvation double_layer polymer",
    plates: "mea flow_cell",
    cell: "three_electrode h_cell rde rrde raman atr xas",
    industry: "furnace mesh microfluidic valve pump autoclave sputter separator reactor",
}
TYPES = {kind: fn for fn, kinds in BUILDERS.items() for kind in kinds.split()}


def site_views(c, spec, width, height):
    """Redraw the same explicitly selected IDs in each detail, at one scale."""
    from adsorption_scene import Atom, draw_adsorption

    if not spec.get("source") or not spec.get("atoms") or "connections" not in spec:
        raise ValueError("Declare the site source, atoms and explicit connections")
    atoms = [Atom(*row) for row in spec["atoms"]]
    selection = set(spec["selection"])
    if (
        not selection
        or len(selection) != len(spec["selection"])
        or not selection <= {a.key for a in atoms}
        or not spec["details"]
    ):
        raise ValueError("Select distinct known atoms and at least one detail")
    if any(
        not isinstance(a.key, str)
        or any(x in a.key for x in ".:")
        or a.key.startswith("roi_")
        for a in atoms
    ):
        raise ValueError("Use simple atom IDs without dots, colons or roi_ prefix")
    camera = {key: spec[key] for key in ("azimuth", "elevation")}
    projected = {a.key: (*project(a.xyz, **camera)[:2], a.radius) for a in atoms}

    def bounds(discs):
        discs = list(discs)
        return (
            min(x - r for x, y, r in discs),
            min(y - r for x, y, r in discs),
            max(x + r for x, y, r in discs),
            max(y + r for x, y, r in discs),
        )

    refs = {}
    zoom = None
    for i, view in enumerate([spec["overview"], *spec["details"]]):
        name = view["id"]
        if not name or name in refs or set(view) != {"id", "box"}:
            raise ValueError("Each site view needs only a unique id and a box")
        x, y, w, h = view["box"]
        if min(w, h) <= 0 or min(x, y) < 0 or x + w > width or y + h > height:
            raise ValueError("Site view outside canvas")
        keys = selection if i else projected.keys()
        a, b, d, e = bounds(projected[key] for key in keys)
        scale = min(w / (d - a), h / (e - b))
        if not i:
            base = scale
        elif scale <= base or (zoom is not None and abs(scale - zoom) > 1e-7):
            raise ValueError("Use one shared detail scale larger than the overview")
        else:
            zoom = scale
        origin = x + (w - (a + d) * scale) / 2, y + (h - (b + e) * scale) / 2
        result = draw_adsorption(
            c,
            name,
            [atom for atom in atoms if atom.key in keys],
            [edge for edge in spec["connections"] if not i or set(edge[:2]) <= keys],
            origin=origin,
            scale=scale,
            source=spec["source"],
            **camera,
            matte=True,
        )
        ports = refs[name] = {}
        for key, (u, v, _, r) in result.positions.items():
            ports[key] = (u, v)
            for side, dx, dy in [
                ("top", 0, -1),
                ("bottom", 0, 1),
                ("left", -1, 0),
                ("right", 1, 0),
            ]:
                ports[key + ":" + side] = (u + dx * r, v + dy * r)
        l, t, r, b = bounds(
            (u, v, r)
            for key, (u, v, _, r) in result.positions.items()
            if key in selection
        )
        ports.update(
            roi_ne=(r + 7, t - 7),
            roi_se=(r + 7, b + 7),
            roi_left=(l - 7, (t + b) / 2),
            roi_right=(r + 7, (t + b) / 2),
        )
        if not i:
            if min(l, t, width - r, height - b) < 8:
                raise ValueError("Reserve 8 px for the selection frame")
            frame = c.rect(
                name + " / selection",
                l - 7,
                t - 7,
                r - l + 14,
                b - t + 14,
                None,
                "667C87",
            )
            frame._element.spPr.ln.set("w", str(2 * U))
            set_semantic_metadata(
                frame,
                {
                    "role": "selection",
                    "source": spec["source"],
                    "atoms": sorted(selection),
                },
            )
    return refs


def _check_scene_link(link, index, component_ids, findings):
    """Check typed ports, not geometry, labels, inferred physical states or private names."""
    role = link.get("role", "link")
    if role != "flow":
        return
    start, end = link["points"][0], link["points"][-1]
    if isinstance(start, str) and isinstance(end, str) and start.rpartition(".")[0] == end.rpartition(".")[0]:
        return  # An internal passage may run from inlet to outlet.
    for endpoint, point, wrong in (
        ("source", start, {"inlet", "inlet_a", "inlet_b"}),
        ("target", end, {"outlet", "drain"}),
    ):
        if isinstance(point, str):
            component, _, port = point.rpartition(".")
            if component in component_ids and port in wrong:
                findings.append({"risk": "check_flow_direction", "link": index, "endpoint": endpoint,
                                 "anchor": point, "check": "核对是外部连接还是内部通路；若有逆流，确认对应工况，勿自动改向。"})


def make_scene(c, spec, width, height, *, findings=None):
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

    if spec.get("diagram") in ("rde_section", "orr_routes"):
        from electrode_diagrams import draw

        return draw(c, spec, width, height)
    if spec.get("diagram") in ("reduction_network", "ketyl_branch"):
        from reaction_plate import ketyl_branch, reaction_network

        draw = ketyl_branch if spec["diagram"] == "ketyl_branch" else reaction_network
        return draw(c, spec, width, height)
    if "diagram" in spec:
        from native_diagrams import draw_diagram

        return draw_diagram(c, spec, width, height)

    refs = (
        site_views(c, spec["site_views"], width, height) if "site_views" in spec else {}
    )
    entries = spec.get("components", [])
    if not entries and not refs:
        raise ValueError("components required")

    def label(name, text, x, y, w, h, size, color=DARK, bold=False):
        shape = c.text(name, text, x, y, w, h, size, color)
        shape.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        for p in shape.text_frame.paragraphs:
            p.alignment = PP_ALIGN.CENTER
            if bold:
                for run in p.runs:
                    run.font.bold = True
        return shape

    for idx, o in enumerate(entries):
        k = o["kind"]
        name = o.get("id", k)
        if not name or name in refs:
            raise ValueError("Use unique component ids")
        if k not in TYPES:
            raise ValueError(f"Unknown scene kind {k}")
        span = width / len(entries)
        x, y, w, h = o.get(
            "box", [span * (idx + 0.09), height * 0.11, span * 0.82, height * 0.78]
        )
        if min(x, y) < 0 or x + w > width or y + h > height or min(w, h) <= 0:
            raise ValueError("Component box outside canvas")
        if "label" in o:
            size = o.get("size", 18)
            h -= size * 2.3
            if h <= 0:
                raise ValueError("More vertical room needed for caption")
            label(name + " caption", o["label"], x, y + h, w, size * 2.3, size)
        start = len(c.slide.shapes)
        ports = (
            TYPES[k](
                c,
                k,
                o,
                o.get("color", TEAL).lstrip("#"),
                o.get("accent", GOLD).lstrip("#"),
            )
            or {}
        )
        shapes = list(c.slide.shapes)[start:]
        if not shapes:
            raise ValueError("Component is empty")
        group = c.group(name, shapes)
        source_x, source_y = group.left, group.top
        source_w, source_h = group.width, group.height
        scale = min(w * U / group.width, h * U / group.height) * portion(
            o, "scale", 1, 0.05, 1
        )
        group.width = round(group.width * scale)
        group.height = round(group.height * scale)
        a, b = group.width / U, group.height / U
        cx, cy = x + w / 2, y + h / 2
        group.left = round((cx - a / 2) * U)
        group.top = round((cy - b / 2) * U)
        refs[name] = {
            "left": (cx - a / 2, cy),
            "right": (cx + a / 2, cy),
            "top": (cx, cy - b / 2),
            "bottom": (cx, cy + b / 2),
            "center": (cx, cy),
        }
        for key, (px, py) in ports.items():
            refs[name][key] = (
                (group.left + (px * U - source_x) * group.width / source_w) / U,
                (group.top + (py * U - source_y) * group.height / source_h) / U,
            )

    component_ids = {o.get("id", o["kind"]) for o in entries}

    def resolve(p):
        if isinstance(p, str):
            try:
                name, anchor = p.rsplit(".", 1)
                return refs[name][anchor]
            except (ValueError, KeyError) as exc:
                raise ValueError(f"Unknown scene anchor: {p}") from exc
        return tuple(p)

    for i, link in enumerate(spec.get("links", [])):
        role = link.get("role", "link")
        styles = {
            "link": (DARK, 3, None, "triangle"),
            "magnify": ("7F939F", 1.8, "dash", None),
            "flow": ("156A86", 5, None, "triangle"),
            "mechanism": ("A84226", 3.5, None, "stealth"),
        }
        if role not in styles:
            raise ValueError("Unknown link role")
        color, weight, dash, tip = styles[role]
        if role == "magnify":
            model = spec.get("site_views")
            if (
                not model
                or len(link["points"]) < 2
                or link["points"][0]
                not in [
                    model["overview"]["id"] + "." + key
                    for key in ("roi_ne", "roi_se", "roi_right", "roi_left")
                ]
                or link["points"][-1]
                not in [
                    view["id"] + "." + key
                    for view in model["details"]
                    for key in ("roi_left", "roi_right")
                ]
            ):
                raise ValueError(
                    "Magnification must connect the selected region to its detail"
                )
        if role == "mechanism":
            evidence = link.get("evidence")
            reference = link.get("reference")
            if evidence not in ("proposed", "calculation", "experiment") or (
                evidence != "proposed"
                and not (isinstance(reference, str) and reference.strip())
            ):
                raise ValueError(
                    "Declare mechanism evidence and cite experiments or calculations"
                )
            dash = {"proposed": "sysDot", "calculation": "dash", "experiment": None}[
                evidence
            ]
        if role != "link" and link.get("arrow", bool(tip)) != bool(tip):
            raise ValueError("Arrow conflicts with link role")
        points = [resolve(p) for p in link["points"]]
        if findings is not None and len(points) >= 2:
            _check_scene_link(link, i + 1, component_ids, findings)
        route = link.get("route", "direct")
        if route != "direct":
            if route not in ("hvh", "vhv", "hv", "vh") or len(points) != 2:
                raise ValueError("hv, vh, hvh or vhv routing requires two endpoints")
            (x0, y0), (x1, y1) = points
            xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
            points[1:1] = {
                "hv": [(x1, y0)],
                "vh": [(x0, y1)],
                "hvh": [(xm, y0), (xm, y1)],
                "vhv": [(x0, ym), (x1, ym)],
            }[route]
        commands = rounded_path(
            points, link.get("radius", 0 if route == "direct" else 14)
        )
        if "lift" in link:
            if len(points) != 2 or "radius" in link:
                raise ValueError("lift requires two endpoints without corners")
            (x0, y0), (x1, y1) = points
            if x0 == x1:
                raise ValueError("lift requires horizontally separated endpoints")
            dy = link["lift"] * 4 / 3
            commands = [("M", x0, y0), ("C", x0, y0 - dy, x1, y1 - dy, x1, y1)]
        line = c.path(
            f"{role.capitalize()} {i + 1}",
            commands,
            None,
            link.get("color", color),
            link.get("width", weight),
        )
        if dash:
            line._element.spPr.ln.append(el("prstDash", val=dash))
        if role != "link":
            set_semantic_metadata(
                line,
                {
                    "role": role,
                    "points": link["points"],
                    **{
                        k: link[k]
                        for k in ("evidence", "reference", "meaning")
                        if k in link
                    },
                },
            )
        if link.get("arrow", True) and tip:
            line._element.spPr.ln.append(el("tailEnd", type=tip))
    for i, d in enumerate(spec.get("dimensions", [])):
        a, b = resolve(d["from"]), resolve(d["to"])
        x0, y0 = a
        x1, y1 = b
        offset = d.get("offset", 20)
        if d.get("axis", "x") == "x":
            y = (max if offset >= 0 else min)(y0, y1) + offset
            p, q = (x0, y), (x1, y)
            box = ((x0 + x1) / 2 - 82, y - 31 if offset < 0 else y, 164, 31)
        elif d["axis"] == "y":
            x = (max if offset >= 0 else min)(x0, x1) + offset
            p, q = (x, y0), (x, y1)
            box = (x if offset >= 0 else x - 164, (y0 + y1) / 2 - 16, 164, 32)
        else:
            raise ValueError("dimension axis must be x or y")
        if p == q:
            raise ValueError("Zero dimension")
        mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        for endpoint, tip in [(a, p), (b, q)]:
            polyline(c, f"Dimension {i} witness", [endpoint, tip], DARK, 1)
            polyline(c, f"Dimension {i} arrow", [mid, tip], DARK, 1.5, arrow=True)
        label(f"Dimension {i}", d["text"], *box, d.get("size", 14))
    for i, note in enumerate(spec.get("annotations", [])):
        if "anchor" in note:
            x, y = resolve(note["anchor"])
            dx, dy = note.get("offset", (0, 0))
            w, h = note["extent"]
            box = (x + dx - w / 2, y + dy - h / 2, w, h)
            if box[0] < 0 or box[1] < 0 or box[0] + w > width or box[1] + h > height:
                raise ValueError("Anchored label outside canvas")
            if note.get("leader"):
                if dy + h / 2 >= -6:
                    raise ValueError("Place a leader label above its anchor")
                polyline(c, f"Leader {i + 1}", [(x + dx, y + dy + h / 2), (x, y - 5)],
                         "617D89", 1.6)
        else:
            box = note["box"]
        shape = label(
            f"Label {i + 1}",
            note["text"],
            *box,
            note.get("size", 18),
            note.get("color", DARK),
            note.get("bold", False),
        )
        if "anchor" in note:
            set_semantic_metadata(shape, {"role": "label", "anchor": note["anchor"]})


def run(config: Path, folder: Path, *, review=None):
    """Render one reusable, editable deck from an explicit scene description."""
    if folder.exists():
        raise FileExistsError(folder)
    spec = json.loads(config.read_text(encoding="utf-8-sig"))
    width, height = spec.get("canvas", [1200, 675])
    c = Canvas(width, height, portable=True)
    if not spec["slides"]:
        raise ValueError("slides required")
    for i, slide in enumerate(spec["slides"]):
        if i:
            c.slide = c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
        findings = []
        make_scene(c, slide, width, height, findings=findings)
        if review is not None:
            for item in findings:
                review["count"] += 1
                if len(review["findings"]) < 6:
                    review["findings"].append({"slide": i + 1, **item})
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        out = Path(tmp) / "scenes.pptx"
        c.save(out)
        folder.mkdir()
        out.rename(folder / out.name)
    return folder / "scenes.pptx"
