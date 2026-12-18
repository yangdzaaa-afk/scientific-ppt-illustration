# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_combo import event_positions, organization

HEADERS = ["X", "A", "Rate", "B", "C", "Ref"]
CONFIG = {
    "stack": ["C", "A", "B"],
    "right_title": "Rate (a.u.)",
    "right": [
        {"column": "Rate", "kind": "line_symbol"},
        {"column": "Ref", "kind": "scatter"},
    ],
}
DATA = np.array([[1, 1, 2, 3, 4, 5], [2, 6, 7, 8, 9, 10]], dtype=float)


def test_preserve_and_rebind():
    before = DATA.copy()
    assert organization(HEADERS, DATA, CONFIG) == [4, 1, 3, 2, 5]
    assert np.array_equal(DATA, before)
    assert organization(HEADERS, DATA[::-1], CONFIG) == [4, 1, 3, 2, 5]


@pytest.mark.parametrize(
    "patch",
    [
        {"stack": ["A", "A", "C"]},
        {"stack": ["A", "C"]},
        {"right": [{"column": "B", "kind": "column"}]},
        {"right_title": ""},
        {"template": "template"},
    ],
)
def test_reject_unbound_metrics(patch):
    with pytest.raises(ValueError):
        organization(HEADERS, DATA, CONFIG | patch)


def test_preserve_input_scale():
    for j, val in [(0, 2), (1, -3), (2, np.nan)]:
        d = DATA.copy()
        d[0, j] = val
        with pytest.raises(ValueError):
            organization(HEADERS, d, CONFIG)


def test_events():
    assert event_positions([{"x": 0, "label": "inject"}], [-1, 1]) == [(0, "inject")]
    for events in (
        [],
        [{"x": True}],
        [{"x": 2}],
        [{"x": 0}, {"x": 0}],
        [{"x": float("nan")}],
    ):
        with pytest.raises(ValueError):
            event_positions(events, [-1, 1])
