# SPDX-License-Identifier: MIT
"""Build a bounded, deterministic semantic index from manuscript text and figures."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from material_identity import mentions

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_FIGURE = re.compile(r"\b(?:fig(?:ure)?|scheme|table)\s*([S]?\d+[A-Za-z]?|[A-Z])", re.I)
_PANEL = re.compile(r"(?:\(([a-z])\)|\b([a-z])[.)])", re.I)
_ROLE_RULES = (
    ("design", ("design", "schematic", "strategy", "构筑", "设计")),
    ("structure", ("morphology", "结构", "形貌")),
    ("characterization", ("xrd", "xps", "xas", "xanes", "exafs", "raman", "ftir", "表征", "配位", "价态")),
    ("performance", ("activity", "yield", "selectivity", "faradaic", "performance", "产率", "选择性", "性能")),
    ("theory", ("dft", "dos", "pdos", "cohp", "neb", "计算", "理论", "自由能")),
    ("operando", ("operando", "in situ", "原位")),
    ("control", ("control", "blank", "对照", "空白")),
    ("mechanism", ("mechanism", "pathway", "intermediate", "机理", "中间体", "反应路径")),
    ("summary", ("conclusion", "summary", "概括", "总结")),
)

# ASCII lexical boundaries retain techniques next to Chinese characters and
# hyphenated modifiers, without extracting "TEM" from ordinary English words.
_MICROSCOPY = re.compile(r"(?<![A-Za-z0-9])(HR(?:S?TEM)|FESEM|ESEM|S?TEM|SEM|HAADF)s?(?![A-Za-z0-9])", re.I)
_ERROR = r"(?:standard\s+error(?:\s+of\s+(?:the\s+)?mean)?|(?:均值|平均值)?标准误(?:差)?)"

def _microscopy(text):
    for m in _MICROSCOPY.finditer(text):
        token = m.group(1)
        left, right = text[max(0, m.start()-55):m.start()], text[m.end():m.end()+55]
        if token.lower() == "sem" and (re.search(r"(?:±|\+\s*/\s*[-−]|"+_ERROR+r")\s*[（(]?\s*$", left, re.I)
                or re.match(r"\s*[（(:：=]\s*"+_ERROR, right, re.I)):
            continue  # explicit statistical meaning; do not treat every SEM as microscopy
        if token.lower() == "stem":
            if re.match(r"[ -]+(?:cells?\b|educat\w*\b)", right, re.I):
                continue
            if token != "STEM" and not (re.search(r"电镜|显微", left[-8:])
                    or re.match(r"\s*(?:[-–/]\s*(?:EDS|EELS)|images?\b|micrographs?\b|图|成像)", right, re.I)):
                continue  # ordinary English stem; an explicit microscopy context overrides casing
        return True
    return False

# Suppress a scoped author/license label, not a sample called CC0 elsewhere.
_LICENSE = re.compile(
    r"(?:\bSPDX-License-Identifier|\bCreative Commons|\blicen[cs](?:ed\s+under|e)|许可(?:证)?|授权)\s*[:：]?\s*"
    r"CC0(?:[- ]1\.0)?(?![A-Za-z0-9])"
    r"|(?:^|(?<=[|;；:：]))\s*CC0[- ]1\.0(?:\s+Universal)?(?=\s*(?:[|;；。.\n]|$|(?:许可|授权|licen[cs]e)))",
    re.I,
)


def _word_text(path):
    with ZipFile(path) as package:
        root = ET.fromstring(package.read("word/document.xml"))
    return ["".join(node.text or "" for node in paragraph.iter(f"{{{_W}}}t")) for paragraph in root.iter(f"{{{_W}}}p")]


def _ppt_text(path):
    with ZipFile(path) as package:
        presentation = ET.fromstring(package.read("ppt/presentation.xml"))
        rels = ET.fromstring(package.read("ppt/_rels/presentation.xml.rels"))
        relmap = {
            node.get("Id"): node.get("Target")
            for node in rels
            if node.get("Type", "").endswith("/slide")
        }
        slide_ids = presentation.find("{http://schemas.openxmlformats.org/presentationml/2006/main}sldIdLst")
        ordered = []
        for node in (slide_ids if slide_ids is not None else ()):
            rid = node.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = relmap.get(rid, "")
            name = target.lstrip("/")
            if not name.startswith("ppt/"):
                name = "ppt/" + name
            if name in package.namelist():
                ordered.append((int(node.get("id")), name))
        result = []
        for number, (slide_id, name) in enumerate(ordered, 1):
            root = ET.fromstring(package.read(name))
            result.append({"slide": number, "slide_id": slide_id,
                           "text": " | ".join("".join(node.text or "" for node in paragraph.iter(f"{{{_A}}}t"))
                                               for paragraph in root.iter(f"{{{_A}}}p"))})
    return result


def _entities(text):
    found = {}
    for item in mentions(_LICENSE.sub(" ", text)):
        found.setdefault(item["id"], []).append(item["text"])
    return found


def _roles(text):
    source = text.casefold()
    return [role for role, terms in _ROLE_RULES if any(term in source for term in terms) or (role == "structure" and _microscopy(text))]


def _palette_decisions(role_names, entities):
    decisions = []
    for role in role_names:
        if role in {"performance", "structure", "characterization", "theory", "control"}:
            encoding = "categorical_color_plus_marker_and_line"
        elif role in {"operando", "summary"}:
            encoding = "sequential_or_shared_entity_color"
        elif role == "mechanism":
            encoding = "semantic_entity_color_with_arrow_or_line_redundancy"
        else:
            encoding = "role_color_with_explicit_legend"
        decisions.append({"role": role, "encoding": encoding,
                          "entities": sorted(entity["id"] for entity in entities),
                          "status": "proposal", "basis": "explicit keywords in manuscript text"})
    return decisions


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
    role_records = []
    for row in sources:
        text = row["text"]
        roles = _roles(text)
        if roles:
            role_records.append({"kind": row["kind"], "paragraph": row["paragraph"], "roles": roles})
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
        figure_rows.append({"slide": row["slide"], "slide_id": row.get("slide_id"),
                            "entities": sorted(found), "figure_mentions": [m.group(0) for m in _FIGURE.finditer(row["text"])],
                            "roles": _roles(row["text"])})
    role_names = list(dict.fromkeys(role for record in role_records for role in record["roles"]))
    storyline = [{"role": role, "evidence_sources": [
        {"kind": record["kind"], "paragraph": record["paragraph"]}
        for record in role_records if role in record["roles"]
    ]} for role in role_names]
    return {
        "schema": "scientific-ppt-visual-semantics-v1",
        "sources": {"manuscript": str(manuscript), "supporting": str(supporting) if supporting else None, "figure": str(Path(figure).resolve()) if figure else None},
        "entities": sorted(entities.values(), key=lambda row: row["id"]),
        "figure_mentions": figures,
        "figure_slides": figure_rows,
        "scientific_storyline": {"roles": storyline, "status": "proposal",
                                 "basis": "keyword evidence only", "inference": "none"},
        "palette_decisions": _palette_decisions(role_names, sorted(entities.values(), key=lambda row: row["id"])),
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
