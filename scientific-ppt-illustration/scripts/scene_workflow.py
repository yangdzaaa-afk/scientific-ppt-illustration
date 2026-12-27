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
      "baseline_pptx": "<original scene PPTX>",      # optional
      "edited_pptx": "<user-edited scene PPTX>",    # optional; required for conflicts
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

* no ``accept`` / ``resolve``: compile (or load) the base deck and use its exact
  copy unless a real edited_pptx was supplied. Plan and apply only the stated
  operations, retaining unrelated user edits when the guards permit;
* ``accept``: additionally inspect the output as a *saved* file
  (``scene_versions``) and accept the exact reviewed tokens into a baseline
  bundle (``scene_baseline``);
* ``resolve``: additionally run the independent four-value protocol
  on the supplied edits. Accept the result only if ``accept`` is also explicit.

To continue after an actual manual component edit: seed the retained original
with scene_baseline.py; inspect the manually edited candidate; review and
explicitly select its exact tokens with scene_baseline.py accept. Supply the
resulting accepted bundle's scene.json as the source of the next normal
edit request. The retained baseline.pptx, not a clean recompile, is edited.
A structured spec can instead name that directory with accepted_bundle.

No host is started.  Every output is a new path; the inputs stay untouched.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import shutil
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


_ID = r"[A-Za-z0-9_.-]+"
_SET = r"(?:改成|改为|改為|设为|换为|变成|改)"
_ACCEPT = r"(?:接受(?:该|为)?基线|(?:生成接受|保存)基线|accept\s+baseline)"
_PREVIEW = re.compile(r"(?:只(?:要)?预览|仅预览|预览|(?:不要|别|不|无需|禁止|不要再)\s*" + _ACCEPT + r")", re.I)
_MOVE = re.compile(rf"(?:(?P<id>{_ID})\s*)?(?:向)?(?P<direction>右|左|上|下)\s*移(?:动)?\s*"
                   r"(?P<n>(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))\s*(?P<unit>px|像素|mm|毫米)?", re.I)
_TEXT = re.compile(rf"(?P<id>{_ID})\s*(?:的)?\s*文字\s*{_SET}\s*(?P<value>.+)")
_FILL = re.compile(rf"(?P<id>{_ID})\s*(?:的)?\s*(?:填充|填色|颜色)?\s*{_SET}\s*(?P<value>.+)")
_QUOTES = {"“": "”", "「": "」", "『": "』", '"': '"', "‘": "’"}


def _clauses(request):
    """Keep quoted replacement text opaque, including its punctuation and commands."""
    text = str(request or "").strip()
    clauses = []
    start = 0
    quote = None
    for pos, char in enumerate(text):
        if quote:
            if char == quote:
                quote = None
        elif char in _QUOTES:
            quote = _QUOTES[char]
        elif char in "，,。；;、\n":
            clauses.append(text[start:pos])
            start = pos + 1
    if quote:
        raise SceneWorkflowError("unterminated quotation in scene edit")
    clauses.append(text[start:])
    return [c.strip() for c in clauses if c.strip()]


def discovery_text(request):
    """Do not route on literal scene replacement text (e.g. “保存基线”)."""
    result = []
    changed = False
    for clause in _clauses(request):
        m = re.fullmatch(rf"((?:请\s*)?(?:(?:把|将)\s*)?{_ID}\s*(?:的)?\s*文字\s*{_SET}\s*)(.+)", clause)
        if m:
            clause = m[1] + "新文本"
            changed = True
        result.append(clause)
    return "，".join(result) if changed else request


def preview_only_request(request):
    """Apply explicit preview-only constraints even with a structured workflow spec."""
    return any(_PREVIEW.fullmatch(re.sub(r"^(?:场景(?:系列)?工作流\s*[：:]\s*)?(?:请\s*)?", "", c))
               for c in _clauses(request))


def plain_scene_ir(data):
    """The raw-scene branch accepted by the unified executor (not a workflow spec)."""
    return isinstance(data, dict) and data.get("schema_version") == 1 and "objects" in data and "page" in data


def bound_control_stages(source, parts):
    """Recognize whole lifecycle stages only for a supplied plain Scene IR."""
    if source is None or Path(source).suffix.lower() != ".json":
        return set()
    controls = set()
    for i, part in enumerate(parts[1:], 1):
        try:
            clauses = _clauses(part)
        except SceneWorkflowError:
            continue
        if clauses and all(_PREVIEW.fullmatch(c) or re.fullmatch(_ACCEPT, c, re.I) for c in clauses):
            controls.add(i)
    if controls:
        try:
            if plain_scene_ir(_load_json(source)):
                return controls
        except (OSError, ValueError, RecursionError):
            pass  # No extra binding privileges for missing, oversized, or malformed input.
    return set()


def _named_color(text):
    """Only a single affirmative value can assign a fill."""
    value = text.strip()
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        return value.lstrip("#").upper()
    return _COLOR_WORDS.get(value) or _COLOR_WORDS.get(value.removesuffix("色"))


def _requested_color(value):
    parts = re.split(r"\s*(?:而不是|而非)\s*", value, maxsplit=1)
    rgb = _named_color(parts[0])
    if rgb is None or (len(parts) == 2 and _named_color(parts[1]) in (None, rgb)):
        raise SceneWorkflowError("unknown or ambiguous fill colour: " + value)
    return rgb


def _page_move_operand(scene,target,amount,axis,sign,unit,receipts):
    """Natural-language page units; structured ops still change source coordinates."""
    from pptx_primitives import U
    physical=unit in ('mm','毫米')
    page_px=amount*(36000/U) if physical else amount
    if not any(root is target for root in scene['objects']):
        # The native update planner doesn't patch nested source components.
        raise SceneWorkflowError('A nested scene move needs a reviewed group-aware update; no page-to-local scale is guessed')
    if 'layout' in target:
        return page_px  # layout.offset is already in page space, even when the leaf has a scale
    transform=target.get('transform',{})
    if not isinstance(transform,dict):
        raise SceneWorkflowError('Invalid source transform for a page-space move')
    raw_scale=transform.get('scale',1)
    if raw_scale==1 and not isinstance(raw_scale,bool):
        return page_px
    from scene_compiler import Parameters
    parameters=Parameters(scene.get('parameters',{}))
    scale=parameters.numeric(raw_scale)
    if scale<=0:
        raise SceneWorkflowError('A page-space move requires a positive scene scale')
    if scale==1:
        return page_px
    if target.get('type') not in ('rect','ellipse','text'):
        raise SceneWorkflowError('A scaled page-space move requires a root native rect, ellipse or text box with editable x/y')
    local=page_px/scale
    if not math.isfinite(local) or not math.isfinite(page_px*U) or round(page_px*U)==0:
        raise SceneWorkflowError('Scaled page-space motion is not a finite nonzero native displacement')
    # A huge source coordinate plus a canceling translation can look in-page
    # yet lose millimetres in floating-point addition. Check native rounding.
    x=_number(target.get('geometry',{}).get(axis),f"{target['id']}.{axis}")
    translate=transform.get('translate',[0,0])
    if not isinstance(translate,list) or len(translate)!=2:
        raise SceneWorkflowError('Invalid source translation for a page-space move')
    origin=parameters.numeric(translate[0 if axis=='x' else 1])
    positions=[(origin+scale*v)*U for v in (x,x+sign*local)]
    if not all(math.isfinite(v) for v in positions):
        raise SceneWorkflowError('Scaled coordinates exceed finite native precision')
    actual=round(positions[1])-round(positions[0])
    expected=round(sign*page_px*U)
    if actual*expected<=0 or abs(actual-expected)>1:
        raise SceneWorkflowError('Requested page distance is not representable at the source coordinate precision')
    if receipts is not None:
        receipts.append({'id':target['id'],'axis':axis,'unit':'mm' if physical else 'logical_px',
                         'requested_delta':sign*amount,'page_delta_emu':expected,
                         'source_delta':sign*local,'source_scale':scale})
    return local


def _parse_request(request, scene, *, motion_frames=None):
    """Parse the bounded edit language, or refuse an unaccounted-for clause.

    Scene px are 10160 EMU, not screen pixels; physical mm are 36000 EMU.
    Baseline acceptance must be a separate affirmative command, never a word
    embedded in replacement text.
    """
    spec = {"scene": None, "ops": []}
    preview_only = False
    previous_move = None
    for raw in _clauses(request):
        clause = re.sub(r"^(?:请\s*)?(?:(?:场景(?:工作流|里|中)?|scene workflow)\s*[：:]?\s*)?"
                        r"(?:(?:然后|并且|再)\s*)?(?:把|将)?\s*", "", raw, flags=re.I).strip()
        if not clause:
            continue
        if _PREVIEW.fullmatch(clause):
            preview_only = True
        elif re.fullmatch(_ACCEPT, clause, re.I):
            spec["accept"] = {"actor": "natural-language-user", "reason": "Explicit baseline acceptance"}
        elif (match := re.fullmatch(rf"(?:(?P<id>{_ID})\s*)?冲突(?:时)?(?:就)?(?P<choice>用源值|取源值|采用源值|用修订值|保留本地|保留手改|用本地)", clause)):
            if "resolve" in spec:
                raise SceneWorkflowError("specify only one conflict decision")
            choice = "keep_local" if match["choice"] in ("保留本地", "保留手改", "用本地") else "take_source"
            decision = {"property": "*", "choice": choice}
            if match["id"]:
                _find(scene, match["id"])
                decision["scene_id"] = match["id"]
            spec["resolve"] = {"actor": "natural-language-user", "reason": "Explicit conflict decision",
                               "choices": [decision]}
        elif (match := _TEXT.fullmatch(clause)):
            identity, value = match["id"], match["value"].strip()
            _find(scene, identity)
            if value[:1] in _QUOTES and value.endswith(_QUOTES[value[0]]):
                value = value[1:-1]
            spec["ops"].append({"op": "text", "id": identity, "text": _string(value, "replacement text")})
        elif (match := _MOVE.fullmatch(clause)):
            identity = match["id"] or (previous_move["id"] if previous_move else None)
            if not identity:
                raise SceneWorkflowError("movement requires an object id")
            target = _find(scene, identity)
            amount = float(match["n"])
            direction = match["direction"]
            axis="x" if direction in "左右" else "y"
            sign=-1 if direction in "左上" else 1
            if unit := (match["unit"] or "").lower():
                amount=_page_move_operand(scene,target,amount,axis,sign,unit,motion_frames)
            if match["id"] or previous_move is None:
                previous_move = {"op": "move", "id": identity, "dx": 0.0, "dy": 0.0}
                spec["ops"].append(previous_move)
            previous_move["d"+axis] += sign*amount
            continue
        elif (match := _FILL.fullmatch(clause)):
            _find(scene, match["id"])
            spec["ops"].append({"op": "fill", "id": match["id"], "rgb": _requested_color(match["value"])})
        else:
            raise SceneWorkflowError("unsupported or ambiguous scene edit clause: " + raw)
        previous_move = None

    if preview_only and "accept" in spec:
        raise SceneWorkflowError("preview-only and baseline acceptance cannot be requested together")
    if not spec["ops"] and "accept" not in spec and "resolve" not in spec:
        raise SceneWorkflowError("request states no finite scene edit (fill/move/text), acceptance or conflict decision")
    return spec, preview_only


def plan_from_request(request, scene):
    """Public plan-only API; discovery and execution share the bounded grammar."""
    return _parse_request(request, scene)[0]


def read_request_source(source, request, expected_sha256, *, motion_frames=None):
    """Inspect one frozen JSON file; no compiler, candidate creation or acceptance."""
    path = Path(source)
    obj, digest = _json_source(path, MAX_SPEC, expected_sha256)
    if not plain_scene_ir(obj):
        return obj, None, False, digest
    if not isinstance(obj['objects'], list) or not isinstance(obj['page'], dict):
        raise SceneWorkflowError("Scene IR requires a page mapping and an objects array")
    try:
        spec, preview = _parse_request(request, obj, motion_frames=motion_frames)
    except (AttributeError, TypeError, RecursionError) as exc:
        raise SceneWorkflowError("Invalid Scene IR object/child structure in edit request") from exc
    spec['scene'] = str(path.resolve())
    return obj, spec, preview, digest


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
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


def _json_source(path, limit, expected_sha256=None):
    from hashlib import sha256
    path = Path(path)
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise SceneWorkflowError(f"JSON input exceeds {limit} bytes: {path}")
    digest = sha256(raw).hexdigest()
    if expected_sha256 and digest != expected_sha256:
        raise SceneWorkflowError("Scene JSON changed after the source was frozen")
    return json.loads(raw.decode('utf-8-sig')), digest


def _load_json(path, limit=MAX_SPEC):
    return _json_source(path, limit)[0]


def _find(scene, identity):
    def walk(rows):
        for row in rows:
            if row.get("id") == identity:
                yield row
            yield from walk(row.get("children", ()))
    matches = list(walk(scene["objects"]))
    if len(matches) != 1:
        raise SceneWorkflowError(("unknown" if not matches else "ambiguous") + f" scene object: {identity}")
    return matches[0]


def _move_declared_label(scene, target, dx, dy, ops):
    """An authored leaf label follows its target through layout.offset, not geometry.x/y."""
    from pptx_primitives import U
    from scene_layout import _ANCHOR_NAMES
    identity=target["id"];layout=target["layout"]
    if (len(ops)!=1 or target.get("type")!="text" or not any(row is target for row in scene["objects"])
            or target.get("metadata") or not isinstance(layout,dict)
            or set(layout)-{"target","self_anchor","target_anchor","offset"}
            or not isinstance(layout.get("target"),str) or layout["target"]==identity
            or any(layout.get(k,"center") not in _ANCHOR_NAMES for k in ("self_anchor","target_anchor"))):
        raise SceneWorkflowError("A layout-bound object needs its reviewed layout; only one top-level leaf text label is supported")
    _find(scene,layout["target"])
    budget=12_000
    def names_target(value):
        nonlocal budget
        todo=[value]
        while todo:
            item=todo.pop();budget-=1
            if budget<0:raise SceneWorkflowError("Source metadata is too large for a single-label move; review the layout explicitly")
            if isinstance(item,str) and item==identity:return True
            if isinstance(item,dict):todo.extend(item);todo.extend(item.values())
            elif isinstance(item,list):todo.extend(item)
        return False
    todo=list(scene["objects"])
    while todo:
        row=todo.pop();todo.extend(row.get("children",()))
        binding=row.get("layout") or {}
        if row is not target and (not isinstance(binding,dict) or binding.get("target")==identity
                                  or names_target(row.get("metadata"))):
            raise SceneWorkflowError("Another source object or relation names this label; review the dependent layout first")
    if (any(not isinstance(edge,dict) or identity in (edge.get("source"),edge.get("target")) or names_target(edge.get("metadata"))
            for edge in scene.get("connections",())) or names_target(scene.get("metadata"))):
        raise SceneWorkflowError("Another source object or relation names this label; review the dependent layout first")
    off=layout.get("offset")
    if type(off) is not list or len(off)!=2 or any(type(v) not in (float,int) or not math.isfinite(v) for v in off):
        raise SceneWorkflowError("Preserve the authored layout, including expressions: a literal two-number offset is required")
    if max(abs(dx),abs(dy))*U<1:
        raise SceneWorkflowError("Requested label move is below one native EMU")
    layout["offset"]=[_number(v+d,"layout.offset") for v,d in zip(off,(dx,dy))]



def _apply_ops(scene, ops):
    if not isinstance(ops, list):
        raise SceneWorkflowError("ops must be a list")
    result = deepcopy(scene)
    for index, op in enumerate(ops):
        if not isinstance(op, dict) or not isinstance(op.get("op"), str):
            raise SceneWorkflowError(f"ops[{index}] requires an op")
        kind, identity = op["op"], _string(op.get("id"), f"ops[{index}].id")
        target = _find(result, identity)
        expected = {"move": {"dx", "dy"}, "fill": {"rgb"}, "text": {"text"}}.get(kind)
        if expected is None or set(op) - ({"id", "op"} | expected):
            raise SceneWorkflowError(f"unsupported operation or fields for {identity}: {kind}")
        if kind == "move" and not set(op).intersection(expected):
            raise SceneWorkflowError(f"move requires dx or dy for {identity}")
        if kind == "text" and target.get("type") != "text":
            raise SceneWorkflowError(f"{identity} is not a text object")
        if kind == "move":
            dx, dy = _number(op.get("dx", 0), "dx"), _number(op.get("dy", 0), "dy")
            if "layout" in target:
                _move_declared_label(result,target,dx,dy,ops)
                continue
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


def _save_scene(scene, path):
    path.write_text(json.dumps(scene, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def _resolution_choices(rows, spec):
    if not rows:
        raise SceneWorkflowError("no actual edit conflicts to resolve")
    decisions = {}
    for entry in spec.get("choices", []):
        prop = _string(entry.get("property"), "choice.property")
        choice = entry.get("choice")
        if choice not in ("keep_local", "take_source"):
            raise SceneWorkflowError(f"unsupported resolution choice: {choice}")
        selected = [r for r in rows if prop in (r["property"], "*")
                    and entry.get("scene_id", r["scene_id"]) == r["scene_id"]]
        if not selected or (len(selected) > 1 and prop != "*"):
            raise SceneWorkflowError("unknown or ambiguous conflict; supply its scene_id and property")
        for row in selected:
            if row["token"] in decisions:
                raise SceneWorkflowError("duplicate decision for one conflict token")
            decisions[row["token"]] = choice
    if len(decisions) != len(rows):
        raise SceneWorkflowError("resolve.choices must select every conflict token")
    return [{"token": token, "choice": choice} for token, choice in decisions.items()]


def _input_file(base_dir, value, suffix, label):
    path = (base_dir / _string(value, label)).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() != suffix:
        raise SceneWorkflowError(f"{label} requires an existing {suffix} file")
    return path


def retained_bundle_path(scene_path, base_dir, spec):
    """Use the same retained-source markers for inspection and execution."""
    accepted_path = None
    if "accepted_bundle" in spec:
        accepted_path = (base_dir / _string(spec["accepted_bundle"], "accepted_bundle")).resolve(strict=True)
    elif scene_path.name == "scene.json":
        # Do not treat arbitrary project directories with a scene.json as bundles.
        # When an accepted bundle is indicated but damaged, validation must
        # fail closed, never silently recompile an unedited look-alike.
        directory = scene_path.parent
        if (directory / "origin.scene.json").exists() or (directory / "acceptance.json").exists():
            accepted_path = directory
        elif (directory / "manifest.json").is_symlink():
            raise SceneWorkflowError("Unsafe retained bundle manifest symlink")
        elif (directory / "manifest.json").is_file():
            try:
                manifest = _load_json(directory / "manifest.json")
            except (OSError, ValueError):
                if (directory / "baseline.pptx").is_file():
                    raise
                return None  # An unrelated project manifest alone did not prove a bundle.
            if isinstance(manifest, dict) and manifest.get("kind") == "accepted_scene_bundle":
                accepted_path = directory
    return accepted_path


def run(spec_path, destination, *, spec_override=None, edited_pptx=None, baseline_pptx=None, preview_only=False, expected_scene_sha256=None):
    """Create a new candidate, or raise. Never manufacture a user's manual edit."""
    from audit_pptx import audit
    from scene_baseline import accept_bundle, inspect_acceptance, load_bundle, plan_from_bundle, seed_bundle
    from scene_registry import compiler_for_scene
    from scene_diff import analyze_regeneration, compare_pptx, diff_scenes, write_report
    from scene_resolution import apply_resolution, preview_resolution, resolve_report
    from scene_update import UpdateRefused, apply_update, create_update_plan

    spec = _load_json(spec_path) if spec_override is None else spec_override
    if not isinstance(spec, dict) or "scene" not in spec:
        raise SceneWorkflowError("spec requires a scene path")
    unsupported = set(spec) - {"scene", "revised_scene", "ops", "baseline_pptx", "edited_pptx", "accepted_bundle", "accept", "resolve"}
    if unsupported:
        raise SceneWorkflowError("unknown scene workflow fields: " + ", ".join(sorted(unsupported)))
    base_dir = Path(spec_path).parent if spec_path is not None else Path.cwd()
    scene_path = _input_file(base_dir, spec["scene"], ".json", "scene")
    base_scene = _json_source(scene_path, MAX_SPEC, expected_scene_sha256)[0]
    accepted_path = retained_bundle_path(scene_path, base_dir, spec)
    accepted_parent = load_bundle(accepted_path) if accepted_path is not None else None
    parent_inputs = accepted_parent.input_files if accepted_parent is not None else []
    if accepted_parent is not None and accepted_parent.scene != base_scene:
        raise SceneWorkflowError("accepted bundle does not match the selected source scene")
    revised = (_load_json(_input_file(base_dir, spec["revised_scene"], ".json", "revised_scene"))
               if spec.get("revised_scene") else base_scene)
    ops=spec.get("ops",[])
    revised = _apply_ops(revised,ops)
    anchored=next((op for op in ops if op.get("op")=="move" and "layout" in _find(revised,op["id"])),None)
    if anchored and (spec.get("resolve") is not None or spec.get("revised_scene")):
        raise SceneWorkflowError("For a layout-bound label, review conflicting/revised source changes separately")
    def deck_input(key, supplied):
        if supplied is not None and key in spec:
            raise SceneWorkflowError(f"supply {key} once only")
        value = str(supplied) if supplied is not None else spec.get(key)
        return _input_file(base_dir, value, ".pptx", key) if value is not None else None

    baseline_source = deck_input("baseline_pptx", baseline_pptx)
    edited = deck_input("edited_pptx", edited_pptx)
    if accepted_parent is not None:
        if baseline_source is not None and _hash(baseline_source) != accepted_parent.pptx_sha256:
            raise SceneWorkflowError("supplied baseline_pptx is not the accepted bundle's retained deck")
        baseline_source = accepted_parent.pptx
    if edited is not None and baseline_source is None:
        raise SceneWorkflowError("supply the retained original baseline_pptx together with edited_pptx; "
                                 "a newly recompiled file is not the original baseline")
    resolve = spec.get("resolve")
    accept = None if preview_only else spec.get("accept")
    for key, instruction in (("resolve", resolve), ("accept", accept)):
        if instruction is not None:
            if not isinstance(instruction, dict):
                raise SceneWorkflowError(f"{key} requires a reviewed decision")
            _string(instruction.get("actor"), key + ".actor")
            _string(instruction.get("reason"), key + ".reason")
    if resolve is not None and edited is None:
        raise SceneWorkflowError("conflict resolution requires an actual edited_pptx; none was supplied")

    # Compare contracts before compiling a baseline: this path never starts a
    # raster renderer just to reject its output as non-native.
    difference = diff_scenes(base_scene, revised)
    folder = Path(destination).expanduser().absolute()
    if folder.suffix.lower() == ".pptx":
        raise SceneWorkflowError("scene workflow produces a bundle; supply a new directory, not a .pptx path")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "input").mkdir()
    work = folder / "work"
    work.mkdir()
    base_json = _save_scene(base_scene, folder / "input" / "base.scene-ir.json")
    revised_json = _save_scene(revised, folder / "input" / "revised.scene-ir.json")
    started = time.perf_counter()
    baseline, latest = work / "baseline.pptx", work / "latest-edited.pptx"
    if baseline_source:
        shutil.copyfile(baseline_source, baseline)
    else:
        compiler_for_scene(base_scene).compile(base_scene).canvas.save(baseline)
    errors = audit(baseline, require_native=True)["errors"]
    if errors:
        raise SceneWorkflowError("baseline failed native audit: " + json.dumps(errors)[:400])
    shutil.copyfile(edited or baseline, latest)
    manual = compare_pptx(baseline, latest, expected_scene_sha256=(
        accepted_parent.manifest["identity_namespace"] if accepted_parent is not None else None))
    workflow = {
        "diff": {"changed": difference.get("changed", []), "affected_ids": difference.get("affected_ids", [])},
        "manual": {"source": str(edited) if edited else None, "sha256": manual["edited_sha256"],
                   "objects": [r.get("scene_id") for r in manual.get("objects", [])],
                   "changed": [r["scene_id"] for r in manual.get("objects", []) if r.get("status") == "changed"]},
    }
    steps = ["load_baseline" if baseline_source else "compile", "use_edited" if edited else "use_baseline", "diff", "manual"]
    report = {"schema": "spi-scene-workflow-1", "mode": "scene_workflow_conflict" if resolve else "scene_workflow_guarded",
              "scene_sha256": difference["base_source_sha256"],
              "steps": steps, "workflow": workflow}
    bundle = accepted_parent.path if accepted_parent is not None else None
    if accepted_parent is not None:
        steps.insert(0, "resume_reviewed_baseline")
        report["resumed_baseline"] = {"bundle_sha256": accepted_parent.sha256,
                                      "revision": accepted_parent.manifest["revision"],
                                      "retained_pptx_sha256": accepted_parent.pptx_sha256,
                                      "reviewed_override_ids": sorted(accepted_parent.manifest["overrides"])}
    approved_local = {}
    if bundle is None and (resolve is not None or accept is not None):
        reviewer = resolve or accept
        bundle = seed_bundle(base_scene, baseline, folder / "accepted-0" if accept else work / "seed",
                             actor=reviewer["actor"], reason="Compiler-equivalent base for this round").path
        steps.append("seed")

    if resolve is None:
        guards = [(base_json, _hash(base_json)), (revised_json, _hash(revised_json))]
        plan = (plan_from_bundle(bundle, revised, latest, scene_files=guards) if bundle else
                create_update_plan(base_scene, revised, baseline, latest, scene_files=guards))
        if accepted_parent is not None:
            # The public workflow source may list only scene.json. Bind the
            # complete originally selected revision, including every adjacent
            # covered file, to the replayable lower-level plan.
            binding = plan.payload.get("accepted_bundle", {})
            bound = {(row["path"], row["sha256"]) for row in plan.payload["scene_files"]}
            if (binding.get("bundle_sha256") != accepted_parent.sha256 or
                    not all((r["path"], r["sha256"]) in bound for r in parent_inputs)):
                raise SceneWorkflowError("reviewed bundle changed during planning; inspect the current revision")
        if anchored and not plan.payload["refusals"]:
            from pptx_primitives import U
            rows=plan.payload["operations"]
            move=rows[0]["operation"].get("move_mm") if len(rows)==1 and rows[0]["scene_id"]==anchored["id"] else None
            requested=[round(anchored.get(axis,0)*U) for axis in ("dx","dy")]
            planned=[round(v*36000) for v in move] if move is not None else []
            if not any(planned) or len(planned)!=2 or any((a==0 and b!=0) or (a!=0 and a*b<=0) or abs(a-b)>1 for a,b in zip(requested,planned)):
                raise SceneWorkflowError("Source layout does not resolve to the requested single native label translation")
        plan_path = folder / "update.plan.json"
        write_report(plan_path, plan.record())
        workflow["plan"] = {"status": plan.payload["status"], "refusals": plan.payload["refusals"]}
        steps.append("plan")
        updated = folder / "updated.pptx"
        journal = folder / "updated.journal.json"
        try:
            apply_update(plan, updated, journal=journal)
        except UpdateRefused as error:
            components = [r["scene_id"] for r in plan.payload["refusals"]
                          if r["reason"] == "generated_component_contents_changed_requires_review"]
            if components:
                raise UpdateRefused(f"{error}\n保留原始与手改 PPTX，先审阅组件 {', '.join(components)} 的实际差异。"
                                    "见 references/scene-baseline.md 的“已审阅的高级组件”："
                                    "inspect → 逐项审阅并 accept → 使用新 bundle 的 scene.json 继续。") from error
            raise
        workflow["apply"] = {"output": updated.name, "journal": journal.name}
        regen = analyze_regeneration(base_scene, revised, baseline, latest, accepted_bundle=bundle if accepted_parent is not None else None)
        write_report(folder / "analyze.json", regen)
        workflow["analyze"] = {"has_conflicts": regen.get("has_conflicts"),
                               "classes": sorted({r.get("class") or r.get("status") for r in regen.get("rows", [])})}
        steps.extend(["apply", "analyze"])
    else:
        preview = preview_resolution(bundle, revised, latest)
        if accepted_parent is not None and preview.payload["bundle"]["sha256"] != accepted_parent.sha256:
            raise SceneWorkflowError("reviewed bundle changed during conflict inspection")
        write_report(folder / "resolution.preview.json", preview.record())
        if preview.payload["hard_refusals"]:
            raise SceneWorkflowError("resolution refused: " + json.dumps(preview.payload["hard_refusals"], ensure_ascii=False))
        rows = preview.payload["items"]
        choices = _resolution_choices(rows, resolve)
        kept = {choice["token"] for choice in choices if choice["choice"] == "keep_local"}
        for row in rows:
            if row["token"] in kept:
                approved_local.setdefault(row["scene_id"], set()).add(row["property"])
        selection = {"report_sha256": preview.sha256, "actor": resolve["actor"],
                     "reason": resolve["reason"], "decisions": choices}
        _save_scene(selection, folder / "resolution.selection.json")
        plan = resolve_report(preview, selection)
        plan_path = folder / "resolution.plan.json"
        write_report(plan_path, plan.record())
        updated, journal = folder / "resolved.pptx", folder / "resolved.journal.json"
        apply_resolution(plan, updated, journal=journal)
        workflow["resolve"] = {"conflicts": len(rows), "choices": [r["property"] for r in rows],
                               "output": updated.name, "journal": journal.name}
        steps.extend(["resolution.preview", "resolution.resolve", "resolution.apply"])

    if not updated.is_file() or not journal.is_file():
        raise SceneWorkflowError("finite edit did not produce its candidate PPTX and journal")
    if accept is not None:
        inspected = inspect_acceptance(bundle, updated, plan=plan_path, journal=journal)
        inspected["workflow_edited_sha256"] = manual["edited_sha256"]
        write_report(folder / "acceptance.preview.json", inspected)
        # A source-update reference already retains unrelated manual edits.
        # They can therefore be absent from save_report.review_items. Do not
        # silently promote them to accepted overrides of the source scene.
        unchecked = set()
        for identity, override in inspected["source_comparison"].get("overrides", {}).items():
            local = set(override["local_properties"])
            if (override["block_all_source_updates"] or override["blocked_properties"] or
                    not local or local - approved_local.get(identity, set())):
                unchecked.add(identity)
        reviewed = accept.get("reviewed_override_ids", [])
        if (not isinstance(reviewed, list) or not all(isinstance(v, str) for v in reviewed)
                or len(reviewed) != len(set(reviewed)) or set(reviewed) != unchecked):
            raise SceneWorkflowError("review the retained manual overrides in acceptance.preview.json; "
                                     "accept.reviewed_override_ids must match: " + ", ".join(sorted(unchecked)))
        if unchecked and accept.get("reviewed_edited_sha256") != manual["edited_sha256"]:
            raise SceneWorkflowError("retained overrides require accept.reviewed_edited_sha256 from "
                                     "the current acceptance.preview.json (stale or absent review)")
        saved = inspected["save_report"]
        # Do not silently select review items: the lower-level acceptance
        # protocol verifies that the exact report, tokens and files match.
        tokens = accept.get("selected_tokens", [])
        digest = accept.get("report_sha256", saved["report_sha256"] if not tokens else None)
        choice = {"report_sha256": digest, "selected_tokens": tokens, "writeback": []}
        _save_scene(choice, folder / "acceptance.selection.json")
        accept_bundle(bundle, updated, folder / "accepted-1", **choice, plan=plan_path, journal=journal,
                      actor=accept["actor"], reason=accept["reason"])
        if not (folder / "accepted-1" / "manifest.json").is_file():
            raise SceneWorkflowError("baseline acceptance produced no manifest")
        workflow["accept"] = {"bundle": str(bundle) if accepted_parent is not None else "accepted-0", "accepted": "accepted-1", "tokens": len(tokens)}
        report["accepted_bundle"] = "accepted-1"
        steps.extend(["inspect", "accept"])
    report["candidate"] = updated.name
    report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    report["files"] = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    return _save_scene(report, folder / "result.json"), report


def _hash(path):
    from scene_diff import _file_hash
    return _file_hash(path)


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
