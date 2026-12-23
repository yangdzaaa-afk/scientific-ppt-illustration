# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from query_capabilities import read_catalog, query

def test_entity_aliases_expand_capability_search():
    rows = read_catalog()
    result = query(rows, text="铜银配色")
    assert result
    assert any(row["id"] in {"C017", "C123"} for row in result)
