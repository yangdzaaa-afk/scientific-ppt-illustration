# SPDX-License-Identifier: MIT
"""Shared native Scene IR compilation and staged artifact delivery.

Both reference reconstruction and the unified router use this function. Keep
it independent of the dispatcher: compiling a scene is not a reason to load
the router, its host adapters, or the capability catalog.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory


def review_saved_connections(path, basis):
    """Read actual native attachment IDs and arrowheads, not intended flow."""
    from zipfile import ZipFile
    from lxml import etree
    from edit_native import N, _shapes
    from reference_relations import RELATIONS, check_basis

    if not isinstance(basis, dict) or not basis:
        raise ValueError("Expected a nonempty relation_basis mapping")
    with ZipFile(path) as package:
        page = etree.fromstring(package.read("ppt/slides/slide1.xml"))
    ids, links, nodes = {}, {}, {}
    for row, obj in _shapes(page):
        meta = row.get("metadata") or {}
        key = meta.get("scene_id")
        if not key:
            continue
        idx = str(row["shape_id"])
        if idx in ids or key in nodes or key in links:
            raise ValueError("Ambiguous saved relation identity")
        ids[idx] = key
        if meta.get("scene_type") == "connector":
            links[key] = (meta.get("metadata", {}), obj)
        else:
            nodes[key] = meta
    drawn, warnings = [], []
    tips = {"triangle", "arrow", "stealth"}
    for key in basis:
        if key not in links:
            raise ValueError(f"{key}: no matching native connector")
        meta, obj = links[key]
        kind = meta.get("scientific_relation")
        if not isinstance(kind, str) or kind not in RELATIONS:
            raise ValueError(f"{key}: supply a supported scientific_relation for this connector")
        endpoints = []
        for tag in ("stCxn", "endCxn"):
            anchor = obj.find("p:nvCxnSpPr/p:cNvCxnSpPr/a:" + tag, N)
            endpoint = ids.get(anchor.get("id")) if anchor is not None else None
            if endpoint not in nodes:
                raise ValueError(f"{key}: missing or unknown saved endpoint")
            endpoints.append(endpoint)
        a, b = endpoints
        heads = []
        for tag in ("headEnd", "tailEnd"):
            elem = obj.find("p:spPr/a:ln/a:" + tag, N)
            heads.append(elem is not None and elem.get("type") in tips)
        if heads == [True, False]:
            a, b = b, a
        if (kind == "association" and any(heads)) or (kind != "association" and sum(heads) != 1):
            warnings.append(dict(id=key, risk="check_direction_markers", endpoints=endpoints,
                                 check="核实箭头是否把关联画成方向、遗漏方向或额外暗示可逆。"))
        drawn.append(dict(id=key, type=kind, source=a, target=b,
                          **{k: meta[k] for k in ("condition", "species", "step") if k in meta}))
    # If there is no unique arrow direction do not mistake shape order for flow.
    ambiguous = {w["id"] for w in warnings}
    issues = [r for r in check_basis(drawn, nodes, basis) if r["id"] not in ambiguous
              or r["risk"] == "different_evidence_scope" or "type" in r["fields"]]
    issues.extend(warnings)
    return {"checked": len(drawn), "count": len(issues), "findings": issues[:6],
            "scope": "Saved connectors against declared evidence only; not a physical validation."}


def compile_scene_ir(scene, destination, *, title=None, portable_spheres=False, report_emitted_types=False, verify_molecular_file=False, authored_svg_source=None):
    """Compile a Scene IR dict to one editable PPTX via the extended registry.

    Returns ``(path, report)``.  ``destination`` may be a ``.pptx`` file or a
    new directory (which also receives record/record-sidecar JSON files).
    """
    from scene_compiler import SceneCompiler
    from scene_registry import scene_font_faces, font_registry_receipt, extended_registry

    single = destination.suffix.lower() == ".pptx"
    if authored_svg_source is not None:
        from hashlib import sha256
        meta=scene.get('metadata',{})
        if (type(authored_svg_source) is not bytes or len(authored_svg_source)>1_000_000 or not meta.get('svg_opacity')
                or sha256(authored_svg_source).hexdigest()!=meta.get('source_sha256')):
            raise ValueError('Authored SVG bytes do not match the source-bound opacity scene')
    faces = scene_font_faces(scene) or {}
    registry = extended_registry(fonts=faces)
    if type(portable_spheres) is not bool:raise ValueError("portable_spheres must be boolean")
    capture=None
    if portable_spheres:
        from sphere_portable_issue import Capture
        capture=Capture();registry=capture.wrap(registry)
    path_basis = scene.get("metadata", {}).get("path_basis")
    if path_basis is not None:
        from figure_reasoning import review_paths, review_saved_paths
        planned_paths = review_paths(scene, path_basis)
    compiled = SceneCompiler(registry=registry).compile(scene)
    portable=capture.seal(compiled) if capture is not None else None
    report = {
        "mode": "scene_ir",
        "objects": {key: shape.name for key, shape in compiled.objects.items()},
        "object_count": len(compiled.objects),
        "source_sha256": compiled.source_sha256,
        "generator_kinds": sorted(registry.kinds),
        "registry_fonts": font_registry_receipt(faces),
    }
    # Count semantic types on objects actually returned by the compiler's emit stage,
    # not all kinds installed in the registry. Connectors may be additional objects.
    if report_emitted_types:
        from collections import Counter
        from edit_native import _metadata, _identity
        report["emitted_scene_types"]=dict(sorted(Counter(_metadata(_identity(shape._element))["scene_type"]
                                                for shape in compiled.objects.values()).items()))
    if portable:report["portable_sphere_issuance"]=portable
    if compiled.sidecar_records:
        report["sidecar_required"] = True
        report["sidecar_object_count"] = len(compiled.sidecar_records)
    # Stage every member privately. Use exclusive links, with the presentation
    # last as the completion marker, and remove only links made by this call.
    # Two separate files cannot be made visible in one filesystem operation.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as folder:
        stage = Path(folder)
        target = destination if single else destination / "scenes.pptx"
        files = []
        if not single:
            files.append(("scene.record.json", destination / "scene.record.json", compiled.record()))
        if compiled.sidecar_records:
            side = destination.with_suffix(".sidecar.json") if single else destination / "scene.sidecar.json"
            files.append(("sidecar.json", side, {"schema": "spi-scene-sidecar-1",
                          "source_sha256": compiled.source_sha256, "records": compiled.sidecar_payload()}))
        for name, _, value in files:
            (stage / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        candidate = stage / "deck.pptx"
        compiled.canvas.save(candidate)
        if "relation_basis" in scene.get("metadata", {}):
            report["scene_review"] = review_saved_connections(candidate, scene["metadata"]["relation_basis"])
            report["review_required"] = True
        if "view_basis" in scene.get("metadata", {}):
            from view_review import review_saved_view
            report["view_review"] = review_saved_view(candidate, scene["metadata"]["view_basis"])
            report["review_required"] = True
        if path_basis is not None:
            saved_paths = review_saved_paths(candidate, path_basis)
            report["path_review"] = {"before": planned_paths, "saved": saved_paths}
            report["review_required"] = True
        if report.get("review_required"):
            report["render_review"] = {"guide": "references/render-readback.md", "entry": "--readback prepare",
                                       "carry": [k for k in ("relation_basis", "view_basis", "path_basis")
                                                 if k in scene.get("metadata", {})]}
        source_links=[]
        if authored_svg_source is not None:
            from svg_group_opacity import verify_saved
            report['svg_source_retention']={**verify_saved(candidate,scene),'sha256':meta['source_sha256'],
                'storage':'original_input_not_embedded' if single else 'authored-source.svg'}
            if not single:
                archived=stage/'authored-source.svg'
                archived.write_bytes(authored_svg_source)
                if sha256(archived.read_bytes()).hexdigest()!=meta['source_sha256']:raise ValueError('Staged SVG source copy differs')
                source_links.append((archived,destination/'authored-source.svg'))
        if verify_molecular_file:
            from molecular_file_request import saved_counts
            report["finite_molecule_saved"]=saved_counts(candidate,scene)
        if portable:
            from sphere_portable_issue import verify_saved
            verify_saved(candidate)  # serialized Open XML, before atomic publication
        if not single:
            destination.mkdir(exist_ok=False)
        made = []
        try:
            for src, dst in [(stage / name, dst) for name, dst, _ in files] + source_links + [(candidate, target)]:
                os.link(src, dst)
                made.append((src, dst))
        except BaseException:
            for src, dst in reversed(made):
                if dst.exists() and src.samefile(dst):
                    dst.unlink()
            if not single and not any(destination.iterdir()):
                destination.rmdir()
            raise
    if title:
        report["title"] = title
    return target, report
