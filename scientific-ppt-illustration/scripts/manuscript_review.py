# SPDX-License-Identifier: MIT
"""Track declared scientific inputs, affected manuscript objects, and review checks."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path

from figure_revision import _review
from manuscript_objects import inspect as inspect_manuscript
from origin_package import scan


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def evaluate(config, *, root, previous=None):
    """Compare a source snapshot and verify explicit cross-file object identities."""
    if not isinstance(config, dict) or config.keys() != {
        "sources",
        "objects",
        "documents",
    }:
        raise ValueError("Supply sources, objects and documents")
    sources, objects, documents = (
        config[k] for k in ("sources", "objects", "documents")
    )
    if not all(isinstance(v, dict) for v in (sources, objects, documents)):
        raise ValueError("Sources, objects and documents must be named maps")
    if not sources or not objects:
        raise ValueError("Declare at least one input and its scientific object")
    hashes = {}
    for key, name in sources.items():
        path = (root / name).resolve()
        hashes[key] = {
            "path": name,
            "sha256": _digest(path) if path.is_file() else None,
        }
    older = previous["sources"] if previous is not None else {}
    if not isinstance(older, dict):
        raise ValueError("Supply a previous review report")
    changed = {
        key
        for key, value in hashes.items()
        if previous is not None and older.get(key) != value
    }
    missing = {key for key, value in hashes.items() if value["sha256"] is None}
    alerts, graph_cache, doc_reports = [], {}, {}
    for key, doc in documents.items():
        if not isinstance(doc, dict) or not {"source"} <= doc.keys() <= {
            "source",
            "review",
        }:
            raise ValueError(f"{key}: provide source and optional review")
        path = root / doc["source"]
        report = inspect_manuscript(path)
        report["review"] = _review(path, doc.get("review", []))
        doc_reports[key] = report
        for item in report["references"]:
            if item["status"] != "found":
                alerts.append({"document": key, **item})
        for item in report["review"]:
            alerts.append({"document": key, **item})
    review_objects = {}
    for key, item in objects.items():
        if not isinstance(item, dict) or not {"inputs"} <= item.keys() <= {
            "inputs",
            "origin",
            "word",
        }:
            raise ValueError(
                f"{key}: provide inputs and optional origin and word bindings"
            )
        dependencies = item["inputs"]
        if (
            not isinstance(dependencies, list)
            or not dependencies
            or any(
                not isinstance(dep, str) or dep not in hashes for dep in dependencies
            )
            or len(dependencies) != len(set(dependencies))
        ):
            raise ValueError(f"{key}: supply distinct declared input IDs")
        impacted = sorted(set(dependencies) & (changed | missing))
        status = {"changed_inputs": impacted, "requires_review": bool(impacted)}
        if "origin" in item:
            binding = item["origin"]
            if not isinstance(binding, dict) or binding.keys() != {"deck", "panel"}:
                raise ValueError(f"{key}: Origin binding requires deck and panel")
            deck = (root / binding["deck"]).resolve()
            if deck not in graph_cache:
                graph_cache[deck] = scan(deck)
            row = graph_cache[deck].get(binding["panel"])
            status["origin"] = dict(
                binding, contents_sha256=row["contents_sha256"] if row else None
            )
            if row is None:
                alerts.append({"object": key, "missing_origin_panel": binding["panel"]})
        if "word" in item:
            binding = item["word"]
            if not isinstance(binding, dict) or binding.keys() != {
                "document",
                "bookmark",
            }:
                raise ValueError(f"{key}: Word binding requires document and bookmark")
            doc = doc_reports.get(binding["document"])
            if doc is None:
                raise ValueError(
                    f"{key}: unknown Word document {binding['document']!r}"
                )
            bookmark = binding["bookmark"].casefold()
            records = [
                r
                for r in doc["objects"]
                if any(n.casefold() == bookmark for n in r["bookmarks"])
            ]
            status["word"] = dict(
                binding, number=records[0]["number"] if len(records) == 1 else None
            )
            if len(records) != 1:
                alerts.append(
                    {
                        "object": key,
                        "missing_or_ambiguous_word_target": binding["bookmark"],
                    }
                )
        review_objects[key] = status
    return {
        "sources": hashes,
        "objects": review_objects,
        "changed_sources": sorted(changed),
        "missing_sources": sorted(missing),
        "removed_source_ids": sorted(set(older) - set(hashes)),
        "documents": {
            key: {"sha256": value["source_sha256"], "review": value["review"]}
            for key, value in doc_reports.items()
        },
        "review": alerts,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    report = evaluate(
        _load(args.manifest),
        root=args.manifest.resolve().parent,
        previous=_load(args.previous) if args.previous else None,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
