# SPDX-License-Identifier: MIT
"""Cross-check manuscript evidence against native shapes and plotted column names."""

import re
from collections import defaultdict
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from manuscript_semantics import build_index
from material_identity import alias_index, mentions, unresolved_charge
from semantic_palette import plan_semantic_palette


def identities(text, aliases=None):
    return {item["id"] for item in mentions(text, aliases)}


def discover(documents, aliases=None):
    evidence = {}
    for name, path in documents.items():
        if path.suffix.lower() != ".docx":
            continue
        for row in build_index(path)["paragraphs"]:
            if row["role"] in {"reference_item", "author"}:
                continue
            for entity in sorted(identities(row.get("identity_text", row["text"]), aliases)):
                evidence.setdefault(entity, []).append([name, row["paragraph"]])
    return evidence


def match(text, evidence, aliases=None):
    if aliases is None:
        aliases = alias_index({name: [] for name in evidence})
    found = identities(text, aliases)
    return sorted(found) if found & evidence.keys() else []


def columns(deck, page, panels):
    from pathlib import Path

    from origin_decks import opened
    from origin_package import scan
    from origin_session import origin_session
    from origin_panel_data import _plot_colors

    rows = scan(deck)
    with TemporaryDirectory() as tmp, origin_session() as op, ZipFile(deck) as z:
        for key, panel in panels.items():
            if "origin" not in panel:
                continue
            row = rows[f"{page}/{panel['name']}"]
            if row["contents_sha256"] != panel["origin"]:
                raise ValueError("Origin binding changed")
            graph = opened(op, z, row, Path(tmp))
            labels = {}
            for book in op.pages("w"):
                for sheet in book:
                    comments = sheet.get_labels("C")
                    for i, label in enumerate(sheet.get_labels("L")):
                        dataset = f"{book.name}_{sheet.obj[i].Name}"
                        comment = comments[i] if i < len(comments) else ""
                        labels.setdefault(dataset, []).append((label or "", comment or ""))
            colors = defaultdict(set)
            for _, dataset, color in _plot_colors(graph):
                colors[dataset].add(color)
            for dataset, rgb in sorted(colors.items()):
                names = labels.get(dataset, [])
                # Only use metadata with a unique worksheet binding. Compare all
                # repeated layers before deciding if a recolor is necessary.
                fields = names[0] if len(names) == 1 else ("", "")
                yield key, dataset, fields, sorted(rgb)
        op.new()


def _extend_palette(palette, used, observations):
    previous = palette or {}
    colors = dict(previous.get("colors", {}))
    if palette and used.keys() <= colors.keys():
        return palette
    entities = {e["id"]: e for e in previous.get("entities", [])}
    for name in colors:
        entities.setdefault(name, {"id": name})
    owners = defaultdict(set)
    for name, values in observations.items():
        for rgb in values:
            owners[rgb].add(name)
    inherited = {}
    for name in sorted(used):
        if name in colors:
            continue
        entity = {"id": name, "role": used[name], "source": "manuscript"}
        values = observations[name]
        if len(values) == 1:
            rgb = next(iter(values))
            if len(owners[rgb]) == 1 and rgb not in colors.values():
                inherited[name] = rgb
                entity.update(confidence="inherited", source="native figure")
        entities[name] = entity
    result = plan_semantic_palette({
        "entities": list(entities.values()),
        "existing": {**colors, **inherited},
        "existing_encodings": previous.get("encodings", {}),
        "background": previous.get("background", "#FFFFFF"),
    })
    result["provenance"]["manuscript"] = True
    return result


def plan(deck, page, panels, documents, palette, shapes, *, sample_aliases=None,
         explicit_shapes=(), explicit_origin=None):
    """Discover new bindings while preserving authoritative selections and colors."""
    from figure_styles import _matches

    records = {name: [] for name in (palette or {}).get("colors", {})}
    for item in (palette or {}).get("entities", []):
        records[item["id"]] = item.get("aliases", [])
    aliases = alias_index(records)
    if sample_aliases is not None:
        for key, name in alias_index(sample_aliases).items():
            if aliases.setdefault(key, name) != name:
                raise ValueError(f"Alias collision on {key}")
    evidence = discover(documents, aliases)
    review, bindings, origin, used = [], [], {}, {}
    observations = defaultdict(set)
    original_colors = {}
    explicit_origin = explicit_origin or {}
    extend = not palette or palette.get("provenance", {}).get("manuscript")
    for name in [b["entity"] for b in explicit_shapes] + [
        n for panel in explicit_origin.values() for n in panel.values()
    ]:
        if not extend and name not in palette["colors"]:
            raise ValueError(f"Explicit entity missing from semantic palette: {name}")
        used[name] = "sample"

    def resolve(fields, target, colors, role="sample"):
        # Keep fields separate so a shape name and caption cannot form a new
        # composite or be interpreted as one material with a suffix.
        names = sorted(set().union(*(identities(t, aliases) for t in fields if t)))
        entity = names[0] if len(names) == 1 else None
        if entity and role != "sample":
            entity = f"{role}:{entity}"
        if (not entity or any(unresolved_charge(t, aliases) for t in fields if t)
                or names[0] not in evidence
                or (not extend and entity not in palette["colors"])):
            review.append({"object": target, "text": " | ".join(fields)[:300], "candidates": names})
            return None
        used[entity] = role
        for rgb in colors:
            if re.fullmatch("#?[0-9a-fA-F]{6}", rgb):
                observations[entity].add("#" + rgb.lstrip("#").upper())
        return entity

    for shape in shapes:
        if shape["type"] != "sp" or not shape.get("fill", {}).get("rgb"):
            continue
        if any(_matches(shape, item["select"]) for item in explicit_shapes):
            continue
        meta = shape.get("metadata") or {}
        role = meta.get("role")
        if role not in {"element", "phase"}:
            role = "sample"
        fields = [v for v in (shape.get("name"), shape.get("identity_text", shape.get("text")),
                              shape.get("alt_text")) if v]
        if isinstance(meta.get(role), str) and meta[role]:
            fields = [meta[role]]
        elif isinstance(meta.get("id"), str) and meta["id"] in records:
            fields = [meta["id"]]
        entity = resolve(fields, shape["shape_id"], [shape["fill"]["rgb"]], role)
        if entity:
            bindings.append({
                "entity": entity, "select": {"shape_id": shape["shape_id"]},
                "fields": ["fill_rgb"], "expected": 1,
            })
    if any("origin" in p for p in panels.values()):
        for key, dataset, fields, *rgb in columns(deck, page, panels):
            if dataset in explicit_origin.get(key, {}):
                continue
            colors = rgb[0] if rgb else []
            entity = resolve([fields] if isinstance(fields, str) else fields, [key, dataset], colors)
            if entity:
                origin.setdefault(key, {})[dataset] = entity
                original_colors[key, dataset] = colors
    if used:
        palette = _extend_palette(palette, used, observations)
    changed = {}
    for key, mapping in origin.items():
        for dataset, name in mapping.items():
            if original_colors[key, dataset] != [palette["colors"][name]]:
                changed.setdefault(key, {})[dataset] = name
    return {
        "status": "matched" if used else "review",
        "palette": palette,
        "evidence": evidence,
        "review": review,
        "palette_bindings": bindings,
        "origin_palette": origin,
        "origin_changes": changed,
    }
