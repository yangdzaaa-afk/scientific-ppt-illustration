# SPDX-License-Identifier: MIT
"""A long-running client must not share editable nested results or reuse stale plans."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import query_capabilities as qc
import task_router


def package(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    impl = tmp_path / "scripts" / "scientific_components.py"
    impl.parent.mkdir()
    impl.write_text("# H cell implementation", encoding="utf-8")
    proof = assets / "test-proof.json"
    proof.write_text(json.dumps({"cases": {"hcell": {"render": "pass", "visual_inspection": "pass",
                                                    "save_reopen": "pass"}}}), encoding="utf-8")
    row = {"id": "C001", "name": "H cell", "category": "design", "implementation_status": "implemented",
           "validation": "powerpoint-case-passed", "implementation": ["scripts/scientific_components.py"],
           "examples": [], "evidence": {"path": "assets/test-proof.json", "cases": ["hcell"]}}
    # The router consults the spectroscopy and chemistry aliases for every request.
    rows = [row, *(dict(row, id=key, aliases=[]) for key in ("C017", "C069", "C121"))]
    (assets / "capabilities.json").write_text(json.dumps({"capabilities": rows}), encoding="utf-8")
    (assets / "techniques.json").write_text(json.dumps({"techniques": [{"id": "demo", "aliases": ["H cell"]}]}),
                                            encoding="utf-8")
    return impl, proof


def test_snapshot_isolation_and_stable_generation(tmp_path):
    package(tmp_path)
    original = qc.read_catalog(tmp_path)
    generation = qc.catalog_generation(tmp_path)
    original[0]["examples"].append("local annotation")
    original[0]["evidence"]["cases"].clear()
    fresh = qc.read_catalog(tmp_path)
    assert fresh[0]["examples"] == []
    assert fresh[0]["evidence"]["cases"] == ["hcell"]
    assert qc.catalog_generation(tmp_path) is generation
    qc.read_techniques(tmp_path)[0]["aliases"].clear()
    assert qc.read_techniques(tmp_path)[0]["aliases"] == ["H cell"]


def test_repeated_route_rechecks_package_dependencies(tmp_path, monkeypatch):
    impl, proof = package(tmp_path)
    # Point both readers at the same miniature package; exercise normal cache path.
    def reader():
        return qc.read_catalog(tmp_path)

    monkeypatch.setattr(task_router, "ROOT", tmp_path)
    monkeypatch.setattr(task_router, "read_catalog", reader)
    monkeypatch.setattr(task_router, "_ORIGINAL_READ_CATALOG", reader)
    request = "画一张 H 型电解池示意图，放在一页可编辑的 PPT 里。"
    expected = task_router.route(request)
    assert expected["entry"] == "scripts/scientific_components.py"
    assert task_router.route(request) == expected
    # These changes are outside the four router catalog files.
    gone = impl.with_suffix(".bak")
    impl.rename(gone)
    with pytest.raises(ValueError, match="reference"):
        task_router.route(request)
    gone.rename(impl)
    assert task_router.route(request) == expected
    good = proof.read_text(encoding="utf-8")
    proof.write_text(good.replace('"pass"', '"pending"', 1), encoding="utf-8")
    with pytest.raises(ValueError, match="evidence stage"):
        task_router.route(request)
    proof.write_text(good, encoding="utf-8")
    assert task_router.route(request) == expected


def test_route_uses_one_validation_per_call_even_when_cube_needs_catalog_details(monkeypatch):
    # Cold: one read feeds validation, parsing and digest. Warm: still validate
    # dependencies and digest before returning an isolated copy of the cached plan.
    q = "把此 Cube 的正负等值面画成一张原生可编辑 PPT，阈值 ±0.263"
    path = ROOT / 'assets/capabilities.json'
    reads, validations = [], []
    orig = Path.read_bytes
    orig_validate = qc._validated_snapshot
    def read(p):
        if p == path:
            reads.append(p)
        return orig(p)
    def validated(root, name, loader):
        validations.append(name)
        return orig_validate(root, name, loader)
    monkeypatch.setattr(Path, 'read_bytes', read)
    monkeypatch.setattr(qc, '_validated_snapshot', validated)
    monkeypatch.setattr(qc, '_VALIDATION_CACHE', {})
    first = task_router.route(q)
    assert first['route'] == 'native_cube_surface'
    first['matches'].clear()
    assert task_router.route(q)['matches']
    assert reads == [path, path]
    assert validations == ['capabilities', 'capabilities']


def test_catalog_generation_does_not_pair_old_records_with_newer_digest(tmp_path, monkeypatch):
    package(tmp_path)
    p = tmp_path / 'assets/capabilities.json'
    original = qc._read_catalog_uncached
    def change_after_read(root, source_bytes):
        rows = original(root, source_bytes)
        updated = json.loads(source_bytes.decode('utf-8'))
        updated['capabilities'][0]['name'] = 'B cell'
        p.write_text(json.dumps(updated), encoding='utf-8')
        return rows
    # Even if every stat is indistinguishable, hash the bytes that were
    # actually parsed. The next request must observe the new content.
    monkeypatch.setattr(qc, '_stat_stamp', lambda _: (1,))
    monkeypatch.setattr(qc, '_read_catalog_uncached', change_after_read)
    assert qc.read_catalog(tmp_path)[0]['name'] == 'H cell'
    assert qc.read_catalog(tmp_path)[0]['name'] == 'B cell'


@pytest.mark.parametrize("operation", ["replace", "remove"])
@pytest.mark.parametrize("name", ["capabilities", "techniques"])
def test_evidence_changed_before_snapshot_never_caches_an_old_pass(tmp_path, monkeypatch, operation, name):
    _, proof = package(tmp_path)
    reader = qc.read_catalog
    if name == "techniques":
        row = json.loads((tmp_path / "assets/capabilities.json").read_text())["capabilities"][0]
        (tmp_path / "assets/techniques.json").write_text(json.dumps({"techniques": [row]}))
        reader = qc.read_techniques
    original = qc._record_paths
    def resource_paths(records, root):
        if operation == "remove":
            proof.unlink()
        else:
            updated = tmp_path / "updated.json"
            updated.write_text(proof.read_text().replace('"pass"', '"pending"', 1))
            updated.replace(proof)
        return original(records, root)
    with monkeypatch.context() as m:
        m.setattr(qc, "_record_paths", resource_paths)
        with pytest.raises(ValueError, match="evidence changed"):
            reader(tmp_path)
    with pytest.raises(ValueError, match="evidence"):
        reader(tmp_path)

@pytest.mark.parametrize("change", ["different_clocks", "wrong_file", "changed_handle"])
def test_evidence_handle_and_path_clocks(tmp_path, monkeypatch, change):
    from types import SimpleNamespace

    _, proof = package(tmp_path)
    info = proof.stat()
    original = qc.os.fstat
    calls = 0

    def fstat(fd):
        nonlocal calls
        actual = original(fd)
        if not qc.os.path.samestat(actual, info):
            return actual
        calls += 1
        return SimpleNamespace(st_dev=info.st_dev, st_ino=info.st_ino + (change == "wrong_file"),
                               st_size=info.st_size, st_mtime_ns=info.st_mtime_ns,
                               st_ctime_ns=info.st_ctime_ns + 100 + (calls if change == "changed_handle" else 0))

    monkeypatch.setattr(qc.os, "fstat", fstat)
    if change == "different_clocks":
        assert qc.read_catalog(tmp_path)[0]["id"] == "C001"
        assert calls == 2
    else:
        with pytest.raises(ValueError, match="changed during validation"):
            qc.read_catalog(tmp_path)
