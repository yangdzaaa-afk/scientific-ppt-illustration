# SPDX-License-Identifier: MIT
"""Build separate native Origin projects and print files in a single private session."""

import json
import re
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from origin_package import digest


def _key(*values):
    return digest(
        json.dumps(
            values, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    )


def _prior(root):
    if root is None:
        return {}
    index = json.loads((root / "index.json").read_text(encoding="utf-8"))
    if index.get("format") != "origin-projects-1":
        raise ValueError("Expected a previous projects output")
    return index["panels"]


def _reuse(root, folder, path, expected):
    if not root or not expected:
        return False
    source = root / path
    if source.is_symlink() or not source.is_file() or source.resolve() != source:
        return False
    data = source.read_bytes()
    if digest(data) != expected:
        return False
    target = folder / path
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_bytes(data)
    return True


def _panel_paths(cfg, base, defaults, width):
    from origin_figures import figure_settings
    from origin_layout import resolve

    ids = set()
    hashes = {}
    rows = []
    for sheet in cfg["figures"]:
        opts, _ = resolve(figure_settings(cfg, sheet))
        for panel in sheet["panels"]:
            name = panel["id"]
            if (
                not re.fullmatch(r"[\w-]{1,80}", name)
                or name.casefold() in ids
                or re.fullmatch(r"(?i:con|prn|aux|nul|(?:com|lpt)[0-9])", name)
            ):
                raise ValueError("Use distinct, portable project IDs")
            ids.add(name.casefold())
            if not panel.get("source") or panel.keys() & {
                "native",
                "image",
                "embedded_panel",
            }:
                raise ValueError(f"{name}: supply a raw numeric table")
            path = (base / panel["source"]).resolve(strict=True)
            if path.suffix.lower() not in (".csv", ".tsv", ".txt", ".xlsx"):
                raise ValueError(f"{name}: expected a CSV, TSV, TXT or XLSX table")
            if path not in hashes:
                hashes[path] = digest(path.read_bytes())
            style = opts | ({"colors": panel["colors"]} if "colors" in panel else {})
            # Placement-only settings never change the native graph.
            for key in (
                "columns",
                "label_pt",
                "labels",
                "label_offset",
                "margin",
                "page",
                "width",
                "height",
                "row_gap",
                "row_pitch",
                "gap",
                "column_gaps",
                "min_gap",
                "min_tick_pt",
                "flow",
                "compact",
                "clearance",
            ):
                style.pop(key, None)
            request = {
                k: v
                for k, v in panel.items()
                if k not in ("box_mm", "label", "span", "break_before")
            }
            signature = _key(
                # Old workbooks could have error columns rendered as ordinary signals.
                ("origin-drawing-3-excel-errors" if path.suffix.lower() == ".xlsx"
                 else "origin-drawing-2-native-line-groups" if panel.get("group_curves", "off") != "off"
                 else "origin-drawing-1"),
                hashes[path],
                request,
                style,
                defaults,
                width if panel.get("print_targets") else None,
            )
            rows.append((panel, path, style, signature))
    return rows, hashes


def _exports(
    current, project, folder, name, record, old, previous, formats, width, dpi, active
):
    from office_output import username
    from origin_figures import dump, read
    from origin_publication import export

    dest = Path("exports") / name
    report = {}
    needed = []
    signatures = {}
    for fmt in formats:
        signature = _key(
            "print-2" if fmt == "pdf" else "print-1",
            record["sha256"],
            fmt,
            width,
            dpi if fmt in ("png", "tif") else None,
            username(),
        )
        signatures[fmt] = signature
        info = old.get("exports", {}).get(fmt, {})
        if old.get("export_keys", {}).get(fmt) == signature and _reuse(
            previous, folder, dest / ("figure." + fmt), info.get("sha256")
        ):
            report[fmt] = info
        else:
            needed.append(fmt)
    if needed:
        with TemporaryDirectory(dir=folder) as work:
            temp = Path(work) / "out"
            op = current()
            if active is None:
                from origin_native import reopen

                # This is the verified disposable batch copy. Keep it alive
                # until the session releases it after the final export.
                active = reopen(op, project, None)
            export(project, temp, needed, width, dpi, session=op, active_graph=active)
            report.update(read(temp / "report.json"))
            (folder / dest).mkdir(exist_ok=True, parents=True)
            for fmt in needed:
                filename = "figure." + fmt
                (temp / filename).rename(folder / dest / filename)
    record.update(
        exports=report,
        export_keys=signatures,
        reused_exports=[f for f in formats if f not in needed],
    )
    dump(folder / dest / "report.json", report)


def projects(config, output, *, formats=None, width_mm=None, dpi=600, reuse=None):
    from delivery_check import require
    from origin_figures import _configure, _inherit_style, _request, dump
    from origin_publication import export_options
    from origin_session import origin_session

    config = Path(config).resolve(strict=True)
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    previous = Path(reuse).resolve(strict=True) if reuse else None
    old_panels = _prior(previous)
    if formats is not None:
        formats, width_mm = export_options(formats, width_mm, dpi)
        if width_mm == int(width_mm):
            width_mm = int(width_mm)
    elif width_mm is not None:
        raise ValueError("Use --width-mm with --formats")
    cfg, defaults, style_project = _request(config)
    if cfg.get("font_devices"):
        raise ValueError("font_devices applies to presentations")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp) / "batch"
        (folder / "projects").mkdir(parents=True)
        records = {}
        with ExitStack() as stack:
            server = None

            def current():
                nonlocal server
                if server is None:
                    server = stack.enter_context(origin_session())
                return server

            if style_project:
                from origin_style import learn_project

                _inherit_style(
                    cfg,
                    learn_project(
                        current(),
                        style_project,
                        cfg.get("learn_graph"),
                        cfg.get("learn_layer", 0),
                    ),
                )
            cfg, defaults, colors = _configure(cfg, defaults, native_only=not formats)
            rows, hashes = _panel_paths(cfg, config.parent, defaults, width_mm)
            for panel, source, style, signature in rows:
                name = panel["id"]
                rel = Path("projects") / (name + ".opju")
                project = folder / rel
                old = old_panels.get(name, {})
                active = None
                # Origin templates and palette names may hide external resources.
                cacheable = not any(k in panel for k in ("template", "palette"))
                hit = bool(
                    cacheable
                    and old.get("key") == signature
                    and _reuse(previous, folder, rel, old.get("sha256"))
                )
                if hit:
                    notes = old.get("drawing", {})
                else:
                    from origin_native import prepare

                    active, _ = prepare(
                        current(),
                        panel,
                        source,
                        project,
                        style,
                        defaults,
                        native_only=True,
                        print_width_mm=width_mm,
                    )
                    notes = {
                        k: panel[k]
                        for k in (
                            "source_points",
                            "point_storage",
                            "print_targets",
                            "export_layer_height_mm",
                            "legend_check",
                            "legend_columns",
                            "verified_colors",
                            "native_line_group",
                            "axis_options",
                        )
                        if k in panel
                    }
                record = records[name] = {
                    "key": signature,
                    "source_sha256": hashes[source],
                    "project": rel.as_posix(),
                    "sha256": require(project)["sha256"],
                    "reused": hit,
                    "drawing": notes,
                }
                if formats:
                    _exports(
                        current,
                        project,
                        folder,
                        name,
                        record,
                        old,
                        previous,
                        formats,
                        width_mm,
                        dpi,
                        active,
                    )
                if server is not None and (
                    not hit or formats and len(record["reused_exports"]) < len(formats)
                ):
                    server.new()
                    if digest(project.read_bytes()) != record["sha256"]:
                        raise ValueError(f"{name}: project changed during export")
            for source, signature in hashes.items():
                if digest(source.read_bytes()) != signature:
                    raise ValueError(f"{source.name}: source changed during batch")
        summary = {
            "projects": len(records),
            "reused_projects": sum(v["reused"] for v in records.values()),
            "exports": len(formats or []) * len(records),
            "reused_exports": sum(
                len(v.get("reused_exports", [])) for v in records.values()
            ),
            "origin_sessions": int(server is not None),
        }
        dump(
            folder / "index.json",
            {
                "format": "origin-projects-1",
                "summary": summary,
                "panels": records,
                "series_colors": colors,
            },
        )
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        folder.rename(output)
    return summary
