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

def test_compound_route_reports_entities_and_workflow_hints():
    rows = read_catalog()
    result = query(rows, text="用 Origin 对 CO₂ 做 XPS 分峰并同步 PPT",)
    assert result
    assert any("co₂" in row.get("matched_entities", []) for row in result)
    assert any("origin-analysis" in row.get("route_hints", []) for row in result)
