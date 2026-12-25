# SPDX-License-Identifier: MIT
"""Conservative automatic bindings between authored PPT objects and entities."""
from material_identity import alias_index, mentions, unresolved_charge
from scientific_entities import canonicalize, extend_registry


def _candidate_text(row):
    return " ".join(
        value for value in (row.get("name"), row.get("identity_text", row.get("text")), row.get("alt_text"))
        if isinstance(value, str)
    )


def plan_bindings(inventory, palette, *, slide=None):
    """Return unique bindings plus review records.

    A unique textual or semantic hit is eligible. Ambiguous and zero-hit
    objects stay in review or pending so an automatic recolor cannot guess.
    """
    if not isinstance(inventory, dict) or not isinstance(palette, dict):
        raise ValueError("inventory and palette must be mappings")
    entities = palette.get("entities", [])
    colors = palette.get("colors", {})
    aliases = {}
    for entity in entities:
        if not isinstance(entity, dict) or not isinstance(entity.get("id"), str):
            continue
        values = entity.get("aliases", [])
        if isinstance(values, list) and all(isinstance(value, str) for value in values):
            aliases[entity["id"]] = values
    entity_registry = extend_registry(aliases) if aliases else None
    names = alias_index(aliases)
    bindings, review, pending = [], [], []
    pages = [slide] if slide is not None else sorted(inventory)
    for page in pages:
        rows = inventory.get(page, [])
        for row in rows:
            if not isinstance(row, dict):
                continue
            text = _candidate_text(row)
            found = {item["id"] for item in mentions(text, names)}
            metadata = row.get("metadata")
            explicit_id = metadata.get("id") if isinstance(metadata, dict) else None
            if isinstance(explicit_id, str) and explicit_id.strip():
                found.add(canonicalize(explicit_id, entity_registry))
            matches = []
            for entity in entities:
                identity = entity.get("id") if isinstance(entity, dict) else None
                if not identity or identity not in colors:
                    continue
                if canonicalize(identity, entity_registry) in found:
                    matches.append(identity)
            if unresolved_charge(text, names) or (len(matches) == 1 and len(found) > 1):
                review.append({"slide": page, "shape_id": row.get("shape_id"),
                               "name": row.get("name"), "reason": "conflicting_entity_evidence",
                               "candidates": sorted(found)})
            elif len(matches) == 1:
                bindings.append({
                    "entity": matches[0],
                    "select": {"shape_id": row["shape_id"]},
                    "fields": ["fill_rgb"],
                    "expected": 1,
                })
            elif len(matches) > 1:
                review.append({"slide": page, "shape_id": row.get("shape_id"),
                               "name": row.get("name"), "reason": "ambiguous_entity_match",
                               "candidates": matches})
            else:
                pending.append({"slide": page, "shape_id": row.get("shape_id"),
                                "name": row.get("name"), "reason": "no_entity_alias_match"})
    return {"bindings": bindings, "review": review, "pending": pending}
