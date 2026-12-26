# SPDX-License-Identifier: MIT
"""Deterministic validation for a built Origin/PPTX delivery folder.

This read-only gate compares a build index, its embedded package and any
available source files. It does not require another model pass or an Office GUI.
"""

import argparse
import json
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from delivery_check import audit
from origin_alternate_views import attest
from origin_package import digest, scan


_GRAPH = ("contents_sha256", "ole_sha256", "emf_sha256", "progId")
_FINAL = (*_GRAPH, "box_mm")


def _source_root(folder, value):
    path = Path(value)
    return path if path.is_absolute() else (folder / path).resolve()


def validate(folder):
    folder = Path(folder).resolve()
    report = {
        "folder": str(folder),
        "ok": False,
        "review_required": True,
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
        if rows:
            # A separate, authored MC picture may show a different graph from the
            # OLE frame. Prove its identity/appearance; this audit does not edit it.
            with ZipFile(deck) as archive:
                attest(archive, rows, rows)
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
            if key in expected:
                report["errors"].append(f"{key}: duplicate Origin panel identity in index")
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

    verified = 0
    for key, item in expected.items():
        row = rows.get(key)
        if row is None:
            continue
        # The final saved placement/preview and its editable project are one
        # panel. A source Contents hash (or a matching aspect ratio) proves
        # neither its visible EMF nor the position under its panel caption.
        # Compare to the saved index, not to a new fingerprint of the same deck.
        # Package part names and relationship IDs may legitimately be renumbered.
        prior = item.get("embedded")
        if not isinstance(prior, dict) or any(not prior.get(k) for k in _FINAL):
            report["errors"].append(
                f"{key}: missing finalized Origin panel record; cannot verify editable object, preview and placement"
            )
        else:
            changed = [k for k in _FINAL if prior[k] != row[k]]
            if changed:
                report["errors"].append(f"{key}: finalized Origin panel mismatch: {', '.join(changed)}")
            else:
                verified += 1
        if "embedded_panel" in item:
            expected_hash = item.get("check", {}).get("contents_sha256") or item.get(
                "pin"
            )
            if not expected_hash:
                report["errors"].append(f"{key}: missing embedded source fingerprint")
            elif row["contents_sha256"] != expected_hash:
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

    report["checks"]["finalized_panel_matches"] = verified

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
    donor_matches = 0
    if source_base:
        root = _source_root(folder, source_base)
        jobs = defaultdict(list)
        for key, item in expected.items():
            name, expected_hash = item.get("source"), item.get("source_sha256")
            if name and expected_hash:
                jobs[(root / name).resolve()].append((key, item, expected_hash))
        for source, jobs_for_source in jobs.items():
            if not source.is_file():
                report["warnings"].append(f"source unavailable for provenance check: {source}")
                continue
            # Hash and, for reused graphs, read the same source bytes once. Two
            # panels in one source deck intentionally have the same file hash.
            data = source.read_bytes()
            actual_hash = digest(data)
            donor = None
            for key, item, expected_hash in jobs_for_source:
                source_checks += 1
                if actual_hash != expected_hash:
                    report["errors"].append(f"{key}: source changed after build: {source}")
                    continue
                if "embedded_panel" not in item or key not in rows:
                    continue  # A raw-table build has no original embedded EMF to compare.
                if donor is None:
                    try:
                        donor = scan(BytesIO(data))
                    except Exception as exc:
                        report["errors"].append(f"cannot inspect embedded source {source.name}: {exc}")
                        donor = {}
                ref = item["embedded_panel"]
                source_row = donor.get(ref) if isinstance(ref, str) else None
                # An imported graph is reused as-is. Ignore the donor's page
                # placement, part names and relationship IDs, not the graph data.
                if source_row is None or any(source_row[k] != rows[key][k] for k in _GRAPH):
                    report["errors"].append(
                        f"{key}: source panel {ref!r} is not the delivered Origin OLE/EMF pair"
                    )
                else:
                    donor_matches += 1
    report["checks"]["source_provenance_checks"] = source_checks
    report["checks"]["embedded_source_panel_matches"] = donor_matches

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
    report["review_required"] = not report["ok"] or bool(report["warnings"])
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
