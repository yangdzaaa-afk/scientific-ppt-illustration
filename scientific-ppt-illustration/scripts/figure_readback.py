# SPDX-License-Identifier: MIT
"""Compare an independent reading of rendered slides with frozen scientific intent.

Only reader/ goes to a reader. No inference service, source discovery, or
unattended edits. The caller supplies observations, never a pass flag.
"""
from __future__ import annotations

from hashlib import sha256
import json
import secrets
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from PIL import Image

from cli_runtime import publish_new_directory
from edit_native import patch_pptx, read_inventory
from figure_task_contract import _digest


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _load(path):
    def unique(pairs):
        _require(len(pairs) == len(dict(pairs)), "Duplicate key in review")
        return dict(pairs)
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def _text(s):
    return isinstance(s, str) and 0 < len(s.strip()) <= 1000


def _rules(plan):
    _require(isinstance(plan, dict) and set(plan) <= {"mode", "checks", "view_basis",
             "relation_basis", "path_basis"}, "Unknown review fields")
    _require(plan.get("mode") in {"create", "reconstruct", "preserve"}, "Select a review mode")
    checks = plan.get("checks")
    _require(isinstance(checks, list) and 1 <= len(checks) <= 64, "Need bounded scientific questions")
    for c in checks:
        _require(isinstance(c, dict) and set(c) == {"question", "choices", "expected", "basis", "targets"}
                 and _text(c["question"]) and _text(c["basis"]), "Supply a neutral question and evidence locator")
        choices = c["choices"]
        _require(isinstance(choices, list) and 2 <= len(choices) <= 8 and all(map(_text, choices))
                 and len(set(choices)) == len(choices) and all(s == s.strip() for s in choices) and "?" not in choices
                 and (c["expected"] in choices or c["expected"] is None), "Invalid choices or reference")
        ids = c["targets"]
        _require(isinstance(ids, list) and all(type(t) is int and t > 0 for t in ids)
                 and len(set(ids)) == len(ids), "Use native object IDs only")
    _require(len({c["question"] for c in checks}) == len(checks), "Repeated question")
    return checks


def _inspect(deck, plan):
    checks = _rules(plan)
    with ZipFile(deck) as package:
        names = package.namelist()
        _require(len(names) == len(set(names)) and not any(
            p.lower().endswith("vbaproject.bin") or p.lower().startswith(("ppt/embeddings/", "ppt/activex/"))
            for p in names), "Review a standalone native drawing without embedded applications or macros")
    inv = read_inventory(deck)
    _require(len(inv["slides"]) == 1 and inv["slides"][0]["part"] == "ppt/slides/slide1.xml",
             "Use a single dedicated figure slide")
    _require(not any("ole" in row for row in inv["slides"][0]["shapes"]),
             "Review the standalone drawing, not a linked application")
    ids = [s["shape_id"] for s in inv["slides"][0]["shapes"]]
    _require(len(set(ids)) == len(ids) and all(set(c["targets"]) <= set(ids) for c in checks),
             "Unknown or ambiguous native object")
    issues = {}
    if "view_basis" in plan:
        from view_review import review_saved_view
        issues["view"] = review_saved_view(deck, plan["view_basis"])
    if "path_basis" in plan:
        from figure_reasoning import review_saved_paths
        issues["path"] = review_saved_paths(deck, plan["path_basis"])
    if "relation_basis" in plan:
        from scene_delivery import review_saved_connections
        issues["relation"] = review_saved_connections(deck, plan["relation_basis"])
    return {k: v["findings"] for k, v in issues.items() if v["count"]}


def _render(deck, folder, host):
    if host:
        from powerpoint_visual_review import review
        report = review(deck, folder, page_widths={1: 1800})
        _require(report["powerpoint_reopen"] == report["visual_export"] == "pass"
                 and report.get("cleanup") == "pass" and not report.get("error"),
                 "PowerPoint did not reopen and export the drawing")
    else:
        from render_pptx import render
        report = render(deck, folder)
    _require(len(report["pages"]) == 1, "Expected one rendered page")
    return folder / report["pages"][0]


def _review_id(record):
    # Associate replies with the frozen questions AND private facts. A private
    # nonce avoids making the public ID an answer key for short choice sets.
    return sha256(json.dumps(record, sort_keys=True, ensure_ascii=False,
                             allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def _reader(record, png):
    # No paths, original wording of the task, object IDs, order of expected
    # answers, source notes, native warnings, or previous readings.
    return dict(review_id=_review_id(record), image_sha256=_digest(png), questions=[
        dict(id=i, question=c["question"], choices=sorted(c["choices"]) + ["?"])
        for i, c in enumerate(record['plan']['checks'], 1)
    ], instruction="只按图作答。返回 review_id、image_sha256 和 answers。每题给 id、answer、cue（具体图像依据）；看不出就选 ?，不要推测。")


def _write(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _packet(deck, plan, folder, host, parent=None):
    identity = _digest(deck)
    issues = _inspect(deck, plan)
    folder = Path(folder)
    _require(not folder.exists() and not folder.is_symlink(), "Use a new review folder")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as d:
        stage = Path(d) / "stage"
        reader = stage / "reader"
        reader.mkdir(parents=True)
        raw = _render(deck, Path(d) / "render", host)
        # Only flattened pixels. Strip all speaker notes, renderer metadata and file names.
        with Image.open(raw) as im:
            pixels = im.convert("RGB")
            pixels.info.clear()
            pixels.save(reader / "figure.png")
        _require(_digest(deck) == identity, "Drawing changed during rendering")
        record = dict(plan=plan, deck_sha256=identity, render_sha256=_digest(reader / "figure.png"),
                      nonce=secrets.token_hex(16),
                      renderer="powerpoint" if host else "libreoffice", native_issues=issues, parent=parent)
        _write(reader / "questions.json", _reader(record, reader / "figure.png"))
        _write(stage / "private.json", record)
        if parent:
            os.link(deck, stage / "candidate.pptx")
        publish_new_directory(stage, folder)
    return dict(status="awaiting_independent_reading", reader="reader", native_issues=issues,
                renderer=record["renderer"], deliverable_ready=False)


def _verified(deck, folder):
    record = _load(folder / "private.json")
    _require(record["deck_sha256"] == _digest(deck), "Drawing changed; render again")
    plan = record["plan"]
    prompt = _reader(record, folder / "reader/figure.png")
    _require(prompt == _load(folder / "reader/questions.json")
             and prompt["image_sha256"] == record["render_sha256"], "Stale image or questions")
    _require(_inspect(deck, plan) == record["native_issues"], "Native findings changed")
    return record, prompt


def _judge(record, prompt, observations):
    _require(isinstance(observations, dict) and set(observations) == {"review_id", "image_sha256", "answers"}
             and observations["review_id"] == prompt["review_id"]
             and observations["image_sha256"] == prompt["image_sha256"], "Reading belongs to another review or image")
    answers = observations["answers"]
    checks = record["plan"]["checks"]
    _require(isinstance(answers, list) and len(answers) == len(checks), "One answer per question")
    results = {}
    for a in answers:
        _require(isinstance(a, dict) and set(a) == {"id", "answer", "cue"} and _text(a["cue"])
                 and type(a["id"]) is int and 1 <= a["id"] <= len(checks)
                 and a["id"] not in results, "Missing, duplicate or invalid reading")
        idx = a["id"]
        c = checks[idx - 1]
        _require(a["answer"] in prompt["questions"][idx - 1]["choices"], "Unknown answer")
        status = ("need_basis" if c["expected"] is None else "unclear" if a["answer"] == "?"
                  else "consistent" if a["answer"] == c["expected"] else "contradiction")
        results[idx] = dict(**a, status=status, basis=c["basis"], targets=c["targets"])
    unresolved = {k for k, v in results.items() if v["status"] != "consistent"}
    decision = "consistent_with_checks"
    if unresolved or record["native_issues"]:
        decision = "review_native" if record["native_issues"] else "revise_locally"
        if any(results[k]["status"] == "need_basis" for k in unresolved):
            decision = "verify_source"
        if decision == "revise_locally" and any(not results[k]["targets"] for k in unresolved):
            decision = "review_targets"
        if record["plan"]["mode"] == "preserve":
            decision = "preserve_and_report"
    return dict(status=decision, readings=[results[k] for k in sorted(results)],
                native_issues=record["native_issues"], deliverable_ready=False)


def _scope(record, result, operations):
    _require(record["plan"]["mode"] != "preserve" and result["status"] == "revise_locally",
             "Do not change a preserved, ungrounded, structurally disputed or already clear drawing")
    targets = {key for r in result["readings"] if r["status"] in ("contradiction", "unclear")
               for key in r["targets"]}
    _require(isinstance(operations, list) and 1 <= len(operations) <= 32, "Supply scoped changes")
    _require(all(isinstance(op, dict) and type(op.get("shape_id")) is int for op in operations)
             and len({op["shape_id"] for op in operations}) == len(operations),
             "Use one appearance edit per target")
    for op in operations:
        _require(op["shape_id"] in targets
                 and type(op.get("slide")) is int and op["slide"] == 1
                 and set(op) - {"shape_id", "slide"}
                 and set(op) <= {"slide", "shape_id", "opacity", "fill_rgb", "line_rgb", "line_pt"},
                 "Only scoped appearance edits; preserve geometry, text, routing and other objects")


def _same_parts(expected, actual):
    with ZipFile(expected) as a, ZipFile(actual) as b:
        names = set(a.namelist())
        _require(len(names) == len(a.namelist()) == len(b.namelist()) and names == set(b.namelist())
                 and all(a.read(n) == b.read(n) for n in names), "Candidate differs outside approved edit")


def run(action, sources, output=None, *, allow_host=False, preserve=False):
    paths = [Path(p) for p in sources]
    count = {"prepare": 2, "assess": 3, "revise": 4, "compare": 5}
    _require(action in count and len(paths) == count[action], "Check --source order in render-readback.md")
    _require(bool(output) == (action in {"prepare", "revise"}), "Only prepare/revise write a fresh folder")
    deck = paths[0]
    _require(deck.suffix.lower() == ".pptx", "Use a native .pptx")
    _require(not allow_host or output, "Only rendering accepts --allow-host")
    if action == "prepare":
        plan = _load(paths[1])
        _rules(plan)
        _require(not preserve or plan["mode"] == "preserve", "Freeze the requested preserve mode in the plan")
        return _packet(deck, plan, Path(output), allow_host)
    folder, answers = paths[1], _load(paths[2])
    record, prompt = _verified(deck, folder)
    first = _judge(record, prompt, answers)
    if action == "assess":
        return first
    _require(not preserve, "Keep the original; use assess only")
    _require(record["parent"] is None, "Review changes from the frozen original, not a chain of guesses")
    if action == "revise":
        ops = _load(paths[3])
        _scope(record, first, ops)
        _require(allow_host == (record["renderer"] == "powerpoint"), "Use the original renderer")
        parent = dict(original=_digest(folder / "private.json"), answers=_digest(paths[2]), operations=ops)
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=Path(output).parent) as tmp:
            draft = Path(tmp) / "draft.pptx"
            patch_pptx(deck, draft, ops, expected_sha256=record["deck_sha256"])
            _require(_digest(deck) == record["deck_sha256"], "Original changed during edit")
            return _packet(draft, record["plan"], Path(output), allow_host, parent)
    revised = paths[3]
    candidate = revised / "candidate.pptx"
    other, reading = _verified(candidate, revised)
    parent = other["parent"]
    _require(parent and parent["original"] == _digest(folder / "private.json")
             and parent["answers"] == _digest(paths[2]) and other["plan"] == record["plan"]
             and other["renderer"] == record["renderer"], "Wrong original, reading or render settings")
    _scope(record, first, parent["operations"])
    with TemporaryDirectory() as tmp:
        check = Path(tmp) / "allowed.pptx"
        patch_pptx(deck, check, parent["operations"], expected_sha256=record["deck_sha256"])
        _same_parts(check, candidate)
    second = _judge(other, reading, _load(paths[4]))
    changed = reading["image_sha256"] != prompt["image_sha256"]
    prefer = changed and second["status"] == "consistent_with_checks"
    return dict(status="prefer_candidate" if prefer else "keep_original_for_review",
                before=first, after=second, visible_change=changed, protected_parts_unchanged=True,
                deliverable_ready=False)
