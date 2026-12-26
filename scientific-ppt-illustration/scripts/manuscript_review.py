# SPDX-License-Identifier: MIT
"""Track declared scientific inputs, affected manuscript objects, and review checks."""

import argparse
from hashlib import file_digest
import json
from math import isclose, isfinite
from pathlib import Path

from figure_revision import _review
from manuscript_objects import inspect as inspect_manuscript
from origin_package import scan


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _cell_checks(root, sources, checks):
    if not isinstance(checks, list):
        raise ValueError("cells must be a list of named workbook checks")
    if not checks:
        return []
    from contextlib import ExitStack

    from openpyxl import load_workbook
    from office_documents import _CELL, _excel_value_equal

    reports, books = [], {}
    with ExitStack() as stack:
        for row in checks:
            required = {"source", "sheet", "cell", "expected"}
            if not isinstance(row, dict) or not required <= row.keys() <= required | {
                "tolerance"
            }:
                raise ValueError(
                    "Provide source, sheet, cell, expected and optional tolerance"
                )
            key, sheet, address, expected = (
                row[k] for k in ("source", "sheet", "cell", "expected")
            )
            if (
                not isinstance(key, str)
                or key not in sources
                or not isinstance(sheet, str)
                or not isinstance(address, str)
                or not _CELL.fullmatch(address)
                or type(expected) not in (str, bool, int, float)
                or (type(expected) is float and not isfinite(expected))
            ):
                raise ValueError(
                    "Choose a named Excel source, sheet, A1 cell and scalar expected value"
                )
            tolerance = row.get("tolerance")
            if "tolerance" in row and (
                type(expected) not in (float, int)
                or type(tolerance) not in (float, int)
                or not isfinite(tolerance)
                or tolerance < 0
            ):
                raise ValueError("Numeric tolerance must be finite and nonnegative")
            path = root / sources[key]["path"]
            if path.suffix.lower() not in {".xlsx", ".xlsm"}:
                raise ValueError(f"{key}: workbook checks require XLSX or XLSM")
            if not path.is_file():
                reports.append(dict(row, status="missing_source"))
                continue
            if path not in books:
                books[path] = load_workbook(path, read_only=True, data_only=True)
                stack.callback(books[path].close)
            book = books[path]
            if sheet not in book.sheetnames:
                reports.append(dict(row, status="missing_sheet"))
                continue
            cell = book[sheet][address.upper()]
            observed = cell.value
            if observed is None:
                status = "blank_or_uncached"
            elif cell.data_type == "e":
                status = "excel_error"
            else:
                same = (
                    _excel_value_equal(observed, expected)
                    if tolerance is None
                    else type(observed) in (float, int)
                    and isclose(observed, expected, rel_tol=0, abs_tol=tolerance)
                )
                status = "found" if same else "different"
            reports.append(
                dict(
                    row,
                    observed=observed
                    if isinstance(observed, (float, int, str, bool, type(None)))
                    else str(observed),
                    status=status,
                )
            )
    return reports


def _color_checks(root, sources, checks):
    if not isinstance(checks, list):
        raise ValueError("colors must be a list of named PowerPoint checks")
    if not checks:
        return []
    from edit_native import RGB, read_inventory

    reports, slides = [], {}
    for row in checks:
        required = {"source", "slide", "rgb"}
        if not isinstance(row, dict) or not required <= row.keys() <= required | {
            "name",
            "semantic_id",
        }:
            raise ValueError("Provide source, slide, rgb and one named shape selector")
        key, slide, rgb = (row[k] for k in ("source", "slide", "rgb"))
        selectors = row.keys() & {"name", "semantic_id"}
        if (
            not isinstance(key, str)
            or key not in sources
            or type(slide) is not int
            or slide < 1
            or not isinstance(rgb, str)
            or not RGB.fullmatch(rgb)
            or len(selectors) != 1
            or not isinstance(row[next(iter(selectors))], str)
        ):
            raise ValueError(
                "Choose a named PPTX source, slide, shape identity and six-digit RGB"
            )
        path = root / sources[key]["path"]
        if path.suffix.lower() != ".pptx":
            raise ValueError(f"{key}: color checks require PPTX")
        if not path.is_file():
            reports.append(dict(row, status="missing_source"))
            continue
        if path not in slides:
            slides[path] = read_inventory(path)["slides"]
        if slide > len(slides[path]):
            reports.append(dict(row, status="missing_slide"))
            continue
        selector = next(iter(selectors))
        matches = [
            n
            for n in slides[path][slide - 1]["shapes"]
            if (n["name"] if selector == "name" else n["metadata"].get("id"))
            == row[selector]
        ]
        if len(matches) != 1:
            reports.append(dict(row, status="missing_or_ambiguous_shape"))
            continue
        actual = matches[0]["fill"]["rgb"]
        status = (
            "non_rgb_fill"
            if actual is None
            else ("found" if actual.upper() == rgb.lstrip("#").upper() else "different")
        )
        reports.append(dict(row, observed=actual, status=status))
    return reports


def evaluate(config, *, root, previous=None):
    """Compare a source snapshot and verify explicit cross-file object identities."""
    required = {"sources", "objects", "documents"}
    if not isinstance(config, dict) or not required <= config.keys() <= required | {
        "cells", "semantics", "lint", "spec",
        "colors",
        "quantities",
        "samples",
        "citations",
    }:
        raise ValueError(
            "Supply sources, objects, documents and optional cells, colors, quantities, samples, citations, semantics or lint"
        )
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
    # Resolve only explicitly jointly bound document scopes, once per manuscript read.
    scopes = {}
    for item in objects.values():
        if isinstance(item, dict) and "origin" in item and isinstance(binding := item.get("word"), dict):
            name = binding.get("origin_bookmark", binding.get("bookmark"))
            if isinstance(name, str) and isinstance(binding.get("document"), str):
                scopes.setdefault(binding["document"], set()).add(name.casefold())
    for key, doc in documents.items():
        if not isinstance(doc, dict) or not {"source"} <= doc.keys() <= {
            "source",
            "review",
        }:
            raise ValueError(f"{key}: provide source and optional review")
        path = root / doc["source"]
        report = inspect_manuscript(path, origin_bookmarks=scopes.get(key, ()))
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
        prior = (previous or {}).get("objects", {}).get(key, {})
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
            old = prior.get("origin", {})
            old_pin = old.get("contents_sha256")
            if row is None or (old_pin and old_pin != row["contents_sha256"]):
                finding = {"object": key, "panel": binding["panel"]}
                if row is None:
                    finding["missing_origin_panel"] = binding["panel"]
                else:
                    finding["changed_origin_content"] = row["contents_sha256"]
                if old_pin:
                    finding["previous_contents_sha256"] = old_pin
                    finding["same_content_candidates"] = sorted(
                        panel for panel, graph in graph_cache[deck].items()
                        if graph["contents_sha256"] == old_pin
                    )
                alerts.append(finding)
                status["requires_review"] = True
        if "word" in item:
            binding = item["word"]
            if (not isinstance(binding, dict) or not {"document", "bookmark"} <= binding.keys()
                    <= {"document", "bookmark", "origin_bookmark"}
                    or not all(isinstance(v, str) and v.strip() for v in binding.values())
                    or ("origin_bookmark" in binding and "origin" not in item)):
                raise ValueError(f"{key}: Word binding requires document and bookmark; origin_bookmark requires a bound Origin panel")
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
            if "origin" in item:
                from word_origin_copy import compare_copy
                scope = binding.get("origin_bookmark", binding["bookmark"])
                fact = doc["origin_bookmarks"][scope.casefold()]
                # A caption-only binding need not enclose any editable copy.
                # An expressly requested (or previously observed) copy cannot disappear silently.
                wanted = "origin_bookmark" in binding or "origin_copy" in prior.get("word", {})
                if wanted or fact["state"] not in {"no_enclosed_origin", "unresolved_bookmark"}:
                    comparison = compare_copy(fact if len(records) == 1 else {"state": "unproved_caption"}, row)
                    status["word"]["origin_copy"] = dict(bookmark=scope, **comparison)
                    if comparison["status"] != "saved_contents_match":
                        status["requires_review"] = True
                        alerts.append({"object": key, "document": binding["document"], "bookmark": scope,
                                       "origin_copy": comparison["status"], "panel": item["origin"]["panel"]})
            previous_number = prior.get("word", {}).get("number")
            if len(records) == 1 and previous_number is not None and previous_number != records[0]["number"]:
                status["requires_review"] = True
                alerts.append({"object": key, "bookmark": binding["bookmark"],
                               "previous_number": previous_number, "number": records[0]["number"]})
            if len(records) != 1:
                status["requires_review"] = True
                alerts.append(
                    {
                        "object": key,
                        "missing_or_ambiguous_word_target": binding["bookmark"],
                    }
                )
        review_objects[key] = status
    checks = {
        "cells": _cell_checks(root, hashes, config.get("cells", [])),
        "colors": _color_checks(root, hashes, config.get("colors", [])),
    }
    def selected_documents(key):
        option = config.get(key, False)
        if option is False:
            return []
        if isinstance(option, dict):
            allowed = {"documents", "spec_name"} if key == "lint" else {"documents"}
            if option.keys() - allowed:
                raise ValueError(f"Unsupported {key} options")
            option = option.get("documents", True)
        if option is True:
            return list(documents)
        if (not isinstance(option, list)
                or any(not isinstance(name, str) or name not in documents for name in option)
                or len(set(option)) != len(option)):
            raise ValueError(f"{key} documents must name distinct declared documents")
        return option

    semantic_docs = selected_documents("semantics")
    lint_docs = selected_documents("lint")
    if semantic_docs or lint_docs:
        from manuscript_semantics import build_index

        indexes = {}
        for key in dict.fromkeys(semantic_docs + lint_docs):
            index = build_index(root / documents[key]["source"])
            if index["source_sha256"] != doc_reports[key]["source_sha256"]:
                raise ValueError(f"{key}: manuscript changed during review")
            indexes[key] = index
        if semantic_docs:
            checks["semantics"] = [
                {"document": key, "status": "found", "report": indexes[key]}
                for key in semantic_docs
            ]
        if lint_docs:
            from manuscript_lint import lint_index
            from manuscript_spec import load_spec

            options = config["lint"] if isinstance(config["lint"], dict) else {}
            spec = config.get("spec")
            if spec is not None and (not isinstance(spec, str) or not spec.strip()):
                raise ValueError("spec must be a JSON path relative to the review manifest")
            selected = (load_spec(root / spec if spec else None, name=options.get("spec_name"))
                        if spec or "spec_name" in options else None)
            checks["lint"] = [
                {"document": key, **lint_index(indexes[key], selected,
                 companions=[indexes[other] for other in lint_docs if other != key])}
                for key in lint_docs
            ]
    if "quantities" in config:
        from manuscript_quantities import check_quantities

        checks["quantities"] = check_quantities(
            config["quantities"], root=root, sources=hashes, documents=documents
        )
    if "samples" in config or "citations" in config:
        from scientific_review import check_documents

        checks.update(check_documents(config, root, documents, previous))
    for kind, rows in checks.items():
        alerts.extend(dict(row, check=kind) for row in rows if row["status"] != "found")
    return {
        "sources": hashes,
        "checks": checks,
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
