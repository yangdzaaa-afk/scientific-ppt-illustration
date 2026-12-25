# SPDX-License-Identifier: MIT
"""Turn folders or ZIP member names into an editable VESTA SI drawing job."""

import argparse
import csv
import json
import math
import os
import re
from collections import Counter
from itertools import groupby
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


def _natural(name):
    return tuple(
        (1, int(s)) if s.isascii() and s.isdigit() else (0, s.casefold())
        for s in re.split("([0-9]{1,200})", name)
    ), name


def _kind(path):
    name = path.name.casefold()
    if name.endswith(".vesta"):
        return "vesta"
    for fmt in ("poscar", "contcar"):
        if (
            name == fmt
            or name.endswith("." + fmt)
            or re.fullmatch(fmt + r"\.(?:vasp|[0-9]+)", name)
        ):
            return fmt
    return "vasp" if name.endswith(".vasp") else None


def _directory_names(folder):
    def failed(error):
        raise error

    for path, dirs, files in os.walk(folder, onerror=failed, followlinks=False):
        parent = Path(path)

        def linked(p):
            return p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction())

        dirs[:] = [
            name
            for name in dirs
            if not name.startswith(".")
            and name != "__MACOSX"
            and not linked(parent / name)
        ]
        for filename in files:
            f = parent / filename
            if not linked(f) and f.is_file() and f.resolve().is_relative_to(folder):
                yield f.relative_to(folder).as_posix()


def inventory(source, kind="all"):
    """Index names only. No extraction, coordinate parsing or executable search."""
    if kind not in {"all", "poscar", "contcar", "vasp", "vesta"}:
        raise ValueError("Unknown structure type filter")
    source = Path(source).resolve(strict=True)
    if source.is_dir():
        names = _directory_names(source)
    else:
        with ZipFile(source) as z:
            names = [i.orig_filename for i in z.infolist() if not i.is_dir()]
    candidates = set()
    for name in names:
        path = PurePosixPath(name)
        fmt = _kind(path)
        if not fmt or (kind != "all" and fmt != kind):
            continue
        if (
            path.is_absolute()
            or ".." in path.parts
            or "\\" in name
            or ":" in name
            or path.as_posix() != name
            or any(ord(c) < 32 for c in name)
        ):
            raise ValueError(f"Use unambiguous relative structure names: {name!r}")
        if any(part.startswith(".") or part == "__MACOSX" for part in path.parts):
            continue
        if name in candidates:
            raise ValueError(f"Duplicate structure member: {name!r}")
        candidates.add(name)
    if not candidates:
        raise ValueError(f"No matching VESTA or VASP structures ({kind})")

    def sort_key(name):
        path = PurePosixPath(name)
        label = path.stem if not path.suffix[1:].isdigit() else path.name
        return tuple(_natural(x) for x in (*path.parent.parts, label)), name

    return sorted(candidates, key=sort_key)


def _model(name, group_by):
    path = PurePosixPath(name)
    folder = path.parent
    label = path.stem
    if path.stem.casefold() in ("poscar", "contcar") and folder.name:
        if path.suffix.lower() in ("", ".vasp"):
            label = folder.name
            if group_by == "auto":
                folder = folder.parent
        else:
            label = path.name
    group = "" if group_by == "none" or not folder.name else folder.as_posix()
    return group, label, ""


def _from_order(order, names):
    selected = {}
    allowed = {"file", "group", "label", "caption"}
    with Path(order).open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        fields = reader.fieldnames or []
        if not {"file", "label"} <= set(fields) <= allowed or len(set(fields)) != len(
            fields
        ):
            raise ValueError("Use CSV file,label and optional group,caption columns")
        for row in reader:
            name = row["file"]
            if (
                None in row
                or None in row.values()
                or name not in names
                or name in selected
            ):
                raise ValueError(
                    f"Missing, malformed or repeated file at CSV line {reader.line_num}: {name!r}"
                )
            values = [row.get(k, "").strip() for k in ("group", "label", "caption")]
            if not values[1] or any(ord(c) < 32 for v in values for c in v):
                raise ValueError(
                    f"Use single-line fields and a nonempty label at CSV line {reader.line_num}"
                )
            selected[name] = tuple(values)
    if not selected:
        raise ValueError("No selected models in order CSV")
    return selected


def _counts(n, per_page, columns):
    """Seek even page heights, with at most one ragged row for full-row caps."""
    pages = math.ceil(n / per_page)
    unit = columns if per_page % columns == 0 else 1
    rows, partial = divmod(n, unit)
    base, extra = divmod(rows, pages)
    counts = [(base + (i < extra)) * unit for i in range(pages)]
    counts[-1] += partial
    return sorted(counts, reverse=True)


def _pages(selected, start, columns, per_page, automatic):
    m = re.fullmatch(r"([A-Za-z]*)([0-9]{1,8})", str(start))
    if not m or int(m[2]) <= 0:
        raise ValueError("Start with a figure identifier such as S31 or 1")
    number = int(m[2])
    pad = len(m[2]) if m[2].startswith("0") else 0
    pages = []
    for group, keys in groupby(selected, key=lambda name: selected[name][0]):
        keys = list(keys)
        labels = Counter(selected[name][1] for name in keys)
        captions = {selected[name][2] for name in keys if selected[name][2]}
        if len(captions) > 1:
            raise ValueError(f"Conflicting captions for group {group!r}")
        caption = next(
            iter(captions),
            f"Structural models ({group})." if group else "Structural models.",
        )
        panels = []
        for name in keys:
            label = selected[name][1]
            if automatic and labels[label] > 1:
                label = name.removeprefix(group + "/")
            panels.append({"file": name, "label": label})
        offset = 0
        counts = _counts(len(panels), per_page, columns)
        for count in counts:
            pages.append(
                {
                    "figure": m[1] + str(number).zfill(pad),
                    "caption": caption,
                    "panels": panels[offset : offset + count],
                }
            )
            number += 1
            offset += count
    return pages


def _path(path, root):
    target = Path(path).resolve(strict=True)
    try:
        return Path(os.path.relpath(target, root)).as_posix()
    except ValueError:
        return target.as_posix()


def plan(
    source,
    output,
    *,
    order=None,
    kind="all",
    group_by="auto",
    start="S1",
    per_page=8,
    columns=2,
    vesta=None,
    width_angstrom=38,
    scale=3,
    align="center",
    semantic_palette=None,
    palette_element=None,
):
    """Write a small standalone job without starting any desktop application."""
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if (
        type(columns) != int
        or not 1 <= columns <= 4
        or type(per_page) != int
        or not 1 <= per_page <= 26
        or type(scale) != int
        or not 1 <= scale <= 6
        or align not in ("center", "bottom")
        or type(width_angstrom) not in (int, float)
        or not 0 < width_angstrom < 100000
    ):
        raise ValueError(
            "Check columns (1..4), per page (1..26), scale (1..6), width and alignment"
        )
    if group_by not in ("auto", "directory", "none") or (order and group_by != "auto"):
        raise ValueError("Supply either an order CSV or a grouping rule")
    executable = ""
    if vesta:
        exe = Path(vesta).resolve(strict=True)
        if exe.name.casefold() != "vesta.exe" or not exe.is_file():
            raise ValueError("Supply the installed VESTA.exe")
        executable = exe.as_posix()
    names = inventory(source, kind)
    selected = (
        _from_order(order, set(names))
        if order
        else {name: _model(name, group_by) for name in names}
    )
    if not order:
        selected = dict(sorted(selected.items(), key=lambda item: _natural(item[1][0])))
    pages = _pages(selected, start, columns, per_page, not order)
    job = {
        "source": _path(source, output.parent.resolve()),
        "vesta": executable,
        "width_angstrom": width_angstrom,
        "scale": scale,
        "columns": columns,
        "align": align,
        "pages": pages,
    }
    if semantic_palette is not None or palette_element:
        from vesta_native import bound_colors

        bindings = {}
        for option in palette_element or []:
            element, sep, entity = option.partition("=")
            if not sep or not element or not entity or element in bindings:
                raise ValueError("Use unique element=entity palette bindings")
            bindings[element] = entity
        job["semantic_palette"] = (
            _path(semantic_palette, output.parent.resolve()) if semantic_palette else None
        )
        job["palette_elements"] = bindings
        # The job may live in a directory which does not exist until publication.
        # Check the actual source now, but keep the relocatable path in the job.
        validation_job = (dict(job, semantic_palette=str(Path(semantic_palette).resolve(strict=True)))
                          if semantic_palette else job)
        bound_colors(validation_job, output.parent)
    data = json.dumps(job, ensure_ascii=False, indent=2) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(data)
    return {
        "job": str(output),
        "matched": len(names),
        "models": len(selected),
        "unselected": len(names) - len(selected),
        "figures": {p["figure"]: len(p["panels"]) for p in pages},
        "needs_vesta_path": not bool(executable),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="New editable job.json")
    parser.add_argument(
        "--vesta", type=Path, help="Explicit path to your installed VESTA.exe"
    )
    parser.add_argument(
        "--kind", choices=("all", "poscar", "contcar", "vasp", "vesta"), default="all"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--group-by", choices=("auto", "directory", "none"), default="auto"
    )
    group.add_argument(
        "--order",
        type=Path,
        help="Ordered CSV selection with file,label[,group,caption]",
    )
    parser.add_argument("--start", default="S1")
    parser.add_argument("--per-page", type=int, default=8)
    parser.add_argument("--columns", type=int, default=2)
    parser.add_argument("--width-angstrom", type=float, default=38)
    parser.add_argument("--scale", type=int, default=3)
    parser.add_argument("--align", choices=("center", "bottom"), default="center")
    parser.add_argument(
        "--render", type=Path, help="Also draw to this new output directory"
    )
    parser.add_argument(
        "--renderer", choices=("direct", "powerpoint"), default="direct"
    )
    parser.add_argument("--width-px", type=int, default=4200)
    parser.add_argument("--semantic-palette", type=Path)
    parser.add_argument("--palette-element", action="append", help="Bind element=entity")
    parser.add_argument("--reuse", type=Path)
    args = vars(parser.parse_args(argv))
    render = args.pop("render")
    options = {k: args.pop(k) for k in ("renderer", "width_px", "reuse")}
    if render and not args["vesta"]:
        parser.error("--render requires an explicit --vesta path")
    if not render and options["reuse"]:
        parser.error("--reuse requires --render")
    report = plan(**args)
    if render:
        from vesta_si import build

        report["drawing"] = build(args["output"], render, **options)
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    main()
