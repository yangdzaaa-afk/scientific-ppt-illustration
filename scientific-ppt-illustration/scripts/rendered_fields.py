"""PyVista adapters for editable Cube scalar-field surfaces.

The routines consume parsed CubeData values and preserve Cube affine world
coordinates. They render supplied fields without scientific interpretation.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from math import isfinite
from numbers import Real
from pathlib import Path

import numpy as np
from cube_data import CubeData


def _levels(levels):
    if isinstance(levels, Real) and not isinstance(levels, bool):
        levels = [levels]
    elif isinstance(levels, (str, bytes)) or not isinstance(levels, Iterable):
        raise TypeError("levels must be a finite number or iterable of numbers")
    result = []
    for level in levels:
        if (
            isinstance(level, bool)
            or not isinstance(level, Real)
            or not isfinite(float(level))
        ):
            raise ValueError("levels must contain finite numbers")
        value = float(level)
        if value in result:
            raise ValueError("levels must be distinct")
        result.append(value)
    if not result:
        raise ValueError("supply at least one isosurface level")
    return result


def _co_registered(reference, other, name):
    if not isinstance(other, CubeData):
        raise TypeError(f"{name} must be CubeData")
    if (
        other.counts != reference.counts
        or not np.allclose(other.origin, reference.origin, atol=1e-9, rtol=0)
        or not np.allclose(
            other.grid_vectors, reference.grid_vectors, atol=1e-9, rtol=1e-8
        )
    ):
        raise ValueError(f"{name} must use a co-registered Cube grid")


def _field(cube, difference):
    if not isinstance(cube, CubeData):
        raise TypeError("cube must be CubeData")
    if difference is not None:
        _co_registered(cube, difference, "difference")
    values = np.asarray(cube.values, dtype=np.float64)
    if difference is not None:
        values = values - np.asarray(difference.values, dtype=np.float64)
    if not np.isfinite(values).all():
        raise ValueError("Cube scalar values must be finite")
    return values


def _structured_grid(cube, values, name):
    import pyvista as pv

    # CubeData stores values as x-outer/y-middle/z-inner. VTK point ids use
    # x-fastest/y-middle/z-outer order, so transpose both coordinates and
    # scalar values together. Keeping only one of these transposes silently
    # moves fields onto the wrong geometry on non-cubic grids.
    index = np.indices(cube.counts, dtype=np.float64)
    points = np.empty((*cube.counts, 3), dtype=np.float64)
    points[...] = np.asarray(cube.origin, dtype=np.float64)
    for axis in range(3):
        points += index[axis][..., None] * np.asarray(
            cube.grid_vectors[axis], dtype=np.float64
        )
    grid = pv.StructuredGrid()
    grid.dimensions = cube.counts
    grid.points = points.transpose(2, 1, 0, 3).reshape(-1, 3)
    grid.point_data[name] = values.reshape(cube.counts).transpose(2, 1, 0).reshape(-1)
    return grid


def _color_for(colors, i, level):
    if colors is None:
        return None
    if isinstance(colors, Mapping):
        if level not in colors:
            raise ValueError(f"colors has no entry for level {level}")
        return colors[level]
    if isinstance(colors, str):
        return colors
    return list(colors)[i]


def _normalise_colors(colors, count):
    if colors is None or isinstance(colors, (str, Mapping)):
        return colors
    try:
        values = list(colors)
    except TypeError:
        return colors
    if len(values) != count:
        raise ValueError("colors must have one entry per level")
    return values


def cube_surfaces(
    cube,
    levels,
    *,
    difference=None,
    colors=None,
    opacity=0.55,
    scalars=None,
    scalar_name="secondary",
    max_faces=None,
    **contour_kwargs,
):
    """Return (PolyData, add_mesh_kwargs) for requested Cube isosurfaces.

    difference is subtracted from cube after strict co-registration.
    scalars is an optional co-registered Cube field sampled onto each
    surface for add_mesh(scalars=scalar_name) coloring.
    """
    if (
        not isinstance(opacity, Real)
        or isinstance(opacity, bool)
        or not 0 <= float(opacity) <= 1
    ):
        raise ValueError("opacity must be between 0 and 1")
    levels = _levels(levels)
    colors = _normalise_colors(colors, len(levels))
    values = _field(cube, difference)
    if scalars is not None:
        _co_registered(cube, scalars, "scalars")
        secondary = np.asarray(scalars.values, dtype=np.float64)
        if not np.isfinite(secondary).all():
            raise ValueError("scalar-color values must be finite")
    else:
        secondary = None
    grid = _structured_grid(cube, values, "field")
    minimum, maximum = float(values.min()), float(values.max())
    for level in levels:
        if not minimum < level < maximum:
            raise ValueError("requested level is outside the field range")
    outputs = []
    for i, level in enumerate(levels):
        mesh = grid.contour(isosurfaces=[level], scalars="field", **contour_kwargs)
        if mesh.n_points == 0 or mesh.n_cells == 0:
            raise ValueError(f"requested level {level} produces an empty isosurface")
        kwargs = {"opacity": float(opacity)}
        if max_faces is not None and mesh.n_cells > max_faces:
            raise ValueError("isosurface exceeds max_faces")
        if secondary is not None:
            color_grid = _structured_grid(cube, secondary, scalar_name)
            sampled = mesh.sample(color_grid)
            if (
                sampled.n_points != mesh.n_points
                or scalar_name not in sampled.point_data
            ):
                raise ValueError("could not sample secondary scalar on isosurface")
            mesh = sampled
            kwargs["scalars"] = scalar_name
            if isinstance(colors, str):
                kwargs["cmap"] = colors
        else:
            color = _color_for(colors, i, level)
            if color is not None:
                kwargs["color"] = color
        kwargs["name"] = f"isosurface {level:g}"
        outputs.append((mesh, kwargs))
    return outputs


def render_cube_png(
    cube,
    output,
    levels,
    *,
    difference=None,
    colors=None,
    opacity=0.55,
    scalars=None,
    scalar_name="secondary",
    width=1600,
    height=1200,
    background="FFFFFF",
    transparent=False,
    **contour_kwargs,
):
    """Render supplied Cube isosurfaces to a transparent or opaque PNG.

    This is a display adapter. It preserves the Cube affine coordinates and
    never assigns physical meaning to a scalar field or contour level.
    """
    if any(type(count) is not int or count < 2 for count in cube.counts):
        raise ValueError("Cube isosurface rendering requires at least two samples per axis")
    if type(width) is not int or type(height) is not int or min(width, height) < 128:
        raise ValueError("width and height must be integers >=128")
    if not isinstance(background, str) or len(background) != 6 or any(c not in "0123456789abcdefABCDEF" for c in background):
        raise ValueError("background must be a six-digit RGB color")
    import pyvista as pv

    level_values = _levels(levels)
    surfaces = cube_surfaces(cube, level_values, difference=difference, colors=colors,
                             opacity=opacity, scalars=scalars, scalar_name=scalar_name,
                             **contour_kwargs)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    plotter = pv.Plotter(off_screen=True, window_size=(width, height), border=False)
    try:
        plotter.set_background("#" + background)
        for mesh, kwargs in surfaces:
            if isinstance(kwargs.get("color"), str) and len(kwargs["color"]) == 4 and kwargs["color"].startswith("#"):
                short = kwargs["color"][1:]
                kwargs = {**kwargs, "color": "#" + "".join(channel * 2 for channel in short)}
            plotter.add_mesh(mesh, smooth_shading=True, lighting=True,
                             specular=.28, ambient=.28, diffuse=.78, **kwargs)
        plotter.view_isometric()
        plotter.camera.parallel_projection = True
        plotter.reset_camera()
        plotter.show(auto_close=False, interactive=False)
        plotter.screenshot(str(output), transparent_background=transparent,
                           window_size=(width, height))
    finally:
        plotter.close()
    return {
        "path": str(output), "width": width, "height": height,
        "transparent": transparent, "backend": "PyVista/VTK",
        "levels": level_values,
        "surfaces": len(surfaces), "source_sha256": cube.source_sha256,
        "limits": ["render is a raster preview", "no scalar interpretation"],
    }

