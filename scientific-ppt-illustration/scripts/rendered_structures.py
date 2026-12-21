# SPDX-License-Identifier: MIT
"""Unified optional VTK renderers for periodic, polyhedral and adsorption scenes.

Every renderer consumes explicit scientific geometry.  Periodic replicas,
polyhedron faces and adsorption contacts are caller-declared.  No bonds,
symmetry operations, adsorption sites or coordination numbers are inferred.
"""
from __future__ import annotations

from collections import defaultdict
from math import isfinite, sqrt
from pathlib import Path

from periodic_structure import PeriodicStructure
from structure_styles import atom_color, atom_display_radius


def _pyvista():
    try:
        import pyvista as pv
    except ImportError as exc:
        raise RuntimeError("VTK structure rendering requires the optional requirements-3d.txt dependencies") from exc
    return pv


def _hex(value, label="color"):
    if not isinstance(value, str) or len(value) not in (6, 7):
        raise ValueError(f"{label} must be a six-digit RGB color")
    value = value.removeprefix("#")
    if len(value) != 6 or any(c not in "0123456789abcdefABCDEF" for c in value):
        raise ValueError(f"{label} must be a six-digit RGB color")
    return "#" + value.upper()


def _vec(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{label} must contain three finite coordinates")
    result = tuple(float(v) for v in value)
    if any(not isfinite(v) for v in result):
        raise ValueError(f"{label} must contain three finite coordinates")
    return result


def _resolution(value, label):
    if type(value) is not int or not 128 <= value <= 6000:
        raise ValueError(f"{label} must be an integer between 128 and 6000")
    return value


def _plotter(pv, width, height, background, transparent):
    _resolution(width, "width")
    _resolution(height, "height")
    background = _hex(background, "background")
    plotter = pv.Plotter(off_screen=True, window_size=(width, height), border=False)
    plotter.set_background(background)
    return plotter, background


def _add_glyphs(plotter, pv, rows, *, smooth=True, opacity=1.0, name="atoms"):
    """Add rows of (position, radius, color, opacity) using batched glyphs."""
    groups = defaultdict(list)
    for position, radius, color, row_opacity in rows:
        if not isfinite(radius) or radius <= 0:
            raise ValueError("atom radius must be positive and finite")
        if not 0 < row_opacity <= 1:
            raise ValueError("atom opacity must be in (0,1]")
        groups[(round(radius, 12), color, round(row_opacity * opacity, 6))].append(position)
    for index, ((radius, color, row_opacity), points) in enumerate(groups.items()):
        cloud = pv.PolyData(points)
        sphere = pv.Sphere(radius=radius, theta_resolution=32, phi_resolution=32)
        mesh = cloud.glyph(geom=sphere, orient=False, scale=False)
        plotter.add_mesh(mesh, color=color, opacity=row_opacity,
                         smooth_shading=smooth, lighting=True,
                         ambient=.30, diffuse=.74, specular=.34,
                         specular_power=28, name=f"{name}-{index}")
    return len(groups)


def _add_cylinder(plotter, pv, a, b, radius, color, name, *, opacity=1.0):
    direction = tuple(b[i] - a[i] for i in range(3))
    length = sqrt(sum(v * v for v in direction))
    if length <= 1e-12:
        raise ValueError("connection endpoints must not coincide")
    axis = tuple(v / length for v in direction)
    midpoint = tuple((a[i] + b[i]) / 2 for i in range(3))
    mesh = pv.Cylinder(center=midpoint, direction=axis, radius=radius,
                       height=length, resolution=24, capping=True)
    plotter.add_mesh(mesh, color=color, opacity=opacity, smooth_shading=True,
                     ambient=.28, diffuse=.76, specular=.24,
                     specular_power=24, name=name)


def _camera(plotter, points, *, padding=1.35):
    if not points:
        raise ValueError("at least one geometry point is required")
    xs = [p[0] for p in points]; ys = [p[1] for p in points]; zs = [p[2] for p in points]
    center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2)
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs), 1.0) * padding
    plotter.view_isometric()
    plotter.camera.focal_point = center
    plotter.camera.position = tuple(center[i] + span * (1.0, 0.85, 1.15)[i] for i in range(3))
    plotter.camera.parallel_projection = True
    plotter.camera.parallel_scale = span
    plotter.enable_lightkit()


def _save(plotter, output, *, width, height, transparent, metadata):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        plotter.show(auto_close=False, interactive=False)
        plotter.screenshot(str(output), transparent_background=transparent,
                           window_size=(width, height))
    finally:
        plotter.close()
    return {"path": str(output), "width": width, "height": height,
            "transparent": transparent, "backend": "PyVista/VTK", **metadata}


def render_periodic_png(periodic, output, *, counts=(1, 1, 1), start=(0, 0, 0),
                        style="vesta", width=1600, height=1200, background="FFFFFF",
                        transparent=False, show_cell=True):
    """Render explicit periodic site replicas and an optional unit-cell frame."""
    if not isinstance(periodic, PeriodicStructure):
        raise TypeError("periodic must be PeriodicStructure")
    periodic.validate()
    if type(counts) not in (tuple, list) or len(counts) != 3 or any(type(v) is not int or v < 1 for v in counts):
        raise ValueError("counts must contain three positive integers")
    if type(start) not in (tuple, list) or len(start) != 3 or any(type(v) is not int for v in start):
        raise ValueError("start must contain three integers")
    pv = _pyvista(); plotter, _ = _plotter(pv, width, height, background, transparent)
    rows = []; points = []; replicas = []
    for cell_i in range(counts[0]):
        for cell_j in range(counts[1]):
            for cell_k in range(counts[2]):
                shift = (start[0] + cell_i, start[1] + cell_j, start[2] + cell_k)
                for site in periodic.sites:
                    fractional = tuple(site.fractional[i] + shift[i] for i in range(3))
                    position = periodic.lattice_geometry.world(fractional)
                    radius = atom_display_radius(site.element, style, model="ball-stick")
                    rows.append((position, radius, atom_color(site.element, style), max(.25, min(1., site.occupancy))))
                    points.append(position); replicas.append((site.identity, shift, position))
    actor_count = _add_glyphs(plotter, pv, rows, name="periodic-atoms")
    lattice = periodic.lattice_geometry
    if show_cell:
        corners = [lattice.world((i, j, k)) for i in (start[0], start[0] + counts[0])
                   for j in (start[1], start[1] + counts[1]) for k in (start[2], start[2] + counts[2])]
        edge_pairs = []
        for i in (0, 1):
            for j in (0, 1):
                edge_pairs.append((i * 4 + j * 2, i * 4 + j * 2 + 1))
        for i in (0, 1):
            edge_pairs.append((i * 4, i * 4 + 2))
            edge_pairs.append((i * 4 + 1, i * 4 + 3))
        for j in (0, 1):
            edge_pairs.append((j * 2, j * 2 + 4))
            edge_pairs.append((j * 2 + 1, j * 2 + 5))
        for index, (u, v) in enumerate(edge_pairs):
            _add_cylinder(plotter, pv, corners[u], corners[v], .012, "#718594", f"cell-edge-{index}")
        points.extend(corners)
    _camera(plotter, points)
    return _save(plotter, output, width=width, height=height, transparent=transparent,
                 metadata={"kind": "periodic", "source_sha256": periodic.source_sha256,
                           "site_replicas": len(replicas), "atom_render_actors": actor_count,
                           "supercell": list(counts), "start": list(start),
                           "show_cell": bool(show_cell),
                           "limits": ["explicit site replicas", "no symmetry or bond inference"]})


def _face_values(faces, n):
    if not isinstance(faces, (list, tuple)) or not faces:
        raise ValueError("polyhedron faces must be a nonempty sequence")
    flat = []
    for face in faces:
        if not isinstance(face, (list, tuple)) or len(face) < 3:
            raise ValueError("each polyhedron face needs at least three indices")
        values = [int(v) for v in face]
        if len(set(values)) != len(values) or any(v < 0 or v >= n for v in values):
            raise ValueError("polyhedron face index is outside vertices")
        flat.extend([len(values), *values])
    return flat


def render_coordination_polyhedra_png(polyhedra, output, *, atoms=(), width=1600,
                                      height=1200, background="FFFFFF", transparent=False):
    """Render caller-declared polyhedron faces and optional atom spheres."""
    if not isinstance(polyhedra, (list, tuple)) or not polyhedra:
        raise ValueError("polyhedra must be a nonempty sequence")
    pv = _pyvista(); plotter, _ = _plotter(pv, width, height, background, transparent)
    points = []; atom_rows = []
    for index, poly in enumerate(polyhedra):
        if not isinstance(poly, dict): raise TypeError("polyhedron must be an object")
        vertices = [_vec(v, "polyhedron vertex") for v in poly.get("vertices", ())]
        if len(vertices) < 4: raise ValueError("polyhedron needs at least four vertices")
        faces = _face_values(poly.get("faces"), len(vertices))
        color = _hex(poly.get("color", "7F9FB2"))
        opacity = float(poly.get("opacity", .34))
        if not 0 < opacity <= 1: raise ValueError("polyhedron opacity must be in (0,1]")
        mesh = pv.PolyData(vertices, faces)
        plotter.add_mesh(mesh, color=color, opacity=opacity, show_edges=True,
                         edge_color="#4D6673", line_width=1.0, smooth_shading=False,
                         name=f"polyhedron-{index}")
        points.extend(vertices)
    for row in atoms:
        if not isinstance(row, dict): raise TypeError("coordination atom must be an object")
        position = _vec(row.get("position"), "coordination atom position")
        radius = float(row.get("radius", .18)); color = _hex(row.get("color", "AAB6BD"))
        if radius <= 0 or not isfinite(radius): raise ValueError("coordination atom radius invalid")
        atom_rows.append((position, radius, color, float(row.get("opacity", 1.0)))); points.append(position)
    actor_count = _add_glyphs(plotter, pv, atom_rows, name="coordination-atoms") if atom_rows else 0
    _camera(plotter, points)
    return _save(plotter, output, width=width, height=height, transparent=transparent,
                 metadata={"kind": "coordination_polyhedra", "polyhedra": len(polyhedra),
                           "atom_render_actors": actor_count,
                           "limits": ["explicit vertices and faces", "no coordination inference"]})


def render_adsorption_png(atoms, connections, output, *, width=1600, height=1200,
                          background="FFFFFF", transparent=False):
    """Render explicit support/active-site/adsorbate atoms and contacts."""
    if not isinstance(atoms, (list, tuple)) or not 0 < len(atoms) <= 10000:
        raise ValueError("atoms must contain 1 to 10000 explicit records")
    if not isinstance(connections, (list, tuple)):
        raise TypeError("connections must be a sequence")
    pv = _pyvista(); plotter, _ = _plotter(pv, width, height, background, transparent)
    by_key = {}; rows = []; points = []
    role_colors = {"support": "718594", "site": "E0A84E", "adsorbate": "4F82B8"}
    for row in atoms:
        if not isinstance(row, dict): raise TypeError("adsorption atom must be an object")
        key = row.get("key"); role = row.get("role")
        if not isinstance(key, str) or not key or key in by_key or role not in role_colors:
            raise ValueError("adsorption atom key and role must be unique and explicit")
        position = _vec(row.get("xyz"), "adsorption atom xyz")
        radius = float(row.get("radius", .18)); color = _hex(row.get("color", role_colors[role]))
        if radius <= 0 or not isfinite(radius): raise ValueError("adsorption atom radius invalid")
        by_key[key] = (position, radius, role); rows.append((position, radius, color, 1.0)); points.append(position)
    seen = set(); connection_count = 0
    for index, connection in enumerate(connections):
        if not isinstance(connection, (list, tuple)) or len(connection) != 3:
            raise ValueError("adsorption connection must be [key, key, kind]")
        u, v, kind = connection
        pair = frozenset((u, v))
        if pair in seen or u == v or u not in by_key or v not in by_key or kind not in ("bond", "contact"):
            raise ValueError("adsorption connection is invalid or duplicated")
        seen.add(pair); a, _, _ = by_key[u]; b, _, _ = by_key[v]
        if kind == "bond":
            _add_cylinder(plotter, pv, a, b, min(by_key[u][1], by_key[v][1]) * .22,
                          "#596B77", f"bond-{index}")
            connection_count += 1
        else:
            # Dashed contacts are display conventions, never inferred bonds.
            for segment in range(5):
                left = segment / 5 + .08 / 5; right = segment / 5 + .72 / 5
                p = tuple(a[i] + (b[i] - a[i]) * left for i in range(3))
                q = tuple(a[i] + (b[i] - a[i]) * right for i in range(3))
                _add_cylinder(plotter, pv, p, q, min(by_key[u][1], by_key[v][1]) * .12,
                              "#8A9AA3", f"contact-{index}-{segment}")
            connection_count += 1
    actor_count = _add_glyphs(plotter, pv, rows, name="adsorption-atoms")
    _camera(plotter, points)
    return _save(plotter, output, width=width, height=height, transparent=transparent,
                 metadata={"kind": "adsorption", "atoms": len(atoms),
                           "connections": connection_count, "atom_render_actors": actor_count,
                           "limits": ["explicit roles and contacts", "contact lines are not inferred bonds"]})
