# SPDX-License-Identifier: MIT
"""Axis edits must verify the intended interval, not its distance from zero."""
from hashlib import sha256
from math import inf, nextafter
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_changes import range_matches
from origin_projects import receipt
from test_origin_changes import run


@pytest.mark.parametrize("role", ["main", "follower", "both"])
@pytest.mark.parametrize("fault", ["other_peak", "reversed", "collapsed", "wrong_span"])
def test_native_transaction_refuses_wrong_readback(tmp_path, monkeypatch, role, fault):
    # The saved host state is injected at reopen, as in the other transaction
    # tests. The edit, scope guards, data fingerprint and no-publish gate run normally.
    a, b = 1710000000, 1710000000.5
    cfg = {"graph": "G", "x": {"range": [a, b], "followers": [{"layer": 1, "range": [a, b]}]}}
    left, right = {"other_peak": (a+8, b+8), "reversed": (b, a),
                   "collapsed": (a, a), "wrong_span": (a, a+.25)}[fault]
    def reopen_state(host):
        for i in [0, 1] if role == "both" else [int(role == "follower")]:
            host.g[i].set_xlim(left, right)
    with pytest.raises(ValueError, match="(Axis read-back mismatch|Unexpected linked x range)"):
        run(tmp_path, monkeypatch, reopen_state, config=cfg)
    dst = tmp_path / "edited.opju"
    assert not dst.exists() and not receipt(dst).exists()
    assert (tmp_path / "original.opju").read_bytes() == b"CPYUA mock original"


@pytest.mark.parametrize("offset,width", [(1710000000., .5), (-1710000000., .5),
                                          (0., 1e-15), (2e-12, 1e-15), (1.2, .02)])
def test_large_offset_and_tiny_units_do_not_hide_wrong_sample_window(offset, width):
    a, b = offset, offset + width
    assert range_matches([a, b, width/5], (a, b))
    assert range_matches([nextafter(a, inf), nextafter(b, inf)], (a, b))
    assert not range_matches([a + 2*width, b + 2*width], (a, b))
    assert not range_matches([a, b-width/100], (a, b))


def test_narrow_unrepresentable_noise_and_wide_nearzero_endpoint():
    a = 1710000000.; b = nextafter(a, inf)
    assert range_matches((a,b), (a,b))
    assert not range_matches((b,nextafter(b,inf)), (a,b))
    assert not range_matches((.1, 1e12), (0.,1e12))
    for limits in [[], [1.], [float("nan"), 2.], [1., inf], [1., 1.], [3., 2.]]:
        assert not range_matches(limits, (1.,2.))


def test_distinct_affine_follower_range_and_one_ulp_readback(tmp_path, monkeypatch):
    a = 1710000000.; b = a+.5
    want = (a+15, b+15)
    cfg = {"graph":"G","x":{"range":[a,b],"followers":[{"layer":1,"range":list(want)}]}}
    def reopen(host):host.g[1].set_xlim(*(nextafter(x, inf) for x in want))
    _, src, dst = run(tmp_path, monkeypatch, reopen, config=cfg)
    assert dst.exists() and receipt(dst).exists()
    assert sha256(src.read_bytes()).hexdigest() != sha256(dst.read_bytes()).hexdigest()
