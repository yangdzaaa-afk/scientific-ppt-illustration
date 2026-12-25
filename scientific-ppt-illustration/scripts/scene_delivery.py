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


def compile_scene_ir(scene, destination, *, title=None):
    """Compile a Scene IR dict to one editable PPTX via the extended registry.

    Returns ``(path, report)``.  ``destination`` may be a ``.pptx`` file or a
    new directory (which also receives record/record-sidecar JSON files).
    """
    from scene_compiler import SceneCompiler
    from scene_registry import default_sans_faces, extended_registry

    single = destination.suffix.lower() == ".pptx"
    exact_family = (scene.get("metadata") or {}).get("registry_sans_family")
    faces = default_sans_faces(exact_family) or {}
    registry = extended_registry(fonts=faces or None)
    compiled = SceneCompiler(registry=registry).compile(scene)
    report = {
        "mode": "scene_ir",
        "objects": {key: shape.name for key, shape in compiled.objects.items()},
        "object_count": len(compiled.objects),
        "source_sha256": compiled.source_sha256,
        "generator_kinds": sorted(registry.kinds),
        "registry_fonts": {alias: {"family": f.family, "requested": f.requested_family,
                              "fallback": f.fallback} for alias, f in faces.items()},
    }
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
