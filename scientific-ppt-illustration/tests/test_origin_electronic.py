# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_analysis import derive


def draw(mode, **opts):
    return derive(
        dict(mode=mode, axes=["Coordinate", "Energy (eV)"], **opts),
        ["x", "a", "b"],
        np.array([[0.0, -2, 1], [1, -1, 1], [2, 2, 2], [3, 3, 2]]),
    )


@pytest.mark.parametrize("mode", ["cohp", "coop", "icohp"])
def test_electronic_sign_and_reference(mode):
    plots, metrics = draw(
        mode, energy_eV="x", reference_eV=1, series=["a", "b"], negate=True
    )
    data = plots[0][2]
    assert data[0][:2] == (2.0, -1.0)
    assert metrics["sign"] == -1


def test_levels_and_phonons():
    plots, _ = draw(
        "levels", energy_eV="a", reference_eV=0, group="b", names={"1": "A", "2": "B"}
    )
    assert plots[0][3]["drawing"]["categories"] == ["A", "B"]
    plots, r = draw(
        "phonon", distance="x", series=["a", "b"], boundaries=[[0, "Γ"], [3, "X"]]
    )
    assert r["minimum_frequency"] == -2
    assert len(plots[0][3]["curves"]) == 5


def test_bad_reference():
    with pytest.raises(ValueError):
        draw("cohp", energy_eV="b", reference_eV=0, series=["a"], negate=False)
