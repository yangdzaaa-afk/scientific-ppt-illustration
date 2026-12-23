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
    if any(isinstance(v, bool) for v in value):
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


def _add_glyphs(plotter, pv, rows, *, smooth=True, opacity=1.0, name="atoms", material=None):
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
        res = 48 if material and len(points) <= 300 else 32
        sphere = pv.Sphere(radius=radius, theta_resolution=res, phi_resolution=res)
        mesh = cloud.glyph(geom=sphere, orient=False, scale=False)
        plotter.add_mesh(mesh, color=color, opacity=row_opacity,
                         smooth_shading=smooth, lighting=True,
                         ambient=.30, diffuse=.74, specular=.34,
                         specular_power=28, name=f"{name}-{index}", **(material or {}))
    return len(groups)


def _add_cylinder(plotter, pv, a, b, radius, color, name, *, opacity=1.0, material=None):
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
                     specular_power=24, name=name, **(material or {}))


def _unit_perpendicular(a, b):
    """Return a stable unit vector perpendicular to a bond direction."""
    axis = tuple(b[i] - a[i] for i in range(3))
    length = sqrt(sum(v * v for v in axis))
    if length <= 1e-12:
        raise ValueError("connection endpoints must not coincide")
    axis = tuple(v / length for v in axis)
    trial = (0.0, 0.0, 1.0) if abs(axis[2]) < .85 else (0.0, 1.0, 0.0)
    side = (axis[1] * trial[2] - axis[2] * trial[1],
            axis[2] * trial[0] - axis[0] * trial[2],
            axis[0] * trial[1] - axis[1] * trial[0])
    norm = sqrt(sum(v * v for v in side))
    return tuple(v / norm for v in side)


def _add_bond_bundle(plotter, pv, a, b, radius, color, name, *, order=1,
                     opacity=1.0, spacing=1.8, material=None):
    """Draw one, two or three explicit parallel rods for a declared bond order."""
    if type(order) is not int or order not in (1, 2, 3):
        raise ValueError("bond order must be 1, 2 or 3")
    side = _unit_perpendicular(a, b)
    offsets = (0.0,) if order == 1 else ((-radius * spacing, radius * spacing)
                                         if order == 2 else
                                         (-radius * spacing, 0.0, radius * spacing))
    for index, offset in enumerate(offsets):
        start = tuple(a[i] + side[i] * offset for i in range(3))
        end = tuple(b[i] + side[i] * offset for i in range(3))
        _add_cylinder(plotter, pv, start, end, radius, color,
                      f"{name}-{index}", opacity=opacity, material=material)


def _endpoint_spec(value, default_shift):
    if isinstance(value, str):
        return value, tuple(default_shift)
    if isinstance(value, dict) and set(value) <= {"site", "shift"} and "site" in value:
        shift = value.get("shift", default_shift)
        if not isinstance(shift, (list, tuple)) or len(shift) != 3 or any(type(v) is not int for v in shift):
            raise ValueError("periodic bond shift must contain three integers")
        return value["site"], tuple(shift)
    raise ValueError("periodic bond endpoint must be a site identity or {site, shift}")


def _periodic_bond_specs(bonds, default_shift):
    if bonds is None:
        return ()
    if not isinstance(bonds, (list, tuple)):
        raise TypeError("periodic bonds must be a sequence")
    result = []
    for row in bonds:
        order = 1; color = "718594"; radius = None
        if isinstance(row, dict):
            if set(row) - {"a", "b", "order", "color", "radius"} or "a" not in row or "b" not in row:
                raise ValueError("periodic bond records require a and b")
            left, right = row["a"], row["b"]
            order = row.get("order", 1); color = _hex(row.get("color", color))
            if "radius" in row:
                radius = float(row["radius"])
        elif isinstance(row, (list, tuple)) and len(row) == 2:
            left, right = row
        elif isinstance(row, (list, tuple)) and len(row) == 4:
            left, left_shift, right, right_shift = row
            left, right = {"site": left, "shift": left_shift}, {"site": right, "shift": right_shift}
        else:
            raise ValueError("periodic bonds must be [site, site], [site, shift, site, shift] or records")
        left = _endpoint_spec(left, default_shift); right = _endpoint_spec(right, default_shift)
        if left == right:
            raise ValueError("periodic bond endpoints must differ")
        if type(order) is not int or order not in (1, 2, 3):
            raise ValueError("periodic bond order must be 1, 2 or 3")
        if radius is not None and (not isfinite(radius) or radius <= 0):
            raise ValueError("periodic bond radius must be positive and finite")
        result.append((left, right, order, color, radius))
    return tuple(result)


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
    direction = tuple(center[i] - plotter.camera.position[i] for i in range(3))
    direction_length = sqrt(sum(value * value for value in direction))
    forward = tuple(value / direction_length for value in direction)
    view_up = tuple(plotter.camera.up)
    right = (forward[1] * view_up[2] - forward[2] * view_up[1],
             forward[2] * view_up[0] - forward[0] * view_up[2],
             forward[0] * view_up[1] - forward[1] * view_up[0])
    right_length = sqrt(sum(value * value for value in right))
    right = tuple(value / right_length for value in right)
    up = (right[1] * forward[2] - right[2] * forward[1],
          right[2] * forward[0] - right[0] * forward[2],
          right[0] * forward[1] - right[1] * forward[0])
    projected_x = [sum((point[i] - center[i]) * right[i] for i in range(3)) for point in points]
    projected_y = [sum((point[i] - center[i]) * up[i] for i in range(3)) for point in points]
    aspect = plotter.window_size[0] / plotter.window_size[1]
    half_height = max(max(abs(value) for value in projected_y),
                      max(abs(value) for value in projected_x) / aspect,
                      .5)
    # parallel_scale is the camera half-height.  Fit the actual projected
    # envelope, including the slide aspect ratio, to avoid clipping rotated cells.
    plotter.camera.parallel_scale = half_height * padding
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
                        transparent=False, show_cell=True, bonds=(), labels=(),
                        show_axes=False, axis_labels=("a", "b", "c"),
                        axis_color="D79B42"):
    """Render explicit periodic replicas, cell frame, labels and caller-declared bonds.

    ``bonds`` never uses distance or element heuristics. Endpoints are either
    site identities in the first displayed cell or ``{"site", "shift"}``
    records. Labels and lattice axes are display annotations only.
    """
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
    positions = {(identity, tuple(shift)): position for identity, shift, position in replicas}
    bond_specs = _periodic_bond_specs(bonds, tuple(start))
    bond_count = 0
    for index, (left, right, order, color, radius) in enumerate(bond_specs):
        if left not in positions or right not in positions:
            raise ValueError("periodic bond endpoint is outside the displayed replicas")
        a, b = positions[left], positions[right]
        _add_bond_bundle(plotter, pv, a, b, radius or .018, color,
                         f"periodic-bond-{index}", order=order)
        points.extend((a, b)); bond_count += 1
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
    if show_axes:
        if not isinstance(axis_labels, (list, tuple)) or len(axis_labels) != 3 or any(not isinstance(v, str) or not v for v in axis_labels):
            raise ValueError("axis_labels must contain three nonempty strings")
        axis_color = _hex(axis_color, "axis_color")
        origin = lattice.world((start[0], start[1], start[2]))
        axis_points = []
        for index, vector in enumerate((lattice.a, lattice.b, lattice.c)):
            end = tuple(origin[i] + vector[i] * counts[index] for i in range(3))
            _add_cylinder(plotter, pv, origin, end, .018, axis_color, f"lattice-axis-{index}")
            axis_points.append(end)
        plotter.add_point_labels(axis_points, list(axis_labels), font_size=16,
                                 text_color="#" + axis_color, point_size=0,
                                 shape=None, always_visible=True,
                                 name="lattice-axis-labels")
        points.extend((origin, *axis_points))
    if labels:
        if labels in (True, "site"):
            labels = [{"identity": site.identity, "shift": list(start), "text": site.identity}
                      for site in periodic.sites]
        if not isinstance(labels, (list, tuple)):
            raise TypeError("labels must be a sequence, true, or 'site'")
        label_points = []; label_text = []
        for row in labels:
            if not isinstance(row, dict) or set(row) - {"identity", "shift", "text"} or "identity" not in row:
                raise ValueError("periodic labels require identity and optional shift/text")
            key = (row["identity"], tuple(row.get("shift", start)))
            if key not in positions:
                raise ValueError("periodic label endpoint is outside the displayed replicas")
            label_points.append(positions[key]); label_text.append(str(row.get("text", key[0])))
        plotter.add_point_labels(label_points, label_text, font_size=14,
                                 text_color="#263746", point_size=0, shape=None,
                                 always_visible=True, name="periodic-site-labels")
    _camera(plotter, points, padding=1.55 if labels or show_axes else 1.35)
    return _save(plotter, output, width=width, height=height, transparent=transparent,
                 metadata={"kind": "periodic", "source_sha256": periodic.source_sha256,
                           "site_replicas": len(replicas), "atom_render_actors": actor_count,
                           "supercell": list(counts), "start": list(start),
                           "show_cell": bool(show_cell),
                           "bonds": bond_count, "labels": len(labels) if isinstance(labels, (list, tuple)) else int(bool(labels)),
                           "show_axes": bool(show_axes),
                           "limits": ["explicit site replicas", "no symmetry or bond inference"]})


def _face_values(faces, n):
    if not isinstance(faces, (list, tuple)) or not faces:
        raise ValueError("polyhedron faces must be a nonempty sequence")
    flat = []
    for face in faces:
        if not isinstance(face, (list, tuple)) or len(face) < 3:
            raise ValueError("each polyhedron face needs at least three indices")
        if any(type(v) is not int for v in face):
            raise ValueError("polyhedron face indices must be integers")
        values = list(face)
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
    seen = set(); connection_count = 0; kind_counts = defaultdict(int)
    styles = {
        "bond": ("596B77", .22, "solid", 1),
        "surface_bond": ("566B78", .27, "solid", 1),
        "coordination": ("D08A32", .15, "solid", 1),
        "contact": ("8A9AA3", .12, "dash", 1),
        "weak_contact": ("8A9AA3", .10, "dash", 1),
        "interaction": ("8667A9", .095, "dot", 1),
    }
    for index, connection in enumerate(connections):
        if not isinstance(connection, (list, tuple)) or len(connection) != 3:
            raise ValueError("adsorption connection must be [key, key, kind]")
        u, v, kind = connection
        pair = frozenset((u, v))
        if pair in seen or u == v or u not in by_key or v not in by_key or kind not in styles:
            raise ValueError("adsorption connection is invalid or duplicated")
        seen.add(pair); a, _, _ = by_key[u]; b, _, _ = by_key[v]
        color, factor, pattern, order = styles[kind]
        radius = min(by_key[u][1], by_key[v][1]) * factor
        if pattern == "solid":
            _add_bond_bundle(plotter, pv, a, b, radius, color, f"{kind}-{index}", order=order)
        else:
            # Dashed and dotted contacts are display conventions, never inferred bonds.
            segments = 7 if pattern == "dot" else 5
            for segment in range(segments):
                left = segment / segments + (.12 if pattern == "dot" else .08) / segments
                right = segment / segments + (.46 if pattern == "dot" else .72) / segments
                p = tuple(a[i] + (b[i] - a[i]) * left for i in range(3))
                q = tuple(a[i] + (b[i] - a[i]) * right for i in range(3))
                _add_cylinder(plotter, pv, p, q, radius, color,
                              f"{kind}-{index}-{segment}")
        connection_count += 1; kind_counts[kind] += 1
    actor_count = _add_glyphs(plotter, pv, rows, name="adsorption-atoms")
    _camera(plotter, points)
    return _save(plotter, output, width=width, height=height, transparent=transparent,
                 metadata={"kind": "adsorption", "atoms": len(atoms),
                           "connections": connection_count, "atom_render_actors": actor_count,
                           "connection_kinds": dict(sorted(kind_counts.items())),
                           "limits": ["explicit roles and contacts", "contact lines are not inferred bonds"]})
