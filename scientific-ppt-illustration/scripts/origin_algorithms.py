# SPDX-License-Identifier: MIT
# Portions Copyright (c) 2026 Jakiec. See ../references/origin-algorithms-license.md
"""Selected OriginSci routines, adapted for explicit inputs and native axes."""

import math
import numbers
from collections.abc import Sequence
from typing import Any


def match_sheet_name(
    sheets: Sequence[str],
    sheet: int | str = 0,
    *,
    source_label: str = "workbook",
) -> str:
    """Match exact names or unambiguous normalized names."""
    if isinstance(sheet, bool):
        raise TypeError("sheet must be an int index or sheet name string, not bool.")
    sheet_list = list(sheets)
    if isinstance(sheet, numbers.Integral):
        idx = int(sheet)
        if idx < 0 or idx >= len(sheet_list):
            raise IndexError(
                f"Sheet index {idx} out of range for {source_label} (sheets: {sheet_list})"
            )
        return sheet_list[idx]

    s_req = str(sheet).strip()
    if sheet in sheet_list:
        return str(sheet)
    if s_req in sheet_list:
        return s_req
    s_low = s_req.lower()

    matches = [n for n in sheets if n.strip().lower() == s_low]
    if len(matches) != 1:
        raise ValueError(f"Ambiguous or unknown worksheet {sheet!r}")
    return matches[0]


def resolve_strict_col_index(columns: Sequence[str], ref: Any) -> int:
    """Resolve column by exact header string (or unique trimmed string) or 0-based non-bool int index."""
    if isinstance(ref, bool):
        raise TypeError(
            "ERR_COLUMN_NOT_FOUND: Column index must be an int or str, not bool."
        )
    if isinstance(ref, numbers.Integral):
        idx = int(ref)
        if idx < 0 or idx >= len(columns):
            raise IndexError(
                f"ERR_COLUMN_NOT_FOUND: Column index {idx} out of range for {len(columns)} columns."
            )
        return idx
    if isinstance(ref, str):
        if columns.count(ref) == 1:
            return columns.index(ref)
        trimmed = ref.strip()
        matches = [i for i, c in enumerate(columns) if c.strip() == trimmed]
        if len(matches) == 1:
            return matches[0]
        raise KeyError(
            f"ERR_COLUMN_NOT_FOUND: Column {ref!r} not found in {list(columns)}."
        )
    raise TypeError(
        f"ERR_COLUMN_NOT_FOUND: Column reference must be exact str or 0-based int, got {type(ref).__name__}."
    )


def compute_nice_linear_step(lo: float, hi: float, max_ticks: int = 6) -> float | None:
    """Choose a clean `1 / 2 / 2.5 / 5 × 10^k` major tick increment so `24 pt` tick labels never crowd."""
    a, b = min(float(lo), float(hi)), max(float(lo), float(hi))
    span = b - a
    if not math.isfinite(span) or span <= 1e-12:
        return None
    raw = span / max(2, int(max_ticks) - 1)
    exp10 = 10.0 ** math.floor(math.log10(raw))
    mults = (1.0, 2.0, 2.5, 5.0, 10.0, 20.0, 25.0, 50.0)
    for m in mults:
        if m in (2.5, 25.0) and span >= 15.0:
            continue
        step = m * exp10
        if step <= 0:
            continue
        first_i = math.ceil((a - 1e-7 * span) / step)
        last_i = math.floor((b + 1e-7 * span) / step)
        n_tks = max(0, last_i - first_i + 1)
        if n_tks <= int(max_ticks):
            return step
    return 50.0 * exp10


def resolve_origin_tick_bitmask(
    tick_direction: Any = "in", *, show_minor: bool = True
) -> int:
    """
    Convert normalized tick direction + minor-tick flag to Origin LabTalk `layer.x.ticks` bitmask:
      - `1` = Major In, `2` = Major Out, `4` = Minor In, `8` = Minor Out
      - `'in'` -> `5` (or `1`), `'out'` -> `10` (or `2`), `'both'` -> `15` (or `3`), `'none'` -> `0`
    """
    d = tick_direction
    if d not in ("in", "out", "none", "both") or type(show_minor) is not bool:
        raise ValueError("Invalid tick policy")
    if d == "none":
        return 0
    if d == "out":
        return 10 if show_minor else 2
    if d == "both":
        return 15 if show_minor else 3
    return 5 if show_minor else 1
