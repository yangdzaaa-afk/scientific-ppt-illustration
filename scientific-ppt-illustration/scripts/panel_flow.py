# SPDX-License-Identifier: MIT
"""Order-preserving, aspect-aware rows shared by slide composition and reflow."""

from dataclasses import dataclass
from math import inf, isfinite, sqrt


@dataclass(frozen=True)
class _Row:
    end: int
    aspect: float
    height: float
    weight: float
    header: float
    minimum: float


def balanced(items, region, gap, row_gap, label_height, columns=None):
    """Maximize the smallest panel area per span without stretching any artwork.

    A row's height must be at least sqrt(min_area) times its largest
    sqrt(span / aspect). The cheapest feasible suffix at each boundary yields
    an exact order-preserving feasibility test for any trial minimum.
    """
    x, y, width, height = region
    if (
        not items
        or any(
            type(v) not in (float, int) or not isfinite(v)
            for v in (*region, gap, row_gap, label_height)
        )
        or min(width, height) <= 0
        or min(gap, row_gap, label_height) < 0
    ):
        raise ValueError("Invalid figure region or gaps")
    if columns is not None and (type(columns) is not int or columns < 1):
        raise ValueError("Use a positive column limit")
    for index, item in enumerate(items):
        ratio = item["aspect"]
        minimum = item.get("min_height", 0)
        span = item.get("span", 1)
        emphasis = item.get("area_weight", 1)
        if (
            type(emphasis) not in (int, float)
            or not isfinite(emphasis)
            or not 0 < emphasis <= 100
            or type(item.get("join_previous", False)) is not bool
            or item.get("join_previous")
            and (index == 0 or item.get("break_before"))
            or type(ratio) not in (float, int)
            or not isfinite(ratio)
            or not 0 < ratio < 1e6
            or type(minimum) not in (float, int)
            or not isfinite(minimum)
            or minimum < 0
            or type(span) is not int
            or not 1 <= span <= 100
            or (columns is not None and span > columns)
            or type(item.get("break_before", False)) is not bool
        ):
            raise ValueError("Invalid panel aspect, column span or row break")
    n = len(items)
    choices = []
    for start in range(n):
        total = used = weight = header = minimum = 0
        rows = []
        for j in range(start, n):
            item = items[j]
            span = item.get("span", 1)
            used += span
            space = width - (j - start) * gap
            if (
                space <= 0
                or columns is not None
                and used > columns
                or j > start
                and item.get("break_before")
            ):
                break
            if item.get("label", True):
                header = label_height
            total += item["aspect"]
            weight = max(
                weight, sqrt(span * item.get("area_weight", 1) / item["aspect"])
            )
            minimum = max(minimum, item.get("min_height", 0))
            if minimum > space / total:
                break
            if j + 1 < n and items[j + 1].get("join_previous"):
                continue
            rows.append(_Row(j + 1, total, space / total, weight, header, minimum))
        choices.append(rows[::-1])

    # Keep a small allowance for Office's font and coordinate rounding when
    # there is room. Exact fits should still be usable on constrained paper.
    reserve = 1.002

    def fit(scale):
        cost = [inf] * n + [-row_gap]
        pick = [None] * n
        for i in range(n - 1, -1, -1):
            for row in choices[i]:
                minimum = max(scale * row.weight, row.minimum * reserve)
                if minimum <= row.height:
                    candidate = minimum + row.header + row_gap + cost[row.end]
                    if candidate < cost[i] - 1e-10:
                        cost[i] = candidate
                        pick[i] = row
        return pick if cost[0] <= height else None

    if not fit(1e-8):
        reserve = 1.0
    lo, hi = (
        0,
        sqrt(
            width
            * height
            / sum(p.get("span", 1) * p.get("area_weight", 1) for p in items)
        ),
    )
    for _ in range(40):
        trial = (lo + hi) / 2
        if fit(trial):
            lo = trial
        else:
            hi = trial
    if lo < 1e-8:
        raise ValueError(
            "No fit. Check the tick size, gaps and labels, or enlarge the region."
        )
    selected = fit(lo)
    rows = []
    i = 0
    while i < n:
        row = selected[i]
        rows.append(row)
        i = row.end
    # Enlarge rows uniformly until a row fills the width. Equal-aspect panels
    # stay the same size even when the last row has fewer entries.
    same = all(
        abs(item["aspect"] / items[0]["aspect"] - 1) < 1e-6
        and item.get("span", 1) == items[0].get("span", 1)
        and item.get("area_weight", 1) == items[0].get("area_weight", 1)
        for item in items
    )
    space = height - row_gap * (len(rows) - 1) - sum(r.header for r in rows)
    common = min(space / len(rows), min(r.height for r in rows))
    if same and common >= max(r.minimum * reserve for r in rows):
        heights = [common] * len(rows)
    else:
        low, high = lo, max(r.height / r.weight for r in rows)
        for _ in range(40):
            mid = (low + high) / 2
            if (
                sum(
                    max(r.minimum * reserve, min(r.height, mid * r.weight))
                    for r in rows
                )
                <= space
            ):
                low = mid
            else:
                high = mid
        heights = [
            max(r.minimum * reserve, min(r.height, r.weight * low)) for r in rows
        ]
    cursor = y + max(0, space - sum(heights)) / 2
    slots = []
    counts = []
    start = 0
    for row, h in zip(rows, heights, strict=True):
        count = row.end - start
        counts.append(count)
        left = x + max(0, width - row.aspect * h - gap * (count - 1)) / 2
        for j in range(start, row.end):
            w = items[j]["aspect"] * h
            slots.append(
                ([left, cursor + row.header, w, h], [left, cursor, w, row.header])
            )
            left += w + gap
        cursor += row.header + h + row_gap
        start = row.end
    return counts, slots
