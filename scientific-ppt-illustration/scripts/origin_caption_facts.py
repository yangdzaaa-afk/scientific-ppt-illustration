"""Small, opt-in evidence handoff for a finished deck. Never copy source records."""
import re

FIELDS = ("sample", "unit", "error_type", "error_source", "n", "version")
ROLES = ("SD", "SEM", "SE", "CI", "ERR")


def _label(value, field):
    # Explicit publication labels only. No arbitrary comments, paths or file names.
    if field == "unit":
        token = r"[\w%°µμΩ·⁻⁰¹⁴⁵⁶⁷⁸⁹^()+−-]+"
        chars = rf"{token}(?:[ /]{token})*"
    else:
        chars = r"[\w()+−-][\w .()+−-]{0,79}"
    return (isinstance(value, str) and len(value) <= 80 and value == value.strip()
            and re.fullmatch(chars, value) and ".." not in value)


def validate(declared, panels, native_only):
    if native_only or not isinstance(declared, dict):
        raise ValueError("caption_facts requires a panel ID mapping and a deck folder")
    if set(declared) - {p["id"] for p in panels}:
        raise ValueError("Unknown panel ID in caption_facts")
    for values in declared.values():
        if not isinstance(values, dict) or set(values) - set(FIELDS) - {"figure_id"}:
            raise ValueError("Invalid caption_facts fields")
        for key, value in values.items():
            if value is None:
                continue
            if key == "n":
                valid = type(value) is int and value > 0
            elif key == "figure_id":
                valid = ((type(value) is int and value > 0) or
                         (isinstance(value, str) and re.fullmatch(r"S?[1-9][0-9]*", value, re.I)))
            elif key == "error_type":
                valid = value in ROLES
            else:
                valid = _label(value, key)
            if not valid:
                raise ValueError(f"Invalid publication label or value: caption_facts.{key}")
    for panel in panels:
        # Don't trust pairing receipts supplied in an old plan.
        panel.pop("error_pairing", None)


def collect(sheets, declared, deck_sha256, reopened_projects):
    rows = []
    for page, sheet in enumerate(sheets, 1):
        for panel in sheet["panels"]:
            key = panel["id"]
            fields = {k: declared.get(key, {}).get(k) for k in FIELDS}
            figure_id = declared.get(key, {}).get("figure_id")
            if figure_id is not None:
                fields["figure_id"] = str(figure_id).upper()
            row = dict(id=key, page=page, **fields)
            pairs = panel.get("error_pairing", {}).get("pairs", [])
            row["pairs"] = [
                {"y": p["y"], "yerr": p["yerr"], "role": p["role"],
                 "unit": p["unit"] if _label(p.get("unit"), "unit") else None}
                for p in pairs
            ]
            if pairs:
                # Mixed roles must not turn into a single panel-wide assertion.
                for field, attr in (("error_type", "role"), ("unit", "unit")):
                    observed = {p[attr] for p in row["pairs"]} - {None, ""}
                    if observed and fields[field] and observed != {fields[field]}:
                        raise ValueError(f"{key}: caption_facts.{field} conflicts with paired columns")
                    if len(observed) == 1 and all(p[attr] for p in row["pairs"]):
                        row[field] = observed.pop()
                row["error_source"] = row["error_source"] or "paired_columns"
            row["declared"] = [k for k, v in fields.items() if v is not None]
            row["project_reopened"] = True if key in reopened_projects else None
            rows.append(row)
    return {"schema": "panel-facts/1", "deck_sha256": deck_sha256, "panels": rows}
