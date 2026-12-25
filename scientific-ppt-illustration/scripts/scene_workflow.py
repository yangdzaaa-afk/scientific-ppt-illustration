# SPDX-License-Identifier: MIT
"""Unified entry for the guarded scene series (diff -> update -> baseline/resolution).

The standalone commands (``scene_diff.py``, ``scene_update.py``,
``scene_baseline.py``, ``scene_versions.py``, ``scene_resolution.py``) each
expose one bounded step of the same workflow: compare source intent with a
manually edited PPTX, apply finite updates with hash guards, accept a saved
baseline, resolve a finite B/A/C/D conflict, and keep a version lineage.  This
module is the single entry that runs one complete round from a JSON spec:

    {
      "scene": "<base Scene IR JSON>",               # required
      "revised_scene": "<revised Scene IR JSON>",    # optional; default: scene
      "ops": [                                       # optional finite edits
        {"op": "move", "id": "inlet", "dx": 10, "dy": 0},
        {"op": "fill", "id": "inlet", "rgb": "CC3344"},
        {"op": "text", "id": "Title", "text": "New title"}
      ],
      "accept": {"actor": "reviewer", "reason": "Reviewed finite update"},  # optional
      "resolve": {"actor": "reviewer", "reason": "Keep local",              # optional
                  "choices": [{"property": "fill_rgb", "choice": "keep_local"}]}
    }

Runs only the requested steps, all in a new output directory:

* no ``accept`` / ``resolve``: compile the base scene, compare with a moved /
  re-coloured / re-texted copy (``scene_diff``), plan and apply the finite
  update (``scene_update``), and report the three-way diff;
* ``accept``: additionally inspect the output as a *saved* file
  (``scene_versions``) and accept the exact reviewed tokens into a baseline
  bundle (``scene_baseline``);
* ``resolve``: additionally run the independent four-value protocol
  (``scene_resolution.preview/resolve/apply`` -> ``scene_baseline`` accept).

No host is started.  Every output is a new path; the inputs stay untouched.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import time

MAX_SPEC = 24_000_000


class SceneWorkflowError(ValueError):
    """Invalid spec or a refused scene-series step."""


_COLOR_WORDS = {
    "红": "CC3344", "深红": "CC3344", "红色": "CC3344", "蓝": "3A7CA5", "蓝色": "3A7CA5",
    "绿": "3E8E5A", "绿色": "3E8E5A", "橙": "E38747", "橙色": "E38747",
    "紫": "7C4D8A", "紫色": "7C4D8A", "灰": "808080", "灰色": "808080",
    "浅蓝": "A8D5E8", "深蓝": "1F3A5F", "浅灰": "DDE6EC",
}


def _named_color(text):
    """Accept #RRGGBB or one of a few common Chinese colour words."""
    match = re.search(r"#?([0-9a-fA-F]{6})", text)
    if match:
        return match.group(1).upper()
    for word in sorted(_COLOR_WORDS, key=len, reverse=True):
        if word in text:
            return _COLOR_WORDS[word]
    return None


def plan_from_request(request, scene):
    """Derive scene_workflow ops/accept/resolve from one natural-language request.

    Understands the finite edit vocabulary of ``scene_update``:
      * "把 X 的填充改成 #RRGGBB / 红色 / 浅蓝"
      * "把 X 右移 12 px / 左移 / 上移 / 下移 / 移动 dx,dy"
      * "把 X 的文字改为 ..."
    plus "接受基线/保存基线" -> accept and "冲突...保留本地/用源值" -> resolve.
    Returns a workflow spec dict, or raises ValueError when nothing is stated.
    """
    text = re.sub(r"\s+", " ", str(request or ""))
    ids = [row.get("id") for row in scene.get("objects", []) if isinstance(row, dict)]
    known = {identity for identity in ids if isinstance(identity, str)}
    ops = []
    # "把 X 的填充改成红色" / "X 填充改为 #CC3344"
    for match in re.finditer(r"([A-Za-z0-9_.\-]+)\s*(?:的)?\s*(?:填充|填色|颜色)\s*(?:改成|改为|改|换为|设为|变成)\s*([^，,。；;]+)", text):
        identity, value = match.group(1), match.group(2)
        color = _named_color(value)
        if identity in known and color:
            ops.append({"op": "fill", "id": identity, "rgb": color})
    # "把 X 改成深红" (a bare colour after 改成 means a fill change)
    for match in re.finditer(r"([A-Za-z0-9_.\-]+)\s*(?:改成|改为|改為|设为|变成)\s*([^，,。；;]+)", text):
        identity, value = match.group(1), match.group(2)
        color = _named_color(value)
        if identity in known and color and not re.search(r"文字", text[max(0, match.start() - 6):match.start()]):
            if not any(op.get("id") == identity and op.get("op") == "fill" for op in ops):
                ops.append({"op": "fill", "id": identity, "rgb": color})
    # "把 X 右移 12 px、上移 8 px" / "X 向左 8 像素": one identity may carry
    # several direction clauses in the same comma-separated phrase.
    moves = {}
    for match in re.finditer(
            r"([A-Za-z0-9_.\-]+)?\s*(?:向)?\s*(右|左|上|下)\s*移[动]?\s*(\d+(?:\.\d+)?)\s*(?:px|像素)?", text):
        identity, direction, amount = match.group(1), match.group(2), float(match.group(3))
        if identity is None:
            # A direction clause continuing the previous identity.
            if not moves:
                continue
            identity = next(reversed(moves))
        if identity not in known:
            continue
        dx = amount if direction == "右" else -amount if direction == "左" else 0
        dy = amount if direction == "下" else -amount if direction == "上" else 0
        current = moves.setdefault(identity, {"op": "move", "id": identity, "dx": 0.0, "dy": 0.0})
        current["dx"] += dx; current["dy"] += dy
    ops.extend(moves.values())
    # "把 X 的文字改为新标题"
    for match in re.finditer(r"([A-Za-z0-9_.\-]+)\s*(?:的)?\s*文字\s*(?:改成|改为|改|设为|变成)\s*([^，,。；;]+)", text):
        identity, value = match.group(1), match.group(2).strip()
        if identity in known and value:
            ops.append({"op": "text", "id": identity, "text": value})
    spec = {"scene": None, "ops": ops}
    if re.search(r"接受基线|保存基线|接受为基线|accept\s*baseline|生成接受基线|接受该基线", text, re.I):
        spec["accept"] = {"actor": "natural-language-user",
                          "reason": "Natural-language request accepted the reviewed finite update"}
    conflict = re.search(r"冲突(?:时)?(?:就)?(?:用源值|取源值|采用源值|用修订值|保留本地|保留手改|用本地)", text)
    if conflict:
        choice = "keep_local" if "保留" in conflict.group(0) or "手改" in conflict.group(0) or "本地" in conflict.group(0) else "take_source"
        spec["resolve"] = {"actor": "natural-language-user",
                           "reason": "Natural-language conflict decision",
                           "choices": [{"property": "*", "choice": choice}]}
    if not ops and "accept" not in spec and "resolve" not in spec:
        raise ValueError("request states no finite scene edit (fill/move/text), acceptance or conflict decision")
    return spec


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SceneWorkflowError(f"{label} must be a number")
    return value


def _string(value, label):
    if not isinstance(value, str) or not value.strip():
        raise SceneWorkflowError(f"{label} must be nonempty text")
    return value


def _rgb(value, label):
    if not isinstance(value, str) or len(value.lstrip("#")) != 6:
        raise SceneWorkflowError(f"{label} must be six-digit RGB")
    text = value.lstrip("#").upper()
    try:
        int(text, 16)
    except ValueError as error:
        raise SceneWorkflowError(f"{label} must be six-digit RGB") from error
    return text


def _load_json(path, limit=MAX_SPEC):
    path = Path(path)
    if path.stat().st_size > limit:
        raise SceneWorkflowError(f"JSON input exceeds {limit} bytes: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _objects(scene):
    return {row["id"]: row for row in scene["objects"]}


def _find(scene, identity):
    """Locate a root object or a child inside the first matching group."""
    objects = _objects(scene)
    if identity in objects:
        return objects[identity]
    for row in scene["objects"]:
        for child in row.get("children", ()):
            if child.get("id") == identity:
                return child
    raise SceneWorkflowError(f"unknown scene object: {identity}")


def _apply_ops(scene, ops):
    if not isinstance(ops, list):
        raise SceneWorkflowError("ops must be a list")
    result = deepcopy(scene)
    for index, op in enumerate(ops):
        if not isinstance(op, dict) or not isinstance(op.get("op"), str):
            raise SceneWorkflowError(f"ops[{index}] requires an op")
        kind, identity = op["op"], _string(op.get("id"), f"ops[{index}].id")
        target = _find(result, identity)
        if kind == "move":
            dx, dy = _number(op.get("dx", 0), "dx"), _number(op.get("dy", 0), "dy")
            geometry = target.setdefault("geometry", {})
            for key, delta in (("x", dx), ("y", dy)):
                if key not in geometry:
                    raise SceneWorkflowError(f"{identity} has no numeric {key} to move")
                geometry[key] = _number(geometry[key], f"{identity}.{key}") + delta
        elif kind == "fill":
            style = target.setdefault("style", {})
            style["fill"] = _rgb(op.get("rgb"), f"{identity}.rgb")
        elif kind == "text":
            geometry = target.setdefault("geometry", {})
            geometry["text"] = _string(op.get("text"), f"{identity}.text")
        else:
            raise SceneWorkflowError(f"unsupported op: {kind}")
    return result


def _simulate_manual(pptx, destination, scene, avoid=(), prefer=(), prop="position"):
    """A file-level PowerPoint edit: move one root 2D object by 20 px.

    The edited file is an input for the diff/update/accept steps; it is not a
    PowerPoint-saved file.  Root coordinates are stored in EMU by Canvas.
    ``avoid`` lists objects the source revision already changes; moving a
    different object keeps this file's manual edit a different property so a
    normal finite update stays applicable (a same-property edit is the
    explicit-conflict case handled by the resolution protocol).
    """
    from edit_native import N, _load
    from lxml import etree as E
    from zipfile import ZipFile
    from scene_compiler import SceneCompiler

    compiled = SceneCompiler().compile(scene)
    # A group scene is not a finite-update target; pick a root 2D shape.
    names = []
    for shape in compiled.canvas.slide.shapes:
        payload = shape._element.find(".//{urn:scientific-ppt-illustration:semantic}metadata")
        if payload is None or not payload.text:
            continue
        record = json.loads(payload.text)
        if record.get("scene_id") and record.get("scene_type") in ("rect", "ellipse", "text"):
            names.append((record["scene_id"], shape.name))
    if not names:
        raise SceneWorkflowError("no identified root 2D scene object to move")
    chosen = [pair for pair in names if pair[0] in prefer]
    if not chosen:
        chosen = [pair for pair in names if pair[0] not in avoid]
    identity, name = (chosen or names)[0]
    _, infos, members, comment, slides = _load(pptx)
    root = slides[0][2]
    node = None
    for element in root.iter():
        identity_node = element.find("p:nvSpPr/p:cNvPr", N)
        if identity_node is not None and identity_node.get("name") == name:
            node = element
            break
    if node is None:
        raise SceneWorkflowError(f"shape not found in deck: {name}")
    if prop == "fill_rgb":
        fill = node.find("p:spPr/a:solidFill/a:srgbClr", N)
        if fill is None:
            raise SceneWorkflowError(f"shape has no explicit RGB fill: {name}")
        fill.set("val", "8899AA")
    elif prop == "text":
        run = node.find(".//a:r/a:t", N)
        if run is None:
            raise SceneWorkflowError(f"shape has no single-run text: {name}")
        run.text = (run.text or "") + " *"
    else:
        offset = node.find("p:spPr/a:xfrm/a:off", N)
        if offset is None:
            raise SceneWorkflowError(f"shape has no direct offset: {name}")
        offset.set("x", str(int(offset.get("x")) + 20 * 10160))
    members[slides[0][1]] = E.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    with destination.open("xb") as handle, ZipFile(handle, "w") as archive:
        archive.comment = comment
        for info in infos:
            archive.writestr(info, members[info.filename])
    return identity


def _save_scene(scene, path):
    path.write_text(json.dumps(scene, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def run(spec_path, destination, *, spec_override=None):
    """Run the requested scene-series round; returns ``(result.json, report)``."""
    if spec_override is not None:
        spec = dict(spec_override)
        base_dir = Path(spec_path).parent if spec_path is not None else Path.cwd()
    else:
        spec = _load_json(spec_path)
        base_dir = Path(spec_path).parent
    if not isinstance(spec, dict) or "scene" not in spec:
        raise SceneWorkflowError("spec requires a scene path")
    destination = Path(destination).expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    destination.mkdir(parents=True, exist_ok=False)
    base_path = (base_dir / spec["scene"]).resolve()
    if not base_path.is_file():
        raise SceneWorkflowError(f"scene file not found: {base_path}")
    base_scene = _load_json(base_path)
    revised_path = (base_dir / spec.get("revised_scene")).resolve() if spec.get("revised_scene") else None
    revised = _load_json(revised_path) if revised_path is not None else deepcopy(base_scene)
    ops = spec.get("ops") or []
    if ops:
        revised = _apply_ops(revised, ops)

    from audit_pptx import audit
    from scene_baseline import accept_bundle, inspect_acceptance, plan_from_bundle, seed_bundle
    from scene_compiler import SceneCompiler
    from scene_diff import analyze_regeneration, compare_pptx, diff_scenes, write_report
    from scene_resolution import apply_resolution, preview_resolution, resolve_report
    from scene_update import apply_update, create_update_plan

    folder = destination
    (folder / "input").mkdir()
    base_json = _save_scene(base_scene, folder / "input" / "base.scene-ir.json")
    revised_json = _save_scene(revised, folder / "input" / "revised.scene-ir.json")
    (folder / "work").mkdir()

    started = time.perf_counter()
    compiled = SceneCompiler(registry=_registry()).compile(base_scene)
    baseline = folder / "work" / "baseline.pptx"
    compiled.canvas.save(baseline, overwrite=True)
    save_check = audit(baseline, require_native=True)
    if save_check["errors"]:
        raise SceneWorkflowError("compiled scene failed the native audit: " + json.dumps(save_check["errors"])[:400])

    latest = folder / "work" / "latest-edited.pptx"
    mode = "conflict" if spec.get("resolve") else "guarded"
    if mode == "conflict":
        # The manual edit changes the same property the source revision
        # changes: this is the explicit B/A/C/D conflict the resolution
        # protocol decides.  Use the property named by the first op.
        first = next((row for row in ops if isinstance(row, dict)), {})
        prop = {"fill": "fill_rgb", "text": "text", "move": "position"}.get(first.get("op"), "position")
        moved_identity = _simulate_manual(baseline, latest, base_scene,
                                          prefer=(first.get("id"),), prop=prop)
    else:
        avoid = tuple(row.get("id") for row in ops if isinstance(row, dict))
        moved_identity = _simulate_manual(baseline, latest, base_scene, avoid=avoid)

    diff = diff_scenes(base_scene, revised)
    manual = compare_pptx(baseline, latest)
    workflow = {
        "moved_identity": moved_identity,
        "diff": {"changed": diff.get("changed", []), "affected_ids": diff.get("affected_ids", [])},
        "manual": {"objects": [row.get("scene_id") for row in manual.get("objects", [])],
                   "changed": [row.get("scene_id") for row in manual.get("objects", [])
                               if row.get("status") == "changed"]},
    }
    report = {
        "schema": "spi-scene-workflow-1",
        "mode": f"scene_workflow_{mode}",
        "scene_sha256": compiled.source_sha256,
        "steps": ["compile", "simulate_manual", "diff", "manual"],
    }

    if mode == "guarded":
        plan_files = [(base_json, _hash(base_json)), (revised_json, _hash(revised_json))]
        plan = create_update_plan(base_scene, revised, baseline, latest, scene_files=plan_files)
        write_report(folder / "update.plan.json", plan.record())
        workflow["plan"] = {"status": plan.payload["status"], "refusals": plan.payload.get("refusals", [])}
        report["steps"].append("plan")
        updated = folder / "updated.pptx"
        try:
            apply_update(plan, updated)
            journal = updated.with_suffix(".journal.json")
            workflow["apply"] = {"output": updated.name, "journal": journal.name}
            regen = analyze_regeneration(base_scene, revised, baseline, latest)
            write_report(folder / "analyze.json", regen)
            workflow["analyze"] = {"has_conflicts": regen.get("has_conflicts"),
                                   "classes": sorted({row.get("class") or row.get("status")
                                                      for row in regen.get("rows", [])})}
            report["steps"].extend(["apply", "analyze"])
            if spec.get("accept"):
                accept_spec = spec["accept"]
                actor = _string(accept_spec.get("actor"), "accept.actor")
                reason = _string(accept_spec.get("reason"), "accept.reason")
                seeded = seed_bundle(base_scene, baseline, folder / "accepted-0", actor=actor,
                                     reason="Initial accepted baseline for the scene workflow")
                bundle = seeded.path
                report["steps"].append("seed")
                # The accepted flow requires a plan bound to this accepted bundle.
                bound_plan = plan_from_bundle(bundle, revised, latest)
                bound_plan_path = folder / "bound-update.plan.json"
                write_report(bound_plan_path, bound_plan.record())
                bound_updated = folder / "bound-updated.pptx"
                apply_update(bound_plan, bound_updated)
                bound_journal = bound_updated.with_suffix(".journal.json")
                updated, journal = bound_updated, bound_journal
                inspected = inspect_acceptance(bundle, updated, plan=bound_plan_path,
                                               journal=journal)
                write_report(folder / "acceptance.preview.json", inspected)
                save_report = inspected.get("save_report") or {}
                tokens = [item["token"] for item in save_report.get("review_items", [])]
                accept_selection = {"report_sha256": save_report.get("report_sha256"),
                                    "selected_tokens": tokens, "writeback": []}
                (folder / "acceptance.selection.json").write_text(
                    json.dumps(accept_selection, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                accepted = accept_bundle(bundle, updated, folder / "accepted-1",
                                         selected_tokens=tokens,
                                         report_sha256=accept_selection["report_sha256"], writeback=[],
                                         plan=bound_plan_path, journal=journal,
                                         actor=actor, reason=reason)
                report["steps"].extend(["inspect", "accept"])
                workflow["accept"] = {"bundle": "accepted-0", "accepted": "accepted-1",
                                      "revision": accepted.manifest["revision"], "tokens": len(tokens)}
                report["accepted_bundle"] = "accepted-1"
            report["files"] = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
            report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
            report["workflow"] = workflow
            result_path = folder / "result.json"
            result_path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            return result_path, report
        except Exception as error:  # noqa: BLE001 - recorded as evidence
            workflow["apply"] = {"refused": f"{type(error).__name__}: {error}"}
            report["files"] = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
            report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
            report["workflow"] = workflow
            result_path = folder / "result.json"
            result_path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            return result_path, report

    # ---- explicit finite conflict resolution (B/A/C/D) ----
    resolve = spec["resolve"]
    actor = _string(resolve.get("actor"), "resolve.actor")
    reason = _string(resolve.get("reason"), "resolve.reason")
    seeded = seed_bundle(base_scene, baseline, folder / "accepted-0", actor=actor,
                         reason="Initial accepted baseline for the scene workflow")
    bundle = seeded.path
    report["steps"].append("seed")
    preview = preview_resolution(bundle, revised, latest)
    write_report(folder / "resolution.preview.json", preview.record())
    rows = preview.payload["items"]
    wanted = {}
    for row in resolve.get("choices", []):
        prop = _string(row.get("property"), "choice.property")
        choice_value = _string(row.get("choice"), "choice.choice")
        if prop == "*":
            # Natural-language "冲突就用源值/保留本地" applies to every conflict.
            for item in rows:
                wanted[item["property"]] = choice_value
        else:
            wanted[prop] = choice_value
    if rows:
        missing = {row["property"] for row in rows} - set(wanted)
        if missing:
            raise SceneWorkflowError("resolve.choices must select every conflict token: " + ", ".join(sorted(missing)))
    choices = []
    for row in rows:
        choice = wanted.get(row["property"], "take_source")
        if choice not in ("keep_local", "take_source"):
            raise SceneWorkflowError(f"unsupported resolution choice: {choice}")
        choices.append({"token": row["token"], "choice": choice})
    selection = {"report_sha256": preview.sha256, "actor": actor, "reason": reason, "decisions": choices}
    selection_path = folder / "resolution.selection.json"
    selection_path.write_text(json.dumps(selection, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    resolved_plan = resolve_report(preview, selection)
    write_report(folder / "resolution.plan.json", resolved_plan.record())
    resolved_pptx = folder / "resolved.pptx"
    apply_resolution(resolved_plan, resolved_pptx,
                     journal=folder / "resolved.journal.json")
    report["steps"].extend(["resolution.preview", "resolution.resolve", "resolution.apply"])
    inspected = inspect_acceptance(bundle, resolved_pptx, plan=folder / "resolution.plan.json",
                                   journal=folder / "resolved.journal.json")
    write_report(folder / "acceptance.preview.json", inspected)
    save_report = inspected.get("save_report") or {}
    tokens = [item["token"] for item in save_report.get("review_items", [])]
    accept_selection = {"report_sha256": save_report.get("report_sha256"),
                        "selected_tokens": tokens, "writeback": []}
    (folder / "acceptance.selection.json").write_text(
        json.dumps(accept_selection, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    accepted = accept_bundle(bundle, resolved_pptx, folder / "accepted-1",
                             selected_tokens=tokens,
                             report_sha256=accept_selection["report_sha256"], writeback=[],
                             plan=folder / "resolution.plan.json",
                             journal=folder / "resolved.journal.json",
                             actor=actor, reason=reason)
    report["steps"].extend(["inspect", "accept"])
    workflow["resolve"] = {"bundle": "accepted-0", "accepted": "accepted-1",
                           "revision": accepted.manifest["revision"],
                           "conflicts": len(rows), "choices": [row["property"] for row in rows],
                           "tokens": len(tokens), "journal": "resolved.journal.json"}
    report["accepted_bundle"] = "accepted-1"
    report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    report["workflow"] = workflow
    report["files"] = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    result_path = folder / "result.json"
    result_path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return result_path, report


def _hash(path):
    from scene_diff import _file_hash
    return _file_hash(path)


def _registry():
    try:
        from scene_registry import extended_registry
        return extended_registry()
    except Exception:  # noqa: BLE001 - the base compiler registry is sufficient
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    result_path, report = run(args.spec, args.out)
    print(str(result_path))
    return report


if __name__ == "__main__":
    main()
