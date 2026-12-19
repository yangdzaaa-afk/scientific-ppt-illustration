# SPDX-License-Identifier: MIT
"""Native grouped concept illustrations, independent of any solver."""

import json
from math import cos, pi, sin, sqrt
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from apparatus_detail import quartz_furnace, titanium_mesh
from material_architectures import core_shell_section_paths, honeycomb_centers
from pptx_primitives import (
    MATERIALS,
    Canvas,
    U,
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
            c.cylinder(
                f"Shaft {i}",
                x,
                0,
                2 * r,
                h,
                0.8 * r,
                MATERIALS[o["material"]] if "material" in o else satin(body, 0),
                shade(body, 0.44),
            )
            if k == "tube":
                b = r * portion(o, "bore", 0.73, 0.1, 0.95)
                c.ellipse(
                    f"Lumen {i}",
                    x + r - b,
                    -0.4 * b,
                    2 * b,
                    0.8 * b,
                    satin(shade(body, -0.5), -85),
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
    for layer in range(layers):
        color = (
            body
            if k != "heterojunction" or layer < layers / 2
            else o.get("second", "709BB5")
        )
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
    # Sheets advance to the right. Faces recede left, exposing the near edge.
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
            cmd = skew([("M", *pts[0])] + [("L", *p) for p in pts[1:]])
            for tone, w in [(DARK, 9), ("90CFCE", 4)]:
                c.path(name + " / channel", cmd, None, tone, w)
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
        transparent_vessel(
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
        transparent_vessel(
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
        transparent_vessel(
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


def industry(c, k, o, body, accent):
    if k == "furnace":
        quartz_furnace(c, "Heated section", 0, 0, 510, 168)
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
        c.rect("Substrate", 0, 0, 430, 200, ("D1DBDF", 62), "90ABA9", True)
        route = [(112, 100), (146, 100), (146, 42)]
        for i in range(6):
            route.extend(
                [
                    (171 + 38 * i, 42 if i % 2 == 0 else 158),
                    (171 + 38 * i, 158 if i % 2 == 0 else 42),
                ]
            )
        route.extend([(392, 42), (392, 100), (418, 100)])
        paths = [
            ([(12, 44), (58, 44), (112, 100)], body),
            ([(12, 156), (58, 156), (112, 100)], accent),
            (route, DARK),
        ]
        for width in (16, 10):
            for pts, rgb in paths:
                polyline(c, "Channel", pts, "FFFFFF" if width == 16 else rgb, width)
        for pos, rgb in zip([(12, 44), (12, 156), (418, 100)], [body, accent, DARK]):
            dot(c, "Port", *pos, 11, rgb)
    elif k == "valve":
        for x in (0, 144):
            c.path(
                "Valve body", polygon([(x, -38), (72, 0), (x, 38)]), satin(body), DARK
            )
        c.rect("Stem", 68, -54, 8, 54, MATERIALS["steel"])
        c.rect("Handle", 31, -65, 82, 12, satin(accent), rounded=True)
    elif k == "pump":
        c.path(
            "Support", polygon([(9, 71), (91, 71), (116, 111), (-16, 111)]), satin(DARK)
        )
        c.ellipse("Housing", 0, 0, 100, 100, satin(body), DARK)
        c.path("Direction", polygon([(26, 20), (82, 50), (26, 80)]), "F4F8F9")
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
        c.rect("Feed line", -52, 129, 65, 14, MATERIALS["steel"], DARK)
        c.rect("Head outlet", 80, -52, 20, 63, MATERIALS["steel"], DARK)
        c.rect("Bottom outlet", 80, 240, 20, 63, MATERIALS["steel"], DARK)
        c.cylinder(
            "Chamber", 0, 0, 180, 241, 38, MATERIALS["glass"], MATERIALS["steel"], DARK
        )
        c.cylinder(
            "Liquid",
            4,
            241 * (1 - level),
            172,
            241 * level - 3,
            35,
            satin(body),
            shade(body, 0.36),
        )
        if k == "separator":
            for i in range(6):
                dot(
                    c,
                    "Droplet",
                    27 + 24 * i,
                    (1 - level) * (88 + 57 * (i % 2)),
                    5,
                    body,
                )
            c.rect("Demister", 6, 32, 168, 15, MATERIALS["carbon"])
        else:
            c.rect("Shaft", 85, -83, 10, 280, MATERIALS["steel"])
            c.rect("Motor", 53, -111, 74, 58, satin(DARK), rounded=True)
            for y in (134, 195):
                c.path(
                    "Impeller",
                    polygon(
                        [
                            (27, y - 10),
                            (90, y - 4),
                            (152, y + 9),
                            (152, y + 18),
                            (90, y + 5),
                            (27, y),
                        ]
                    ),
                    satin(accent),
                )
        c.cylinder("Front glass", 0, 0, 180, 241, 38, MATERIALS["glass"], None, DARK)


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


def make_scene(c, spec, width, height):
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

    refs = {}
    entries = spec["components"]
    if not entries:
        raise ValueError("components required")

    def label(name, text, x, y, w, h, size):
        shape = c.text(name, text, x, y, w, h, size, DARK)
        shape.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        for p in shape.text_frame.paragraphs:
            p.alignment = PP_ALIGN.CENTER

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
        TYPES[k](
            c, k, o, o.get("color", TEAL).lstrip("#"), o.get("accent", GOLD).lstrip("#")
        )
        shapes = list(c.slide.shapes)[start:]
        if not shapes:
            raise ValueError("Component is empty")
        group = c.group(name, shapes)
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

    def resolve(p):
        if isinstance(p, str):
            name, anchor = p.rsplit(".", 1)
            return refs[name][anchor]
        return tuple(p)

    for i, l in enumerate(spec.get("links", [])):
        points = [resolve(p) for p in l["points"]]
        polyline(
            c,
            f"Link {i + 1}",
            points,
            l.get("color", DARK),
            l.get("width", 3),
            arrow=l.get("arrow", True),
        )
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
    for i, l in enumerate(spec.get("annotations", [])):
        label(f"Label {i + 1}", l["text"], *l["box"], l.get("size", 18))


def run(config: Path, folder: Path):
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
        make_scene(c, slide, width, height)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        out = Path(tmp) / "scenes.pptx"
        c.save(out)
        folder.mkdir()
        out.rename(folder / out.name)
    return folder / "scenes.pptx"
