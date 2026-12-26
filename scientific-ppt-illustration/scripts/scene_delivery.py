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


def compile_scene_ir(scene, destination, *, title=None, portable_spheres=False, report_emitted_types=False, verify_molecular_file=False):
    """Compile a Scene IR dict to one editable PPTX via the extended registry.

    Returns ``(path, report)``.  ``destination`` may be a ``.pptx`` file or a
    new directory (which also receives record/record-sidecar JSON files).
    """
    from scene_compiler import SceneCompiler
    from scene_registry import scene_font_faces, font_registry_receipt, extended_registry

    single = destination.suffix.lower() == ".pptx"
    faces = scene_font_faces(scene) or {}
    registry = extended_registry(fonts=faces)
    if type(portable_spheres) is not bool:raise ValueError("portable_spheres must be boolean")
    capture=None
    if portable_spheres:
        from sphere_portable_issue import Capture
        capture=Capture();registry=capture.wrap(registry)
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
            for src, dst in [(stage / name, dst) for name, dst, _ in files] + [(candidate, target)]:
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
