# SPDX-License-Identifier: MIT
"""Track a specified ion and its projected moment in a completed fixed-cell NEB."""

import csv
import json
import re
import numpy as np

from visual_fields import line, numeric, plotter, sampled_barriers


def read_outcar(path, species):
    """Final ionic position, sigma-to-zero energy and collinear site projections."""
    with path.open("rb") as f:
        # Large OUTCAR files can contain thousands of earlier electronic steps.
        size = f.seek(0, 2)
        f.seek(max(0, size - 4 * 1024 * 1024))
        text = f.read().decode("ascii", errors="replace")
    if "General timing and accounting" not in text:
        raise ValueError("Require a finished VASP output with final timing block")
    before, sep, after = text.rpartition("TOTAL-FORCE (eV/Angst)")
    if not sep or "direct lattice vectors" not in before:
        raise ValueError("Missing final positions or lattice in the OUTCAR tail")
    cell = numeric(
        [
            r.split()[:3]
            for r in before.rsplit("direct lattice vectors", 1)[1].splitlines()[1:4]
        ]
    )
    rows = after.splitlines()[2:]
    n = len(species)
    if len(rows) <= n or not rows[n].strip().startswith("---"):
        raise ValueError("Species count differs from position table")
    positions = numeric([r.split()[:3] for r in rows[:n]])
    match = re.search(r"energy\(sigma->0\)\s*=\s*([+\-0-9.eE]+)", after)
    if (
        not match
        or "magnetization (x)" not in after
        or re.search(r"magnetization \([yz]\)", after)
    ):
        raise ValueError(
            "Require collinear VASP site projections and final sigma->0 energy"
        )
    mag = after.rsplit("magnetization (x)", 1)[1].splitlines()
    if (
        not mag[2].strip().endswith("tot")
        or len(mag) < 4 + n
        or any(int(mag[i + 4].split()[0]) != i + 1 for i in range(n))
    ):
        raise ValueError("Invalid collinear site table")
    moments = numeric([row.split()[-1] for row in mag[4 : 4 + n]])
    return dict(
        cell_A=cell.tolist(),
        species=species,
        positions_A=positions.tolist(),
        energy_eV=float(match[1]),
        moment_muB=moments.tolist(),
    )


def track(images, job):
    from ase.geometry import find_mic

    if len(images) < 3:
        raise ValueError("Need at least three images")
    cell = numeric(images[0]["cell_A"])
    atoms = images[0]["species"]
    n = len(atoms)
    if cell.shape != (3, 3) or abs(np.linalg.det(cell)) < 1e-9 or n < 2:
        raise ValueError("Invalid periodic cell or atomic configuration")
    max_jump = job["max_jump_A"]
    if not 0 < max_jump < np.inf or job.get("match", "order") not in (
        "order",
        "nearest",
    ):
        raise ValueError(
            "Choose a finite maximum displacement and order or nearest matching"
        )
    pos = []
    moments = []
    energies = []
    orders = []
    for frame in images:
        xyz = numeric(frame["positions_A"])
        spin = numeric(frame["moment_muB"])
        if (
            xyz.shape != (n, 3)
            or spin.shape != (n,)
            or sorted(frame["species"]) != sorted(atoms)
            or not np.allclose(numeric(frame["cell_A"]), cell, rtol=1e-8, atol=1e-7)
        ):
            raise ValueError(
                "All images must share cell, composition and complete site data"
            )
        indices = np.arange(n)
        if pos:
            if job.get("match", "order") == "nearest":
                # Only accept unique nearest neighbours. Never resolve an ambiguous exchange silently.
                _, d = find_mic(
                    (xyz[None, :, :] - pos[-1][:, None, :]).reshape(-1, 3), cell
                )
                d = d.reshape(n, n)
                d[np.not_equal.outer(atoms, frame["species"])] = np.inf
                indices = d.argmin(axis=1)
                if len(set(indices)) < n or np.any(
                    np.diff(np.partition(d, 1, axis=1)[:, :2], axis=1) < 1e-6
                ):
                    raise ValueError(
                        "Ambiguous nearest atom match. Provide ordered images"
                    )
            elif atoms != frame["species"]:
                raise ValueError("Species order changed")
            step, length = find_mic(xyz[indices] - pos[-1], cell)
            if length.max() > max_jump:
                raise ValueError(
                    "Displacement exceeds max_jump_A. Verify image ordering"
                )
            xyz = pos[-1] + step
        pos.append(xyz)
        moments.append(spin[indices])
        energies.append(frame["energy_eV"])
        orders.append((indices + 1).tolist())
    return cell, np.array(pos), np.array(moments), numeric(energies), orders


def render_shell(root, key, points, values, indices, j, view, scale):
    """Render the same sampled local neighborhood at different image numbers."""
    import pyvista as pv
    from delivery_check import generated_png

    grid = pv.PolyData(points)
    grid["initial_site_1based"] = indices + 1
    grid["projected_moment_muB"] = values
    grid["tracked_site"] = (np.arange(len(indices)) == 0).astype(np.uint8)
    grid.save(root / (key + ".vtp"))
    pl = plotter(j)
    try:
        pl.enable_parallel_projection()
        pl.camera_position = view
        pl.camera.parallel_scale = scale
        # Guides denote selected distances without assigning chemical bonds.
        k = j.get("guides", 0)
        if not 0 <= k < len(points):
            raise ValueError("Guide count exceeds displayed neighbours")
        for i in np.argsort(np.linalg.norm(points - points[0], axis=1))[1 : k + 1]:
            pl.add_mesh(
                pv.Line(points[0], points[i]).tube(radius=0.026),
                color="#687F90",
                smooth_shading=True,
            )
        depth = points @ (np.array(view[0]) - view[1])
        far = (max(depth) - depth) / (np.ptp(depth) or 1)
        for i, p in enumerate(points):
            active = i == 0
            radius = (
                j.get("site_radius_A", 0.55)
                if active
                else j.get("neighbor_radius_A", 0.38)
            )
            sphere = pv.Sphere(
                radius=radius, center=p, theta_resolution=52, phi_resolution=52
            )
            color = (
                j.get("site_color", "#D66A35")
                if active
                else j.get("neighbor_color", "#527B91")
            )
            rgb = np.array(pv.Color(color).float_rgb)
            if not active:
                rgb = rgb + (1 - rgb) * far[i] * 0.47
            pl.add_mesh(
                sphere,
                color=rgb.tolist(),
                smooth_shading=True,
                specular=0.28,
                specular_power=25,
                ambient=0.27,
                diffuse=0.76,
            )
        pl.reset_camera_clipping_range()
        file = root / (key + ".png")
        pl.screenshot(str(file))
        generated_png(file)
    finally:
        pl.close()
    return dict(id=key, image=file.name)


def prepare(base, root, j, info):
    from ase.geometry import find_mic

    if "outcars" in j:
        if "source" in j:
            raise ValueError("Specify either outcars or source")
        images = [read_outcar(base / f, j["species"]) for f in j["outcars"]]
    else:
        images = json.loads((base / j["source"]).read_text(encoding="utf-8-sig"))
    cell, pos, spin, e, orders = track(images, j)
    if type(j["site"]) is not int or not 1 <= j["site"] <= pos.shape[1]:
        raise ValueError("Specify a one-based site in the first image")
    s = j["site"] - 1
    distances = np.linalg.norm(np.diff(pos, axis=0), axis=(1, 2))
    x = np.r_[0, np.cumsum(distances)]
    rel = e - e[0]
    k = j["neighbors"]
    if type(k) is not int or not 1 <= k < len(pos[0]):
        raise ValueError("Choose a valid neighbour count")
    vectors, _ = find_mic((pos - pos[:, s : s + 1]).reshape(-1, 3), cell)
    separations = np.linalg.norm(vectors.reshape(pos.shape), axis=2)
    separations[:, s] = np.inf
    nearest = np.argsort(separations, axis=1)[:, :k]
    d = np.take_along_axis(separations, nearest, axis=1).mean(axis=1)
    info.update(sampled_barriers(x, rel))
    info.update(
        source_indices_1based=orders,
        tracked_site_by_image=[o[s] for o in orders],
        tracked_displacement_A=float(np.linalg.norm(pos[-1, s] - pos[0, s])),
        neighbor_sites_1based=(nearest + 1).tolist(),
        path_A=x.tolist(),
    )
    key = j["id"]
    with (root / (key + "_sites.csv")).open("x", encoding="utf-8", newline="") as f:
        out = csv.writer(f)
        out.writerow(
            [
                "image",
                "initial_site",
                "source_site",
                "x_A",
                "y_A",
                "z_A",
                "projected_muB",
            ]
        )
        for i, sites in enumerate(pos):
            for m, point in enumerate(sites):
                out.writerow([i, m + 1, orders[i][m], *point, spin[i, m]])
    panels = []
    show = j.get("show", [])
    if show:
        if len(set(show)) != len(show) or not all(
            type(i) is int and 0 <= i < len(pos) for i in show
        ):
            raise ValueError("Choose distinct image indices")
        mid = int(e.argmax())
        vectors, _ = find_mic(pos[mid] - pos[mid, s], cell)
        shell = j.get("shell", k)
        if type(shell) is not int or not 1 <= shell < len(pos[0]):
            raise ValueError("Invalid number of neighbour sites in the view")
        indices = np.r_[s, np.argsort(separations[mid])[:shell]]
        offsets = vectors[indices] + pos[mid, s] - pos[mid, indices]
        local = pos[:, indices] + offsets
        center = (pos[0, s] + pos[-1, s]) / 2
        eye = numeric(j["eye"])
        up = numeric(j["up"])
        if np.linalg.norm(np.cross(eye, up)) < 1e-6:
            raise ValueError("Camera and vertical vectors must be nonparallel")
        view = [(center + eye * 10).tolist(), center.tolist(), up.tolist()]
        scale = j.get(
            "scale_A", float(np.max(np.linalg.norm(local - center, axis=2))) + 0.7
        )
        for i in show:
            guides = j.get("guides", 0)
            if guides:
                shown = np.argsort(np.linalg.norm(local[i] - local[i, 0], axis=1))[
                    1 : guides + 1
                ]
                if (
                    guides != k
                    or set(indices[shown]) != set(nearest[i])
                    or not np.allclose(
                        np.linalg.norm(local[i, shown] - local[i, 0], axis=1),
                        np.sort(separations[i])[:k],
                    )
                ):
                    raise ValueError(
                        "Show the same minimum-image contacts as the distance trace"
                    )
            panels.append(
                render_shell(
                    root,
                    key + f"_i{i}",
                    local[i],
                    spin[i, indices],
                    indices,
                    j,
                    view,
                    scale,
                )
            )
    for suffix, y, title in [
        ("energy", rel, "Relative energy (eV)"),
        ("distance", d, f"Mean distance to {k} nearest ions (Å)"),
        ("moment", spin[:, s], "Projected moment (μ_{B})"),
    ]:
        panel = line(
            root,
            key + "_" + suffix,
            x,
            {title: y},
            ["Path length (Å)", title],
            "line_symbol",
        )
        panel["legend"] = "hide"
        panels.append(panel)
    return panels
