# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import pytest
from scientific_entities import aliases_for, canonicalize, resolve_mapping, normalize_formula, extend_registry, find_entities

def test_common_aliases_resolve_to_one_identity():
    assert canonicalize(' copper ') == 'Cu'
    assert canonicalize('二氧化钛') == 'TiO₂'
    assert canonicalize('二氧化钛/钛') == 'TiO₂/Ti'
    assert '银' in aliases_for('Ag')

def test_alias_conflict_is_rejected():
    with pytest.raises(ValueError, match='Conflicting'):
        resolve_mapping({'Cu': '#C77E29', 'copper': '#607A9C'})

def test_formula_typography_and_charge_aliases_are_canonical():
    assert normalize_formula(' NO₃⁻ ') == 'no3-'
    assert canonicalize('CO₂') == 'CO₂'
    assert canonicalize('NO3-') == 'NO₃⁻'
    assert set(find_entities('Reference labels: Cu&Ag; CO₂; NO₃⁻')) >= {'Cu&Ag', 'CO₂', 'NO₃⁻'}

def test_custom_registry_aliases_are_deterministic_and_collisions_fail():
    registry = extend_registry({'sample': ['My sample', '样品']})
    assert canonicalize('my sample', registry) == 'sample'
    with __import__('pytest').raises(ValueError, match='Alias collision'):
        extend_registry({'sample': ['copper']})
