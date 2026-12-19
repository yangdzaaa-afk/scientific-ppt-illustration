# SPDX-License-Identifier: MIT
"""Read completed calculations and write Origin requests or VTK views."""

import csv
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
    values = numeric(obj.data[channel])
    # VASP stores the density multiplied by the cell volume.
    if fmt == "chgcar":
        values = values / obj.structure.volume
        if channel != "total":
            quantity = "Spin density (e Å⁻³)"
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


def contour(root, key, values, bounds, axes, j):
    if min(values.shape) < 2 or len(axes) != 2:
        raise ValueError("Expected two matrix axes")
    source = key + ".csv"
    np.savetxt(root / source, numeric(values), delimiter=",")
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
    if a not in (0, 1, 2):
        raise ValueError("Use lattice direction 0, 1 or 2")
    key = j["id"]
    info.update(
        quantity=name,
        steps_A=steps.tolist(),
        origin_A=start.tolist(),
        grid=list(data.shape),
    )
    u, v = [i for i in range(3) if i != a]
    if j["mode"] == "average":
        # For a triclinic cell the spacing is the normal projection.
        normal = np.cross(steps[u], steps[v])
        distance = abs(np.dot(normal, steps[a])) / np.linalg.norm(normal)
        x = np.arange(data.shape[a]) * distance
        avg = data.mean(axis=(u, v))
        curves = {name: avg}
        if "vacuum_A" in j or "fermi_eV" in j:
            if (
                j["format"].lower() != "locpot"
                or j.get("subtract")
                or j.get("channel", "total") != "total"
            ):
                raise ValueError(
                    "Work function requires total LOCPOT and aligned Fermi energy"
                )
            lo, hi = j["vacuum_A"]
            region = avg[(x >= lo) & (x <= hi)]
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
    if idx < 0 or idx >= data.shape[a]:
        raise ValueError("Slice outside volume")
    spans = [np.linalg.norm(steps[k]) * (data.shape[k] - 1) for k in (u, v)]
    if abs(steps[u] @ steps[v]) > 1e-8 * np.linalg.norm(steps[u]) * np.linalg.norm(
        steps[v]
    ):
        raise ValueError("Skew plane needs a world-space VTK slice")
    return contour(
        root,
        key,
        np.take(data, idx, axis=a).T,
        [0, spans[0], 0, spans[1]],
        j.get("axes", ["u (Å)", "v (Å)"]),
        j,
    )


def descriptors(base, root, j):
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
    return contour(root, j["id"], val, [xx[0], xx[-1], yy[0], yy[-1]], j["axes"], j)


def neb(base, root, j, info):
    cols = csv_columns(base / j["source"])
    x, e = cols[j["coordinate"]], cols[j["energy_eV"]]
    if len(e) < 3 or np.any(np.diff(x) <= 0):
        raise ValueError("Specify ordered initial, intermediate and final images")
    info.update(
        sampled_forward_eV=float(e.max() - e[0]),
        sampled_reverse_eV=float(e.max() - e[-1]),
        highest_index=int(e.argmax()),
    )
    panels = [
        line(
            root,
            j["id"],
            x,
            {"NEB": e - e[0]},
            [j["coordinate"], "Relative energy (eV)"],
            "line_symbol",
        )
    ]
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
                    f"Image {i}    {e[i] - e[0]:+.3f} eV",
                    font_size=13,
                    color="#293448",
                    position="upper_left",
                )
                panels.append(snapshot(pl, root, j["id"] + f"_image{i}", j, bounds))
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


def vtk_view(base, root, j, key, info):
    import pyvista as pv

    mesh, field = vtk_source(base, j)
    values = numeric(mesh.point_data[field])
    mode = j["mode"]
    scalar = field
    if values.ndim == 2 and values.shape[1] == 3:
        scalar = "Magnitude of " + field
        mesh[scalar] = np.linalg.norm(values, axis=1)
    elif values.ndim != 1:
        raise ValueError("Choose a scalar or 3-component vector")
    if mode == "profile":
        start, end = numeric(j["line"])
        if np.linalg.norm(end - start) == 0:
            raise ValueError("A profile needs distinct endpoints")
        sample = mesh.sample_over_line(start, end, resolution=j.get("segments", 200))
        if not np.all(sample["vtkValidPointMask"]):
            raise ValueError("Profile leaves domain")
        x = np.linalg.norm(sample.points - start, axis=1)
        y = sample[field]
        if values.ndim == 2:
            y = y @ ((end - start) / np.linalg.norm(end - start))
        info["integral"] = float(np.trapezoid(y, x))
        return line(root, key, x, {j["axes"][1]: y}, j["axes"])
    if mode == "section":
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
        pts = pv.PolyData(mesh.points[::step])
        pts[field] = values[::step]
        pts[scalar] = mesh[scalar][::step]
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
    quantity = j.get("quantity", scalar)
    bounds = j.get("bounds", obj.bounds if mode == "sites" else mesh.bounds)
    clim = j.get("clim", mesh.get_data_range(scalar))
    if clim[0] >= clim[1]:
        raise ValueError("Set clim for a constant field")
    info.update(quantity=quantity, clim=list(clim), points=obj.n_points)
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
                title=quantity,
                color="black",
                position_x=0.20,
                position_y=0.035,
                width=0.60,
                height=0.11,
                title_font_size=max(14, min(32, int(pl.window_size[0] * 0.025))),
                label_font_size=max(12, min(26, int(pl.window_size[0] * 0.020))),
                n_labels=5,
            ),
            lighting=mode != "section",
        )
        if j.get("outline", True):
            pl.add_mesh(mesh.outline(), color="#65717C", opacity=0.38)
        return snapshot(pl, root, key, j, bounds)
    finally:
        pl.close()


def process(base, root, j, info):
    mode = j["mode"]
    if mode in ("average", "slice"):
        return [grid_panel(base, root, j, info)]
    if mode == "descriptor":
        return [descriptors(base, root, j)]
    if mode == "neb":
        return neb(base, root, j, info)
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
    if mode == "profile" or not all(k in j for k in ("bounds", "clim")):
        raise ValueError("Specify fixed bounds and clim for a sequence of field views")
    from PIL import Image

    panels = []
    frames = []
    try:
        for i, source in enumerate(j["frames"]):
            key = j["id"] + f"_{i:04d}"
            info[key] = {}
            panel = vtk_view(base, root, dict(j, source=source), key, info[key])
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
