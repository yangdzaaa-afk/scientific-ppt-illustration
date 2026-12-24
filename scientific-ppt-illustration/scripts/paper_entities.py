# SPDX-License-Identifier: MIT
"""Cross-check manuscript evidence against native shapes and plotted column names."""

import re
import unicodedata
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from manuscript_semantics import build_index
from periodic_structure import ELEMENTS
from scientific_entities import canonicalize, find_entities, normalize_text
from semantic_palette import plan_semantic_palette


def identities(text):
    if not text.strip():
        return set()
    text = unicodedata.normalize("NFKC", text)
    hits = set(find_entities(text))
    for token in re.findall(
        r"(?<![a-zA-Z0-9/-])(?:[A-Z][a-z]?\d*)+(?:/(?:[A-Z][a-z]?\d*)+)?(?![a-zA-Z0-9/-])",
        text,
    ):
        symbols = re.findall(r"[A-Z][a-z]?", token)
        if all(s in ELEMENTS for s in symbols) and (
            any(c.isdigit() for c in token)
            or len(symbols) > 1
            and any(c.islower() for c in token)
        ):
            hits.add(canonicalize(token))
    for sample in re.findall(
        r"(?:Sample|Catalyst|Trace|样品|催化剂)\s+[A-Z0-9][A-Za-z0-9-]*\b", text
    ):
        if not find_entities(sample):
            hits.add(sample)
    return hits


def discover(documents):
    evidence = {}
    for name, path in documents.items():
        if path.suffix.lower() != ".docx":
            continue
        for row in build_index(path)["paragraphs"]:
            if row["role"] in {"reference_item", "author"}:
                continue
            for entity in sorted(identities(row["text"])):
                evidence.setdefault(entity, []).append([name, row["paragraph"]])
    return evidence


def match(text, evidence):
    if not text.strip():
        return []
    found = identities(text)
    normalized = normalize_text(text)
    for name in evidence:
        if re.search(
            r"(?<![\w/-])" + re.escape(normalize_text(name)) + r"(?![\w/-])", normalized
        ):
            found.add(name)
    return sorted(found) if found & evidence.keys() else []


def columns(deck, page, panels):
    from pathlib import Path

    from origin_decks import opened
    from origin_package import scan
    from origin_session import origin_session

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
                    for i, label in enumerate(sheet.get_labels("L")):
                        dataset = f"{book.name}_{sheet.obj[i].Name}"
                        labels.setdefault(dataset, []).append(label or "")
            for dataset in sorted(
                {p.name for layer in graph for p in layer.plot_list()}
            ):
                names = labels.get(dataset, [])
                yield key, dataset, names[0] if len(names) == 1 else ""
        op.new()


def plan(deck, page, panels, documents, palette, shapes):
    evidence = discover(documents)
    review, bindings, origin = [], [], {}
    used = set()

    def resolve(text, target):
        names = match(text, evidence)
        if (
            len(names) != 1
            or names[0] not in evidence
            or (palette and names[0] not in palette["colors"])
        ):
            review.append({"object": target, "text": text, "candidates": names})
            return None
        used.add(names[0])
        return names[0]

    for shape in shapes:
        if shape["type"] != "sp" or not shape.get("fill", {}).get("rgb"):
            continue
        text = " ".join(
            s for s in (shape["name"], shape.get("text"), shape.get("alt_text")) if s
        )
        entity = resolve(text, shape["shape_id"])
        if entity:
            bindings.append(
                {
                    "entity": entity,
                    "select": {"shape_id": shape["shape_id"]},
                    "fields": ["fill_rgb"],
                    "expected": 1,
                }
            )
    if any("origin" in p for p in panels.values()):
        for key, dataset, label in columns(deck, page, panels):
            entity = resolve(label, [key, dataset])
            if entity:
                origin.setdefault(key, {})[dataset] = entity
    if not used:
        raise ValueError(f"No unambiguous manuscript bindings: {review[:8]}")
    if not palette:
        palette = plan_semantic_palette(
            {"entities": [{"id": n, "role": "sample"} for n in sorted(used)]}
        )
    return {
        "palette": palette,
        "evidence": evidence,
        "review": review,
        "palette_bindings": bindings,
        "origin_palette": origin,
    }
