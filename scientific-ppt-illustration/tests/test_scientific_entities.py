# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import pytest
from scientific_entities import aliases_for, canonicalize, resolve_mapping

def test_common_aliases_resolve_to_one_identity():
    assert canonicalize(' copper ') == 'Cu'
    assert canonicalize('二氧化钛') == 'TiO₂/Ti'
    assert '银' in aliases_for('Ag')

def test_alias_conflict_is_rejected():
    with pytest.raises(ValueError, match='Conflicting'):
        resolve_mapping({'Cu': '#C77E29', 'copper': '#607A9C'})
