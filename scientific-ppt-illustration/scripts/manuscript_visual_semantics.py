# SPDX-License-Identifier: MIT
"""Build a bounded, deterministic semantic index from manuscript text and figures."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from scientific_entities import REGISTRY, canonicalize

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_FIGURE = re.compile(r"\b(?:fig(?:ure)?|scheme|table)\s*([S]?\d+[A-Za-z]?|[A-Z])", re.I)
_PANEL = re.compile(r"(?:\(([a-z])\)|\b([a-z])[.)])", re.I)


def _word_text(path):
    with ZipFile(path) as package:
        root = ET.fromstring(package.read("word/document.xml"))
    return ["".join(node.text or "" for node in paragraph.iter(f"{{{_W}}}t")) for paragraph in root.iter(f"{{{_W}}}p")]


def _ppt_text(path):
    with ZipFile(path) as package:
        names = sorted(name for name in package.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name))
        result = []
        for number, name in enumerate(names, 1):
            root = ET.fromstring(package.read(name))
            result.append({"slide": number, "text": "".join(node.text or "" for node in root.iter(f"{{{_A}}}t"))})
    return result


def _entities(text):
    found = {}
    source = text.casefold()
    for alias, identity in REGISTRY["aliases"].items():
        if alias.isascii():
            if not re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", source):
                continue
        elif alias not in source:
            continue
        found.setdefault(identity, []).append(alias)
    return found


def analyze(manuscript, *, figure=None, supporting=None):
    manuscript = Path(manuscript).resolve(strict=True)
    if manuscript.suffix.lower() != ".docx":
        raise ValueError("manuscript must be a DOCX")
    paragraphs = _word_text(manuscript)
    sources = [{"kind": "manuscript", "paragraph": i + 1, "text": text} for i, text in enumerate(paragraphs) if text.strip()]
    if supporting is not None:
        supporting = Path(supporting).resolve(strict=True)
        if supporting.suffix.lower() != ".docx":
            raise ValueError("supporting must be a DOCX")
        sources.extend({"kind": "supporting", "paragraph": i + 1, "text": text} for i, text in enumerate(_word_text(supporting)) if text.strip())
    slides = _ppt_text(Path(figure).resolve(strict=True)) if figure is not None else []
    entities = {}
    figures = []
    for row in sources:
        text = row["text"]
        for identity, aliases in _entities(text).items():
            record = entities.setdefault(identity, {"id": identity, "aliases": [], "occurrences": []})
            record["aliases"] = sorted(set(record["aliases"]) | set(aliases))
            record["occurrences"].append({"kind": row["kind"], "paragraph": row["paragraph"]})
        match = _FIGURE.search(text)
        if match:
            panels = sorted(set((m[1] or m[2]).casefold() for m in _PANEL.finditer(text)))
            figures.append({"label": match.group(0), "kind": match.group(0).split()[0].casefold(), "panels": panels, "source": row["kind"], "paragraph": row["paragraph"]})
    figure_rows = []
    for row in slides:
        found = _entities(row["text"])
        figure_rows.append({"slide": row["slide"], "entities": sorted(found), "figure_mentions": [m.group(0) for m in _FIGURE.finditer(row["text"])]})
    return {
        "schema": "scientific-ppt-visual-semantics-v1",
        "sources": {"manuscript": str(manuscript), "supporting": str(supporting) if supporting else None, "figure": str(Path(figure).resolve()) if figure else None},
        "entities": sorted(entities.values(), key=lambda row: row["id"]),
        "figure_mentions": figures,
        "figure_slides": figure_rows,
        "conclusion_inference": "none; text and explicit entity aliases only",
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("manuscript", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--figure", type=Path)
    parser.add_argument("--supporting", type=Path)
    args = parser.parse_args(argv)
    report = analyze(args.manuscript, figure=args.figure, supporting=args.supporting)
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
