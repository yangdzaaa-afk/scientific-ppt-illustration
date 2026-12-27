# SPDX-License-Identifier: MIT
"""Read-only checks for named samples, authored Word equations and citations."""

import json
import re
from collections import Counter, defaultdict
from hashlib import sha256

from caption_source_scope import MANAGED
from math_argument_visibility import visibility_issues
from manuscript_objects import _structure
from manuscript_quantities import _word, contiguous_word_groups
from native_scripts import M, W, scientific_segments, script_char
from word_math import equation


def _signature(node):
    """Preserve operators, their argument order and text, ignoring run styling."""
    if node.tag == M + "t":
        return node.text or ""
    children = []
    for child in node:
        if not isinstance(child.tag, str) or child.tag.startswith(W):
            continue
        if child.tag.endswith("Pr"):
            if child.tag in {M + "naryPr", M + "dPr"}:
                for key in ("chr", "begChr", "endChr"):
                    prop = child.find(M + key)
                    if prop is not None:
                        children.append((key, prop.get(M + "val")))
            continue
        part = _signature(child)
        if isinstance(part, str) and children and isinstance(children[-1], str):
            children[-1] += part
        else:
            children.append(part)
    if node.tag == M + "r" and len(children) == 1 and isinstance(children[0], str):
        return children[0]
    return node.tag.removeprefix(M), children


def check_equation(spec, root, documents, cache):
    if (
        not isinstance(spec, dict)
        or set(spec) != {"document", "bookmark", "expression"}
        or not isinstance(spec["document"], str)
        or spec["document"] not in documents
        or not isinstance(spec["bookmark"], str)
        or not spec["bookmark"].strip()
    ):
        raise ValueError("Specify document, bookmark and expected equation expression")
    path = root / documents[spec["document"]]["source"]
    if path not in cache:
        cache[path] = _word(path)
    nodes, _, _, bookmarks = _structure(cache[path][0])
    target = bookmarks.get(spec["bookmark"].casefold())
    expected = _signature(equation(spec["expression"]))
    math = (
        [node for node in nodes[target[1] + 1 : target[2]] if node.tag == M + "oMath"]
        if target
        else []
    )
    if len(math) != 1:
        return dict(spec, status="missing_or_ambiguous_equation", matches=len(math))
    observed = _signature(math[0])
    issues = visibility_issues(math[0])
    status = "found" if observed == expected and not issues else "different_equation"
    if any(row["state"] == "unverified_setting" for row in issues):
        status = "unverified_equation_visibility"
    return dict(spec, status=status, observed=observed,
                **({"argument_visibility": issues} if issues else {}))


def _selection(keys, documents):
    if (
        not isinstance(keys, list)
        or not keys
        or any(not isinstance(k, str) or k not in documents for k in keys)
        or len(set(keys)) != len(keys)
    ):
        raise ValueError("Choose distinct declared documents")
    return keys


def _spell(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Supply nonempty sample names")
    return [(c, level) for part, level in scientific_segments(text) for c in part]


def _sample_rules(rows, documents):
    if not isinstance(rows, list):
        raise TypeError("samples must list canonical names and aliases")
    rules = defaultdict(dict)
    for row in rows:
        if (
            not isinstance(row, dict)
            or "canonical" not in row
            or set(row) - {"canonical", "aliases", "documents"}
            or not isinstance(row.get("aliases", []), list)
        ):
            raise ValueError("Supply canonical, optional aliases and documents")
        canonical = row["canonical"]
        preferred = _spell(canonical)
        for doc in _selection(row.get("documents", list(documents)), documents):
            for term in [canonical, *row.get("aliases", [])]:
                flat = "".join(c for c, _ in _spell(term))
                if flat in rules[doc]:
                    raise ValueError(
                        "Sample spellings must be unambiguous after script normalization"
                    )
                rules[doc][flat] = (canonical, term, preferred)
    return rules


def _characters(runs):
    for run in runs:
        align = run.find(W + "rPr/" + W + "vertAlign")
        baseline = align.get(W + "val") if align is not None else None
        level = {"subscript": -25000, "superscript": 30000}.get(baseline)
        for char in run.findtext(W + "t"):
            glyph, script = script_char(char)
            yield glyph, script or level


def _samples(doc, root, paragraphs, rules):
    # Avoid matching Cu inside Cu&Ag, Cu/Ti or Cu-1. Allow adjacent CJK prose.
    boundary = r"[A-Za-z0-9_+&/−–—-]"
    options = "|".join(map(re.escape, sorted(rules, key=len, reverse=True)))
    pattern = re.compile(rf"(?<!{boundary})(?:{options})(?!{boundary})")
    hits = {key: [] for key, _, _ in rules.values()}
    for paragraph, runs in contiguous_word_groups(root):
        chars = list(_characters(runs))
        text = "".join(c for c, _ in chars)
        for match in pattern.finditer(text):
            key, term, preferred = rules[match[0]]
            status = "found" if key == term else "alias"
            if (
                status == "found"
                and any(level for _, level in preferred)
                and chars[match.start() : match.end()] != preferred
            ):
                status = "script_mismatch"
            hits[key].append(
                {"paragraph": paragraphs[paragraph], "spelling": term, "status": status}
            )
    for key, locations in hits.items():
        status = "missing_sample" if not locations else "found"
        if any(item["status"] != "found" for item in locations):
            status = "review"
        yield {
            "document": doc,
            "canonical": key,
            "locations": locations,
            "status": status,
        }


_DOI_ASCII_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_DOI_URL = re.compile(r"https?://(?:dx\.)?doi\.org/", re.I | re.ASCII)
_DOI_LABEL = re.compile(r"doi:[ \t]*", re.I | re.ASCII)


def _doi_identity(text):
    """Offline comparison of stored DOI names, not an existence or source lookup."""
    raw = text.strip()
    name = raw
    if url := _DOI_URL.match(raw):
        name = raw[url.end():]
        # Only a literal resolver path: do not discard query/fragment, interpret
        # percent-encoding, or treat URL-normalized dot segments as DOI text.
        if any(c in name for c in "%?#\\") or any(p in {"", ".", ".."} for p in name.split("/")):
            return ("literal", raw)
    elif label := _DOI_LABEL.match(raw):
        name = raw[label.end():]
    if (not re.fullmatch(r"10\.[0-9]+(?:\.[0-9]+)*/.+", name) or
            any(not c.isprintable() or c.isspace() for c in name)):
        return ("literal", raw)
    # DOI Handbook 3.2.5 specifies ASCII-only case folding; don't collapse
    # distinct Unicode characters in a name (e.g. ß into ss).
    return ("doi", name.translate(_DOI_ASCII_FOLD))


def _zotero(code, row, metadata):
    try:
        data = json.loads(code[code.index("{") :])
        if not isinstance(data, dict):
            raise TypeError
        items = data.get("citationItems")
        cid = data.get("citationID")
        if (
            not isinstance(cid, str)
            or not cid.strip()
            or not isinstance(items, list)
            or not items
        ):
            raise ValueError
        entries = []
        for item in items:
            if not isinstance(item, dict):
                raise TypeError
            uris = item.get("uris")
            details = item.get("itemData", {})
            if (
                not isinstance(uris, list)
                or not uris
                or any(not isinstance(u, str) or not u.strip() for u in uris)
                or not isinstance(details, dict)
            ):
                raise ValueError
            for key in ("DOI", "title"):
                value = details.get(key)
                if isinstance(value, str) and value.strip():
                    normalized = _doi_identity(value) if key == "DOI" else " ".join(value.split())
                    for uri in uris:
                        entries.append(((uri, key), normalized))
    except (ValueError, TypeError, RecursionError):
        row["issues"].append("unreadable_zotero_metadata")
        return
    row.update(citation_id=cid, item_count=len(items))
    for key, value in entries:
        metadata[key][value].append(row)


def _citations(roots, options, previous):
    metadata = defaultdict(lambda: defaultdict(list))
    results = []
    prior = (previous or {}).get("checks", {}).get("citations", [])
    for doc in options["documents"]:
        root, paragraphs = roots[doc]
        rows = []
        for field in _structure(root)[2]:
            match = MANAGED.match(field.code)
            if not match:
                continue
            kind = match[1].upper()
            paragraph = next(field.node.iterancestors(W + "p"), None)
            row = {
                "kind": kind,
                "paragraph": paragraphs.get(paragraph),
                "issues": [],
                "code_sha256": sha256(field.code.encode()).hexdigest(),
                "cache_sha256": sha256(field.value.encode()).hexdigest(),
            }
            if not field.value.strip():
                row["issues"].append("empty_cache")
            if kind == "ZOTERO_ITEM":
                _zotero(field.code, row, metadata)
            rows.append(row)
        ids = Counter(r.get("citation_id") for r in rows)
        for row in rows:
            if "citation_id" in row and ids[row["citation_id"]] > 1:
                row["issues"].append("duplicate_citation_id")
        issues = []
        if not rows:
            issues.append("no_managed_fields")
        if options.get("require_bibliography") and not any(
            r["kind"] in {"ZOTERO_BIBL", "EN.REFLIST", "CSL_BIBLIOGRAPHY"} for r in rows
        ):
            issues.append("missing_bibliography")
        old = next((rec for rec in prior if rec["document"] == doc), None)
        if old is not None:
            for key in ("code_sha256", "cache_sha256"):
                if Counter(r[key] for r in old["fields"]) != Counter(
                    r[key] for r in rows
                ):
                    issues.append("changed_" + key)
            if not any(i.startswith("changed_") for i in issues):
                pairs = Counter(
                    (r["code_sha256"], r["cache_sha256"]) for r in old["fields"]
                )
                if pairs != Counter(
                    (r["code_sha256"], r["cache_sha256"]) for r in rows
                ):
                    issues.append("changed_field_cache_pair")
        results.append({"document": doc, "fields": rows, "issues": issues})
    for (_, key), values in metadata.items():
        if len(values) > 1:
            # Casing can be ordinary title styling OR a different scientific
            # term (CO vs Co). Request review; never choose one spelling.
            issue = ("title_case_difference" if key == "title" and len({t.casefold() for t in values}) == 1
                     else "conflicting_" + key)
            for group in values.values():
                for row in group:
                    if issue not in row["issues"]:
                        row["issues"].append(issue)
    for result in results:
        result["status"] = (
            "review"
            if result["issues"] or any(row["issues"] for row in result["fields"])
            else "found"
        )
    return results


def check_documents(config, root, documents, previous):
    checks = {}
    rules = _sample_rules(config.get("samples", []), documents)
    selection = set(rules)
    if "citations" in config:
        options = config["citations"]
        if (
            not isinstance(options, dict)
            or "documents" not in options
            or set(options) - {"documents", "require_bibliography"}
            or type(options.get("require_bibliography", False)) is not bool
        ):
            raise ValueError(
                "Specify citation documents and optional require_bibliography"
            )
        selection.update(_selection(options["documents"], documents))
    roots = {}
    for key in selection:
        doc = _word(root / documents[key]["source"])[0]
        roots[key] = doc, {p: i for i, p in enumerate(doc.iter(W + "p"), 1)}
    if "samples" in config:
        checks["samples"] = [
            item
            for key, terms in rules.items()
            for item in _samples(key, *roots[key], terms)
        ]
    if "citations" in config:
        checks["citations"] = _citations(roots, options, previous)
    return checks
