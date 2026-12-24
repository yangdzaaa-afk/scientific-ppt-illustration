# SPDX-License-Identifier: MIT
"""Apply one semantic palette to an explicitly bound set of native PPTX files.

Add a documents mapping to a semantic_palette request. Each output filename
maps to {source, palette_bindings, optional expected_sha256}. Bindings follow
figure_styles.plan and require a positive expected count after exclusions.
A saved palette can replace the request fields via semantic_palette: path.
"""
import json
import ntpath
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

from edit_native import patch_pptx, read_inventory
from figure_styles import _matches, plan
from scene_baseline import _rename_exclusive
from scene_diff import _file_hash, _unique_pairs
from semantic_palette import load_palette, plan_semantic_palette


def _read_json(path, pins):
    data = path.read_bytes()
    pins[path] = sha256(data).hexdigest()
    value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_pairs)
    if not isinstance(value, dict):
        raise TypeError("Expected a JSON object")
    return value


def _check_exclusions(source, bindings, digest):
    if not any("except" in binding for binding in bindings):
        return
    inventory = read_inventory(source)
    if inventory["source_sha256"] != digest:
        raise ValueError("Source changed during palette planning")
    for binding in bindings:
        if "except" not in binding:
            continue
        exclusions = [
            row for page in inventory["slides"]
            if "slides" not in binding or page["slide"] in binding["slides"]
            for row in page["shapes"] if _matches(row, binding["except"])
        ]
        if not exclusions or not all(_matches(row, binding["select"]) for row in exclusions):
            raise ValueError("Exclusions must match within the selected objects")
        named = binding["except"].get("names")
        if named and set(named) != {row["name"] for row in exclusions}:
            raise ValueError("Not all named exclusions were found")
        selected = binding["select"].get("names")
        if selected:
            found = {
                row["name"] for page in inventory["slides"]
                if "slides" not in binding or page["slide"] in binding["slides"]
                for row in page["shapes"] if _matches(row, binding["select"])
            }
            if set(selected) != found:
                raise ValueError("Not all named targets were found")


def _targets(report):
    blocked = [row for row in report["review"] if row["reason"] != "small_print"]
    if blocked:
        raise ValueError(f"Uneditable palette targets: {blocked}")
    targets = {}
    offset = 0
    # figure_styles returns one record per match in binding order.
    for binding in report["semantic_palette"]["bindings"]:
        count = binding["expected"]
        rows = report["objects"][offset:offset + count]
        offset += count
        if len(rows) != count:
            raise ValueError("Unexpected binding count")
        names = binding["select"].get("names")
        if names and not binding.get("except") and {r["name"] for r in rows} != set(names):
            raise ValueError("Not all named targets were found")
        fields = binding.get("fields", binding.get("field", "fill_rgb"))
        fields = [fields] if isinstance(fields, str) else fields
        if len(fields) != len(set(fields)):
            raise ValueError("Duplicate palette fields")
        for row in rows:
            key = (row["slide"], row["shape_id"])
            identity = (binding["entity"], row["name"])
            previous, used = targets.setdefault(key, (identity, set()))
            if previous != identity or used.intersection(fields):
                raise ValueError(f"Overlapping palette bindings for {key}")
            used.update(fields)
    return targets


def apply(config: Path, destination: Path) -> dict:
    """Publish a new directory only after all bindings and files pass readback."""
    destination = Path(destination).expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    config = Path(config).resolve(strict=True)
    pins = {}
    request = _read_json(config, pins)
    docs = request.pop("documents", None)
    if not isinstance(docs, dict) or not docs:
        raise ValueError("Supply a nonempty documents mapping")
    if "semantic_palette" in request:
        if set(request) != {"semantic_palette"}:
            raise ValueError("Use either a saved palette or a palette request")
        saved = request["semantic_palette"]
        if isinstance(saved, str):
            saved = _read_json((config.parent / saved).resolve(strict=True), pins)
        if not isinstance(saved, dict):
            raise ValueError("Supply a saved palette object or path")
        palette = load_palette(saved)
    else:
        palette = load_palette(plan_semantic_palette(request))

    jobs = {}
    names = set()
    for name, doc in docs.items():
        leaf = PureWindowsPath(name)
        reserved = ntpath.isreserved(name) if hasattr(ntpath, "isreserved") else leaf.is_reserved()
        if (leaf.name != name or leaf.suffix.lower() != ".pptx" or ":" in name
                or reserved or name.casefold() in names):
            raise ValueError("Choose distinct PPTX filenames without paths")
        names.add(name.casefold())
        if (not isinstance(doc, dict) or not isinstance(doc.get("source"), str)
                or doc.keys() - {"source", "palette_bindings", "expected_sha256"}):
            raise ValueError("Supply source, palette_bindings and optional expected_sha256")
        source = (config.parent / doc["source"]).resolve(strict=True)
        if source.suffix.lower() != ".pptx" or not source.is_file() or source in pins:
            raise ValueError("Choose distinct PPTX sources")
        bindings = doc.get("palette_bindings")
        if not isinstance(bindings, list) or not bindings or any(
            not isinstance(item, dict) or type(item.get("expected")) is not int
            or item["expected"] < 1 for item in bindings
        ):
            raise ValueError("Supply palette_bindings with positive expected counts")
        digest = pins[source] = _file_hash(source)
        if doc.get("expected_sha256", digest) != digest:
            raise ValueError(f"Source SHA256 conflict: {source}")
        jobs[name] = (source, {"semantic_palette": palette, "palette_bindings": bindings})

    report = {"documents": {}, "review": list(palette.get("warnings", [])),
              "config_sha256": pins[config], "visual_validation": "not_run"}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        output = stage / "palette.json"
        output.write_text(json.dumps(palette, ensure_ascii=False, allow_nan=False, indent=2)
                          + "\n", encoding="utf-8")
        report["palette_sha256"] = _file_hash(output)
        for name, (source, spec) in jobs.items():
            proposal = plan(source, spec)
            digest = pins[source]
            if proposal["source_sha256"] != digest:
                raise ValueError(f"Source changed: {source}")
            targets = _targets(proposal)
            _check_exclusions(source, spec["palette_bindings"], digest)
            target = stage / name
            changes = proposal["operations"]
            if changes:
                patch_pptx(source, target, changes, expected_sha256=digest)
            else:
                target.write_bytes(source.read_bytes())
            check = plan(target, spec)
            if (check["operations"] or _targets(check) != targets
                    or (not changes and check["source_sha256"] != digest)):
                raise ValueError(f"Palette readback failed: {name}")
            report["documents"][name] = {
                "source": str(source), "source_sha256": digest, "sha256": check["source_sha256"],
                "matched": len(targets), "changed": len(changes),
                "status": "updated" if changes else "unchanged",
                "objects": proposal["objects"],
            }
            report["review"].extend(dict(row, document=name) for row in check["review"])
        for name, item in report["documents"].items():
            if _file_hash(stage / name) != item["sha256"]:
                raise ValueError(f"Candidate changed: {name}")
        if _file_hash(output) != report["palette_sha256"]:
            raise ValueError("Candidate palette changed")
        for path, expected in pins.items():
            if _file_hash(path) != expected:
                raise ValueError(f"Source changed: {path}")
        _rename_exclusive(stage, destination)
    return report
