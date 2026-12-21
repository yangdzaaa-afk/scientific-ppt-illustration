"""Tests for PyVista Cube isosurface adapters."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cube_data import CubeData
from rendered_fields import cube_surfaces


def cube(values, vectors=((1, 0, 0), (0, 1, 0), (0, 0, 1)), origin=(10, 20, 30)):
    return CubeData(
        (5, 5, 5),
        origin,
        vectors,
        tuple(values),
        (),
        (),
        (),
        "angstrom",
        "sha",
        origin,
        vectors,
        "fixture",
    )


def radial():
    return cube(
        [
            (i - 2) ** 2 + (j - 2) ** 2 + (k - 2) ** 2 - 3
            for i in range(5)
            for j in range(5)
            for k in range(5)
        ]
    )


def test_surfaces_keep_affine_world_coordinates_and_levels():
    result = cube_surfaces(radial(), [-2, 2], colors=["#f00", "#00f"], opacity=0.4)
    assert len(result) == 2
    for (mesh, options), level, color in zip(result, [-2, 2], ["#f00", "#00f"]):
        assert mesh.n_points and mesh.n_cells
        assert options["opacity"] == 0.4
        assert options["color"] == color
        assert options["name"] == f"isosurface {level:g}"
        assert np.all(mesh.points[:, 0] >= 8.9)
        assert np.all(mesh.points[:, 0] <= 14.1)


def test_difference_and_secondary_scalar_coloring():
    base = radial()
    zero = cube([1.0] * 125)
    secondary = cube(
        [i + 2 * j + 3 * k for i in range(5) for j in range(5) for k in range(5)]
    )
    meshes = cube_surfaces(
        base,
        [0],
        difference=zero,
        scalars=secondary,
        colors="viridis",
        scalar_name="potential",
    )
    mesh, options = meshes[0]
    assert mesh.n_points and "potential" in mesh.point_data
    assert options["scalars"] == "potential"
    assert options["cmap"] == "viridis"


def test_rejects_unregistered_grids_and_invalid_options():
    base = radial()
    shifted = cube(base.values, origin=(10, 20, 31))
    with pytest.raises(ValueError, match="co-registered"):
        cube_surfaces(base, [0], difference=shifted)
    with pytest.raises(ValueError, match="opacity"):
        cube_surfaces(base, [0], opacity=1.1)
    with pytest.raises(ValueError, match="colors"):
        cube_surfaces(base, [0, 1], colors=["red"])
    with pytest.raises(ValueError, match="outside"):
        cube_surfaces(base, [100])


def test_negative_levels_are_regular_contours():
    result = cube_surfaces(radial(), [-2])
    mesh, options = result[0]
    assert mesh.n_points
    assert options["name"] == "isosurface -2"


def test_non_cubic_cube_axis_order_preserves_area_and_secondary_sampling():
    counts = (3, 4, 5)
    values = tuple(i for i in range(3) for _j in range(4) for _k in range(5))
    secondary = tuple(10 * i + j + 0.1 * k
                     for i in range(3) for j in range(4) for k in range(5))
    base = CubeData(counts, (10, 20, 30), ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
                    values, (), (), (), "angstrom", "base", (10, 20, 30),
                    ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "fixture")
    color_field = CubeData(counts, (10, 20, 30), ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
                           secondary, (), (), (), "angstrom", "secondary", (10, 20, 30),
                           ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "fixture")
    mesh, options = cube_surfaces(base, [1.5], scalars=color_field,
                                  scalar_name="potential")[0]
    assert mesh.area == pytest.approx(12.0, abs=1e-8)
    assert mesh.n_points == 20
    assert options["scalars"] == "potential"
    assert np.all(np.isfinite(mesh.point_data["potential"]))
    assert np.all(mesh.point_data["vtkValidPointMask"] == 1)


def test_render_cube_png_produces_real_image_and_rejects_thin_grids(tmp_path):
    from PIL import Image
    from rendered_fields import render_cube_png
    path = tmp_path / "field.png"
    result = render_cube_png(radial(), path, (level for level in [-2, 2]), colors=["#f00", "#00f"],
                             width=320, height=240)
    assert result["surfaces"] == 2
    assert Image.open(path).size == (320, 240)
    thin = CubeData((1, 5, 5), (0, 0, 0), ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
                    tuple([0.0] * 25), (), (), (), "angstrom", "sha", (0, 0, 0),
                    ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "fixture")
    with pytest.raises(ValueError, match="two samples"):
        render_cube_png(thin, path, [0])
