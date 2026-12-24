# SPDX-License-Identifier: MIT
"""Load small, inheritable manuscript formatting specifications."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

BUILTINS = {
    "sci_manuscript": {
        "schema": "scientific-manuscript-spec-v1", "name": "sci_manuscript",
        "roles": {
            "body": {"font_candidates": ["Times New Roman"], "size_pt": 12,
                     "line_spacing": 2.0},
            "heading1": {"bold": True, "size_pt": 12},
            "heading2": {"bold": True, "italic": True, "size_pt": 12},
            "heading3": {"italic": True, "size_pt": 12},
            "Figure": {"size_pt": 10, "bold": False},
            "Table": {"size_pt": 10, "bold": False},
            "reference_item": {"size_pt": 10, "hanging_indent_pt": 18},
        },
        "tables": {"style": "three_line", "header_rows": 1,
                   "repeat_header": True, "keep_rows": True},
        "lint": {"require_caption_references": True, "check_units": True},
    },
    "thesis_undergrad": {
        "schema": "scientific-manuscript-spec-v1", "name": "thesis_undergrad",
        "roles": {
            "body": {"font_candidates": ["SimSun", "宋体"], "size_pt": 12,
                     "line_spacing": 1.5, "first_line_indent_pt": 24},
            "heading1": {"bold": True, "size_pt": 16, "alignment": "center"},
            "heading2": {"bold": True, "size_pt": 14},
            "Figure": {"size_pt": 10, "alignment": "center"},
            "Table": {"size_pt": 10, "alignment": "center"},
            "reference_item": {"size_pt": 10, "hanging_indent_pt": 18},
        },
        "tables": {"style": "three_line", "header_rows": 1,
                   "repeat_header": True, "keep_rows": True},
        "lint": {"require_caption_references": True, "check_units": True},
    },
}


BUILTINS["jacs_article"] = {
    "schema": "scientific-manuscript-spec-v1", "name": "jacs_article",
    "provenance": {
        "url": "https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat",
        "guideline_date": "2026-12-18",
        "scope": "JACS Article without a template. Typography only.",
        "choices": "Times for text, retain Symbol. Preserve 1.5 or double spacing and font size.",
    },
    "roles": {role: {"font_candidates": ["Times", "Symbol"], "line_spacing": 1.5}
              for role in ("title", "author", "abstract", "abstract_heading", "keywords", "body",
                           "references_heading", "reference_item", "acknowledgement", "Figure", "Table",
                           "Scheme", "Equation", *(f"heading{i}" for i in range(1, 10)))},
}
BUILTINS["jacs_article"]["constraints"] = [
    {"role": role, "property": "line_spacing", "kind": "allowed", "value": [1.5, 2], "strength": "required"}
    for role in BUILTINS["jacs_article"]["roles"]
]


def journal_profile(request):
    """Resolve supported names without passing off generic SCI rules as journal rules."""
    try:
        from journal_library import profile
    except ModuleNotFoundError as exc:
        if exc.name != "journal_library":
            raise
    else:
        return profile(request)
    text = request.casefold()
    if not re.search(r"(?<![a-z])jacs(?![a-z])|journal of the american chemical society|美国化学会志", text):
        return None
    text = re.sub("不用模板|未用模板|不使用模板|无模板|without a template", "", text)
    if re.search(r"communication|通讯|快报|综述|review|perspective|模板|template|jacs\s*au|不按|不要用", text):
        return None
    return "jacs_article"


def _merge(base, update):
    result = copy.deepcopy(base)
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _read(path):
    path = Path(path).resolve(strict=True)
    if path.suffix.lower() not in {".json"}:
        raise ValueError("Manuscript specs currently use JSON to keep the core dependency-free")
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise TypeError("Manuscript spec must be an object")
    return path, payload


def load_spec(source=None, *, name=None, search_paths=(), _parents=()):
    """Load a built-in or JSON spec and recursively resolve ``extends``."""
    if source is not None and name is not None:
        raise ValueError("Choose a spec source or a built-in name")
    if isinstance(name, dict):
        source = name
    if source is None:
        name = name or "sci_manuscript"
        if name not in BUILTINS:
            candidates = [Path(item) / f"{name}.json" for item in search_paths]
            path = next((item for item in candidates if item.is_file()), None)
            if path is None:
                source = journal_profile(name)
                if source is None:
                    raise ValueError(f"Unknown manuscript spec {name!r}")
                if isinstance(source, str):
                    return copy.deepcopy(BUILTINS[source])
            else:
                source = path
        else:
            return copy.deepcopy(BUILTINS[name])
    if isinstance(source, dict):
        path, payload = Path("inline.json"), copy.deepcopy(source)
    else:
        path, payload = _read(source)
    if path in _parents:
        raise ValueError(f"Circular manuscript spec inheritance: {path.name}")
    payload.setdefault("name", path.stem)
    parent = payload.get("extends")
    if "extends" in payload:
        if not isinstance(parent, str) or not parent.strip():
            raise ValueError("spec extends must be a string")
        if parent in BUILTINS or not parent.lower().endswith(".json"):
            base = load_spec(name=parent, _parents=(*_parents, path))
        else:
            base_path = path.parent / parent
            base = load_spec(base_path, _parents=(*_parents, path))
        replaced = {(role, key) for role, fields in payload.get("roles", {}).items() for key in fields}
        replaced.update((row["role"], row["property"]) for row in payload.get("constraints", []))
        if "constraints" in base:
            payload["constraints"] = [
                row for row in base["constraints"] if (row["role"], row["property"]) not in replaced
            ] + payload.get("constraints", [])
        payload = _merge(base, payload)
    payload.setdefault("schema", "scientific-manuscript-spec-v1")
    if payload["schema"] != "scientific-manuscript-spec-v1":
        raise ValueError("Unknown manuscript spec schema")
    roles = payload.get("roles", {})
    if not isinstance(roles, dict) or not all(isinstance(row, dict) for row in roles.values()):
        raise TypeError("spec roles must map role names to objects")
    for row in payload.get("constraints", []):
        if (not isinstance(row, dict) or not {"role", "property", "value", "kind", "strength"} <= row.keys()
                or row["kind"] not in {"allowed", "fixed", "range", "minimum", "maximum", "unspecified"}
                or row["strength"] not in {"required", "recommended", "optional", "prohibited", "conditional",
                                          "exception", "unspecified"}):
            raise ValueError("Invalid manuscript constraint")
    lint = payload.get("lint", {})
    if (not isinstance(lint, dict) or lint.keys() - {"require_caption_references", "check_units"}
            or any(type(value) is not bool for value in lint.values())):
        raise ValueError("Invalid manuscript lint options")
    return payload


def role_format(spec, role):
    if not isinstance(spec, dict) or not isinstance(role, str):
        raise TypeError("Supply a manuscript spec and role")
    value = spec.get("roles", {}).get(role)
    return copy.deepcopy(value) if isinstance(value, dict) else None
