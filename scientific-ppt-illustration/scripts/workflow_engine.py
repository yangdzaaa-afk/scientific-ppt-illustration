# SPDX-License-Identifier: MIT
"""A small, resumable execution engine for scientific figure workflows.

The engine deliberately knows nothing about PowerPoint, Origin or VESTA.  It
executes a declared DAG of Python actions, records artifact provenance and
keeps failure boundaries explicit.  Host-specific scripts can register an
action and use the same state/manifest protocol without making a partial
workflow look successful.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable, Mapping


SCHEMA = "scientific-ppt-workflow-v1"
STATUSES = {"pending", "running", "succeeded", "failed", "blocked"}


def _digest(path: Path) -> str:
    hasher = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def _now() -> float:
    return time.time()


def _json_copy(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True))


@dataclass
class Artifact:
    """A file or logical value passed between workflow nodes."""

    id: str
    path: str | None = None
    sha256: str | None = None
    kind: str = "file"
    producer: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_value(cls, artifact_id: str, value: Any, *, producer: str | None = None) -> "Artifact":
        if isinstance(value, Artifact):
            row = copy.deepcopy(value)
            row.id = artifact_id
            if producer is not None:
                row.producer = producer
            row.refresh()
            return row
        if isinstance(value, (str, os.PathLike)):
            path = str(Path(value).resolve())
            row = cls(id=artifact_id, path=path, producer=producer)
            row.refresh()
            return row
        if isinstance(value, Mapping):
            data = dict(value)
            data["id"] = artifact_id
            data.setdefault("producer", producer)
            row = cls(
                id=artifact_id,
                path=data.get("path"),
                sha256=data.get("sha256"),
                kind=data.get("kind", "file"),
                producer=data.get("producer"),
                metadata=dict(data.get("metadata") or {}),
            )
            # A manifest carries the expected source digest.  Preserve it so
            # ``from_manifest`` can detect a file changed after the run.  New
            # mappings without a digest are still fingerprinted immediately.
            if row.sha256 is None:
                row.refresh()
            return row
        return cls(id=artifact_id, kind="value", producer=producer, metadata={"value": value})

    def refresh(self) -> "Artifact":
        if self.path:
            path = Path(self.path).expanduser().resolve()
            self.path = str(path)
            if path.is_file():
                self.sha256 = _digest(path)
            elif self.sha256 is None:
                self.sha256 = ""
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "sha256": self.sha256,
            "kind": self.kind,
            "producer": self.producer,
            "metadata": _json_copy(self.metadata),
        }


@dataclass
class WorkflowNode:
    id: str
    action: str
    depends_on: list[str] = field(default_factory=list)
    inputs: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    status: str = "pending"
    error: str | None = None
    started_at: float | None = None
    finished_at: float | None = None
    attempts: int = 0
    result: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id or not isinstance(self.id, str):
            raise ValueError("workflow node id must be a non-empty string")
        if not self.action or not isinstance(self.action, str):
            raise ValueError(f"node {self.id!r} action must be a non-empty string")
        if self.status not in STATUSES:
            raise ValueError(f"node {self.id!r} has invalid status {self.status!r}")

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> "WorkflowNode":
        if not isinstance(row, Mapping):
            raise ValueError("workflow node must be an object")
        return cls(
            id=str(row.get("id", "")),
            action=str(row.get("action", "")),
            depends_on=list(row.get("depends_on", row.get("needs", [])) or []),
            inputs=list(row.get("inputs", []) or []),
            outputs=list(row.get("outputs", []) or []),
            metadata=dict(row.get("metadata") or {}),
            status=row.get("status", "pending"),
            error=row.get("error"),
            started_at=row.get("started_at"),
            finished_at=row.get("finished_at"),
            attempts=int(row.get("attempts", 0)),
            result=dict(row.get("result") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "action": self.action,
            "depends_on": list(self.depends_on),
            "inputs": list(self.inputs),
            "outputs": list(self.outputs),
            "metadata": _json_copy(self.metadata),
            "status": self.status,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "attempts": self.attempts,
            "result": _json_copy(self.result),
        }


@dataclass
class NodeContext:
    node: WorkflowNode
    inputs: dict[str, Artifact]
    artifacts: dict[str, Artifact]
    workflow_id: str


class WorkflowEngine:
    """Execute a declared workflow while preserving independent progress."""

    def __init__(self, nodes: list[WorkflowNode | Mapping[str, Any]], *, workflow_id: str | None = None,
                 artifacts: Mapping[str, Any] | None = None, metadata: Mapping[str, Any] | None = None):
        self.workflow_id = workflow_id or uuid.uuid4().hex
        self.nodes = [node if isinstance(node, WorkflowNode) else WorkflowNode.from_dict(node) for node in nodes]
        self.metadata = dict(metadata or {})
        self.artifacts: dict[str, Artifact] = {}
        for key, value in (artifacts or {}).items():
            self.artifacts[key] = Artifact.from_value(key, value)
        self.events: list[dict[str, Any]] = []
        self.created_at = _now()
        self.updated_at = self.created_at
        self._validate_graph()

    def _validate_graph(self) -> None:
        ids = [node.id for node in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("workflow node ids must be unique")
        known = set(ids)
        output_owners: dict[str, str] = {}
        for node in self.nodes:
            unknown = set(node.depends_on) - known
            if unknown:
                raise ValueError(f"node {node.id!r} depends on unknown nodes: {sorted(unknown)}")
            unknown_inputs = set(node.inputs) - set(self.artifacts) - {
                output for other in self.nodes for output in other.outputs
            }
            if unknown_inputs:
                raise ValueError(f"node {node.id!r} references unknown artifacts: {sorted(unknown_inputs)}")
            for output in node.outputs:
                owner = output_owners.setdefault(output, node.id)
                if owner != node.id:
                    raise ValueError(f"artifact {output!r} is declared by both {owner!r} and {node.id!r}")
        # Kahn's algorithm catches cycles without executing anything.
        remaining = {node.id: set(node.depends_on) for node in self.nodes}
        ready = [key for key, deps in remaining.items() if not deps]
        seen = 0
        while ready:
            current = ready.pop()
            seen += 1
            for key, deps in remaining.items():
                if current in deps:
                    deps.remove(current)
                    if not deps:
                        ready.append(key)
        if seen != len(remaining):
            raise ValueError("workflow contains a dependency cycle")

    def node(self, node_id: str) -> WorkflowNode:
        for node in self.nodes:
            if node.id == node_id:
                return node
        raise KeyError(node_id)

    def _event(self, node: WorkflowNode | None, event: str, **details: Any) -> None:
        self.events.append({"time": _now(), "node": node.id if node else None, "event": event, **details})
        self.updated_at = self.events[-1]["time"]

    def _blocked_pass(self) -> bool:
        changed = False
        for node in self.nodes:
            if node.status != "pending":
                continue
            blockers = [self.node(dep) for dep in node.depends_on if self.node(dep).status in {"failed", "blocked"}]
            if blockers:
                node.status = "blocked"
                node.error = "blocked by failed dependency: " + ", ".join(item.id for item in blockers)
                node.finished_at = _now()
                self._event(node, "blocked", reason=node.error)
                changed = True
        return changed

    def ready_nodes(self) -> list[WorkflowNode]:
        self._blocked_pass()
        return [node for node in self.nodes if node.status == "pending" and all(self.node(dep).status == "succeeded" for dep in node.depends_on)]

    def _resolve_inputs(self, node: WorkflowNode) -> dict[str, Artifact]:
        result = {}
        for artifact_id in node.inputs:
            if artifact_id not in self.artifacts:
                raise KeyError(f"node {node.id} input artifact is unavailable: {artifact_id}")
            result[artifact_id] = self.artifacts[artifact_id]
        return result

    def _register_outputs(self, node: WorkflowNode, output: Any) -> dict[str, Artifact]:
        if output is None:
            output = {}
        if isinstance(output, Artifact):
            if len(node.outputs) != 1:
                raise ValueError(f"node {node.id} returned one artifact but declares {len(node.outputs)} outputs")
            output = {node.outputs[0]: output}
        if not isinstance(output, Mapping):
            raise ValueError(f"node {node.id} action must return a mapping of output artifacts")
        expected = set(node.outputs)
        actual = set(output)
        if actual != expected:
            raise ValueError(f"node {node.id} outputs differ from declaration, expected {sorted(expected)}, got {sorted(actual)}")
        registered = {}
        for artifact_id, value in output.items():
            artifact = Artifact.from_value(artifact_id, value, producer=node.id)
            if artifact.path and not Path(artifact.path).is_file():
                raise FileNotFoundError(f"node {node.id} declared missing output file: {artifact.path}")
            registered[artifact_id] = artifact
        self.artifacts.update(registered)
        return registered

    def run(self, actions: Mapping[str, Callable[[NodeContext], Any]], *, retry_failed: bool = False) -> dict[str, Any]:
        if retry_failed:
            self.reset_failed()
        self._blocked_pass()
        while True:
            ready = self.ready_nodes()
            if not ready:
                break
            for node in ready:
                action = actions.get(node.action)
                node.attempts += 1
                node.started_at = _now()
                node.finished_at = None
                node.error = None
                node.status = "running"
                self._event(node, "started", action=node.action, attempt=node.attempts)
                try:
                    if action is None:
                        raise KeyError(f"no action registered for {node.action!r}")
                    context = NodeContext(node=node, inputs=self._resolve_inputs(node), artifacts=dict(self.artifacts), workflow_id=self.workflow_id)
                    output = action(context)
                    registered = self._register_outputs(node, output)
                    node.result = {"outputs": sorted(registered), "artifact_sha256": {key: value.sha256 for key, value in registered.items()}}
                    node.status = "succeeded"
                    self._event(node, "succeeded", outputs=sorted(registered))
                except Exception as exc:  # noqa: BLE001 - failure is captured in the manifest
                    node.status = "failed"
                    node.error = f"{type(exc).__name__}: {exc}"
                    node.result = {}
                    self._event(node, "failed", error=node.error)
                finally:
                    node.finished_at = _now()
                    self.updated_at = node.finished_at
                self._blocked_pass()
        self._blocked_pass()
        return self.snapshot()

    def reset_failed(self) -> None:
        failed = {node.id for node in self.nodes if node.status == "failed"}
        changed = True
        while changed:
            changed = False
            for node in self.nodes:
                if node.status == "blocked" and set(node.depends_on) & failed and node.id not in failed:
                    failed.add(node.id)
                    changed = True
        for node in self.nodes:
            if node.status in {"failed", "blocked"} and node.id in failed:
                node.status = "pending"
                node.error = None
                node.started_at = None
                node.finished_at = None
                node.result = {}
                self._event(node, "reset")

    def validate_artifacts(self) -> list[str]:
        errors = []
        for artifact in self.artifacts.values():
            if artifact.path:
                path = Path(artifact.path)
                if not path.is_file():
                    errors.append(f"missing artifact file: {path}")
                elif artifact.sha256 and _digest(path) != artifact.sha256:
                    errors.append(f"artifact changed: {path}")
        return errors

    def snapshot(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "workflow_id": self.workflow_id,
            "metadata": _json_copy(self.metadata),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "nodes": [node.to_dict() for node in self.nodes],
            "artifacts": {key: value.to_dict() for key, value in self.artifacts.items()},
            "events": _json_copy(self.events),
            "status": self.status(),
        }

    def status(self) -> str:
        statuses = {node.status for node in self.nodes}
        if statuses <= {"succeeded"}:
            return "succeeded"
        if "running" in statuses:
            return "running"
        if "failed" in statuses:
            return "failed"
        if "blocked" in statuses:
            return "blocked"
        return "pending"

    def save_manifest(self, path: str | os.PathLike[str]) -> Path:
        destination = Path(path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(self.snapshot(), stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, destination)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return destination

    @classmethod
    def from_manifest(cls, path: str | os.PathLike[str], *, verify_artifacts: bool = True) -> "WorkflowEngine":
        source = Path(path).expanduser().resolve(strict=True)
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
        if payload.get("schema") != SCHEMA:
            raise ValueError("unsupported workflow manifest schema")
        engine = cls(payload.get("nodes", []), workflow_id=payload.get("workflow_id"), artifacts=payload.get("artifacts", {}), metadata=payload.get("metadata", {}))
        engine.created_at = payload.get("created_at", engine.created_at)
        engine.updated_at = payload.get("updated_at", engine.updated_at)
        engine.events = list(payload.get("events", []))
        if verify_artifacts:
            errors = engine.validate_artifacts()
            if errors:
                raise ValueError("workflow artifact verification failed: " + "; ".join(errors))
        return engine


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    inspect = commands.add_parser("inspect")
    inspect.add_argument("manifest", type=Path)
    args = parser.parse_args(argv)
    if args.action == "inspect":
        engine = WorkflowEngine.from_manifest(args.manifest)
        print(json.dumps(engine.snapshot(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
