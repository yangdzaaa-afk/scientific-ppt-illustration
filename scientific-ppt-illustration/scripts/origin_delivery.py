# SPDX-License-Identifier: MIT
"""Deterministic validation for a built Origin/PPTX delivery folder.

This is a post-build gate. It reads the build index and embedded package only,
so routine verification does not require another model pass or an Office GUI.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from delivery_check import audit
from origin_package import digest, scan


def _source_root(folder, value):
    path = Path(value)
    return path if path.is_absolute() else (folder / path).resolve()


def validate(folder):
    folder = Path(folder).resolve()
    report = {
        "folder": str(folder),
        "ok": False,
        "errors": [],
        "warnings": [],
        "checks": {},
    }
    index = folder / "index.json"
    deck = folder / "figures.pptx"
    if not index.is_file():
        report["errors"].append("missing index.json")
        return report
    if not deck.is_file():
        report["errors"].append("missing figures.pptx")
        return report
    try:
        manifest = json.loads(index.read_text(encoding="utf-8"))
        rows = scan(deck)
        report["checks"]["pptx_audit"] = audit(deck)
        if report["checks"]["pptx_audit"]["review"]:
            report["errors"].append(
                "PPTX delivery audit: "
                + "; ".join(report["checks"]["pptx_audit"]["review"])
            )
    except Exception as error:
        report["errors"].append(f"cannot inspect delivery: {error}")
        return report

    expected = {}
    for number, sheet in enumerate(manifest.get("figures", []), 1):
        for item in sheet.get("panels", []):
            if "native" in item or "image" in item:
                continue
            key = f"{number}/{item.get('id', '')}"
            expected[key] = item
    report["checks"]["expected_panels"] = len(expected)
    report["checks"]["embedded_panels"] = len(rows)
    if set(rows) != set(expected):
        report["errors"].append(
            "panel mapping mismatch, missing="
            + repr(sorted(set(expected) - set(rows)))
            + ", extra="
            + repr(sorted(set(rows) - set(expected)))
        )

    for key, item in expected.items():
        row = rows.get(key)
        if row is None:
            continue
        if "embedded_panel" in item:
            expected_hash = item.get("check", {}).get("contents_sha256") or item.get(
                "pin"
            )
            if expected_hash and row["contents_sha256"] != expected_hash:
                report["errors"].append(f"{key}: embedded source fingerprint mismatch")
        else:
            fingerprint = item.get("copy_fingerprint", {})
            expected_hash = fingerprint.get("contents_sha256")
            if not expected_hash:
                report["errors"].append(f"{key}: missing source graph fingerprint")
            elif row["contents_sha256"] != expected_hash:
                report["errors"].append(f"{key}: source-to-pasted OLE mismatch")
        box = item.get("page_box_mm")
        if box and len(box) == 4:
            sw, sh = row["box_mm"][2:]
            if sw <= 0 or sh <= 0 or abs(sw / sh / (box[2] / box[3]) - 1) > 0.003:
                report["errors"].append(f"{key}: pasted object aspect ratio mismatch")

    shared_ole = [name for name, count in Counter(r["ole"] for r in rows.values()).items() if count > 1]
    shared_emf = [name for name, count in Counter(r["emf"] for r in rows.values()).items() if count > 1]
    report["checks"]["shared_ole_parts"] = shared_ole
    report["checks"]["shared_emf_parts"] = shared_emf
    if shared_ole:
        report["errors"].append("shared embedded OLE parts: " + repr(shared_ole))
    if shared_emf:
        report["errors"].append("shared EMF previews: " + repr(shared_emf))

    source_base = manifest.get("source_base")
    source_checks = 0
    if source_base:
        root = _source_root(folder, source_base)
        for item in expected.values():
            name, expected_hash = item.get("source"), item.get("source_sha256")
            if not name or not expected_hash:
                continue
            source = (root / name).resolve()
            if not source.is_file():
                report["warnings"].append(f"source unavailable for provenance check: {source}")
                continue
            source_checks += 1
            if digest(source.read_bytes()) != expected_hash:
                report["errors"].append(f"source changed after build: {source}")
    report["checks"]["source_provenance_checks"] = source_checks

    temporary = []
    for path in folder.rglob("*"):
        if path.is_file() and (
            path.name.startswith("~$")
            or path.suffix.lower() in {".tmp", ".lock", ".partial"}
        ):
            temporary.append(str(path.relative_to(folder)))
    report["checks"]["temporary_files"] = temporary
    if temporary:
        report["errors"].append("temporary files remain: " + repr(temporary))

    report["ok"] = not report["errors"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="built Origin/PPTX delivery folder")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = validate(args.folder)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    raise SystemExit(0 if result["ok"] else 1)
