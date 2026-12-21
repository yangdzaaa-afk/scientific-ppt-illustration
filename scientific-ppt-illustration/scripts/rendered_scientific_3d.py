# SPDX-License-Identifier: MIT
"""One optional VTK canvas for structures and caller-declared scalar layers.

The module deliberately treats orbital, density and scalar-field labels as
annotations supplied by the caller. It combines explicit atoms/connections
with Cube isosurfaces without assigning physical meaning to any field.
"""
from __future__ import annotations

from math import hypot, isfinite
from pathlib import Path

from cube_data import CubeData, parse_cube
from rendered_fields import cube_surfaces
from rendered_structures import (
    _add_bond_bundle,
    _add_glyphs,
    _camera,
    _hex,
    _plotter,
    _pyvista,
    _vec,
)


def _cube(value):
    if isinstance(value, CubeData):
        return value
    if isinstance(value, str):
        return parse_cube(value, source_name="scene-layer")
    raise TypeError("field layer requires CubeData or cube text")


def _atom_rows(layer):
    rows = []
    atoms = layer.get("atoms", ())
    if not isinstance(atoms, (list, tuple)) or not atoms:
        raise ValueError("atom layer requires at least one explicit atom")
    for row in atoms:
        if not isinstance(row, dict) or set(row) - {"key", "xyz", "position", "radius", "color", "opacity"}:
            raise ValueError("atom layer has unknown fields")
        position = _vec(row.get("xyz", row.get("position")), "atom position")
        radius = float(row.get("radius", .18)); color = _hex(row.get("color", "AAB6BD"))
        opacity = float(row.get("opacity", 1.0))
        if not isfinite(radius) or radius <= 0 or not 0 < opacity <= 1:
            raise ValueError("atom layer radius/opacity is invalid")
        rows.append((position, radius, color, opacity))
    return rows


def _connection_rows(layer, atoms):
    by_key = {row.get("key"): _vec(row.get("xyz", row.get("position")), "atom position")
              for row in atoms if isinstance(row, dict) and row.get("key")}
    connections = layer.get("connections", ())
    if not isinstance(connections, (list, tuple)):
        raise TypeError("connection layer requires a sequence")
    result = []
    for row in connections:
        if not isinstance(row, dict) or set(row) - {"a", "b", "order", "color", "radius"} or "a" not in row or "b" not in row:
            raise ValueError("connection layer records require a and b")
        a = by_key.get(row["a"], row["a"] if isinstance(row["a"], (list, tuple)) else None)
        b = by_key.get(row["b"], row["b"] if isinstance(row["b"], (list, tuple)) else None)
        if a is None or b is None:
            raise ValueError("connection endpoint must be an atom key or coordinate")
        result.append((a, b, int(row.get("order", 1)), _hex(row.get("color", "718594")), float(row.get("radius", .04))))
    return result


def _fixed_view(plotter, camera):
    keys = {"position", "focal_point", "up", "parallel_scale"}
    if not isinstance(camera, dict) or camera.keys() != keys:
        raise ValueError("camera requires position, focal_point, up and parallel_scale")
    vectors = {key: _vec(camera[key], "camera " + key)
               for key in ("position", "focal_point", "up")}
    scale = camera["parallel_scale"]
    direction = tuple(p - c for p, c in zip(vectors["position"], vectors["focal_point"]))
    a, b, c = direction
    u, v, w = vectors["up"]
    if (type(scale) not in (int, float) or not isfinite(scale) or scale <= 0
            or hypot(b*w - c*v, c*u - a*w, a*v - b*u) <= 1e-12):
        raise ValueError("camera needs a positive scale and a nondegenerate view and up vector")
    plotter.camera_position = (vectors["position"], vectors["focal_point"], vectors["up"])
    plotter.camera.parallel_projection = True
    plotter.camera.parallel_scale = scale
    plotter.enable_lightkit()
    plotter.reset_camera_clipping_range()
    return {**vectors, "parallel_scale": scale}


def render_scientific_3d_png(layers, output, *, width=1600, height=1200,
                             background="FFFFFF", transparent=False,
                             max_faces=None, camera=None):
    """Render explicit structure and scalar layers in one depth-aware scene.

    Supported layer kinds are ``atoms``, ``connections``, ``isosurface``,
    ``scalar_field`` and ``orbital``. The latter two are display names only.
    Every isosurface layer must provide a Cube field and levels.
    """
    if not isinstance(layers, (list, tuple)) or not layers:
        raise ValueError("layers must be a nonempty sequence")
    pv = _pyvista(); plotter, _ = _plotter(pv, width, height, background, transparent)
    points = []; metadata = []; atom_records = []
    try:
        for index, layer in enumerate(layers):
            if not isinstance(layer, dict) or "kind" not in layer:
                raise ValueError("each scientific 3-D layer requires kind")
            kind = layer["kind"]
            if kind == "atoms":
                rows = _atom_rows(layer); atom_records.extend(layer["atoms"])
                _add_glyphs(plotter, pv, rows, name=f"scientific-atoms-{index}")
                points.extend(row[0] for row in rows); metadata.append({"kind": kind, "count": len(rows)})
            elif kind == "connections":
                rows = _connection_rows(layer, atom_records)
                for j, (a, b, order, color, radius) in enumerate(rows):
                    _add_bond_bundle(plotter, pv, a, b, radius, color,
                                     f"scientific-connection-{index}-{j}", order=order)
                    points.extend((a, b))
                metadata.append({"kind": kind, "count": len(rows)})
            elif kind in {"isosurface", "scalar_field", "orbital"}:
                field = _cube(layer.get("cube", layer.get("cube_text")))
                levels = layer.get("levels")
                if levels is None:
                    raise ValueError(f"{kind} layer requires levels")
                secondary = layer.get("scalars", layer.get("scalar_cube_text"))
                secondary = _cube(secondary) if secondary is not None else None
                surfaces = cube_surfaces(field, levels, difference=_cube(layer["difference_text"]) if "difference_text" in layer else None,
                                         colors=layer.get("colors"), opacity=float(layer.get("opacity", .55)),
                                         scalars=secondary, scalar_name=str(layer.get("scalar_name", "secondary")),
                                         max_faces=max_faces)
                for mesh, kwargs in surfaces:
                    plotter.add_mesh(mesh, smooth_shading=True, lighting=True,
                                     ambient=.28, diffuse=.78, specular=.30,
                                     specular_power=28, **kwargs)
                    points.extend(tuple(p) for p in mesh.points)
                metadata.append({"kind": kind, "levels": list(levels),
                                 "source_sha256": field.source_sha256,
                                 "grid_windows": field.windows,
                                 "scalar_unit": field.scalar_unit,
                                 "secondary": secondary is not None,
                                 "field_role": layer.get("field_role")})
            else:
                raise ValueError(f"unsupported scientific 3-D layer kind {kind!r}")
        if camera is None:
            _camera(plotter, points, padding=1.45)
        else:
            camera = _fixed_view(plotter, camera)
        return _save_scientific(plotter, output, width, height, transparent,
                                {"layers": metadata, "camera": camera,
                                 "limits": ["caller-declared layers", "no scalar or orbital interpretation"]})
    finally:
        plotter.close()


def _save_scientific(plotter, output, width, height, transparent, metadata):
    output = Path(output); output.parent.mkdir(parents=True, exist_ok=True)
    plotter.show(auto_close=False, interactive=False)
    plotter.screenshot(str(output), transparent_background=transparent,
                       window_size=(width, height))
    return {"path": str(output), "width": width, "height": height,
            "transparent": transparent, "backend": "PyVista/VTK", **metadata}
