# SPDX-License-Identifier: MIT
"""Add editable PowerPoint motion to explicitly selected native shapes."""

import argparse
from collections import Counter
from copy import copy, deepcopy
from hashlib import sha256
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from edit_native import N, _load, _shapes
from office_output import serialize, write


P = "{" + N["p"] + "}"
R = "{" + N["r"] + "}"
TRIGGERS = {"on_click": 1, "with_previous": 2, "after_previous": 3}
SELECTORS = {"name", "shape_id", "semantic_id", "text_equals", "text_contains", "role"}


def _number(value, name, *, allow_zero=False):
    if (
        type(value) not in (float, int)
        or not isfinite(value)
        or value < 0
        or (not value and not allow_zero)
    ):
        raise ValueError(
            f"{name} must be finite and {'nonnegative' if allow_zero else 'positive'}"
        )
    return value


def _pair(value):
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or any(type(n) not in (int, float) or not isfinite(n) for n in value)
    ):
        raise ValueError("Each motion waypoint requires finite x/y offsets in mm")
    return tuple(value)


def _path(points, width_mm, height_mm):
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError("Supply at least a start and an end")
    points = [_pair(value) for value in points]
    if points[0] != (0, 0) or any(a == b for a, b in zip(points, points[1:])):
        raise ValueError(
            "Start the path at [0, 0] and use distinct consecutive waypoints"
        )
    nodes = [f"L {x / width_mm:.10f} {y / height_mm:.10f}" for x, y in points[1:]]
    return "M 0 0 " + " ".join(nodes) + " E"


def _operations(operations, slide_rows, width, height):
    if not isinstance(operations, list) or not operations:
        raise ValueError("Supply a nonempty list of motion operations")
    result, seen = [], set()
    for row in operations:
        required = {"slide", "points_mm"}
        if not isinstance(
            row, dict
        ) or not required <= row.keys() <= required | SELECTORS | {
            "seconds",
            "delay",
            "trigger",
        }:
            raise ValueError(
                "Use slide, one shape selector, points_mm and optional seconds, delay or trigger"
            )
        slide = row["slide"]
        selector = row.keys() & SELECTORS
        if type(slide) is not int or slide not in slide_rows or len(selector) != 1:
            raise ValueError(
                "Select an existing one-based slide and one shape identity"
            )
        key = next(iter(selector))
        value = row[key]
        if type(value) is not (int if key == "shape_id" else str) or not value:
            raise ValueError("Use a numeric shape_id or a nonempty semantic selector")
        matches = [
            (item, node)
            for item, node in slide_rows[slide]
            if not item["parent_path"]
            and (
                (item["metadata"].get("id") if key == "semantic_id" else item[key]) == value
                if key in {"shape_id", "name", "semantic_id"}
                else (
                    item.get("text") == value
                    if key == "text_equals"
                    else value in (item.get("text") or "")
                    if key == "text_contains"
                    else item["metadata"].get("role") == value
                )
            )
        ]
        if len(matches) != 1:
            raise ValueError(f"Slide {slide}: select one unambiguous top-level shape")
        target, node = matches[0]
        if node.tag not in {P + "sp", P + "grpSp", P + "pic"}:
            raise ValueError("Motion targets are native shapes, groups or images")
        shape_id = target["shape_id"]
        if (slide, shape_id) in seen:
            raise ValueError(
                "Put successive waypoints for one shape in a single motion operation"
            )
        seen.add((slide, shape_id))
        trigger = row.get("trigger", "on_click")
        if not isinstance(trigger, str) or trigger not in TRIGGERS:
            raise ValueError(
                "trigger must be on_click, with_previous or after_previous"
            )
        result.append(
            {
                "slide": slide,
                "shape_id": shape_id,
                "name": target["name"],
                "path": _path(row["points_mm"], width, height),
                "seconds": _number(row.get("seconds", 1.2), "seconds"),
                "delay": _number(row.get("delay", 0), "delay", allow_zero=True),
                "trigger": trigger,
            }
        )
    return result


def _add_motion(slide, row):
    shape = next((s for s in slide.Shapes if s.Id == row["shape_id"]), None)
    if shape is None:
        raise ValueError(f"PowerPoint did not find shape {row['shape_id']}")
    sequence = slide.TimeLine.MainSequence
    # A path preset supplies motion only. A Custom entrance effect would also
    # insert a visibility change and hide a molecule during its movement.
    effect = sequence.AddEffect(shape, 149, 0, TRIGGERS[row["trigger"]])
    behavior = effect.Behaviors.Item(1)
    if behavior.Type != 1:
        raise ValueError("PowerPoint did not create a motion behavior")
    behavior.MotionEffect.Path = row["path"]
    effect.Timing.Duration = row["seconds"]
    effect.Timing.TriggerDelayTime = row["delay"]
    effect.Timing.SmoothStart = False
    effect.Timing.SmoothEnd = False


def _author(path, operations):
    from office_session import powerpoint_session

    with powerpoint_session() as app:
        doc = app.Presentations.Open(str(path), False, False, False)
        try:
            for row in operations:
                _add_motion(doc.Slides(row["slide"]), row)
            doc.Save()
        finally:
            doc.Close()
            doc = None


def _path_key(path):
    return tuple(
        token.upper() if token.isalpha() else round(float(token), 7)
        for token in re.findall(
            r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|[A-Za-z]", path or ""
        )
    )


def _motions(timing):
    if timing is None:
        return []
    records = []
    for motion in timing.iter(P + "animMotion"):
        target = motion.find("p:cBhvr/p:tgtEl/p:spTgt", N)
        duration = motion.find("p:cBhvr/p:cTn", N)
        if target is not None and duration is not None:
            records.append(
                (target.get("spid"), _path_key(motion.get("path")), duration.get("dur"))
            )
    return records


def _timing(source, staged, operations):
    _, _, _, _, before = source
    _, _, _, _, after = staged
    if len(before) != len(after):
        raise ValueError("PowerPoint altered slide order or count")
    edited = {}
    for number in sorted({row["slide"] for row in operations}):
        _, part, original = before[number - 1]
        _, _, revised = after[number - 1]
        old_ids = {row["shape_id"] for row, _ in _shapes(original)}
        new_ids = {row["shape_id"] for row, _ in _shapes(revised)}
        if old_ids != new_ids:
            raise ValueError(f"PowerPoint changed shape IDs on slide {number}")
        prior, current = original.find(P + "timing"), revised.find(P + "timing")
        if current is None or any(
            attr.startswith(R) for n in current.iter() for attr in n.attrib
        ):
            raise ValueError("Expected a self-contained native motion timeline")
        expected = Counter(_motions(prior))
        expected.update(
            (
                str(row["shape_id"]),
                _path_key(row["path"]),
                str(round(row["seconds"] * 1000)),
            )
            for row in operations
            if row["slide"] == number
        )
        if Counter(_motions(current)) != expected:
            raise ValueError(f"Motion paths or timings changed on slide {number}")
        if prior is not None:
            original.replace(prior, deepcopy(current))
        else:
            extensions = original.find(P + "extLst")
            original.insert(
                original.index(extensions) if extensions is not None else len(original),
                deepcopy(current),
            )
        edited[part] = serialize(original)
    return edited


def apply(source, request, output):
    """Write a new deck, transplanting just the native animation timelines."""
    from pptx import Presentation

    if Path(output).is_symlink():
        raise FileExistsError(output)
    source, output = Path(source).resolve(strict=True), Path(output).resolve()
    if (
        source.suffix.lower() != ".pptx"
        or output.suffix.lower() != ".pptx"
        or source == output
    ):
        raise ValueError("Supply an existing PPTX and a new PPTX path")
    if output.exists():
        raise FileExistsError(output)
    package = _load(source)
    data, infos, members, comment, slides = package
    if any(name.lower().startswith("_xmlsignatures/") for name in members):
        raise ValueError("Use an unsigned copy")
    page = Presentation(BytesIO(data))
    slide_rows = {i: list(_shapes(root)) for i, _, root in slides}
    operations = _operations(
        request, slide_rows, page.slide_width / 36000, page.slide_height / 36000
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".motion-", dir=output.parent) as temp:
        staged = Path(temp) / "motion.pptx"
        staged.write_bytes(data)
        _author(staged, operations)
        replacements = _timing(package, _load(staged), operations)
        result = BytesIO()
        with ZipFile(result, "w") as archive:
            archive.comment = comment
            for info in infos:
                name = info.filename
                archive.writestr(copy(info), replacements.get(name, members[name]))
        Presentation(result)
        if sha256(source.read_bytes()).digest() != sha256(data).digest():
            raise ValueError("Source changed during motion authoring")
        write(result.getvalue(), output, edited=False)
    return {
        "source_sha256": sha256(data).hexdigest(),
        "changed_parts": sorted(replacements),
        "motions": operations,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("request", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    data = json.loads(args.request.read_text(encoding="utf-8-sig"))
    print(
        json.dumps(apply(args.source, data, args.output), indent=2, ensure_ascii=False)
    )


if __name__ == "__main__":
    main()
