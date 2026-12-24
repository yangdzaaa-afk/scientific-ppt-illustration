# SPDX-License-Identifier: MIT
"""Hash-guarded, recoverable publication of multi-file candidates.

This module is deliberately independent of Office, Origin and VESTA.  A host
adapter produces candidate files, then this protocol verifies and publishes
them.  ``atomic`` mode publishes the complete set or restores every destination
that was changed.  ``best_effort`` mode records each file independently so an
unrelated failure can be resumed without claiming that the whole delivery
succeeded.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import time
import uuid
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable, Mapping


SCHEMA = "scientific-ppt-delivery-v1"
MODES = frozenset({"atomic", "best_effort"})
STATUSES = frozenset({"pending", "committing", "published", "failed", "rolled_back"})


def file_sha256(path: str | os.PathLike[str]) -> str | None:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        return None
    digest = sha256()
    with source.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _now() -> float:
    return time.time()


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(left)) == os.path.normcase(str(right))


def _write_atomic(path: Path, payload: Mapping[str, Any], *, new=False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if new:
            os.link(temporary, path)
        else:
            os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _copy_atomic(source: Path, destination: Path, *, expected, previous) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as target, source.open("rb") as original:
            shutil.copyfileobj(original, target)
            target.flush()
            os.fsync(target.fileno())
        if file_sha256(temporary) != expected:
            raise ValueError("input changed during copy")
        if destination.is_symlink() or file_sha256(destination) != previous:
            raise ValueError("destination changed during copy")
        if previous is None:
            os.link(temporary, destination)
        else:
            os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _clean_entry(row: Mapping[str, Any], index: int, manifest: Path) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        raise ValueError(f"entries[{index}] must be an object")
    entry_id = row.get("id", f"file-{index + 1}")
    if not isinstance(entry_id, str) or not entry_id.strip():
        raise ValueError(f"entries[{index}].id must be nonempty text")
    candidate_raw = row.get("candidate")
    destination_raw = row.get("destination")
    if not isinstance(candidate_raw, (str, os.PathLike)) or not isinstance(destination_raw, (str, os.PathLike)):
        raise ValueError(f"entries[{index}] requires candidate and destination paths")
    candidate = Path(candidate_raw).expanduser().resolve(strict=True)
    destination = Path(destination_raw).expanduser()
    if destination.is_symlink():
        raise ValueError("delivery destination must not be a link")
    destination = destination.resolve()
    if not candidate.is_file():
        raise FileNotFoundError(candidate)
    if _same_path(candidate, destination):
        raise ValueError(f"candidate and destination must be different: {candidate}")
    if _same_path(destination, manifest):
        raise ValueError("delivery manifest cannot be a destination")
    if destination.exists() and not destination.is_file():
        raise ValueError(f"destination is not a regular file: {destination}")
    digest = file_sha256(candidate)
    if row.get("expected_sha256", digest) != digest:
        raise ValueError(f"candidate no longer matches workflow result: {candidate}")
    return {
        "id": entry_id.strip(),
        "candidate": str(candidate),
        "destination": str(destination),
        "required": bool(row.get("required", True)),
        "candidate_sha256": digest,
        "destination_before_sha256": file_sha256(destination),
        "destination_existed": destination.is_file(),
        "published_sha256": None,
        "status": "pending",
        "error": None,
        "backup": None,
    }


class DeliveryTransaction:
    """A journaled publication transaction for candidate files."""

    def __init__(self, manifest: Path, payload: Mapping[str, Any]):
        self.manifest = Path(manifest).expanduser().resolve()
        if payload.get("schema") != SCHEMA:
            raise ValueError("unsupported delivery manifest schema")
        if payload.get("mode") not in MODES:
            raise ValueError("delivery mode must be atomic or best_effort")
        self.payload = dict(payload)
        self.payload.setdefault("entries", [])
        self.payload.setdefault("events", [])

    @classmethod
    def prepare(
        cls,
        entries: Iterable[Mapping[str, Any]],
        manifest: str | os.PathLike[str],
        *,
        mode: str = "atomic",
        transaction_id: str | None = None,
    ) -> "DeliveryTransaction":
        path = Path(manifest).expanduser().resolve()
        if mode not in MODES:
            raise ValueError("delivery mode must be atomic or best_effort")
        if path.exists():
            raise FileExistsError(path)
        rows = [_clean_entry(row, index, path) for index, row in enumerate(entries)]
        if not rows:
            raise ValueError("delivery requires at least one candidate")
        ids = [row["id"] for row in rows]
        if len(ids) != len(set(ids)):
            raise ValueError("delivery entry ids must be unique")
        destinations = [Path(row["destination"]) for row in rows]
        if set(destinations) & {Path(row["candidate"]) for row in rows}:
            raise ValueError("delivery destinations must not replace other candidates")
        if transaction_id is not None and (not isinstance(transaction_id, str)
                or not transaction_id or not transaction_id.replace("-", "").replace("_", "").isalnum()):
            raise ValueError("invalid transaction id")
        if len(destinations) != len(set(destinations)):
            raise ValueError("delivery destinations must be unique")
        payload = {
            "schema": SCHEMA,
            "transaction_id": transaction_id or uuid.uuid4().hex,
            "mode": mode,
            "status": "pending",
            "manifest": str(path),
            "created_at": _now(),
            "updated_at": _now(),
            "backup_dir": None,
            "rollback": None,
            "entries": rows,
            "events": [{"time": _now(), "event": "prepared", "entry_count": len(rows)}],
        }
        transaction = cls(path, payload)
        _write_atomic(path, transaction.payload, new=True)
        return transaction

    @classmethod
    def load(cls, manifest: str | os.PathLike[str], *, verify: bool = True) -> "DeliveryTransaction":
        path = Path(manifest).expanduser().resolve(strict=True)
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        transaction = cls(path, payload)
        if verify:
            errors = transaction.verify_candidates()
            if errors:
                raise ValueError("delivery candidate verification failed: " + "; ".join(errors))
        return transaction

    @property
    def entries(self) -> list[dict[str, Any]]:
        return self.payload["entries"]

    def _event(self, event: str, **details: Any) -> None:
        self.payload.setdefault("events", []).append({"time": _now(), "event": event, **details})
        self.payload["updated_at"] = _now()

    def save(self) -> Path:
        self.payload["updated_at"] = _now()
        _write_atomic(self.manifest, self.payload)
        return self.manifest

    def snapshot(self) -> dict[str, Any]:
        return json.loads(json.dumps(self.payload, ensure_ascii=False))

    def verify_candidates(self) -> list[str]:
        errors: list[str] = []
        for row in self.entries:
            candidate = Path(row["candidate"])
            actual = file_sha256(candidate)
            if actual is None:
                errors.append(f"{row['id']}: missing candidate {candidate}")
            elif actual != row.get("candidate_sha256"):
                errors.append(f"{row['id']}: candidate changed")
        return errors

    def _backup_destination(self, row: dict[str, Any], backup_dir: Path) -> None:
        destination = Path(row["destination"])
        if not destination.is_file():
            row["backup"] = None
            return
        if row.get("backup"):
            previous = Path(row["backup"])
            if (previous.parent != backup_dir or previous.is_symlink()
                    or file_sha256(previous) != row["destination_before_sha256"]):
                raise ValueError("original backup missing or changed")
            return
        backup = backup_dir / (uuid.uuid4().hex + ".bak")
        _copy_atomic(destination, backup, expected=row["destination_before_sha256"], previous=None)
        row["backup"] = str(backup)

    def _publish_one(self, row: dict[str, Any], backup_dir: Path) -> None:
        candidate = Path(row["candidate"])
        destination = Path(row["destination"])
        if file_sha256(candidate) != row.get("candidate_sha256"):
            raise ValueError(f"{row['id']}: candidate changed before publish")
        current = file_sha256(destination)
        before = row.get("destination_before_sha256")
        if current != before:
            raise ValueError(f"{row['id']}: destination changed after prepare")
        self._backup_destination(row, backup_dir)
        self.save()  # Persist rollback information before replacing the destination.
        _copy_atomic(candidate, destination, expected=row["candidate_sha256"], previous=before)
        row["published_sha256"] = file_sha256(destination)
        if row["published_sha256"] != row.get("candidate_sha256"):
            raise ValueError(f"{row['id']}: published hash mismatch")
        row["status"] = "published"
        row["error"] = None

    def _rollback_entry(self, row: dict[str, Any]) -> str | None:
        destination = Path(row["destination"])
        backup = row.get("backup")
        try:
            current = file_sha256(destination)
            if destination.is_symlink():
                raise ValueError("destination is now a link")
            if current == row["destination_before_sha256"]:
                row["status"] = "rolled_back"
                return None
            if current != row["candidate_sha256"]:
                raise ValueError("destination changed after publication, preserving user edits")
            if row["destination_existed"]:
                if not backup or file_sha256(backup) != row["destination_before_sha256"]:
                    raise ValueError("original backup missing or changed")
                _copy_atomic(Path(backup), destination, expected=row["destination_before_sha256"],
                             previous=current)
            else:
                destination.unlink()
            row["status"] = "rolled_back"
            return None
        except Exception as exc:  # noqa: BLE001
            return f"{row['id']}: rollback failed: {type(exc).__name__}: {exc}"

    def rollback(self) -> dict[str, Any]:
        if self.payload.get("finalized_at"):
            raise ValueError("finalized delivery cannot be rolled back")
        errors = []
        for row in self.entries:
            if row.get("status") in {"published", "committing"}:
                error = self._rollback_entry(row)
                if error:
                    errors.append(error)
        self.payload["rollback"] = {"attempted": True, "succeeded": not errors, "errors": errors, "time": _now()}
        self.payload["status"] = "failed" if errors else "rolled_back"
        self._event("rollback", errors=errors)
        self.save()
        return self.snapshot()

    def recover(self) -> dict[str, Any]:
        """Reconcile a journal after interruption without guessing identity."""
        errors = []
        for row in self.entries:
            destination = Path(row["destination"])
            actual = file_sha256(destination)
            if actual == row.get("candidate_sha256"):
                row["published_sha256"] = actual
                row["status"] = "published"
            elif row.get("status") == "published":
                errors.append(f"{row['id']}: published destination changed")
            elif actual != row.get("destination_before_sha256"):
                errors.append(f"{row['id']}: destination differs from pre-transaction state")
        if errors:
            self.payload["status"] = "failed"
        elif all(row.get("status") == "published" for row in self.entries):
            self.payload["status"] = "published"
        else:
            self.payload["status"] = "pending"
        self._event("recovered", errors=errors)
        self.save()
        return {**self.snapshot(), "errors": errors}

    def finalize(self) -> dict[str, Any]:
        """Release rollback backups after an independently accepted delivery."""
        if self.payload.get("status") != "published" or any(
            row.get("status") != "published" for row in self.entries
        ):
            raise ValueError("only a fully published delivery can be finalized")
        if any(file_sha256(row["destination"]) != row["candidate_sha256"] for row in self.entries):
            raise ValueError("published destination changed")
        backup_dir = self.payload.get("backup_dir")
        if backup_dir:
            path = Path(backup_dir)
            if (path.parent != self.manifest.parent or path.is_symlink()
                    or path.resolve() != path
                    or path.name != f".{self.manifest.stem}.backup-{self.payload['transaction_id']}"):
                raise ValueError("unexpected backup directory")
            backups = {Path(row["backup"]): row["destination_before_sha256"]
                       for row in self.entries if row.get("backup")}
            if set(path.iterdir()) != set(backups) or any(
                    file.is_symlink() or file.suffix != ".bak" or file_sha256(file) != expected
                    for file, expected in backups.items()):
                raise ValueError("unexpected backup contents")
            for file in backups:
                file.unlink()
            path.rmdir()
        self.payload["backup_dir"] = None
        self.payload["finalized_at"] = _now()
        self._event("finalized")
        self.save()
        return self.snapshot()

    def publish(self) -> dict[str, Any]:
        if self.payload.get("finalized_at"):
            raise ValueError("delivery already finalized")
        if any(row["status"] in {"published", "committing"} for row in self.entries):
            recovery = self.recover()
            if recovery["errors"] or recovery["status"] == "published":
                return recovery
        candidate_errors = self.verify_candidates()
        if candidate_errors:
            self.payload["status"] = "failed"
            for error in candidate_errors:
                self._event("candidate_rejected", error=error)
            self.save()
            return {**self.snapshot(), "errors": candidate_errors}
        backup_dir = self.manifest.parent / f".{self.manifest.stem}.backup-{self.payload['transaction_id']}"
        if not self.payload.get("backup_dir"):
            backup_dir.mkdir(parents=True, exist_ok=False)
        elif (str(backup_dir) != self.payload["backup_dir"] or not backup_dir.is_dir()
              or backup_dir.resolve() != backup_dir):
            raise ValueError("backup directory changed")
        self.payload["backup_dir"] = str(backup_dir)
        self.payload["status"] = "committing"
        self._event("commit_started", mode=self.payload["mode"])
        self.save()
        errors: list[str] = []
        for row in self.entries:
            if row.get("status") == "published":
                continue
            row["status"] = "committing"
            try:
                self._publish_one(row, backup_dir)
                self._event("published", entry=row["id"])
            except Exception as exc:  # noqa: BLE001
                row["status"] = "failed"
                row["error"] = f"{type(exc).__name__}: {exc}"
                errors.append(f"{row['id']}: {row['error']}")
                self._event("publish_failed", entry=row["id"], error=row["error"])
                if self.payload["mode"] == "atomic":
                    break
            finally:
                self.save()
        if errors and self.payload["mode"] == "atomic":
            rollback = self.rollback()
            rollback["errors"] = errors + rollback.get("rollback", {}).get("errors", [])
            return rollback
        if errors:
            self.payload["status"] = "failed"
        else:
            self.payload["status"] = "published"
        self._event("commit_finished", errors=errors)
        self.save()
        return {**self.snapshot(), "errors": errors}


def _load_entries(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, list):
        return payload
    if isinstance(payload, Mapping) and isinstance(payload.get("entries"), list):
        return payload["entries"]
    raise ValueError("delivery entries must be a JSON list or an object with entries")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("entries", type=Path)
    prepare.add_argument("manifest", type=Path)
    prepare.add_argument("--mode", choices=sorted(MODES), default="atomic")
    for name in ("publish", "inspect", "recover", "rollback", "finalize"):
        command = commands.add_parser(name)
        command.add_argument("manifest", type=Path)
    args = parser.parse_args(argv)
    if args.action == "prepare":
        result = DeliveryTransaction.prepare(_load_entries(args.entries), args.manifest, mode=args.mode).snapshot()
    else:
        transaction = DeliveryTransaction.load(args.manifest, verify=False)
        if args.action == "publish":
            result = transaction.publish()
        elif args.action == "recover":
            result = transaction.recover()
        elif args.action == "rollback":
            result = transaction.rollback()
        elif args.action == "finalize":
            result = transaction.finalize()
        else:
            result = transaction.snapshot()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.action in {"publish", "rollback", "recover"} and result["status"] in {"failed", "rolled_back"}:
        if args.action != "rollback" or result["status"] == "failed":
            raise SystemExit(2)


if __name__ == "__main__":
    main()
