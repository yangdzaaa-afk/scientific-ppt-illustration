# SPDX-License-Identifier: MIT
"""Read completed calculations and write Origin requests or VTK views."""

import csv
from itertools import zip_longest
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np


def numeric(values):
    a = np.asarray(values, dtype=float)
    if not a.size or not np.isfinite(a).all():
        raise ValueError("Expected finite samples")
    return a


def csv_columns(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f)
        names = next(rows)
        data = numeric(list(rows))
    if data.ndim != 2 or data.shape[1] != len(names) or len(set(names)) != len(names):
        raise ValueError("Expected a rectangular CSV with distinct column names")
    return dict(zip(names, data.T, strict=True))


def volume(path, job):
    fmt = job["format"].lower()
    if fmt == "cube":
        from cube_data import read_cube

        c = read_cube(
            path, length_unit=job.get("length_unit"), scalar_unit=job["quantity"]
        )
        return (
            numeric(c.values).reshape(c.counts),
            numeric(c.grid_vectors),
            numeric(c.origin),
            job["quantity"],
        )
    from pymatgen.io.vasp.outputs import Chgcar, Elfcar, Locpot

    reader, quantity = {
        "chgcar": (Chgcar, "Electron density (e Å⁻³)"),
        "elfcar": (Elfcar, "ELF"),
        "locpot": (Locpot, "Potential (eV)"),
    }[fmt]
    obj = reader.from_file(path)
    channel = job.get("channel", "total")
    keys = set(obj.data)
    if fmt != "chgcar" and keys in ({"spin_up", "spin_down"}, {"total", "diff"}):
        if channel not in ("spin_up", "spin_down"):
            raise ValueError(
                "Specify spin_up or spin_down for two-channel LOCPOT/ELFCAR"
            )
        source_key = (
            channel
            if channel in keys
            else {"spin_up": "total", "spin_down": "diff"}[channel]
        )
    elif channel not in keys or ("diff_x" in keys and channel == "diff"):
        raise ValueError(
            "Choose a stored scalar channel. Use diff_x, diff_y or diff_z for noncollinear data"
        )
    else:
        source_key = channel
    values = numeric(obj.data[source_key])
    # VASP stores the density multiplied by the cell volume.
    if fmt == "chgcar":
        values = values / obj.structure.volume
        if channel != "total":
            quantity = "Spin density (e Å⁻³)"
    if channel != "total":
        quantity += f" [{channel}]"
    return (
        values,
        obj.structure.lattice.matrix / np.array(values.shape)[:, None],
        np.zeros(3),
        quantity,
    )


def read_field(base, j):
    data, step, start, name = volume(base / j["source"], j)
    for other in j.get("subtract", []):
        ref, basis, offset, _ = volume(base / other, j)
        if (
            ref.shape != data.shape
            or not np.allclose(basis, step, atol=1e-9, rtol=1e-8)
            or not np.allclose(offset, start, atol=1e-9, rtol=0)
        ):
            raise ValueError("Difference requires co-registered grids")
        data = data - ref
    return data, step, start, ("Δ " if j.get("subtract") else "") + name


def line(root, key, x, curves, axes, kind="line"):
    if len(x) < 2 or not curves or len(axes) != 2:
        raise ValueError("Expected at least two samples and two axes")
    source = key + ".csv"
    with (root / source).open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Coordinate", *curves])
        writer.writerows(numeric(np.column_stack([x, *curves.values()])))
    return dict(
        id=key,
        source=source,
        axes=axes,
        curves=[dict(x="Coordinate", y=y, kind=kind) for y in curves],
    )


def contour(root, key, values, bounds, axes, j, info):
    if min(values.shape) < 2 or len(axes) != 2:
        raise ValueError("Expected two matrix axes")
    source = key + ".csv"
    np.savetxt(root / source, numeric(values), delimiter=",")
    info["matrix_range"] = [float(values.min()), float(values.max())]
    return dict(
        id=key,
        source=source,
        axes=axes,
        kind="contour",
        xymap=list(map(float, bounds)),
        fill_only=True,
        **{k: j[k] for k in ("levels", "palette") if k in j},
    )


def grid_panel(base, root, j, info):
    data, steps, start, name = read_field(base, j)
    a = j["axis"]
    if type(a) is not int or a not in (0, 1, 2):
        raise ValueError("Use lattice direction 0, 1 or 2")
    key = j["id"]
    info.update(
        quantity=name,
        steps_A=steps.tolist(),
        origin_A=start.tolist(),
        grid=list(data.shape),
    )
    u, v = [i for i in range(3) if i != a]
    normal = np.cross(steps[u], steps[v])
    normal /= np.linalg.norm(normal)
    if normal @ steps[a] < 0:
        normal = -normal
    distance = float(normal @ steps[a])
    info.update(normal=normal.tolist(), plane_spacing_A=distance)
    if j["format"].lower() == "chgcar":
        # One periodic voxel per sample. The last plane is not a repeated edge.
        info["integral_e"] = float(data.sum() * abs(np.linalg.det(steps)))
    if j["mode"] == "average":
        x = np.arange(data.shape[a]) * distance
        avg = data.mean(axis=(u, v))
        curves = {name: avg}
        if "vacuum_A" in j or "fermi_eV" in j:
            if (
                j["format"].lower() != "locpot"
                or j.get("subtract")
                or j.get("channel", "total") != "total"
                or not {"vacuum_A", "fermi_eV"} <= j.keys()
            ):
                raise ValueError(
                    "Work function requires total LOCPOT and aligned Fermi energy"
                )
            lo, hi = numeric(j["vacuum_A"])
            tol = distance * 1e-9
            region = avg[(x >= lo - tol) & (x <= hi + tol)]
            if len(region) < 2:
                raise ValueError("Choose a sampled vacuum interval")
            ef = float(j["fermi_eV"])
            level = float(region.mean())
            info.update(
                vacuum_eV=level,
                vacuum_range_eV=float(np.ptp(region)),
                work_function_eV=level - ef,
            )
            curves.update(Vacuum=np.full_like(avg, level), Fermi=np.full_like(avg, ef))
        return line(root, key, x, curves, j.get("axes", ["Normal distance (Å)", name]))
    idx = j["index"]
    if type(idx) is not int or idx < 0 or idx >= data.shape[a]:
        raise ValueError("Slice outside volume")
    origin = start + steps[a] * idx
    info.update(plane_origin_A=origin.tolist(), plane_axes=[u, v])
    spans = [np.linalg.norm(steps[k]) * (data.shape[k] - 1) for k in (u, v)]
    if abs(steps[u] @ steps[v]) > 1e-8 * np.linalg.norm(steps[u]) * np.linalg.norm(
        steps[v]
    ):
        import pyvista as pv

        # Keep each original (u,v) sample at its true Cartesian position.
        section = np.take(data, idx, axis=a)
        if min(section.shape) < 2:
            raise ValueError("Slice requires two varying axes")
        grid = pv.StructuredGrid()
        grid.points = (
            np.indices(section.shape).reshape(2, -1, order="F").T @ steps[[u, v]]
            + origin
        )
        grid.dimensions = (*section.shape, 1)
        grid.point_data[name] = section.ravel(order="F")
        center = grid.points.mean(axis=0)
        up = np.cross(normal, steps[u])
        if up @ steps[v] < 0:
            normal, up = -normal, -up
        job = {
            "view": [(center + normal).tolist(), center.tolist(), up.tolist()],
            "outline": False,
            **j,
        }
        return render_view(grid, grid, name, root, job, key, info)
    return contour(
        root,
        key,
        np.take(data, idx, axis=a).T,
        [0, spans[0], 0, spans[1]],
        j.get("axes", ["u (Å)", "v (Å)"]),
        j,
        info,
    )


def descriptors(base, root, j, info):
    cols = csv_columns(base / j["source"])
    x, y, z = [cols[j[c]] for c in ("x", "y", "z")]
    xx, xi = np.unique(x, return_inverse=True)
    yy, yi = np.unique(y, return_inverse=True)
    if (
        len(xx) * len(yy) != len(z)
        or len(set(zip(x, y))) != len(z)
        or any(
            len(q) < 2
            or not np.allclose(np.diff(q), q[1] - q[0], rtol=1e-8, atol=1e-12)
            for q in (xx, yy)
        )
    ):
        raise ValueError("Need a complete uniformly sampled descriptor grid")
    val = np.empty((len(yy), len(xx)))
    val[yi, xi] = z
    return contour(root, j["id"], val, [xx[0], xx[-1], yy[0], yy[-1]], j["axes"], j, info)


def sampled_barriers(x, e):
    """Resolve measured extrema, retaining the entire interval of a flat summit."""
    if len(e) < 3 or np.any(np.diff(x) <= 0):
        raise ValueError("Specify ordered initial, intermediate and final images")
    edges = np.r_[0, np.flatnonzero(np.diff(e)) + 1, len(e)]
    peaks = []
    for k in range(1, len(edges) - 2):
        a, b = int(edges[k]), int(edges[k + 1] - 1)
        if e[a] <= e[a - 1] or e[b] <= e[b + 1]:
            continue
        left, right = a - 1, b + 1
        while left > 0 and e[left - 1] <= e[left]:
            left -= 1
        while right < len(e) - 1 and e[right + 1] <= e[right]:
            right += 1
        peaks.append(
            dict(
                indices=[a, b],
                coordinate=[float(x[a]), float(x[b])],
                relative_eV=float(e[a]),
                left_index=left,
                right_index=right,
                forward_eV=float(e[a] - e[left]),
                reverse_eV=float(e[b] - e[right]),
            )
        )
    return dict(
        sampled_peaks=peaks,
        reaction_eV=float(e[-1] - e[0]),
        initial_eV=float(e[0]),
        final_eV=float(e[-1]),
        sampled_forward_eV=float(e.max() - e[0]),
        sampled_reverse_eV=float(e.max() - e[-1]),
        highest_index=int(e.argmax()),
        highest_indices=np.flatnonzero(e == e.max()).tolist(),
    )


def neb(base, root, j, info):
    from hashlib import sha256
    from io import BytesIO, StringIO
    from neb_path_units import bind, selected_columns

    multi = "paths" in j
    specs = j.get("paths", [{}])
    if (
        not isinstance(specs, list)
        or not specs
        or not all(isinstance(s, dict) for s in specs)
    ):
        raise ValueError("Specify NEB paths as separate objects")
    if multi and ("structures" in j or "reference_eV" not in j):
        raise ValueError("Use a shared reference_eV and provide structures per path")
    if "reference_eV" in j and (
        type(j["reference_eV"]) not in (int, float)
        or not np.isfinite(j["reference_eV"])
    ):
        raise ValueError("Specify a finite common reference_eV")
    key = j["id"]
    columns = []
    headers = []
    curves = []
    views = []
    paths, bindings = {}, {}
    for n, spec in enumerate(specs, 1):
        if set(spec) - {
            "name",
            "source",
            "coordinate",
            "energy_eV",
            "structures",
            "show",
            "format",
        }:
            raise ValueError("Use common NEB settings at the job level")
        path = j | spec
        name = path.get("name", "NEB" if not multi else "")
        if not isinstance(name, str) or not name.strip() or name in paths:
            raise ValueError("Choose unique NEB path names")
        content = (base / path["source"]).read_bytes()
        if path.get("format", "csv") == "vtst":
            # neb.dat columns are image, cumulative distance, energy, force, ...
            raw = numeric(np.loadtxt(BytesIO(content), ndmin=2, usecols=(0, 1, 2)))
            if np.any(np.diff(raw[:, 0]) != 1):
                raise ValueError("Expected consecutive VTST image numbers")
            x, energy = raw[:, 1], raw[:, 2]
            xlabel, elabel = "Distance (Å)", "Energy (eV)"
            indices = [2, 3]   # VTST: image, cumulative distance, energy, ...
        elif path.get("format", "csv") == "csv":
            xlabel, elabel = path["coordinate"], path["energy_eV"]
            stream = StringIO(content.decode("utf-8-sig"), newline="")
            selected, indices = selected_columns(csv.reader(stream), xlabel, elabel)
            x, energy = numeric(selected).T
        else:
            raise ValueError("NEB accepts CSV or VTST neb.dat")
        if n == 1:
            axes = j.get("axes", [xlabel, "Relative energy (eV)"])
        elif "axes" not in j and xlabel != axes[0]:
            raise ValueError(
                "Specify matching coordinate units with axes for different X labels"
            )
        binding = bind(xlabel, elabel, axes)
        binding.update(source=path["source"], source_sha256=sha256(content).hexdigest(),
                       format=path.get("format", "csv"), source_columns_1based=indices, rows=len(x))
        if n > 1 and next(iter(bindings.values()))["plot_coordinate_unit"] != binding["plot_coordinate_unit"]:
            raise ValueError("Specify one common coordinate unit for the NEB plot; labels alone cannot rescale paths")
        bindings[name] = binding
        x = x * binding["coordinate_to_plot"]
        absolute_eV = energy * binding["energy_to_eV"]
        if n == 1:
            reference = float(j.get("reference_eV", absolute_eV[0]))
        e = absolute_eV - reference
        paths[name] = sampled_barriers(x, e)
        columns.extend([x, e * binding["eV_to_plot"]])
        headers.extend([f"Coordinate{n}" if multi else "Coordinate", name])
        curves.append(dict(x=2 * n - 2, y=2 * n - 1, kind="line_symbol", name=name))
        if "structures" in path:
            views.extend(
                neb_views(
                    base, root, path, x, e, name, key + (f"_p{n}" if multi else "")
                )
            )
    info["reference_eV"] = reference
    info["path_source_bindings"] = bindings
    if multi:
        info["paths"] = paths
    else:
        info.update(paths[name])
    source = key + ".csv"
    with (root / source).open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(zip_longest(*columns, fillvalue=""))
    panel = dict(id=key, source=source, axes=axes, curves=curves)
    if multi:
        panel["legend"] = j.get("legend", "auto")
    return [panel, *views]


def neb_views(base, root, j, x, e, name, key):
    panels = []
    if "structures" in j:
        import pyvista as pv
        from ase.io import read
        from ase.data.colors import jmol_colors
        from ase.data import covalent_radii

        if len(j["structures"]) != len(x):
            raise ValueError("Match each NEB sample with a structure")
        atoms = [read(base / path) for path in j["structures"]]
        if any(not np.array_equal(atoms[0].numbers, m.numbers) for m in atoms):
            raise ValueError("NEB atom identities/order differ")
        points = np.vstack([m.positions for m in atoms])
        bounds = np.vstack((points.min(axis=0) - 1, points.max(axis=0) + 1)).T.ravel()
        for i in j.get("show", sorted({0, int(e.argmax()), len(e) - 1})):
            if i < 0 or i >= len(e):
                raise ValueError("Invalid NEB image index")
            m = atoms[i]
            pl = plotter(j)
            try:
                for n in np.unique(m.numbers):
                    group = pv.PolyData(m.positions[m.numbers == n])
                    mesh = group.glyph(
                        orient=False,
                        scale=False,
                        geom=pv.Sphere(
                            radius=covalent_radii[n] * j.get("radius_factor", 0.65)
                        ),
                    )
                    pl.add_mesh(
                        mesh,
                        color=jmol_colors[n].tolist(),
                        smooth_shading=True,
                        specular=0.2,
                    )
                pl.add_text(
                    f"{name}    Image {i}    {e[i]:+.3f} eV",
                    font_size=13,
                    color="#293448",
                    position="upper_left",
                )
                panels.append(snapshot(pl, root, key + f"_image{i}", j, bounds))
            finally:
                pl.close()
    return panels


def plotter(j):
    import pyvista as pv

    import sys

    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        old = kernel.GetErrorMode()
        kernel.SetErrorMode(old | 3)
        try:
            renderer = pv.Plotter
        finally:
            kernel.SetErrorMode(old)
    else:
        renderer = pv.Plotter
    pl = renderer(off_screen=True, window_size=j.get("size", [1600, 1200]))
    pl.set_background("white")
    return pl


def snapshot(pl, root, key, j, bounds):
    from delivery_check import generated_png

    pl.camera_position = j.get("view", [1.7, -2.4, 1.35])
    pl.enable_parallel_projection()
    pl.reset_camera(bounds=bounds)
    pl.camera.zoom(0.78)
    file = root / (key + ".png")
    pl.screenshot(str(file))
    generated_png(file)
    return dict(id=key, image=file.name)


def bader(path, j):
    import pyvista as pv

    rows = []
    for text in path.read_text().splitlines():
        fields = text.split()
        if fields and fields[0].isdigit():
            if int(fields[0]) != len(rows) + 1 or len(fields) < 5:
                raise ValueError("Malformed ACF.dat atom table")
            rows.append(fields[1:5])
    values = numeric(rows)
    if np.any(values[:, 3] < 0):
        raise ValueError("Expected electron populations")
    mesh = pv.PolyData(values[:, :3])
    if "valence" in j:
        val = numeric(j["valence"])
        if val.shape != (len(rows),):
            raise ValueError("Supply one matching ZVAL per atom")
        name = "Net charge (e)"
        mesh[name] = val - values[:, 3]
    else:
        name = "Electron population"
        mesh[name] = values[:, 3]
    return mesh, name


def vtk_source(base, j):
    import pyvista as pv

    path = base / j["source"]
    fmt = j.get("format", "vtk").lower()
    if fmt == "bader":
        return bader(path, j)
    if fmt == "vtk":
        if path.suffix.lower() not in {".vtu", ".vti", ".vts", ".vtr", ".vtk", ".vtp"}:
            raise ValueError("Use a single exported VTK dataset")
        mesh = pv.read(path)
        if j.get("cell_to_point"):
            if j["mode"] == "profile" and j["field"] in mesh.cell_data:
                # Some VTK grid filters keep integral cell storage for nodal
                # averages. Casting after the filter cannot restore its lost
                # fractions. Only promote this continuous profile field, not
                # unrelated integer arrays (e.g. material IDs) in the mesh.
                selected = np.asarray(mesh.cell_data[j["field"]])
                if selected.dtype.kind in "iu":
                    continuous = selected.astype(np.float64)
                    if selected.dtype.itemsize >= 8:
                        # Check the original integer type, not float/int equality
                        # (which coerces both operands to float). Out-of-range
                        # casts at an int64/uint64 endpoint also fail this test.
                        with np.errstate(invalid="ignore"):
                            exact = np.array_equal(continuous.astype(selected.dtype), selected)
                        if not exact:
                            raise ValueError("Selected integer cell profile is not exactly representable in float64")
                    mesh.cell_data[j["field"]] = continuous
            mesh = mesh.cell_data_to_point_data()
        if j["field"] not in mesh.point_data:
            raise ValueError("Choose a point field or request cell_to_point")
        return mesh, j["field"]
    data, steps, start, name = read_field(base, j)
    mesh = pv.StructuredGrid()
    mesh.points = np.indices(data.shape).reshape(3, -1, order="F").T @ steps + start
    mesh.dimensions = data.shape
    mesh.point_data[name] = data.ravel(order="F")
    return mesh, name


def scalar_source(base, j):
    mesh, field = vtk_source(base, j)
    values = numeric(mesh.point_data[field])
    mode = j["mode"]
    scalar = field
    if values.ndim == 2 and values.shape[1] == 3:
        scalar = "Magnitude of " + field
        mesh[scalar] = np.linalg.norm(values, axis=1)
    elif values.ndim != 1:
        raise ValueError("Choose a scalar or 3-component vector")
    if "color_by" in j and (
        mode != "surface"
        or j["color_by"] not in mesh.point_data
        or numeric(mesh.point_data[j["color_by"]]).ndim != 1
    ):
        raise ValueError("color_by needs a point scalar for surface mode")
    return mesh, field, values, scalar


def vtk_view(base, root, j, key, info):
    import pyvista as pv

    mesh, field, values, scalar = scalar_source(base, j)
    mode = j["mode"]
    if mode == "profile":
        points = numeric(j["line"])
        if points.shape != (2, 3):
            raise ValueError("Specify two Cartesian XYZ endpoints")
        start, end = points
        length = np.linalg.norm(end - start)
        if length == 0:
            raise ValueError("A profile needs distinct endpoints")
        segments = j.get("segments", 200)
        if type(segments) is not int or segments < 1:
            raise ValueError("Use a positive integer number of segments")
        # vtkLineSource uses single precision and may collapse short transects
        # at large world-coordinate offsets. Integer arrays also quantize probes.
        probes = np.linspace(start, end, segments + 1, dtype=np.float64)
        if np.any(np.all(probes[1:] == probes[:-1], axis=1)):
            raise ValueError(
                "Profile spacing is below the precision of the world coordinates"
            )
        mesh.point_data[field] = values
        sample = pv.PolyData(probes).sample(mesh)
        if not np.all(sample["vtkValidPointMask"]):
            raise ValueError("Profile leaves domain")
        x = np.linspace(0, length, segments + 1)
        y = numeric(sample.point_data[field])
        if values.ndim == 2:
            y = y @ ((end - start) / length)
        info.update(
            integral=float(np.trapezoid(y, x)),
            length=float(length),
            segments=segments,
            component="tangential" if values.ndim == 2 else "scalar",
        )
        return line(root, key, x, {j["axes"][1]: y}, j["axes"])
    if mode == "section":
        if not np.linalg.norm(numeric(j["normal"])):
            raise ValueError("Specify a nonzero plane normal")
        obj = mesh.slice(normal=j["normal"], origin=j["origin"])
    elif mode == "surface":
        for level in j["isovalues"]:
            if not mesh[scalar].min() < level < mesh[scalar].max():
                raise ValueError("Isovalue outside field range")
        obj = mesh.contour(isosurfaces=j["isovalues"], scalars=scalar)
        if "color_by" in j:
            scalar = j["color_by"]
            if scalar not in obj.point_data:
                raise ValueError("Select another available point scalar")
    elif mode == "arrows":
        step = j.get("stride", 1)
        if step < 1 or values.ndim != 2 or j["factor"] <= 0:
            raise ValueError("Arrows need a vector field and positive scale")
        indices = np.arange(0, len(values), step)
        indices = indices[mesh[scalar][indices] > 0]
        if not len(indices):
            raise ValueError("No nonzero sampled vectors")
        pts = pv.PolyData(mesh.points[indices])
        pts[field] = values[indices]
        pts[scalar] = mesh[scalar][indices]
        obj = pts.glyph(orient=field, scale=scalar, factor=j["factor"])
    elif mode == "streamlines":
        if values.ndim != 2:
            raise ValueError("Streamlines need a vector field")
        obj = mesh.streamlines_from_source(
            pv.PolyData(numeric(j["seeds"])),
            vectors=field,
            compute_vorticity=False,
            max_length=j["length"],
        ).tube(radius=j["radius"])
    elif mode == "sites":
        obj = mesh.glyph(orient=False, scale=False, geom=pv.Sphere(radius=j["radius"]))
    elif mode == "boundary":
        obj = mesh.extract_surface(algorithm="dataset_surface")
    else:
        raise ValueError("Unknown field view")
    if not obj.n_points:
        raise ValueError("No geometry in selected domain")
    if values.ndim == 2 and mode in ("section", "streamlines"):
        # Interpolate vector components before taking the norm, including reversals.
        obj[scalar] = np.linalg.norm(obj.point_data[field], axis=1)
    return render_view(mesh, obj, scalar, root, j, key, info)


def scalar_limits(low, high):
    if high == low:
        pad = abs(high) * 0.01 or 1.0
        return [low - pad, high + pad]
    return [low, high]


def render_view(mesh, obj, scalar, root, j, key, info):
    quantity = j.get("quantity", scalar)
    bounds = numeric(
        j.get("bounds", obj.bounds if j["mode"] == "sites" else mesh.bounds)
    )
    raw = numeric(obj.point_data[scalar])
    lo, hi = mesh.get_data_range(scalar, preference="point")
    clim = numeric(j.get("clim", scalar_limits(min(lo, raw.min()), max(hi, raw.max()))))
    if (
        clim.shape != (2,)
        or clim[0] >= clim[1]
        or bounds.shape != (6,)
        or np.any(bounds[1::2] < bounds[::2])
        or not np.any(bounds[1::2] > bounds[::2])
    ):
        raise ValueError("Expected increasing color limits and valid spatial bounds")
    info.update(
        quantity=quantity,
        clim=clim.tolist(),
        bounds=bounds.tolist(),
        points=obj.n_points,
        display_range=[float(raw.min()), float(raw.max())],
        clipped_points=int(np.count_nonzero((raw < clim[0]) | (raw > clim[1]))),
    )
    if j.get("mesh", True):
        obj.extract_surface(algorithm="dataset_surface").save(root / (key + ".vtp"))
    pl = plotter(j)
    try:
        pl.add_mesh(
            obj,
            scalars=scalar,
            clim=clim,
            cmap=j.get("cmap", "viridis"),
            scalar_bar_args=dict(
                # VTK's bundled fonts omit the superscript minus glyph.
                title=quantity.replace("e Å⁻³", "e/Å³").replace("Δ ", "Delta "),
                color="black",
                position_x=0.20,
                position_y=0.035,
                width=0.60,
                height=0.11,
                title_font_size=max(14, min(32, int(pl.window_size[0] * 0.025))),
                label_font_size=max(12, min(26, int(pl.window_size[0] * 0.020))),
                n_labels=5,
            ),
            lighting=j["mode"] not in ("section", "slice"),
        )
        if j.get("outline", True):
            pl.add_mesh(mesh.outline(), color="#65717C", opacity=0.38)
        if "frame_label" in j:
            pl.add_text(
                str(j["frame_label"]),
                font_size=12,
                color="#293448",
                position="upper_left",
            )
        return snapshot(pl, root, key, j, bounds.tolist())
    finally:
        pl.close()


def shared_limits(base, j):
    """Streaming prepass over metadata/ranges, without retaining an entire series."""
    if (
        not isinstance(j["frames"], list)
        or not j["frames"]
        or not all(isinstance(f, str) and f for f in j["frames"])
    ):
        raise ValueError("Specify a sequence of filenames")
    if "frame_labels" in j and len(j["frame_labels"]) != len(j["frames"]):
        raise ValueError("Specify one label per frame")
    if "duration_ms" in j and (
        type(j["duration_ms"]) is not int or not 10 <= j["duration_ms"] <= 655350
    ):
        raise ValueError("Specify a supported GIF duration in ms")
    if "bounds" in j and "clim" in j:
        return j
    ranges = []
    boxes = []
    for source in j["frames"]:
        mesh, field, values, scalar = scalar_source(base, dict(j, source=source))
        target = j.get("color_by", scalar)
        lo, hi = mesh.get_data_range(target, preference="point")
        if values.ndim == 2 and j["mode"] in ("section", "streamlines"):
            lo = 0.0
        ranges.append((lo, hi))
        box = np.array(mesh.bounds)
        if j["mode"] == "sites":
            box += np.tile([-1.0, 1.0], 3) * j["radius"]
        boxes.append(box)
        del mesh, values
    combined = np.column_stack(
        [np.min(boxes, axis=0)[::2], np.max(boxes, axis=0)[1::2]]
    ).ravel()
    return {
        "bounds": combined.tolist(),
        "clim": scalar_limits(min(r[0] for r in ranges), max(r[1] for r in ranges)),
        **j,
    }


def process(base, root, j, info):
    mode = j["mode"]
    if "frames" in j and mode not in (
        "sites",
        "arrows",
        "section",
        "streamlines",
        "boundary",
        "surface",
    ):
        raise ValueError("frames needs a rendered field view")
    if mode in ("average", "slice"):
        return [grid_panel(base, root, j, info)]
    if mode == "descriptor":
        return [descriptors(base, root, j, info)]
    if mode == "neb":
        return neb(base, root, j, info)
    if mode == "neb_projection":
        from neb_projection import prepare

        return prepare(base, root, j, info)
    if mode in ("free_energy", "bands", "dos", "pdos"):
        from origin_analysis import derive

        cols = csv_columns(base / j["source"])
        graphs, metrics = derive(j, list(cols), np.column_stack(list(cols.values())))
        info.update(metrics)
        _, names, data, panel = graphs[0]
        return [
            line(
                root,
                j["id"],
                data[:, 0],
                dict(zip(names[1:], data[:, 1:].T)),
                panel["axes"],
            )
        ]
    if "frames" not in j:
        return [vtk_view(base, root, j, j["id"], info)]
    j = shared_limits(base, j)
    from PIL import Image

    panels = []
    frames = []
    try:
        for i, source in enumerate(j["frames"]):
            key = j["id"] + f"_{i:04d}"
            info[key] = {}
            frame_job = dict(j, source=source)
            if "frame_labels" in j:
                frame_job["frame_label"] = j["frame_labels"][i]
            panel = vtk_view(base, root, frame_job, key, info[key])
            panels.append(panel)
            if "duration_ms" in j:
                with Image.open(root / panel["image"]) as im:
                    frames.append(im.convert("RGB"))
        if frames:
            frames[0].save(
                root / (j["id"] + ".gif"),
                save_all=True,
                append_images=frames[1:],
                duration=j["duration_ms"],
                loop=0,
            )
    finally:
        for frame in frames:
            frame.close()
    return panels


def run(config: Path, folder: Path):
    if folder.exists():
        raise FileExistsError(folder)
    cfg = json.loads(config.read_text(encoding="utf-8-sig"))
    folder.parent.mkdir(exist_ok=True, parents=True)
    panels = []
    report = {}
    with TemporaryDirectory(dir=folder.parent) as tmp:
        root = Path(tmp)
        for job in cfg["jobs"]:
            key = job["id"]
            if (
                not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,42}", key)
                or key.lower() in report
            ):
                raise ValueError("Choose distinct short job IDs")
            info = {}
            report[key.lower()] = dict(input=job, results=info)
            panels.extend(process(config.parent, root, job, info))
        if not panels or len(set(p["id"].lower() for p in panels)) != len(panels):
            raise ValueError("Expected distinct panels")
        if "scale_groups" in cfg:
            from scientific_scales import apply_matrix_scales, scale_groups

            apply_matrix_scales(scale_groups(cfg["scale_groups"]), panels, report, root)
        for name, content in (
            ("request", {"figures": [{"panels": panels}]}),
            ("fields", report),
        ):
            (root / (name + ".json")).write_text(
                json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False),
                encoding="utf-8",
            )
        if folder.exists():
            raise FileExistsError(folder)
        root.rename(folder)
