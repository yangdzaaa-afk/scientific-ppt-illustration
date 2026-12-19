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
        np.loadtxt(tmp_path / "new/rho.csv", delimiter=",", skiprows=1, encoding="utf-8"),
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
