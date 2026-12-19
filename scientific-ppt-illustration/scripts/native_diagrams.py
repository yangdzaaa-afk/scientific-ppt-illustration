# SPDX-License-Identifier: MIT
"""Native scientific plates. Original conceptual geometry, in logical pixels."""

from contextlib import contextmanager
from math import cos, hypot, pi, sin, sqrt
from random import Random

from edit_native import set_semantic_metadata
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx_primitives import el, gradient, radial_gradient
from scientific_components import ellipse_path, polygon
from visual_scenes import rounded_path, shade

INK = "203946"
RULE = "627985"
MUTED = "506875"
PAGE = "FFFFFF"


@contextmanager
def group(c, name, **metadata):
    start = len(c.slide.shapes)
    yield
    obj = c.group(name, list(c.slide.shapes)[start:])
    if metadata:
        set_semantic_metadata(obj, metadata)


def text(c, name, value, x, y, w, size=16, color=INK, bold=False):
    """Position each label by its centre, without automatic wrapping or fitting."""
    h = size * 1.75
    shape = c.text(name, value, x - w / 2, y - h / 2, w, h, size, color)
    tf = shape.text_frame
    tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = False
    for p in tf.paragraphs:
        p.alignment = PP_ALIGN.CENTER
        for run in p.runs:
            run.font.bold = bold
    return shape


def stroke(c, name, points, color=RULE, width=1.5, *, arrow=False, radius=0, dash=None):
    obj = c.path(name, rounded_path(points, radius), None, color, width)
    line = obj._element.spPr.ln
    if dash:
        line.append(el("prstDash", val=dash))
    if arrow:
        line.append(el("tailEnd", type="triangle"))
    return obj


def leader(c, name, points):
    x, y = points[-1]
    stroke(c, name + " / halo", points, PAGE, 4.3)
    stroke(c, name + " / leader", points)
    c.ellipse(name + " / anchor", x - 3.4, y - 3.4, 6.8, 6.8, INK, PAGE, 1.3)


def wash(color, angle=40, light=0.26, shadow=0.14):
    return gradient(
        [
            (0, shade(color, light), 100),
            (55, color, 100),
            (100, shade(color, -shadow), 100),
        ],
        angle,
    )


def project_face(path, x, y):
    """Parallel projection of an upright sheet. Depth recedes to the right."""
    return [
        (
            kind,
            *(v + x if i % 2 == 0 else y + v - 0.5 * p[i - 1] for i, v in enumerate(p)),
        )
        for kind, *p in path
    ]


def sheet(c, name, x, t, color, face):
    # All mating faces share one orientation and the same projected extent.
    c.path(
        name + " / top",
        polygon([(x, 205), (x + 150, 130), (x + t + 150, 130), (x + t, 205)]),
        shade(color, 0.46),
        shade(color, -0.12),
        0.65,
    )
    c.rect(
        name + " / edge",
        x,
        205,
        t,
        320,
        wash(shade(color, -0.24), 90),
        shade(color, -0.33),
    )
    c.path(
        name + " / face",
        project_face(polygon([(0, 0), (150, 0), (150, 320), (0, 320)]), x + t, 205),
        face,
        shade(color, -0.28),
        1,
    )


def porous_layer(c, name, x):
    # One paired set of diagonal fibre families, cut flush at all four edges.
    with group(c, name, role="porous transport layer"):
        sheet(c, name, x, 14, "516673", wash("66808B"))
        for direction, col in [(1, "304A56"), (-1, "B8C9CC")]:
            mesh = []
            for offset in range(-150, 320, 8):
                lo, hi = max(0, -offset), min(150, 320 - offset)
                if hi > lo:
                    mesh.extend(
                        [
                            ("M", lo if direction == 1 else 150 - lo, offset + lo),
                            ("L", hi if direction == 1 else 150 - hi, offset + hi),
                        ]
                    )
            c.path(
                name + " / fibres",
                project_face(mesh, x + 14, 205),
                None,
                (col, 83),
                1.25,
            )


def catalyst_layer(c, name, x, col):
    with group(c, name, role="catalyst coating"):
        sheet(c, name, x, 6, col, wash(col, 65, 0.36, 0.19))
        rng = Random(1723)
        # Native compound stipple, intentionally schematic, not particle counts.
        for tone in (shade(col, -0.43), shade(col, 0.63)):
            marks = []
            for _ in range(380):
                u, v, r = (
                    rng.uniform(2, 148),
                    rng.uniform(2, 318),
                    rng.uniform(0.45, 1.55),
                )
                marks.extend(ellipse_path(u, v, r * 0.74, r))
            c.path(name + " / texture", project_face(marks, x + 6, 205), (tone, 56))


def fitting(c, name, port, side, color, inlet):
    x, y = port
    outward = -1 if side == "anode" else 1

    def sleeve(offset, w, h):
        a = x + outward * offset
        metallic = gradient(
            [
                (0, "6A8591", 100),
                (26, "F2F7F8", 100),
                (60, "A5B9C2", 100),
                (100, "426070", 100),
            ],
            90,
        )
        c.rect(
            name + " / sleeve",
            min(a, a + outward * w),
            y - h / 2,
            w,
            h,
            metallic,
            "485F6B",
        )

    sleeve(0, 53, 17)
    sleeve(2, 16, 29)
    sleeve(39, 8, 22)
    p = (x + outward * 57, y)
    q = (x + outward * 123, y)
    stroke(c, name + " / direction", [q, p] if inlet else [p, q], color, 4, arrow=True)


def flow_field(c, side, opts, n):
    is_left = side == "anode"
    name = opts["label"]
    col = opts["color"]
    edge = 146 if is_left else 876
    thickness = 29
    # Both grooves are on the inward face. Right plate is cut away to that plane.
    origin = edge + thickness if is_left else edge
    with group(
        c, name, role="flow field", side=side, view="face" if is_left else "cutaway"
    ):
        if is_left:
            sheet(c, name, edge, thickness, "8EABB7", wash("B4C7CF", 48))
        else:
            # Front flange is cut to a narrow land; carry the edge highlight
            # around the top and right side of the section plane.
            c.path(
                name + " / cut rim",
                polygon(
                    [
                        (edge, 205),
                        (edge + 150, 130),
                        (edge + 179, 130),
                        (edge + 179, 450),
                        (edge + 150, 450),
                    ]
                ),
                wash("7F98A7"),
                "526B79",
            )
            c.path(
                name + " / exposed face",
                project_face(
                    polygon([(0, 0), (150, 0), (150, 320), (0, 320)]), origin, 205
                ),
                wash("B4C7CF", 48),
                "526B79",
            )
            c.path(
                name + " / bevel",
                polygon(
                    [
                        (edge, 205),
                        (edge + 150, 130),
                        (edge + 179, 130),
                        (edge + 29, 205),
                    ]
                ),
                ("EEF4F7", 60),
                "8199A2",
                0.7,
            )
        outer = 0 if is_left else 150
        route = [(outer, 36)]
        for i in range(n):
            a, b = (23, 127) if (i % 2 == 0) == is_left else (127, 23)
            route.extend([(a, 36 + i * 248 / (n - 1)), (b, 36 + i * 248 / (n - 1))])
        route.append((outer, 284))
        # Route the inlet and outlet all the way through the edge at the same
        # centre height. A single path avoids a split seam at the bend.
        port_x = origin + outer + (-thickness if is_left else thickness)
        inlet_y = 205 + 36 - outer * 0.5
        commands = [
            ("M", port_x, inlet_y),
            ("L", origin + outer, inlet_y),
            *project_face(rounded_path(route, 14), origin, 205)[1:],
            ("L", port_x, inlet_y + 248),
        ]
        for tone, w in [("E8F2F4", 18), ("405866", 15), (col, 10)]:
            c.path(name + " / channel", commands, None, tone, w)
        # Read each arrow's direction straight from that pass, after mirroring.
        for i in range(n):
            direction = 1 if route[2 * i + 2][0] > route[2 * i + 1][0] else -1
            y = 36 + i * 248 / (n - 1)
            tip = polygon(
                [
                    (origin + 75 + direction * a, y + 167.5 + direction * b)
                    for a, b in [(8, -4), (-4, 7), (-3, 1.5), (-8, -1)]
                ]
            )
            c.path(name + " / flow direction", tip, PAGE)
        for inlet, delta in [(True, 36), (False, 284)]:
            y = 205 + delta - outer * 0.5
            label = opts["inlet" if inlet else "outlet"]
            with group(
                c,
                name + " / " + label,
                role="inlet" if inlet else "outlet",
                anchor=[port_x, y],
            ):
                fitting(c, name, (port_x, y), side, col, inlet)
                text(
                    c,
                    name + " / port",
                    label,
                    63 if is_left else 1137,
                    y - 26,
                    120,
                    15,
                    col,
                    True,
                )


def electrolyzer(c, spec):
    n = spec["passes"]
    if type(n) != int or n not in (4, 6, 8, 10):
        raise ValueError(
            "Use an even number of passes from 4 to 10 for same-edge ports"
        )
    flow_field(c, "anode", spec["anode"], n)
    porous_layer(c, "Anode porous layer", 347)
    with group(
        c, spec["assembly"], role="catalyst-coated membrane", source=spec["source"]
    ):
        catalyst_layer(c, "Anode catalyst", 449, "B26B44")
        with group(c, "Membrane", role="ion-conducting membrane"):
            sheet(c, "Membrane", 545, 12, "A1CDC9", wash("CCEBE4", 35, 0.51, 0.13))
        catalyst_layer(c, "Cathode catalyst", 647, "237E8D")
    porous_layer(c, "Cathode porous layer", 748)
    flow_field(c, "cathode", spec["cathode"], n)
    for side, x, target in [
        ("anode", 208, (230, 177.5)),
        ("cathode", 983, (943, 171.5)),
    ]:
        with group(c, side + " / heading"):
            text(c, side, spec[side]["label"], x, 46, 298, 19, INK, True)
            leader(c, side, [(x, 69), (x, 107), target])
    with group(c, "Membrane / function"):
        text(c, "Membrane", spec["membrane"][0], 606, 46, 264, 19, INK, True)
        text(c, "Ion transport", spec["membrane"][1], 606, 77, 240, 15, MUTED)
        leader(c, "Membrane", [(606, 100), (606, 206)])
    for x, target in [(278, (384, 484)), (875, (793, 481))]:
        with group(c, "Transport / function"):
            leader(c, "PTL", [(x, 563), (x, 545), target])
            text(c, "PTL", spec["porous"][0], x, 585, 263, 16, INK, True)
            text(c, "Transport", spec["porous"][1], x, 613, 268, 13.5, MUTED)
    with group(c, "Catalysts / function"):
        for x, target in [(535, (480, 485)), (614, (675, 486))]:
            leader(c, "Catalysts", [(x, 563), (x, 548), target])
        text(c, "Catalyst", spec["catalyst"][0], 575, 585, 225, 16, INK, True)
        text(c, "Catalysis", spec["catalyst"][1], 575, 613, 225, 13.5, MUTED)
    text(c, "Section note", spec["cutaway"], 977, 654, 430, 13, MUTED)
    text(c, "Scale note", spec["note"], 184, 654, 330, 13, MUTED)


def interface_geometry(spec):
    """Generate indexed topology first, then a single orthographic projection."""
    from pptx_primitives import project

    lattice = spec["lattice"]
    rows, cols, seam = (lattice[k] for k in ("rows", "columns", "seam"))
    if (
        not all(type(v) == int for v in (rows, cols, seam))
        or not 3 <= rows <= 10
        or not 7 <= cols <= 20
        or not 1 <= seam < cols
    ):
        raise ValueError("Supply a bounded honeycomb with an interior seam")
    ripple = lattice["ripple"]
    if not 0 <= ripple <= 0.35 or not 35 <= lattice["elevation"] <= 75:
        raise ValueError("Use a shallow ripple and an unobstructed viewing elevation")
    sites = {}
    edges = []
    for i in range(cols):
        for j in range(rows):
            for k in (0, 1):
                key = (i, j, k)
                x = i * sqrt(3) / 2
                z = j * 3 + (i % 2) * 1.5 + k
                y = ripple * (sin(x * 0.86 + z * 0.45) + 0.4 * cos(z * 1.13))
                sites[key] = (x, y, z)
            edges.append(((i, j, 0), (i, j, 1)))
            for neighbor in (i - 1, i + 1):
                if 0 <= neighbor < cols and j + i % 2 < rows:
                    edges.append(((i, j, 1), (neighbor, j + i % 2, 0)))
    sub, vac = (tuple(spec[k]["index"]) for k in ("substitution", "vacancy"))
    if (
        sub not in sites
        or vac not in sites
        or {sub[0], vac[0]} != {seam - 1, seam}
        or (sub, vac) not in edges
        and (vac, sub) not in edges
    ):
        raise ValueError(
            "Declare adjacent substitution and vacancy across the interface"
        )
    focus = [(a + b) / 2 for a, b in zip(sites[sub], sites[vac])]
    radius = spec["detail"]["radius"]
    if not 1.6 <= radius <= 3:
        raise ValueError("Use a selection radius in 1.6..3 lattice units")
    selected = {
        p
        for p, (x, y, z) in sites.items()
        if hypot(x - focus[0], z - focus[2]) <= radius
    }
    projected = {
        p: project(xyz, lattice["azimuth"], lattice["elevation"])
        for p, xyz in sites.items()
    }
    return projected, [e for e in edges if vac not in e], selected


def fit_sites(coordinates, keys, box):
    x, y, w, h = box
    a, b, _ = zip(*(coordinates[p] for p in keys))
    scale = min(w / (max(a) - min(a) + 0.62), h / (max(b) - min(b) + 0.62))
    tx = x + (w - scale * (max(a) + min(a))) / 2
    ty = y + (h - scale * (max(b) + min(b))) / 2
    return {
        p: (tx + u * scale, ty + v * scale, d)
        for p, (u, v, d) in coordinates.items()
        if p in keys
    }, scale


def draw_domain(c, name, spec, coords, scale, edges, selection=None):
    seam = spec["lattice"]["seam"]
    sub, vac = (tuple(spec[k]["index"]) for k in ("substitution", "vacancy"))
    near = max(p[2] for p in coords.values())
    far = min(p[2] for p in coords.values())
    with group(
        c,
        name,
        role="lateral interface",
        source=spec["source"],
        scale=scale,
        substitution=sub,
        vacancy=vac,
    ):
        # Depth bands keep the editable framework compact. Cross-interface
        # edges use a neutral colour; all edges incident to the vacancy are gone.
        bands = {}
        for a, b in edges:
            if a not in coords or b not in coords:
                continue
            x, y, d = coords[a]
            u, v, e = coords[b]
            level = round(5 * (near - 0.5 * (d + e)) / (near - far))
            domain = (a[0] >= seam) if (a[0] >= seam) == (b[0] >= seam) else None
            bands.setdefault((level, domain), []).extend([("M", x, y), ("L", u, v)])
        for (level, domain), commands in bands.items():
            base = spec["domains"][domain]["color"] if domain is not None else RULE
            col = shade(base, 0.13 + level * 0.084)
            c.path(
                name + " / lattice", commands, None, shade(col, -0.10), scale * 0.115
            )
            c.path(name + " / ridge", commands, None, shade(col, 0.35), scale * 0.068)
        if selection:
            x, y, rx, ry = selection
            c.ellipse("Selection halo", x - rx, y - ry, 2 * rx, 2 * ry, None, PAGE, 5.5)
            c.ellipse("Selection", x - rx, y - ry, 2 * rx, 2 * ry, None, INK, 1.8)
        for p in sorted(coords, key=lambda p: coords[p][2]):
            if p == vac:
                continue
            x, y, d = coords[p]
            role = spec["domains"][int(p[0] >= seam)]
            color = shade(role["color"], 0.42 * (near - d) / (near - far))
            r = 0.218 * scale
            if p == sub:
                color = spec["substitution"]["color"]
                r = 0.31 * scale
            fill = radial_gradient(
                [
                    (0, shade(color, 0.31), 100),
                    (43, shade(color, 0.07), 100),
                    (84, shade(color, -0.16), 100),
                    (100, shade(color, -0.21), 100),
                ],
                focus=(0.36, 0.32),
            )
            c.ellipse(
                name
                + " / "
                + ("Substitution " if p == sub else "Node ")
                + ".".join(map(str, p)),
                x - r,
                y - r,
                r * 2,
                r * 2,
                fill,
            )
        x, y, _ = coords[vac]
        r = 0.218 * scale
        mark = c.ellipse(
            name + " / Vacancy", x - r, y - r, r * 2, r * 2, None, INK, 1.9
        )
        mark._element.spPr.ln.append(el("prstDash", val="dash"))


def lateral_interface(c, spec):
    coords, edges, selected = interface_geometry(spec)
    full, s = fit_sites(coords, coords, (43, 120, 662, 457))
    detail, t = fit_sites(coords, selected, (768, 142, 374, 388))
    if t <= s:
        raise ValueError("Detail must be larger than overview")
    sub, vac = (tuple(spec[k]["index"]) for k in ("substitution", "vacancy"))

    def center(points):
        return tuple((a + b) / 2 for a, b in zip(points[sub][:2], points[vac][:2]))

    x, y = center(full)
    u, v = center(detail)
    compression = sin(spec["lattice"]["elevation"] * pi / 180)
    r = spec["detail"]["radius"] * s
    R = r * t / s
    dx, dy = u - x, (v - y) / compression
    distance = hypot(dx, dy)
    nx, ny = dx / distance, dy / distance
    q = (r - R) / distance
    if (
        abs(q) >= 1
        or u + R > 1195
        or u - R < 710
        or v + R * compression > 545
        or v - R * compression < 100
    ):
        raise ValueError("Selection and inset must fit")
    with group(c, "Detail guides", role="magnification", selection=sorted(selected)):
        for sign in (-1, 1):
            tx = q * nx - sign * sqrt(1 - q * q) * ny
            ty = (q * ny + sign * sqrt(1 - q * q) * nx) * compression
            stroke(
                c,
                "Detail projection",
                [(x + tx * r, y + ty * r), (u + tx * R, v + ty * R)],
                "8397A4",
                1.45,
                dash="dash",
            )
        c.ellipse(
            "Inset",
            u - R,
            v - R * compression,
            2 * R,
            2 * R * compression,
            "F7FAFB",
            "A7BCC5",
            1.2,
        )
    draw_domain(c, "Interface", spec, full, s, edges, (x, y, r, r * compression))
    draw_domain(c, spec["detail"]["label"], spec, detail, t, edges)
    for i in (0, 1):
        # Labels sit over the two declared material domains.
        p = (
            (max(0, spec["lattice"]["seam"] // 2 - 1), 0, 0)
            if not i
            else ((spec["lattice"]["seam"] + spec["lattice"]["columns"]) // 2, 0, 0)
        )
        a, b, _ = full[p]
        role = spec["domains"][i]
        text(c, role["label"], role["label"], a, 61, 172, 19, role["color"], True)
        stroke(c, "Domain annotation", [(a, 84), (a, b - 0.28 * s)], role["color"], 1.6)
    for p, key, side in [(sub, "substitution", -1), (vac, "vacancy", 1)]:
        a, b, _ = detail[p]
        ty = 61 if side < 0 else 580

        # Search vertical lanes on either side of the target centre. Keep
        # at least the halo width free around every unrelated node.
        def clearance(delta, a=a, b=b, p=p, side=side):
            return min(
                (
                    abs(px - a - delta) - t * (0.31 if j == sub else 0.218)
                    for j, (px, py, _) in detail.items()
                    if j != p and side * (py - b) > 0
                ),
                default=t,
            )

        delta = max(
            [0, *[s * t * i / 100 for i in range(1, 16) for s in (-1, 1)]],
            key=clearance,
        )
        if clearance(delta) < 3:
            raise ValueError("No clear label lane; adjust azimuth or detail radius")
        lane = a + delta
        with group(c, key + " / callout", index=p):
            text(c, key, spec[key]["label"], lane, ty, 330, 19, INK, True)
            leader(
                c, key, [(lane, ty - side * 26), (lane, b + side * 0.36 * t), (a, b)]
            )
    text(c, "Scale note", spec["note"], 237, 634, 448, 14, MUTED)


def draw_diagram(c, spec, width, height):
    if any(
        key in spec
        for key in ("components", "site_views", "links", "annotations", "dimensions")
    ):
        raise ValueError("Use a dedicated slide for a native diagram")
    if (width, height) != (1200, 675) or not spec.get("source", "").strip():
        raise ValueError("Provide a source and use a 1200 by 675 diagram canvas")
    if spec["diagram"] == "electrolyzer":
        electrolyzer(c, spec)
    elif spec["diagram"] == "lateral_interface":
        lateral_interface(c, spec)
    else:
        raise ValueError("Unknown native diagram")
    if any(
        s.left < 0
        or s.top < 0
        or s.left + s.width > c.presentation.slide_width
        or s.top + s.height > c.presentation.slide_height
        for s in c.slide.shapes
    ):
        raise ValueError("Check diagram bounds and label clearance")
