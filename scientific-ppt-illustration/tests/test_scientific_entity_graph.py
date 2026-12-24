# SPDX-License-Identifier: MIT
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_entity_graph import EntityGraph, build_graph, file_sha256


def test_unique_alias_and_provenance_roundtrip(tmp_path: Path):
    source = tmp_path / "origin.opju"
    source.write_bytes(b"origin fixture")
    graph = EntityGraph(entities=[{"id": "Cu-1", "aliases": ["Cu1", "Sample-A"]}])
    ref = graph.add_source("Cu-1", source, kind="origin", object_ref={"page": "Sample-A"},
                           method="manual", evidence=["user-confirmed mapping"])
    assert ref["sha256"] == file_sha256(source)
    resolved = graph.resolve("Cu1")
    assert resolved["status"] == "unique"
    assert resolved["entity"] == "Cu-1"
    output = tmp_path / "entities.json"
    graph.save(output, verify=True)
    loaded = EntityGraph.load(output, verify=True)
    assert loaded.manifest(verify=True)["sources"][0]["sha256"] == ref["sha256"]
    assert loaded.resolve("Sample-A")["entity"] == "Cu-1"


def test_ambiguity_and_pending_are_recorded(tmp_path: Path):
    source = tmp_path / "figure.pptx"
    source.write_bytes(b"pptx fixture")
    graph = EntityGraph(entities=[
        {"id": "Cu_atom", "aliases": ["Cu atom"]},
        {"id": "Cu_support", "aliases": ["Cu support"]},
    ])
    result = graph.resolve("Cu")
    assert result["status"] == "pending"
    assert graph.unresolved[-1]["reason"] == "no_registered_alias"
    review = graph.resolve("Cu atom", source=source)
    assert review["status"] == "unique"


def test_manual_binding_resolves_unmatched_source(tmp_path: Path):
    source = tmp_path / "sample-a.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    graph = EntityGraph(aliases={"Ag-2": ["silver catalyst"]})
    pending = graph.resolve("Sample-A", source=source)
    assert pending["status"] == "pending"
    graph.bind_resolution(pending, entity_id="Ag-2", source=source,
                          object_ref={"sheet": "data", "range": "A:B"},
                          evidence=["author mapping table"])
    assert graph.manifest()["sources"][0]["entity"] == "Ag-2"
    assert graph.verify_sources()[0]["ok"] is True


def test_build_graph_spec_rejects_stale_source(tmp_path: Path):
    source = tmp_path / "input.txt"
    source.write_text("original", encoding="utf-8")
    spec = {
        "entities": [{"id": "E1", "aliases": ["entity one"]}],
        "sources": [{"entity": "E1", "path": str(source), "kind": "text"}],
    }
    graph = build_graph(spec)
    source.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="provenance"):
        graph.verify_sources()


def test_manifest_is_json_serializable(tmp_path: Path):
    graph = EntityGraph(aliases={"X": ["x sample"]})
    payload = json.dumps(graph.manifest(), ensure_ascii=False)
    assert '"schema": "scientific-entity-graph-v1"' in payload
