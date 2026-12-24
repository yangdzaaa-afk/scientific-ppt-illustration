# SPDX-License-Identifier: MIT
"""Cross-file scientific entity registry with explicit provenance.

This module deliberately keeps identity resolution conservative.  Text and
aliases can produce a unique candidate, but a filename or a short label never
proves that two records are the same scientific object.  Ambiguous and
unmatched references remain visible in the manifest until a user supplies an
explicit binding.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable, Mapping

from scientific_entities import canonicalize, extend_registry, normalize_text


SCHEMA = "scientific-entity-graph-v1"
STATUSES = frozenset({"confirmed", "review", "pending", "ambiguous"})
METHODS = frozenset({"manual", "alias", "metadata", "context", "import"})


def file_sha256(path: str | os.PathLike[str]) -> str:
    """Return the SHA-256 digest of an existing file without changing it."""
    source = Path(path).expanduser().resolve(strict=True)
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _clean_id(value: Any, field: str = "entity id") -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be nonempty text")
    return value.strip()


def _clean_status(value: Any) -> str:
    status = value if isinstance(value, str) else "confirmed"
    if status not in STATUSES:
        raise ValueError(f"status must be one of {sorted(STATUSES)}")
    return status


def _clean_method(value: Any) -> str:
    method = value if isinstance(value, str) else "manual"
    if method not in METHODS:
        raise ValueError(f"method must be one of {sorted(METHODS)}")
    return method


def _alias_key(value: str) -> str:
    value = normalize_text(value)
    # Preserve chemical punctuation while making common labels comparable.
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip()


def _source_ref(source: Mapping[str, Any] | str | os.PathLike[str], *, object_ref=None,
                label=None, kind=None, include_hash=True) -> dict[str, Any]:
    if isinstance(source, Mapping):
        row = dict(source)
        path_value = row.get("path", row.get("file"))
    else:
        row = {}
        path_value = source
    if path_value is None:
        raise ValueError("source requires a path or file")
    path = Path(path_value).expanduser().resolve()
    row["path"] = str(path)
    if kind is not None:
        row["kind"] = _clean_id(kind, "source kind")
    if label is not None:
        row["label"] = _clean_id(label, "source label")
    if object_ref is not None:
        if not isinstance(object_ref, Mapping):
            raise ValueError("object_ref must be an object")
        row["object"] = dict(object_ref)
    if include_hash and path.is_file():
        row["sha256"] = file_sha256(path)
    elif include_hash and row.get("sha256") is not None:
        digest = row["sha256"]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("source sha256 must be a lowercase hexadecimal SHA-256 digest")
    return row


class EntityGraph:
    """A serializable registry of entities, aliases and source bindings."""

    def __init__(self, *, entities: Iterable[Mapping[str, Any]] | None = None,
                 aliases: Mapping[str, Iterable[str]] | None = None,
                 root: str | os.PathLike[str] | None = None):
        self.root = str(Path(root).expanduser().resolve()) if root is not None else None
        self.entities: dict[str, dict[str, Any]] = {}
        self.sources: list[dict[str, Any]] = []
        self.bindings: list[dict[str, Any]] = []
        self.unresolved: list[dict[str, Any]] = []
        if aliases:
            for entity_id, values in aliases.items():
                self.register_entity(entity_id, aliases=values)
        if entities:
            for entity in entities:
                if not isinstance(entity, Mapping):
                    raise ValueError("entities must contain objects")
                self.register_entity(entity.get("id"), aliases=entity.get("aliases", ()),
                                     role=entity.get("role"), metadata=entity.get("metadata"))

    def register_entity(self, entity_id: str, *, aliases: Iterable[str] = (), role=None,
                        metadata: Mapping[str, Any] | None = None) -> dict[str, Any]:
        entity_id = _clean_id(entity_id)
        if isinstance(aliases, str):
            aliases = [aliases]
        values = {_alias_key(entity_id)}
        for alias in aliases:
            values.add(_alias_key(_clean_id(alias, "alias")))
        current = self.entities.get(entity_id)
        if current is None:
            current = {"id": entity_id, "aliases": [], "sources": [], "metadata": {}}
            self.entities[entity_id] = current
        current_aliases = {_alias_key(x) for x in current["aliases"]}
        for alias in sorted(values):
            for other_id, other in self.entities.items():
                if other_id == entity_id:
                    continue
                if alias in {_alias_key(other_id), *(_alias_key(x) for x in other["aliases"])}:
                    raise ValueError(f"Alias collision between {other_id} and {entity_id}: {alias}")
            if alias != _alias_key(entity_id) and alias not in current_aliases:
                current["aliases"].append(alias)
        if role is not None:
            current["role"] = _clean_id(role, "role")
        if metadata is not None:
            if not isinstance(metadata, Mapping):
                raise ValueError("metadata must be an object")
            current["metadata"].update(dict(metadata))
        return dict(current)

    def add_source(self, entity_id: str, source: Mapping[str, Any] | str | os.PathLike[str], *,
                   object_ref: Mapping[str, Any] | None = None, label: str | None = None,
                   kind: str | None = None, status: str = "confirmed", method: str = "manual",
                   evidence: Iterable[str] = ()) -> dict[str, Any]:
        entity_id = _clean_id(entity_id)
        if entity_id not in self.entities:
            self.register_entity(entity_id)
        status, method = _clean_status(status), _clean_method(method)
        ref = _source_ref(source, object_ref=object_ref, label=label, kind=kind)
        ref["status"] = status
        ref["method"] = method
        ref["evidence"] = [str(x) for x in evidence]
        key = (ref["path"], json.dumps(ref.get("object", {}), sort_keys=True, ensure_ascii=False))
        for old in self.sources:
            old_key = (old["path"], json.dumps(old.get("object", {}), sort_keys=True, ensure_ascii=False))
            if old_key == key:
                if old.get("entity") != entity_id:
                    raise ValueError("Source object is already bound to another entity")
                return dict(old)
        ref["entity"] = entity_id
        self.sources.append(ref)
        self.entities[entity_id]["sources"].append(len(self.sources) - 1)
        self.bindings.append({"entity": entity_id, "source": len(self.sources) - 1,
                              "status": status, "method": method, "evidence": ref["evidence"]})
        return dict(ref)

    def resolve(self, label: str, *, source: Mapping[str, Any] | str | None = None,
                metadata_id: str | None = None, context: str | None = None) -> dict[str, Any]:
        label = _clean_id(label, "label")
        candidates: set[str] = set()
        if metadata_id:
            metadata_id = _clean_id(metadata_id, "metadata id")
            if metadata_id in self.entities:
                candidates.add(metadata_id)
        key = _alias_key(label)
        for entity_id, entity in self.entities.items():
            aliases = {_alias_key(entity_id), *(_alias_key(x) for x in entity["aliases"])}
            if key in aliases:
                candidates.add(entity_id)
        if context:
            context_key = _alias_key(context)
            for entity_id, entity in self.entities.items():
                if context_key in {_alias_key(x) for x in entity["aliases"]}:
                    candidates.add(entity_id)
        if len(candidates) == 1:
            return {"status": "unique", "entity": next(iter(candidates)), "candidates": sorted(candidates),
                    "label": label, "reason": "explicit_metadata_or_unique_alias"}
        if len(candidates) > 1:
            result = {"status": "ambiguous", "entity": None, "candidates": sorted(candidates),
                      "label": label, "reason": "multiple_alias_matches"}
        else:
            result = {"status": "pending", "entity": None, "candidates": [],
                      "label": label, "reason": "no_registered_alias"}
        if source is not None:
            result["source"] = _source_ref(source, include_hash=True)
        self.unresolved.append(dict(result))
        return result

    def bind_resolution(self, resolution: Mapping[str, Any], *, entity_id: str,
                        source: Mapping[str, Any] | str | os.PathLike[str],
                        object_ref: Mapping[str, Any] | None = None,
                        evidence: Iterable[str] = ()) -> dict[str, Any]:
        if resolution.get("status") not in {"pending", "ambiguous", "review", "unique"}:
            raise ValueError("resolution has an invalid status")
        return self.add_source(entity_id, source, object_ref=object_ref, status="confirmed",
                               method="manual", evidence=evidence)

    def verify_sources(self, *, strict: bool = True) -> list[dict[str, Any]]:
        results = []
        for ref in self.sources:
            path = Path(ref["path"])
            exists = path.is_file()
            actual = file_sha256(path) if exists else None
            expected = ref.get("sha256")
            row = {"path": str(path), "exists": exists, "expected_sha256": expected,
                   "actual_sha256": actual, "ok": bool(exists and (not expected or expected == actual))}
            results.append(row)
            if strict and not row["ok"]:
                raise ValueError(f"Source provenance check failed: {path}")
        return results

    def manifest(self, *, verify: bool = False) -> dict[str, Any]:
        if verify:
            self.verify_sources(strict=True)
        return {
            "schema": SCHEMA,
            "entities": [self.entities[key] for key in sorted(self.entities)],
            "sources": self.sources,
            "bindings": self.bindings,
            "unresolved": self.unresolved,
            "root": self.root,
        }

    def save(self, destination: str | os.PathLike[str], *, verify: bool = False) -> Path:
        path = Path(destination).expanduser().resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.manifest(verify=verify), ensure_ascii=False, indent=2) + "\n"
        # Publish the manifest atomically so an interrupted write cannot leave
        # a partially valid identity map for a later linked revision.
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            temporary.write_text(payload, encoding="utf-8")
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()
        return path

    @classmethod
    def load(cls, source: str | os.PathLike[str], *, verify: bool = False,
             allow_schema: str = SCHEMA) -> "EntityGraph":
        path = Path(source).expanduser().resolve(strict=True)
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("schema") != allow_schema:
            raise ValueError(f"Unsupported entity graph schema: {payload.get('schema')!r}")
        graph = cls(root=payload.get("root"))
        for row in payload.get("entities", []):
            graph.register_entity(row["id"], aliases=row.get("aliases", ()), role=row.get("role"),
                                  metadata=row.get("metadata"))
        for ref in payload.get("sources", []):
            entity = ref.get("entity")
            if not entity:
                raise ValueError("Source record missing entity")
            graph.add_source(entity, ref, status=ref.get("status", "confirmed"),
                             method=ref.get("method", "manual"), evidence=ref.get("evidence", ()))
        graph.unresolved = list(payload.get("unresolved", []))
        if verify:
            graph.verify_sources(strict=True)
        return graph


def build_graph(spec: Mapping[str, Any], *, root=None) -> EntityGraph:
    """Build a graph from a JSON-compatible spec without writing files."""
    if not isinstance(spec, Mapping):
        raise ValueError("entity graph spec must be an object")
    graph = EntityGraph(entities=spec.get("entities", ()), aliases=spec.get("aliases"), root=root)
    for row in spec.get("sources", ()):
        if not isinstance(row, Mapping):
            raise ValueError("sources must contain objects")
        graph.add_source(row.get("entity"), row, object_ref=row.get("object"),
                         label=row.get("label"), kind=row.get("kind"),
                         status=row.get("status", "confirmed"), method=row.get("method", "manual"),
                         evidence=row.get("evidence", ()))
    return graph


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    graph = build_graph(spec, root=args.root)
    graph.save(args.output, verify=args.verify)
    print(json.dumps({"schema": SCHEMA, "output": str(args.output.resolve()),
                      "entities": len(graph.entities), "sources": len(graph.sources),
                      "unresolved": len(graph.unresolved)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
