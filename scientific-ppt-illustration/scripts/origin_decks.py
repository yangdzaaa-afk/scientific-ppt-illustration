# SPDX-License-Identifier: MIT
"""Read-only review and explicitly scoped restyling across PowerPoint files."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from origin_emf import check_preview, preview
from origin_package import contents, digest, replace, scan
from origin_revision import (
    check_render_change,
    edit,
    invariants,
    limits,
    scope,
    structure,
)
from origin_session import origin_session
from origin_typography import ROLES, inspect_graph, target_style


def plan(config):
    from origin_figures import read

    cfg = read(config)
    if cfg.keys() - {
        "decks",
        "style",
        "roles",
        "targets",
        "locked",
        "pending",
        "mode",
        "states",
        "pins",
        "edits",
        "previous",
    }:
        raise ValueError("Unknown deck setting")
    style = target_style(cfg.get("style"))
    decks, panels, hashes = {}, {}, {}
    for alias, path in cfg["decks"].items():
        if (
            not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", alias)
            or alias.casefold() in {k.casefold() for k in decks}
            or re.fullmatch(r"(?i:con|aux|prn|nul|com[1-9]|lpt[1-9])", alias)
        ):
            raise ValueError("Invalid deck alias")
        path = (config.parent / path).resolve(strict=True)
        if path in decks.values() or path.suffix.lower() != ".pptx":
            raise ValueError("Supply distinct PPTX files")
        decks[alias] = path
        hashes[alias] = digest(path.read_bytes())
        for name, row in scan(path).items():
            panels[alias + "/" + name] = row
    if not panels:
        raise ValueError("No editable Origin panels")
    roles = cfg.get("roles", {})
    if (
        not isinstance(roles, dict)
        or roles.keys() - panels.keys()
        or any(
            not isinstance(v, dict) or any(role not in ROLES for role in v.values())
            for v in roles.values()
        )
    ):
        raise ValueError("Unknown panel or invalid roles")

    def keys(name):
        values = cfg.get(name, [])
        if name == "targets" and values == "all":
            return set(panels)
        if not isinstance(values, list) or set(values) - panels.keys():
            raise ValueError(f"Unknown panel in {name}")
        return set(values)

    blocked = keys("pending") | keys("locked")
    selected = keys("targets") if "targets" in cfg else set(cfg.get("edits", {}))
    revision = scope(cfg, panels, selected, blocked)
    selected -= blocked
    manifest = {
        **revision,
        "files": hashes,
        "style": style,
        "roles": roles,
        "targets": sorted(selected),
        "protected": sorted(blocked),
    }
    return decks, panels, manifest


def opened(op, z, row, temp):
    from origin_native import select_graph

    op.new()
    project = temp / "panel.opju"
    project.write_bytes(contents(z.read(row["ole"])))
    if not op.open(str(project)):
        raise ValueError("Cannot open embedded Origin project")
    return select_graph(op, None)


def review(config, output):
    decks, panels, manifest = plan(config)
    from contextlib import ExitStack

    from origin_figures import read

    prior = read(config).get("previous")
    previous = read(config.parent / prior).get("panels", {}) if prior else {}
    results = {}
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory() as tmp, ExitStack() as sessions:
        op = None
        for alias, path in decks.items():
            with ZipFile(path) as z:
                for key, row in panels.items():
                    if key.split("/", 1)[0] != alias:
                        continue
                    stamp = digest(
                        json.dumps(
                            [
                                3,
                                row["contents_sha256"],
                                row["emf_sha256"],
                                row["box_mm"],
                                manifest["style"],
                                manifest["roles"].get(key, {}),
                            ],
                            sort_keys=True,
                        ).encode()
                    )
                    if previous.get(key, {}).get("stamp") == stamp:
                        results[key] = previous[key]
                        continue
                    if op is None:
                        op = sessions.enter_context(origin_session())
                    g = opened(op, z, row, Path(tmp))
                    result = inspect_graph(
                        op, g, manifest["style"], manifest["roles"].get(key, {})
                    )
                    result.update(
                        stamp=stamp,
                        contents_sha256=row["contents_sha256"],
                        structure=structure(op, g),
                    )
                    result["box_mm"] = row["box_mm"]
                    result["preview"] = preview(z.read(row["emf"]), row["box_mm"][3])
                    results[key] = result
    unchanged(decks, manifest)
    summary = {
        "panels": len(results),
        "different": sum(bool(v["differences"]) for v in results.values()),
        "warnings": sum(len(v["warnings"]) for v in results.values()),
        "selected": len(manifest["targets"]),
    }
    with output.open("x", encoding="utf8") as f:
        json.dump(
            {"manifest": manifest, "summary": summary, "panels": results},
            f,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
    print(summary)


def unchanged(decks, manifest):
    if any(digest(p.read_bytes()) != manifest["files"][k] for k, p in decks.items()):
        raise ValueError("Deck changed during processing, review again")


def protected(op, graph, patch=None):
    """Fingerprint axes, strokes and data. Never save after probing hidden datasets."""
    from origin_projects import fingerprint, links

    geometry, names = [], []
    if patch:
        geometry.append(invariants(op, graph, patch))
    for index, layer in enumerate(graph):
        layer.activate()
        plots = [
            (p.name, p.group, None if patch else p.get_float("line.width"))
            for p in layer.plot_list()
        ]
        names.extend(p[0] for p in plots)
        props = [
            op.lt_float("layer." + k)
            for k in (
                "factor",
                "left",
                "top",
                "width",
                "height",
                "x.thickness",
                "y.thickness",
                "x.ticklength",
                "y.ticklength",
                "x2.ticklength",
                "y2.ticklength",
            )
        ]
        geometry.append((limits(layer, index, patch or {}), links(layer), props, plots))
    matrices = {b.name for b in op.pages("m")}
    books = list(op.pages("w"))
    data = fingerprint(op) if matrices or books else None
    xy = list(dict.fromkeys(n for n in names if n not in matrices))
    if not data and not xy:
        raise ValueError("No verifiable data")
    curves = {}
    if xy and not books:
        if not all(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:@\d+)?", n) for n in xy):
            raise ValueError("Unsupported Origin dataset name")
        sheet = op.new_sheet()
        sheet.get_book().name = "ProbeXY"
        sheet.cols = 2 * len(xy)
        for j, name in enumerate(xy):
            sheet.lt_exec(f"col({2 * j + 1})=xof({name});col({2 * j + 2})={name};")
            values = [sheet.to_list(2 * j + k) for k in (0, 1)]
            # Embedded XY series can have independent trailing gaps.
            if not all(values):
                raise ValueError("Cannot verify XY data")
            curves[name] = digest(json.dumps(values, default=str).encode())
    return digest(json.dumps([geometry, data, curves], default=str).encode())


def make_donor(app, op, source, rows, alias, keys, manifest, tmp):
    import ctypes

    from origin_figures import clipboard_snapshot, restore, transfer

    path = tmp / f"{alias}-donor.pptx"
    pairs = {}
    doc = app.Presentations.Add(False)
    original = ctypes.windll.user32.GetClipboardSequenceNumber()
    state = [original]
    clip = {}
    try:
        clip = clipboard_snapshot()
        with ZipFile(source) as z:
            for i, key in enumerate(keys, 1):
                g = opened(op, z, rows[key], tmp)
                patch = manifest["edits"].get(key)
                if patch:
                    edit(op, g, patch, False)
                else:
                    inspect_graph(
                        op,
                        g,
                        manifest["style"],
                        manifest["roles"].get(key, {}),
                        apply=True,
                    )
                slide = doc.Slides.Add(i, 12)
                size = [op.lt_float("page.width"), op.lt_float("page.height")]
                shape = transfer(g, slide, {"size": size}, state)
                shape.Name = f"Panel{i}"
                pairs[key.split("/", 1)[1]] = f"{i}/Panel{i}"
        doc.SaveAs(str(path), 24)
    finally:
        try:
            doc.Saved = True
            doc.Close()
        finally:
            if state[0] != original:
                restore(clip, state[0])
    return path, pairs


def verify(op, source, output, alias, keys, rows, updated, manifest, tmp):
    changed = {rows[key][role] for key in keys for role in ("ole", "emf")}
    checked = {}
    with ZipFile(source) as a, ZipFile(output) as b:
        from office_output import metadata

        expected = metadata(a)
        if set(a.namelist()) | set(expected) != set(b.namelist()) or any(
            (expected[p] if p in expected else a.read(p)) != b.read(p)
            for p in b.namelist()
            if p not in changed
        ):
            raise ValueError(f"{alias}: unrelated package changes")
        for key in keys:
            row = rows[key]
            new = updated[key.split("/", 1)[1]]
            if row["box_mm"] != new["box_mm"]:
                raise ValueError(f"{key}: placement changed")
            graph = opened(op, b, new, tmp)
            result = inspect_graph(
                op, graph, manifest["style"], manifest["roles"].get(key, {})
            )
            patch = manifest["edits"].get(key)
            if patch:
                edit(op, graph, patch, True)
            bar = (
                not patch
                and "colorbar_pt" in manifest["style"]
                and any("spectrum1" in layer["fields"] for layer in result["layers"])
            )
            before = preview(a.read(row["emf"]), row["box_mm"][3], colorbar=bar)
            after = preview(b.read(new["emf"]), new["box_mm"][3], colorbar=bar)
            try:
                if patch:
                    check_render_change(before, after, patch)
                else:
                    check_preview(before, after)
            except ValueError as e:
                raise ValueError(f"{key}: {e}") from e
            if before["colorbar_edge"] != after["colorbar_edge"]:
                result["warnings"].append(
                    "Colorbar right edge adjusted by Origin within 3 EMF units"
                )
            if not patch and result["differences"]:
                raise ValueError(f"{key}: typography mismatch {result['differences']}")
            original = protected(op, graph, patch)
            if protected(op, opened(op, a, row, tmp), patch) != original:
                raise ValueError(f"{key}: axes, bindings or data changed")
            checked[key] = {
                "protected_sha256": original,
                "before": row["contents_sha256"],
                "after": new["contents_sha256"],
                "preview": after,
                "warnings": result["warnings"],
            }
    return checked


def restyle(config, report, folder):
    from origin_figures import dump, read

    decks, rows, manifest = plan(config)
    audit = read(report)
    if audit["manifest"] != manifest:
        raise ValueError("Files or scope changed, review again")
    mode = manifest["mode"]
    if mode == "plan":
        raise ValueError("Planning is read-only")
    keys = [
        k
        for k in manifest["targets"]
        if k in manifest["edits"] or audit["panels"][k]["differences"]
    ]
    if not keys and mode != "final":
        raise ValueError("No selected differences. No output created")
    folder = folder.resolve()
    if folder.exists():
        raise FileExistsError(folder)
    folder.parent.mkdir(parents=True, exist_ok=True)
    checked = {}
    with TemporaryDirectory(dir=folder.parent) as d:
        tmp = Path(d)
        out = tmp / "result"
        out.mkdir()
        from contextlib import nullcontext

        from office_session import powerpoint_session

        with (powerpoint_session() if keys else nullcontext()) as app, \
                (origin_session() if keys else nullcontext()) as op:
            for alias, source in decks.items():
                selected = [k for k in keys if k.startswith(alias + "/")]
                if not selected:
                    continue
                donor, pairs = make_donor(
                    app, op, source, rows, alias, selected, manifest, tmp
                )
                path = out / f"{alias}.pptx"
                updated = replace(source, donor, pairs, path)
                checked.update(
                    verify(
                        op, source, path, alias, selected, rows, updated, manifest, tmp
                    )
                )
                doc = app.Presentations.Open(str(path), True, False, False)
                try:
                    for n in sorted({int(k.split("/")[0]) for k in pairs}):
                        from delivery_check import generated_png

                        target = out / f"{alias}-{n}.png"
                        doc.Slides(n).Export(str(target), "PNG", 1800)
                        generated_png(target)
                finally:
                    doc.Close()
                    doc = None
                if mode == "draft":
                    path.unlink()
        if mode == "final":
            from office_output import write

            release = out / "delivery"
            release.mkdir()
            for alias, source in decks.items():
                path = out / f"{alias}.pptx"
                if path.exists():
                    path.rename(release / path.name)
                else:
                    write(source.read_bytes(), release / path.name, edited=False)
        unchanged(decks, manifest)
        dump(out / "verified.json", {"manifest": manifest, "checked": checked})
        out.rename(folder)
    print(f"Verified {len(checked)} panels")
