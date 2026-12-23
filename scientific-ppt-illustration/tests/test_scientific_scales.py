# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from scientific_scales import plan_scales, scale_groups
from scalar_fields import ScalarGrid2D, heatmap_scales

def test_shared_centered_scale_and_explicit_levels():
    plans = plan_scales({'a': ('rho', 'e/Å³', -2, 3), 'b': ('rho', 'e/Å³', -1, 2)}, domain=(-3, 3), center=0)
    assert plans['a'].record()['shared_input_mapping']
    assert plans['a'].levels(4) == [-3.0, -1.5, 0.0, 1.5, 3.0]

def test_independent_panel_max_records_divisors():
    plans = plan_scales({'a': ('I', 'a.u.', 0, 4), 'b': ('I', 'a.u.', 0, 8)}, mode='independent', normalization='panel_max')
    assert plans['a'].record()['display_unit'] == '1'
    assert plans['a'].divisor == 4
    assert plans['b'].divisor == 8

def test_heatmap_scales_reject_mismatched_shared_units():
    a = ScalarGrid2D((0, 1), (0, 1), ((-1, 1), (-2, 2)), units='e', quantity='charge')
    b = ScalarGrid2D((0, 1), (0, 1), ((0, 1), (0, 2)), units='V', quantity='potential')
    with pytest.raises(ValueError, match='identical quantity and unit'):
        heatmap_scales({'a': a, 'b': b})

def test_scale_groups_reject_duplicate_panel():
    with pytest.raises(ValueError, match='only one scale group'):
        list(scale_groups([{'panels': ['a']}, {'panels': ['a']}]))
