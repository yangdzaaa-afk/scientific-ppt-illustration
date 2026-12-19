# SPDX-License-Identifier: MIT
"""Small deterministic grids and exported-result fixtures."""

import sys
import json
from pathlib import Path
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import visual_fields as vf
from origin_native import table


def execute(tmp_path, *jobs):
    config = tmp_path / "case.json"
    config.write_text(json.dumps({"jobs": jobs}))
    root = tmp_path / "new"
    vf.run(config, root)
    panels = json.loads((root / "request.json").read_text(encoding="utf-8"))["figures"][
        0
    ]["panels"]
    info = json.loads((root / "fields.json").read_text(encoding="utf-8"))
    for p in panels:
        if "source" in p:
            table(root / p["source"], p)
    return info


def test_vasp(tmp_path):
    from pymatgen.io.vasp.outputs import Chgcar, Locpot
    from pymatgen.core import Structure

    structure = Structure([[2, 0, 0], [0, 2, 0], [2, 0, 6]], ["H"], [[0, 0, 0]])
    a = np.indices((2, 2, 3))[2].astype(float)
    Chgcar(structure, {"total": a * 24}).write_file(tmp_path / "CHGCAR")
    Chgcar(structure, {"total": a * 12}).write_file(tmp_path / "part")
    Locpot(structure, {"total": a}).write_file(tmp_path / "LOCPOT")
    job = dict(format="chgcar", source="CHGCAR", axis=2, subtract=["part"])
    report = execute(
        tmp_path,
        dict(job, id="rho", mode="average"),
        dict(job, id="xy", mode="slice", index=1),
        dict(
            id="potential",
            format="locpot",
            source="LOCPOT",
            axis=2,
            mode="average",
            fermi_eV=-3,
            vacuum_A=[1, 4.01],
        ),
    )
    assert report["potential"]["results"]["work_function_eV"] == pytest.approx(4.5)
    np.testing.assert_allclose(
        np.loadtxt(
            tmp_path / "new/rho.csv", delimiter=",", skiprows=1, encoding="utf-8"
        ),
        [[0, 0], [2, 0.5], [4, 1]],
    )
    np.testing.assert_allclose(np.loadtxt(tmp_path / "new/xy.csv", delimiter=","), 0.5)


def test_descriptor_and_path(tmp_path):
    (tmp_path / "d.csv").write_text("x,y,z\n1,0,1\n0,0,2\n1,1,3\n0,1,4\n")
    (tmp_path / "e.csv").write_text("d,E,B\n0,2,2\n1,4,5\n2,1,1\n")
    report = execute(
        tmp_path,
        dict(
            id="d",
            mode="descriptor",
            source="d.csv",
            x="x",
            y="y",
            z="z",
            axes=["A", "B"],
        ),
        dict(id="e", mode="neb", source="e.csv", coordinate="d", energy_eV="E"),
        dict(
            id="f",
            mode="free_energy",
            source="e.csv",
            step="d",
            paths=["E", "B"],
            half_width=0.2,
            axes=["Path", "G (eV)"],
        ),
    )
    assert report["e"]["results"]["sampled_reverse_eV"] == 3
    np.testing.assert_array_equal(
        np.loadtxt(tmp_path / "new/d.csv", delimiter=","), [[2, 1], [4, 3]]
    )


def test_reject_grid(tmp_path):
    (tmp_path / "d.csv").write_text("x,y,z\n1,0,1\n0,0,2\n1,1,3\n0,0,4\n")
    with pytest.raises(ValueError, match="uniform"):
        execute(
            tmp_path,
            dict(
                id="d",
                mode="descriptor",
                source="d.csv",
                x="x",
                y="y",
                z="z",
                axes=["A", "B"],
            ),
        )
    assert not (tmp_path / "new").exists()


def test_neb_views(tmp_path):
    (tmp_path / "e.csv").write_text("d,E\n0,2\n1,4\n2,1\n")
    for i in range(3):
        (tmp_path / f"{i}.xyz").write_text(
            f"2\nexample\nC 0 0 0\nO {1 + i * 0.2} 0 0\n"
        )
    execute(
        tmp_path,
        dict(
            id="neb",
            mode="neb",
            source="e.csv",
            coordinate="d",
            energy_eV="E",
            structures=["0.xyz", "1.xyz", "2.xyz"],
            size=[600, 480],
        ),
    )
    assert len(list((tmp_path / "new").glob("*.png"))) == 3


def test_views(tmp_path):
    import pyvista as pv

    mesh = pv.ImageData(dimensions=(6, 6, 6))
    mesh["T"] = mesh.points.sum(axis=1)
    mesh["V"] = np.column_stack([1 + mesh.points[:, 1], np.zeros((mesh.n_points, 2))])
    mesh.save(tmp_path / "a.vti")
    mesh["T"] = mesh["T"] + 1
    mesh.save(tmp_path / "b.vti")
    (tmp_path / "ACF.dat").write_text(
        "# X Y Z CHARGE MIN VOL\n 1  0 0 0 0.3 1 1\n 2  1 1 1 1.5 2 2\n"
    )
    common = dict(source="a.vti", size=[600, 480])
    scalar = dict(common, field="T")
    vector = dict(common, field="V")
    report = execute(
        tmp_path,
        dict(
            scalar,
            id="cut",
            mode="section",
            normal=[0, 0, 1],
            origin=[1, 1, 2],
            frames=["a.vti", "b.vti"],
            duration_ms=200,
            clim=[0, 16],
            bounds=[0, 5] * 3,
        ),
        dict(scalar, id="iso", mode="surface", isovalues=[7]),
        dict(
            vector,
            id="profile",
            mode="profile",
            line=[[0, 1, 2], [5, 1, 2]],
            axes=["x", "V"],
        ),
        dict(vector, id="arr", mode="arrows", factor=0.18, stride=8),
        dict(
            vector,
            id="stream",
            mode="streamlines",
            seeds=[[2, 1, 2], [2, 3, 4]],
            length=8,
            radius=0.1,
        ),
        dict(
            id="sites",
            mode="sites",
            format="bader",
            source="ACF.dat",
            valence=[1, 1],
            radius=0.3,
            size=[600, 480],
        ),
    )
    assert report["profile"]["results"]["integral"] == pytest.approx(10)
    assert (tmp_path / "new/cut.gif").stat().st_size > 1000
    assert pv.read(tmp_path / "new/iso.vtp").n_points > 1
    assert (tmp_path / "new/sites.png").stat().st_size > 1000


def test_paths_with_intermediates_and_separate_coordinates(tmp_path):
    (tmp_path / "a.csv").write_text("x,e\n0,-8\n1,-6\n1.1,-6\n2,-9\n3,-4\n4,-8\n")
    (tmp_path / "neb.dat").write_text("0 0 -9 2\n1 0.5 -7 0\n2 1 -6 -1\n")
    job = dict(
        id="paths",
        mode="neb",
        axes=["Distance (Å)", "Energy (eV)"],
        paths=[
            dict(name="A", source="a.csv", coordinate="x", energy_eV="e"),
            dict(name="B", format="vtst", source="neb.dat"),
        ],
    )
    with pytest.raises(ValueError, match="reference_eV"):
        execute(tmp_path, job)
    result = execute(tmp_path, dict(job, reference_eV=-9))["paths"]["results"]["paths"]
    a, b = result["A"], result["B"]
    assert a["initial_eV"] == 1 and b["initial_eV"] == 0
    assert a["sampled_forward_eV"] == 4
    assert b["sampled_peaks"] == []
    assert a["sampled_peaks"][0]["indices"] == [1, 2]
    assert a["sampled_peaks"][1]["forward_eV"] == 5
    panel = json.loads((tmp_path / "new/request.json").read_text(encoding="utf-8"))[
        "figures"
    ][0]["panels"][0]
    headers, values = table(tmp_path / "new/paths.csv", panel)
    assert [s["rows"] for s in panel["column_map"]] == [6, 3]
    np.testing.assert_allclose(values[:3, 2:], [[0, 0], [0.5, 2], [1, 3]])


def test_oblique_slice_and_spin(tmp_path):
    from pymatgen.io.vasp.outputs import Chgcar, Locpot
    from pymatgen.core import Structure
    import pyvista as pv

    s = Structure([[3, 0, 0], [1, 2, 0], [1, 0, 4]], ["H"], [[0, 0, 0]])
    a = np.arange(12, dtype=float).reshape(3, 2, 2)
    Chgcar(s, {"total": a * 24}).write_file(tmp_path / "CHGCAR")
    Locpot(s, {"spin_up": a, "spin_down": a + 1}).write_file(tmp_path / "LOCPOT")
    j = dict(source="LOCPOT", mode="average", axis=2, format="locpot", id="p")
    with pytest.raises(ValueError, match="spin_up"):
        execute(tmp_path, j)
    results = execute(
        tmp_path,
        dict(j, channel="spin_down"),
        dict(
            id="slice",
            format="chgcar",
            source="CHGCAR",
            axis=2,
            index=1,
            mode="slice",
            size=[640, 480],
        ),
    )
    np.testing.assert_allclose(
        np.loadtxt(tmp_path / "new/p.csv", skiprows=1, delimiter=",")[:, 1], [6, 7]
    )
    info = results["slice"]["results"]
    assert info["integral_e"] == pytest.approx(132)
    obj = pv.read(tmp_path / "new/slice.vtp")
    assert obj.n_points == 6
    for p, z in zip(obj.points, obj[info["quantity"]]):
        i, k, _ = np.rint(
            (p - [0.5, 0, 2]) @ np.linalg.inv(s.lattice.matrix) * [3, 2, 2]
        ).astype(int)
        assert z == pytest.approx(a[i, k, 1])


def test_vector_reversal_and_shared_limits(tmp_path):
    import pyvista as pv

    for step in [1, 2]:
        grid = pv.ImageData(dimensions=(2, 2, 2), spacing=(step, 1, 1))
        grid["v"] = np.column_stack(
            [step * (grid.points[:, 2] * 2 - 1), np.zeros((8, 2))]
        )
        grid.save(tmp_path / f"{step}.vti")
    info = execute(
        tmp_path,
        dict(
            id="slice",
            field="v",
            mode="section",
            normal=[0, 0, 1],
            origin=[0, 0, 0.5],
            frames=["1.vti", "2.vti"],
            frame_labels=["1 s", "2 s"],
            size=[640, 480],
        ),
    )["slice"]["results"]
    for frame in info.values():
        assert frame["clim"] == [0, 2]
        assert frame["bounds"] == [0, 2, 0, 1, 0, 1]
        assert frame["display_range"] == [0, 0]


def test_profile_large_offset_integer_field_and_direction(tmp_path):
    import pyvista as pv

    offset = 1e8
    grid = pv.ImageData(dimensions=(2, 2, 2), origin=(offset, 0.0, 0.0))
    grid["potential"] = (grid.points[:, 0] - offset).astype(np.int32)
    grid["flow"] = np.tile([2, 3, 0], (grid.n_points, 1))
    grid.save(tmp_path / "field.vti")
    points = [[offset, 0.25, 0.5], [offset + 1, 0.25, 0.5]]
    job = dict(
        mode="profile",
        source="field.vti",
        line=points,
        segments=4,
        axes=["Length (m)", "Velocity (m/s)"],
        field="flow",
    )
    report = execute(
        tmp_path,
        dict(job, id="fwd"),
        dict(job, id="rev", line=points[::-1]),
        dict(job, id="scalar", field="potential", axes=["Length (m)", "Potential (V)"]),
    )
    assert report["fwd"]["results"]["integral"] == pytest.approx(2)
    assert report["rev"]["results"]["integral"] == pytest.approx(-2)
    assert report["scalar"]["results"]["integral"] == pytest.approx(0.5)
    xy = np.loadtxt(tmp_path / "new/scalar.csv", delimiter=",", skiprows=1)
    np.testing.assert_allclose(xy, np.column_stack([np.linspace(0, 1, 5)] * 2))


def test_profile_missing_domain(tmp_path):
    import pyvista as pv

    mesh = pv.ImageData(dimensions=(2, 2, 2))
    mesh["phi"] = mesh.points[:, 0]
    mesh.save(tmp_path / "field.vti")
    with pytest.raises(ValueError, match="leaves domain"):
        execute(
            tmp_path,
            dict(
                id="bad",
                mode="profile",
                source="field.vti",
                line=[[0, 0, 0], [2, 0, 0]],
                field="phi",
                axes=["x", "phi"],
            ),
        )
