# SPDX-License-Identifier: MIT
"""Build a compact, reusable semantic index for an authored PPTX.

The index is a cacheable lookup manifest.  It exposes only identities already
stored in the presentation and never assigns scientific meaning from color or
geometry.  Use ``edit_native.py semantic_bind`` to add explicit metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from cli_runtime import configure_utf8_output
from edit_native import _metadata_filter, _metadata_matches, _semantic_ids, _semantic_role, read_inventory


def build_index(source, *, include_unbound=False):
    inventory = read_inventory(source)
    objects = []
    unbound = 0
    for slide in inventory["slides"]:
        for shape in slide["shapes"]:
            metadata = shape.get("metadata") or {}
            if not metadata:
                unbound += 1
                if not include_unbound:
                    continue
            objects.append({
                "slide": slide["slide"],
                "shape_id": shape["shape_id"],
                "name": shape["name"],
                "parent_path": [item["name"] for item in shape.get("parent_path", [])],
                "metadata": metadata,
                **({"semantic_id": shape["semantic_id"], "semantic_ids": shape["semantic_ids"]} if "semantic_id" in shape else {}),
                **({"semantic_role": shape["semantic_role"]} if "semantic_role" in shape else {}),
                "text": shape.get("text"),
                "type": shape.get("type"),
            })
    return {
        "schema": "scientific-ppt-semantic-index-v1",
        "source_sha256": inventory["source_sha256"],
        "slides": len(inventory["slides"]),
        "semantic_objects": objects,
        "semantic_object_count": len(objects),
        "unbound_object_count": unbound,
        "note": "Only explicit object metadata is indexed. Unbound objects require semantic_bind or an explicit shape selector.",
    }


def write_index(source, destination, *, include_unbound=False):
    """Persist an object index for repeated planning within one edit cycle."""
    payload = build_index(source, include_unbound=include_unbound)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


def load_index(index, *, source=None, allow_stale=False):
    """Load a persisted index and reject it when its source changed.

    The source check makes the cache useful for repeated semantic lookup while
    preventing an old shape identity from being applied to a newer PPTX.
    """
    index = Path(index)
    payload = json.loads(index.read_text(encoding="utf-8"))
    if payload.get("schema") != "scientific-ppt-semantic-index-v1":
        raise ValueError("Unsupported semantic index schema")
    if source is not None:
        digest = hashlib.sha256(Path(source).read_bytes()).hexdigest()
        if digest != payload.get("source_sha256") and not allow_stale:
            raise ValueError("Semantic index source SHA256 differs from the current PPTX")
    return payload


def query_index(payload, *, slide=None, metadata=None, role=None, semantic_id=None):
    """Return explicit semantic objects from a persisted index."""
    if not isinstance(payload, dict) or not isinstance(payload.get("semantic_objects"), list):
        raise ValueError("Invalid semantic index payload")
    if slide is not None and (type(slide) is not int or slide < 1):
        raise ValueError("slide must be a positive integer")
    metadata = _metadata_filter(metadata) if metadata is not None and metadata != {} else {}
    result = []
    for item in payload["semantic_objects"]:
        if slide is not None and item.get("slide") != slide:
            continue
        values = item.get("metadata") or {}
        if not _metadata_matches({"metadata": values}, metadata):
            continue
        if role is not None and _semantic_role(values) != role:
            continue
        if semantic_id is not None and semantic_id not in _semantic_ids(values):
            continue
        result.append(item)
    return result


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx", type=Path, nargs="?")
    parser.add_argument("--include-unbound", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--index", type=Path, help="read an existing semantic index")
    parser.add_argument("--query-role")
    parser.add_argument("--query-id", help="stable authored ID or Scene IR identity")
    parser.add_argument("--query-slide", type=int)
    parser.add_argument("--query-metadata", type=json.loads)
    parser.add_argument("--allow-stale", action="store_true")
    args = parser.parse_args(argv)
    if args.index:
        result = load_index(args.index, source=args.pptx, allow_stale=args.allow_stale)
    else:
        if args.pptx is None:
            parser.error("pptx is required when --index is not supplied")
        result = build_index(args.pptx, include_unbound=args.include_unbound)
    if any(v is not None for v in (args.query_role,args.query_id,args.query_slide,args.query_metadata)):
        result = {"schema": "scientific-ppt-semantic-query-v1", "source_sha256": result["source_sha256"],
                  "objects": query_index(result, slide=args.query_slide, metadata=args.query_metadata,
                                         role=args.query_role, semantic_id=args.query_id)}
    payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(payload)
    print(payload, end="")


if __name__ == "__main__":
    main()
