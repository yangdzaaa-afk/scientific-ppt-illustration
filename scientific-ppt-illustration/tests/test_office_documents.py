import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from office_documents import _excel_updates, _excel_value_equal, _word_replacements


def test_word_edit_schema_is_small_and_deterministic():
    assert _word_replacements([{"find": "CH₂", "replace": "CH3"}]) == [
        {"find": "CH₂", "replace": "CH3"}
    ]
    with pytest.raises(ValueError):
        _word_replacements([{"find": ""}])
    with pytest.raises(ValueError):
        _word_replacements([{"find": "x", "replace": 1}])


def test_excel_edit_schema_rejects_ambiguous_or_invalid_updates():
    assert _excel_updates(
        [{"sheet": "Data", "cell": "b2", "value": 3.0}, {"sheet": "Data", "cell": "C3", "formula": "=A1+B1"}]
    ) == [
        {"sheet": "Data", "cell": "B2", "value": 3.0},
        {"sheet": "Data", "cell": "C3", "formula": "=A1+B1"},
    ]
    for row in (
        {"sheet": "Data", "cell": "A0", "value": 1},
        {"sheet": "Data", "cell": "A1", "value": 1, "formula": "=1"},
        {"sheet": "Data", "cell": "A1"},
    ):
        with pytest.raises(ValueError):
            _excel_updates([row])


def test_excel_numeric_verification_tolerates_com_rounding():
    assert _excel_value_equal(1.00000000001, 1.0)
    assert not _excel_value_equal(1.01, 1.0)
