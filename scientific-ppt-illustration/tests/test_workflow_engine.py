# SPDX-License-Identifier: MIT
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from workflow_engine import Artifact, WorkflowEngine


def test_dag_passes_artifacts_and_keeps_independent_node_after_failure(tmp_path: Path):
    source = tmp_path / "source.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    output = tmp_path / "output.txt"
    independent = tmp_path / "independent.txt"
    calls = []

    def read(context):
        calls.append((context.node.id, sorted(context.inputs)))
        return {"table": Artifact.from_value("table", source)}

    def transform(context):
        assert context.inputs["table"].sha256
        output.write_text("derived", encoding="utf-8")
        return {"figure": output}

    def independent_action(context):
        independent.write_text("kept", encoding="utf-8")
        return {"report": independent}

    engine = WorkflowEngine(
        [
            {"id": "read", "action": "read", "inputs": ["source"], "outputs": ["table"]},
            {"id": "transform", "action": "transform", "depends_on": ["read"], "inputs": ["table"], "outputs": ["figure"]},
            {"id": "independent", "action": "independent", "outputs": ["report"]},
            {"id": "blocked", "action": "missing", "depends_on": ["transform"], "inputs": ["figure"], "outputs": ["final"]},
        ],
        artifacts={"source": source},
    )
    state = engine.run({"read": read, "transform": transform, "independent": independent_action})
    assert state["status"] == "failed"
    assert engine.node("read").status == "succeeded"
    assert engine.node("transform").status == "succeeded"
    assert engine.node("independent").status == "succeeded"
    assert engine.node("blocked").status == "failed"
    assert engine.node("blocked").error.startswith("KeyError")
    assert calls == [("read", ["source"])]


def test_failure_blocks_descendants_but_allows_unrelated_nodes(tmp_path: Path):
    kept = tmp_path / "kept.txt"

    def fail(_context):
        raise RuntimeError("host refused write")

    def keep(_context):
        kept.write_text("ok", encoding="utf-8")
        return {"kept": kept}

    engine = WorkflowEngine([
        {"id": "bad", "action": "bad"},
        {"id": "child", "action": "child", "depends_on": ["bad"]},
        {"id": "other", "action": "keep", "outputs": ["kept"]},
    ])
    engine.run({"bad": fail, "keep": keep})
    assert engine.node("bad").status == "failed"
    assert engine.node("child").status == "blocked"
    assert engine.node("other").status == "succeeded"
    assert kept.is_file()


def test_manifest_roundtrip_and_stale_artifact_rejected(tmp_path: Path):
    source = tmp_path / "source.txt"
    source.write_text("before", encoding="utf-8")
    engine = WorkflowEngine([{"id": "read", "action": "read", "outputs": ["copy"]}], artifacts={"source": source})
    engine.run({"read": lambda context: {"copy": context.inputs.get("source", source)}})
    manifest = tmp_path / "workflow.json"
    engine.save_manifest(manifest)
    restored = WorkflowEngine.from_manifest(manifest)
    assert restored.workflow_id == engine.workflow_id
    assert restored.node("read").status == "succeeded"
    source.write_text("after", encoding="utf-8")
    with pytest.raises(ValueError, match="artifact verification failed"):
        WorkflowEngine.from_manifest(manifest)


def test_cycle_is_rejected():
    with pytest.raises(ValueError, match="dependency cycle"):
        WorkflowEngine([
            {"id": "a", "action": "a", "depends_on": ["b"]},
            {"id": "b", "action": "b", "depends_on": ["a"]},
        ])


def test_retry_failed_resets_failed_branch_only(tmp_path: Path):
    output = tmp_path / "result.txt"
    attempts = {"count": 0}

    def flaky(_context):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("temporary")
        output.write_text("done", encoding="utf-8")
        return {"result": output}

    engine = WorkflowEngine([{"id": "step", "action": "flaky", "outputs": ["result"]}])
    engine.run({"flaky": flaky})
    assert engine.status() == "failed"
    engine.run({"flaky": flaky}, retry_failed=True)
    assert engine.status() == "succeeded"
    assert engine.node("step").attempts == 2
