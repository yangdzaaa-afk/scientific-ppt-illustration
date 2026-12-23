# SPDX-License-Identifier: MIT
"""Deterministic evidence-aware ordering for manuscript figure panels.

The planner uses only caller-supplied scientific roles and relationships. It
never removes a panel or infers scientific conclusions.
"""
from copy import deepcopy

ROLE_PRIORITY = {
    "summary": 0,
    "mechanism": 1,
    "performance": 2,
    "theory": 3,
    "design": 4,
    "structure": 5,
    "characterization": 6,
    "operando": 7,
    "control": 8,
    "other": 9,
}
DEFAULT_WEIGHT = {
    "summary": 1.30,
    "mechanism": 1.25,
    "performance": 1.20,
    "theory": 1.10,
    "design": 1.00,
    "structure": 1.00,
    "characterization": 0.90,
    "operando": 1.00,
    "control": 0.85,
    "other": 1.00,
}


def _weight(value, role):
    if value is None:
        return DEFAULT_WEIGHT.get(role, DEFAULT_WEIGHT["other"])
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.25 <= value <= 4:
        raise ValueError(f"Invalid evidence weight for {role}")
    return float(value)


def plan(panels, *, columns=2, primary=(), preserve_order=False):
    """Plan reading order, relative prominence and explicit evidence relations.

    Each panel needs a unique ``id`` and caller-supplied ``role``. Optional
    ``weight``, ``group``, ``paired_with`` and ``shared_axis`` are carried into
    the report. All input panel IDs remain in the output.
    """
    if not isinstance(panels, list) or not panels:
        raise ValueError("evidence panels must be a nonempty list")
    if type(columns) is not int or not 1 <= columns <= 12:
        raise ValueError("columns must be an integer from 1 to 12")
    if not isinstance(primary, (list, tuple)) or any(not isinstance(v, str) or not v for v in primary):
        raise ValueError("primary must list panel IDs")
    rows = []
    seen = set()
    for index, panel in enumerate(panels):
        if not isinstance(panel, dict) or panel.keys() - {"id", "role", "weight", "group", "paired_with", "shared_axis"}:
            raise ValueError("Each evidence panel needs id, role and optional relations")
        identity, role = panel.get("id"), panel.get("role", "other")
        if not isinstance(identity, str) or not identity.strip() or identity in seen:
            raise ValueError("Evidence panel IDs must be unique nonempty text")
        if not isinstance(role, str) or not role.strip():
            raise ValueError(f"{identity}: role must be nonempty text")
        role = role.strip().casefold()
        paired = panel.get("paired_with", [])
        if isinstance(paired, str):
            paired = [paired]
        if not isinstance(paired, list) or any(not isinstance(v, str) or not v for v in paired):
            raise ValueError(f"{identity}: paired_with must list panel IDs")
        shared = panel.get("shared_axis")
        if shared is not None and (not isinstance(shared, str) or not shared.strip()):
            raise ValueError(f"{identity}: shared_axis must be text")
        rows.append({
            "id": identity,
            "role": role,
            "weight": _weight(panel.get("weight"), role),
            "group": panel.get("group", "") if isinstance(panel.get("group", ""), str) else None,
            "paired_with": list(dict.fromkeys(paired)),
            "shared_axis": shared,
            "input_index": index,
        })
        seen.add(identity)
    if any(target not in seen for row in rows for target in row["paired_with"]):
        raise ValueError("paired_with must reference existing panel IDs")
    if any(target not in seen for target in primary):
        raise ValueError("primary must reference existing panel IDs")
    primary_set = set(primary)
    if preserve_order:
        ordered = rows[:]
    else:
        ordered = sorted(rows, key=lambda row: (
            0 if row["id"] in primary_set else 1,
            ROLE_PRIORITY.get(row["role"], ROLE_PRIORITY["other"]),
            row["input_index"],
        ))
    slots = []
    for index, row in enumerate(ordered):
        row = dict(row)
        row["reading_order"] = index + 1
        row["column"] = index % columns + 1
        row["prominence"] = "primary" if row["id"] in primary_set else (
            "high" if row["weight"] >= 1.2 else "standard"
        )
        slots.append(row)
    shared_axes = {}
    for row in slots:
        if row["shared_axis"]:
            shared_axes.setdefault(row["shared_axis"], []).append(row["id"])
    relations = [
        {"source": row["id"], "target": target, "kind": "paired"}
        for row in slots for target in row["paired_with"]
    ]
    weights = [max((row["weight"] for row in slots[index::columns]), default=1.0) for index in range(columns)]
    return {
        "schema": "scientific-ppt-evidence-layout-v1",
        "columns": columns,
        "panels": slots,
        "column_weights": weights,
        "shared_axes": shared_axes,
        "relations": relations,
        "preserves_all_panels": len(slots) == len(panels),
        "conclusion_inference": "none; roles and relationships are caller-provided",
    }
