# SPDX-License-Identifier: MIT
"""Read-only discovery of scientific entity references across source files.

The scanner produces reviewable candidates.  It never confirms that two files
refer to the same sample by filename, image appearance or a coincidental short
label.  Explicit aliases can yield a unique candidate.  Multiple registered
entities in one context become ``ambiguous`` and requested labels without a
match become ``pending``.
"""
from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Iterable, Mapping
from xml.etree import ElementTree as ET

from formula_identity_text import drawing_identity_text, script_chars
from material_identity import alias_index, mentions
from scientific_entities import REGISTRY, extend_registry
from scientific_entity_graph import file_sha256


SCHEMA = "scientific-entity-source-scan-v1"
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "gb18030", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _xml_text(node: ET.Element) -> str:
    return "".join(node.itertext()).strip()


def _text_chunks(path: Path) -> tuple[list[dict[str, Any]], str | None]:
    suffix = path.suffix.casefold()
    if suffix in {".txt", ".csv", ".tsv", ".vesta", ".cif", ".xyz", ".json"}:
        text = _read_text(path)
        if suffix == ".json":
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                value = text
            chunks = []

            def visit(item: Any, location: str = "$") -> None:
                if isinstance(item, Mapping):
                    for key, value in item.items():
                        visit(value, f"{location}.{key}")
                elif isinstance(item, list):
                    for index, value in enumerate(item):
                        visit(value, f"{location}[{index}]")
                elif isinstance(item, str) and item.strip():
                    chunks.append({"text": item, "object": {"json_path": location}})

            visit(value)
            return chunks or [{"text": text, "object": {"line": 1}}], None
        return [{"text": line, "object": {"line": index + 1}}
                for index, line in enumerate(text.splitlines()) if line.strip()], None

    if suffix == ".cdxml":
        # ChemDraw captions and atom labels are text spans. Do not infer a
        # material or structure by concatenating different nodes.
        root = ET.parse(path).getroot()
        chunks = []
        for node in root.iter():
            if node.tag.rsplit("}", 1)[-1] == "t":
                text = _xml_text(node)
                if text:
                    chunks.append({"text": text, "object": {"cdxml_id": node.get("id")}})
        return chunks, None

    if suffix == ".docx":
        with zipfile.ZipFile(path) as archive:
            data = archive.read("word/document.xml")
        root = ET.fromstring(data)
        chunks = []
        for index, paragraph in enumerate(root.findall(f".//{{{_W}}}p")):
            parts = []
            for run in paragraph.findall(f".//{{{_W}}}r"):
                align = run.find(f"{{{_W}}}rPr/{{{_W}}}vertAlign")
                role = align.get(f"{{{_W}}}val") if align is not None else None
                parts.extend(script_chars(node.text or "", role) for node in run.findall(f"{{{_W}}}t"))
            text = "".join(parts)
            if text.strip():
                chunks.append({"text": text, "object": {"paragraph": index + 1}})
        return chunks, None

    if suffix == ".pptx":
        chunks = []
        with zipfile.ZipFile(path) as archive:
            slide_names = sorted(
                name for name in archive.namelist()
                if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
            )
            for slide_index, name in enumerate(slide_names, 1):
                root = ET.fromstring(archive.read(name))
                for shape in root.findall(f".//{{{_P}}}sp"):
                    c_nv = shape.find(f".//{{{_P}}}cNvPr")
                    props = {}
                    if c_nv is not None:
                        if c_nv.get("id"):
                            props["shape_id"] = int(c_nv.get("id"))
                        if c_nv.get("name"):
                            props["name"] = c_nv.get("name")
                        if c_nv.get("descr"):
                            props["alt_text"] = c_nv.get("descr")
                    text = drawing_identity_text(shape, "{" + _A + "}")
                    search_text = " | ".join(value for value in (props.get("name"), props.get("alt_text"), text) if value)
                    if search_text.strip():
                        props["slide"] = slide_index
                        chunks.append({"text": search_text, "object": props})
        return chunks, None

    if suffix == ".xlsx":
        chunks = []
        with zipfile.ZipFile(path) as archive:
            shared = []
            if "xl/sharedStrings.xml" in archive.namelist():
                root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                shared = [_xml_text(node) for node in root.findall(f".//{{{_S}}}si")]
            for name in sorted(n for n in archive.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)):
                root = ET.fromstring(archive.read(name))
                for cell in root.findall(f".//{{{_S}}}c"):
                    value_node = cell.find(f"{{{_S}}}v")
                    if value_node is None or value_node.text is None:
                        continue
                    value = value_node.text
                    if cell.get("t") == "s":
                        try:
                            value = shared[int(value)]
                        except (ValueError, IndexError):
                            pass
                    chunks.append({"text": value, "object": {"sheet": name.rsplit("/", 1)[-1], "cell": cell.get("r")}})
        return chunks, None

    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            return [], "pypdf unavailable"
        reader = PdfReader(str(path))
        return [
            {"text": page.extract_text() or "", "object": {"page": index + 1}}
            for index, page in enumerate(reader.pages) if (page.extract_text() or "").strip()
        ], None

    return [], f"unsupported extension: {suffix or '<none>'}"


def _candidate_rows(path: Path, chunks: Iterable[Mapping[str, Any]], registry: Mapping[str, Any],
                    labels: Iterable[str], include_pending: bool, digest: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    requested = [str(label).strip() for label in labels if str(label).strip()]
    matched_requested: set[str] = set()
    index = alias_index(registry["canonical"])
    requested_ids = {label: {item["id"] for item in mentions(label, index)} for label in requested}
    for chunk in chunks:
        text = str(chunk.get("text", "")).strip()
        if not text:
            continue
        found = {}
        for item in mentions(text, index):
            # E.g. "Cu1" can be an atom index, not a new sample.
            if re.fullmatch(r"[A-Z][a-z]?1", item["id"]) and item["id"] not in registry["canonical"]:
                continue
            found.setdefault(item["id"], []).append(item["text"])
        if found:
            status = "unique" if len(found) == 1 else "ambiguous"
            entities = sorted(found)
            for entity in entities:
                aliases = sorted(found[entity])
                rows.append({
                    "status": status,
                    "entity": entity if status == "unique" else None,
                    "candidates": entities,
                    "matched_aliases": aliases,
                    "source": str(path),
                    "sha256": digest,
                    "object": dict(chunk.get("object") or {}),
                    "evidence": text[:500],
                    "reason": ("multiple_entities_in_context" if status != "unique" else
                               "unique_registered_alias" if entity in registry["canonical"] else "material_name"),
                })
            matched_requested.update(label for label, ids in requested_ids.items() if ids and ids <= found.keys())
    if include_pending:
        for label in requested:
            if label not in matched_requested:
                rows.append({
                    "status": "pending",
                    "entity": None,
                    "candidates": [],
                    "matched_aliases": [],
                    "source": str(path),
                    "sha256": digest,
                    "object": {},
                    "label": label,
                    "evidence": None,
                    "reason": "requested_label_not_found",
                })
    return rows


def scan_file(path: str | Path, *, registry: Mapping[str, Any] | None = None,
              labels: Iterable[str] = (), include_pending: bool = False) -> dict[str, Any]:
    source = Path(path).expanduser().resolve(strict=True)
    chunks, skipped = _text_chunks(source)
    digest = file_sha256(source)
    result = {
        "path": str(source),
        "sha256": digest,
        "format": source.suffix.casefold().lstrip("."),
        "chunks": len(chunks),
        "skipped": skipped,
        "candidates": _candidate_rows(source, chunks, registry or REGISTRY, labels, include_pending, digest),
    }
    return result


def scan_sources(paths: Iterable[str | Path], *, aliases: Mapping[str, Iterable[str]] | None = None,
                 labels: Iterable[str] = (), include_pending: bool = False) -> dict[str, Any]:
    registry = extend_registry(aliases, base=None) if aliases else REGISTRY
    files = [Path(path).expanduser().resolve(strict=True) for path in paths]
    results = [scan_file(path, registry=registry, labels=labels, include_pending=include_pending) for path in files]
    candidates = [row for result in results for row in result["candidates"]]
    return {
        "schema": SCHEMA,
        "sources": results,
        "candidates": candidates,
        "summary": {
            "source_count": len(results),
            "candidate_count": len(candidates),
            "unique": sum(row["status"] == "unique" for row in candidates),
            "ambiguous": sum(row["status"] == "ambiguous" for row in candidates),
            "pending": sum(row["status"] == "pending" for row in candidates),
            "skipped_sources": sum(bool(row["skipped"]) for row in results),
        },
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--label", action="append", default=[])
    parser.add_argument("--aliases", type=Path, help="JSON mapping of entity IDs to aliases")
    parser.add_argument("--include-pending", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    aliases = None
    if args.aliases:
        aliases = json.loads(args.aliases.read_text(encoding="utf-8-sig"))
    result = scan_sources(args.paths, aliases=aliases, labels=args.label, include_pending=args.include_pending)
    payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")


if __name__ == "__main__":
    main()
