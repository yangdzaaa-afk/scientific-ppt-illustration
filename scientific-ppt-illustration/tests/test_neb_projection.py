# SPDX-License-Identifier: MIT
"""NEB projection, periodic matching and gallery regression."""

import json
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from neb_projection import read_outcar, track, prepare
from origin_native import table


def frame(a, b, energy):
    return dict(
        species=["Fe", "Fe"],
        positions_A=[[a, 1, 0], [b, 1, 0]],
        moment_muB=[2.3, 2.4],
        energy_eV=energy,
        cell_A=np.eye(3) * 10,
    )


def test_track_boundary_reordering_and_ambiguity():
    images = [frame(9.7, 4, 1), frame(0.1, 4, 2), frame(4, 0.5, 1)]
    job = dict(match="nearest", max_jump_A=0.6)
    _, pos, m, _, order = track(images, job)
    np.testing.assert_allclose(pos[:, 0, 0], [9.7, 10.1, 10.5])
    assert order[-1] == [2, 1]
    assert m[-1, 0] == 2.4
    with pytest.raises(ValueError, match="Displacement"):
        track(images, dict(job, match="order"))
    with pytest.raises(ValueError, match="Ambiguous"):
        track([*images[:2], frame(1, 1, 0)], job)


def test_read_final_step(tmp_path):
    path = tmp_path / "OUTCAR"
    path.write_text("""energy(sigma->0) = -4
direct lattice vectors                 reciprocal lattice vectors
 3 0 0 0.333 0 0
 0 3 0 0 0.333 0
 0 0 3 0 0 0.333
 POSITION                         TOTAL-FORCE (eV/Angst)
 ----
 1 1 1 0 0 0
 2 2 2 0 0 0
 ----
energy(sigma->0) = -3.25
magnetization (x)

 # of ion s p d tot
 ----
 1 0 0 1.01 1.01
 2 0 0 1.22 1.22
 ----
General timing and accounting""")
    result = read_outcar(path, ["Fe", "Fe"])
    assert result["energy_eV"] == -3.25
    assert result["moment_muB"] == [1.01, 1.22]
    with pytest.raises(ValueError, match="count"):
        read_outcar(path, ["Fe"])
    path.write_text(path.read_text().replace("magnetization (x)", "magnetization (z)"))
    with pytest.raises(ValueError, match="collinear"):
        read_outcar(path, ["Fe", "Fe"])


def test_collinear_fe31_gallery(tmp_path):
    folder = ROOT.parent / "docs/gallery/df-study"
    if not folder.exists():
        pytest.skip("Repository-only public fixture")
    job = json.loads((folder / "path.json").read_text())["jobs"][0]
    info = {}
    panels = prepare(folder, tmp_path, dict(job, show=[]), info)
    assert info["tracked_site_by_image"] == [8, 8, 8, 8, 1]
    assert info["sampled_forward_eV"] == pytest.approx(0.32520181)
    assert info["tracked_displacement_A"] == pytest.approx(2.450793)
    assert info["path_A"][-1] == pytest.approx(2.9986062)
    for p in panels:
        table(tmp_path / p["source"], p)
    np.testing.assert_allclose(
        np.loadtxt(
            tmp_path / "Fe_moment.csv", delimiter=",", skiprows=1, encoding="utf-8"
        )[:, 1],
        [2.603, 2.725, 2.761, 2.725, 2.606],
    )
