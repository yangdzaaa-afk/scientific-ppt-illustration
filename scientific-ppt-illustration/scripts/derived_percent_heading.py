# SPDX-License-Identifier: MIT
"""Distinguish the declared denominator/formula from a manuscript table's saved percentage metric."""
from collections import defaultdict
import re
import unicodedata

# Intentionally whole, ordinary headings: no inference from a substring (e.g.
# "uncertainty of FE", "yield/FE" or "Fe"). No product/stoichiometry inference.
NAMES = {
    "FE": {"faradaic efficiency", "faradic efficiency", "faraday efficiency", "法拉第效率"},
    "yield": {"yield", "molar yield", "product yield", "chemical yield", "reaction yield",
              "收率", "产率", "摩尔收率", "摩尔产率", "产物收率", "产物产率"},
    "selectivity": {"selectivity", "product selectivity", "molar selectivity",
                    "选择性", "产物选择性", "摩尔选择性"},
    # An observed title, not a new executable formula.
    "conversion": {"conversion", "reactant conversion", "feed conversion", "转化率", "原料转化率", "反应物转化率"},
}


def family(title):
    s = " ".join(unicodedata.normalize("NFC", title).translate(str.maketrans("（）ＦＥ", "()FE")).split())
    if s == "FE" or re.fullmatch(r"(?i:faradaic efficiency|faradic efficiency|法拉第效率)\s*\(FE\)", s):
        return "FE"
    return next((k for k, labels in NAMES.items() if s.casefold() in labels), None)


def inspect(loc, word, groups, cache, formula):
    """Verify only the declared table/header cell. Do not search for an apparently better column."""
    from manuscript_quantities import HEADER_UNIT
    from quantity_table_identity import _grid, _plain_cell
    result = {"expected": formula, "scope": "saved formula family only; not product, specimen or reaction identity"}
    try:
        if loc["row"] <= loc["unit_row"]:
            raise ValueError("metric_heading_must_be_above_value")
        group_key = ("metric_groups", word)
        if group_key not in cache:
            by_p = defaultdict(list)
            for g in groups:
                by_p[g.paragraph].append(g)
            cache[group_key] = by_p
        grid_key = ("derived_percent_grid", word, loc["table"], loc["unit_row"])
        if grid_key not in cache:
            cache[grid_key] = _grid(word, loc["table"], loc["unit_row"])
        cell = cache[grid_key][0][loc["column"] - 1]
        heading = _plain_cell(cell, cache[group_key]).strip()
    except (ValueError, IndexError) as e:
        return dict(result, status="unproved_header_cell", reason=str(e))
    unit = HEADER_UNIT.search(heading)
    actual = family(heading[:unit.start()].strip()) if unit else None
    if actual is None:
        return dict(result, status="unidentified_or_qualified_heading")
    return dict(result, observed=actual, status="same_formula_family" if actual == formula else "different_formula_family")
