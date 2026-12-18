# SPDX-License-Identifier: MIT
"""Build, inspect and patch editable Origin panels in publication decks."""

import argparse
import ctypes
import json
import math
import re
import time
from pathlib import Path
from statistics import median

from origin_layout import geometry, place, plan, resolve
from origin_package import digest, replace, scan

PT = 72 / 25.4


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def dump(path, obj):
    Path(path).write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )


def apply_template(config, preset):
    """Resolve the opt-in layout without mutating the original request or preset."""
    from copy import deepcopy

    if not config.get("layout_template"):
        return config, preset
    if config["layout_template"] != "cuag":
        raise ValueError("Unknown layout_template")
    cfg = deepcopy(config)
    spec = read(Path(__file__).resolve().parents[1] / "assets" / "origin-cuag.json")
    for sheet in cfg["figures"]:
        panels = sheet["panels"] = [p.copy() for p in sheet["panels"]]
        explicit = {}
        for field in ("project", "profile", "journal", "request"):
            explicit.update(cfg.get(field, {}))
            explicit.update(sheet.get(field, {}))
        layout = spec["defaults"].copy()
        ids = [p["id"] for p in panels]
        for prefix, rule in spec["figures"].items():
            cells = "".join(rule["rows"])
            expected = [prefix + c for c in dict.fromkeys(cells)]
            if ids != expected or explicit.get("columns", 3) != 3:
                continue
            if any(
                p.get("break_before")
                or p.get("span", cells.count(key[-1])) != cells.count(key[-1])
                for p, key in zip(panels, ids)
            ):
                continue
            for p in panels:
                letter = p["id"][-1]
                p.setdefault("label", letter)
                p.setdefault("span", cells.count(letter))
            layout.update({k: v for k, v in rule.items() if k != "rows"})
            break
        layout["columns"] = min(
            layout["columns"], sum(p.get("span", 1) for p in panels)
        )
        if "gap" in explicit:
            layout.pop("column_gaps", None)
        if "row_gap" in explicit:
            layout.pop("row_pitch", None)
        if "aspect" in explicit and "frame_width" not in explicit:
            layout.pop("frame_width", None)
        if "width" not in explicit:
            layout["width"] = min(
                layout["width"],
                explicit.get("page", layout["page"])[0] - 2 * explicit.get("margin", 0),
            )
        # User/project/journal fields retain their original provenance.
        sheet["layout_defaults"] = {
            k: v for k, v in layout.items() if k not in explicit
        }
    return cfg, {k: v for k, v in preset.items() if k != "colors"}


def options(config, page, panels):
    # Prefer observed source sizes. Without physical constraints, derive a working
    # canvas from the actual graph pages. Never assume a paper or journal size.
    units = sum(i.get("span", 1) for i in panels)
    cols = math.ceil(math.sqrt(units))
    settings = {}
    for key in ("project", "profile", "journal", "request"):
        settings[key] = config.get(key, {}) | page.get(key, {})
    settings["layout_defaults"] = page.get("layout_defaults", {})
    chosen, _ = resolve(settings)
    cols = chosen.get("columns", cols)
    sizes = [
        [i["layer_mm"][1] * s / (i["frame"][3] - i["frame"][1]) for s in i["size"]]
        for i in panels
    ]
    width = median(p[0] for p in sizes) * cols
    height = median(p[1] for p in sizes) * math.ceil(units / cols)
    inset = 2 * chosen.get("margin", 0)
    if "frame_width" in chosen or "frame_height" in chosen:
        ratio = chosen.get("aspect", median(geometry(p)[0] for p in panels))
        fw = chosen.get("frame_width", chosen.get("frame_height", 0) * ratio)
        fh = chosen.get("frame_height", fw / ratio)
        width = max(width, fw * cols * 1.6)
        height = max(height, fh * len(panels) * 1.6)
    if "width" in chosen:
        if "frame_height" not in chosen and "frame_width" not in chosen:
            height *= chosen["width"] / width
        width = chosen["width"]
    return resolve(
        settings, {"page": [width + inset, chosen.get("height", height) + inset]}
    )


def fit_template(sheet):
    """Relax inherited dimensions only when real labels or a higher priority limit require it."""
    opts = sheet["options"]
    source = sheet["decision_sources"]
    if not sheet.get("layout_defaults"):
        return
    for fields in (("column_gaps", "row_pitch"), ("frame_width", "frame_height")):
        try:
            plan(sheet["panels"], opts)
            return
        except ValueError as exc:
            if not str(exc).startswith("No fit."):
                raise
        for key in fields:
            if source.get(key) == "layout_defaults":
                sheet.setdefault("relaxed_defaults", {})[key] = opts.pop(key)
                source.pop(key)
    plan(sheet["panels"], opts)


def redraw(op, items, settings):
    from origin_native import measure, reframe, reopen, verify_table

    # Fit again after a changed native aspect, including ink from labels/colorbars.
    for attempt in range(5):
        result = plan(items, settings)
        changed = False
        for item in items:
            key = item["id"]
            frame = result["frames"][key]
            ratio = frame[2] / frame[3]
            if abs(geometry(item)[0] / ratio - 1) <= 0.0008:
                continue
            if "image" in item:
                continue
            if attempt == 4:
                raise ValueError(f"{key}: layout did not converge")
            path = item["_project"]
            g = reopen(op, path, item["graph"])
            reframe(op, g, ratio)
            if not op.save(str(path)):
                raise ValueError("Origin reframe save failed")
            g = reopen(op, path, item["graph"])
            item.update(measure(op, g, item["_png"], item.get("layer", 0)))
            if "numbers_sha256" in item["check"]:
                verify_table(op, item["_source"], item)
            changed = True
        if not changed:
            return result


def transfer(graph, slide, item, state):
    seq = ctypes.windll.user32.GetClipboardSequenceNumber
    for _ in range(3):
        before = seq()
        if state[0] is not None and state[0] != before:
            raise RuntimeError("Clipboard changed outside this build")
        graph.copy_page("OLE", ratio=100)
        time.sleep(0.32)
        if seq() == before:
            continue
        state[0] = seq()
        shape = slide.Shapes.PasteSpecial(10).Item(1)
        if shape.Type != 7 or "Origin" not in shape.OLEFormat.ProgID:
            raise ValueError("Origin embedding failed")
        w, h = item["size"]
        if abs(shape.Width / shape.Height * h / w - 1) < 0.005:
            return shape
        shape.Delete()
    raise RuntimeError("No matching Origin graph on clipboard")


def clipboard_snapshot():
    # Eagerly copy common by-value formats. An IDataObject proxy can point back
    # to the current clipboard and recurse on OleFlushClipboard.
    import win32clipboard as cb

    formats = [cb.CF_UNICODETEXT, cb.CF_DIB] + [
        cb.RegisterClipboardFormat(n)
        for n in ("HTML Format", "Rich Text Format", "PNG")
    ]
    cb.OpenClipboard()
    try:
        return {
            fmt: cb.GetClipboardData(fmt)
            for fmt in formats
            if cb.IsClipboardFormatAvailable(fmt)
        }
    finally:
        cb.CloseClipboard()


def restore(snapshot, sequence):
    import win32clipboard as cb

    if not snapshot:
        return
    try:
        cb.OpenClipboard()
        try:
            if ctypes.windll.user32.GetClipboardSequenceNumber() == sequence:
                cb.EmptyClipboard()
                for fmt, value in snapshot.items():
                    cb.SetClipboardData(fmt, value)
        finally:
            cb.CloseClipboard()
    except cb.error:
        print("Warning: could not restore clipboard")


def publish(op, folder, sheets):
    import win32com.client as wc
    from origin_native import reopen

    app = wc.Dispatch("PowerPoint.Application")
    pages = [p["options"]["page"] for p in sheets]
    if any(p != pages[0] for p in pages):
        raise ValueError("PowerPoint needs a common page size. Build separate decks.")
    doc = app.Presentations.Add(False)
    path = folder / "figures.pptx"
    seq = ctypes.windll.user32.GetClipboardSequenceNumber
    original = seq()
    state = [original]
    clip = {}
    try:
        clip = clipboard_snapshot()
        doc.PageSetup.SlideWidth, doc.PageSetup.SlideHeight = [x * PT for x in pages[0]]
        for i, sheet in enumerate(sheets, 1):
            slide = doc.Slides.Add(i, 12)
            opts = sheet["options"]
            tops = {}
            for item in sheet["panels"]:
                _, y, _, h = sheet["layout"]["frames"][item["id"]]
                tops[y] = min(tops.get(y, y), y - geometry(item)[1][1] * h)
            for j, item in enumerate(sheet["panels"]):
                key = item["id"]
                frame = sheet["layout"]["frames"][key]
                x, y, w, h = frame
                if "image" in item:
                    # Explicit microscopy or supplied artwork. No generated graph substitutes.
                    iw, ih = item["size"]
                    ratio = min(w / iw, h / ih)
                    box = [
                        x + (w - iw * ratio) / 2,
                        y + (h - ih * ratio) / 2,
                        iw * ratio,
                        ih * ratio,
                    ]
                    shape = slide.Shapes.AddPicture(
                        str(item["_source"]), False, True, *[a * PT for a in box]
                    )
                else:
                    g = reopen(op, item["_project"], item["graph"])
                    shape = transfer(g, slide, item, state)
                    box = place(item, frame)
                    shape.LockAspectRatio = -1
                    shape.Height = box[3] * PT
                    shape.Left, shape.Top = box[0] * PT, box[1] * PT
                    actual = shape.Width / PT
                    if abs(actual - box[2]) > 0.005 * box[2]:
                        raise ValueError(f"{key}: wrong pasted width")
                shape.Name = key
                item["page_box_mm"] = box
                if opts.get("labels", True):
                    font = opts.get("label_pt", 9)
                    text = item.get("label", chr(97 + j) if j < 26 else str(j + 1))
                    y0 = tops[y]
                    tag = slide.Shapes.AddTextbox(
                        1, x * PT, y0 * PT - font * 1.4, w * PT, font * 1.4
                    )
                    tag.Name = key + "_label"
                    tf = tag.TextFrame
                    tf.AutoSize = 0
                    tf.MarginLeft = tf.MarginRight = tf.MarginTop = tf.MarginBottom = 0
                    tf.TextRange.Text = text
                    tf.TextRange.Font.Name = opts.get("font", "Arial")
                    tf.TextRange.Font.Size = font
                    tf.TextRange.Font.Bold = -1
                    if "label_offset" in opts:
                        dx, dy = opts["label_offset"]
                        tag.Width = max(font, tf.TextRange.BoundWidth + 1)
                        tag.Left = (x + dx) * PT - tag.Width / 2
                        tag.Top = (y + dy) * PT - tag.Height / 2
                        tf.TextRange.ParagraphFormat.Alignment = 2
                        tf.VerticalAnchor = 3
                    if (
                        tf.TextRange.BoundWidth > w * PT
                        or tf.TextRange.BoundHeight > font * 1.45
                    ):
                        raise ValueError(f"{key}: label overflows reserved area")
        doc.SaveAs(str(path), 24)
    finally:
        doc.Saved = True
        doc.Close()
        if state[0] != original:
            restore(clip, state[0])
    from origin_package import repair_preview_ids

    repair_preview_ids(path)
    rows = scan(path)
    expected = {
        f"{i}/{p['id']}"
        for i, s in enumerate(sheets, 1)
        for p in s["panels"]
        if "image" not in p
    }
    if set(rows) != expected:
        raise ValueError("Embedded panel mismatch")
    fresh = app.Presentations.Open(str(path), True, False, False)
    try:
        for i, sheet in enumerate(sheets, 1):
            slide = fresh.Slides(i)
            slide.Export(str(folder / f"page-{i}.png"), "PNG", 2200)
            for item in sheet["panels"]:
                key = item["id"]
                if "image" not in item:
                    if slide.Shapes(key).Type != 7:
                        raise ValueError("Lost editable object")
                    item["embedded"] = rows[f"{i}/{key}"]
    finally:
        fresh.Close()


def check_render(sheet, preview):
    import numpy as np
    from PIL import Image

    with Image.open(preview) as im:
        mask = np.asarray(im.convert("RGB")).min(axis=2) < 228
    ph, pw = mask.shape
    w, h = sheet["options"]["page"]
    for item in sheet["panels"]:
        if "image" in item:
            continue
        x, y, a, b = sheet["layout"]["frames"][item["id"]]
        l, t, r, d = [
            round(z)
            for z in (x * pw / w, y * ph / h, (x + a) * pw / w, (y + b) * ph / h)
        ]

        # Record missing edges (including intentional open axes), never claim a pass.
        def edge(plane, start, end, col):
            band = plane[start + 3 : end - 3, max(0, col - 3) : col + 4]
            return bool(band.size and band.mean(axis=0).max() > 0.65)

        item["edges_ltrb"] = [
            edge(mask, t, d, l),
            edge(mask.T, l, r, t),
            edge(mask, t, d, r),
            edge(mask.T, l, r, d),
        ]
        if not mask[t:d, l:r].any():
            raise ValueError(f"Blank plot {item['id']}")


def build(config, folder):
    import originpro as op
    from origin_native import measure, prepare
    from PIL import Image

    config, folder = Path(config).resolve(), Path(folder).resolve()
    cfg = read(config)
    sheets = cfg["figures"]
    if not sheets or not all(s["panels"] for s in sheets):
        raise ValueError("No panels")
    preset = config.parent / cfg.get(
        "preset", Path.home() / ".codex/chart-presets/electrodesk.json"
    )
    defaults = read(preset) if preset.is_file() else {}
    if "preset" in cfg and not defaults:
        raise ValueError("Missing preset")
    folder.mkdir(parents=True, exist_ok=False)
    dump(folder / "request.json", cfg)
    cfg, defaults = apply_template(cfg, defaults)
    sheets = cfg["figures"]
    project_dir = folder / "projects"
    project_dir.mkdir()
    all_ids = set()
    try:
        op.set_show(False)
        for sheet in sheets:
            items = sheet["panels"]
            opts, _ = resolve(
                {
                    k: cfg.get(k, {}) | sheet.get(k, {})
                    for k in (
                        "layout_defaults",
                        "project",
                        "profile",
                        "journal",
                        "request",
                    )
                }
            )
            for item in items:
                key = item["id"]
                if not re.fullmatch(r"[\w-]{1,80}", key) or key.lower() in all_ids:
                    raise ValueError("Provide unique short panel IDs")
                all_ids.add(key.lower())
                src = (
                    config.parent / item.get("image", item.get("source", ""))
                ).resolve()
                item["_source"] = src
                item["source_sha256"] = digest(src.read_bytes())
                if "image" in item:
                    with Image.open(src) as im:
                        w, h = im.size
                    item.update(
                        size=[w, h],
                        frame=[0, 0, w, h],
                        ink=[0, 0, w, h],
                        layer_mm=[w * 25.4 / 300, h * 25.4 / 300],
                    )
                    continue
                project = project_dir / f"panel_{key}.opju"
                item["_project"], item["_png"] = project, project.with_suffix(".png")
                appearance = opts | (
                    {"colors": item["colors"]} if "colors" in item else {}
                )
                g, item["check"] = prepare(op, item, src, project, appearance, defaults)
                item.update(measure(op, g, item["_png"], item.get("layer", 0)))
            sheet["options"], sheet["decision_sources"] = options(cfg, sheet, items)
        if all(sheet["decision_sources"]["page"] == "measured" for sheet in sheets):
            common = list(
                map(max, zip(*(sheet["options"]["page"] for sheet in sheets)))
            )
            for sheet in sheets:
                sheet["options"]["page"] = common
        for sheet in sheets:
            fit_template(sheet)
            opts = sheet["options"]
            if opts.get("labels", True) and "label_pt" not in opts:
                preliminary = plan(sheet["panels"], opts | {"labels": False})
                ticks = [
                    item["tick_pt"] * preliminary["layer_height"] / item["layer_mm"][1]
                    for item in sheet["panels"]
                    if item.get("tick_pt", 0) > 0
                ]
                if ticks:
                    opts["label_pt"] = round(1.2 * median(ticks), 1)
                    sheet["decision_sources"]["label_pt"] = (
                        "estimated from final tick labels"
                    )
            sheet["layout"] = redraw(op, sheet["panels"], opts)
            for item in sheet["panels"]:
                if "image" in item:
                    continue
                item["project"] = item["_project"].relative_to(folder).as_posix()
                item["project_sha256"] = digest(item["_project"].read_bytes())
                tick = (
                    item["tick_pt"]
                    * sheet["layout"]["layer_height"]
                    / item["layer_mm"][1]
                )
                item["estimated_tick_pt"] = tick
                if tick < sheet["options"].get("min_tick_pt", 0):
                    raise ValueError(
                        f"{item['id']}: estimated final tick {tick:.2f} pt below minimum"
                    )
        publish(op, folder, sheets)
        for i, sheet in enumerate(sheets, 1):
            check_render(sheet, folder / f"page-{i}.png")
            for item in sheet["panels"]:
                if digest(item["_source"].read_bytes()) != item["source_sha256"]:
                    raise ValueError("Source changed during build")
                for k in ("_project", "_source", "_png"):
                    item.pop(k, None)
        dump(
            folder / "index.json",
            dict(
                figures=sheets,
                activation="not tested",
                edit_writeback="not tested",
                source_base=str(config.parent),
            ),
        )
    finally:
        op.exit()


def inventory(project):
    """List graph names, layers and dataset references in a disposable project."""
    import shutil
    import tempfile

    import originpro as op

    if project.suffix.lower() not in (".opj", ".opju"):
        raise ValueError("Expected .opj or .opju")
    found = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / project.name
        shutil.copyfile(project, path)
        try:
            op.set_show(False)
            op.new()
            if not op.open(str(path)):
                raise ValueError("Origin could not open the project copy")
            for g in op.graph_list("p"):
                g.activate()
                layers = []
                for index, l in enumerate(g):
                    l.activate()
                    record = dict(layer=index, plots=[p.name for p in l.plot_list()])
                    if op.lt_float("layer.unit") != 7:
                        op.lt_exec("layer.unit=1;")
                        record["layer_percent"] = [
                            op.lt_float("layer." + k)
                            for k in ("left", "top", "width", "height")
                        ]
                        record["tick_pt"] = op.lt_float("layer.x.label.pt")
                    layers.append(record)
                found.append(dict(graph=g.name, layers=layers))
        finally:
            op.exit()
    return found


def compare(before, after):
    a, b = scan(before), scan(after)
    return {
        key: ["added"]
        if key not in a
        else ["removed"]
        if key not in b
        else [
            k
            for k in ("contents_sha256", "emf_sha256", "ole_sha256", "progId", "box_mm")
            if a[key][k] != b[key][k]
        ]
        for key in sorted(a.keys() | b.keys())
    }


def recover(folder, output):
    """Reopen only our own trusted embedded projects and compare with source values."""
    from zipfile import ZipFile

    import numpy as np
    import originpro as op
    from origin_native import recover_table, reopen
    from origin_package import contents

    folder, output = folder.resolve(), output.resolve()
    report = read(folder / "index.json")
    deck = folder / "figures.pptx"
    rows = scan(deck)
    output.mkdir(parents=True, exist_ok=False)
    checks = {}
    try:
        op.set_show(False)
        with ZipFile(deck) as z:
            for i, sheet in enumerate(report["figures"], 1):
                for p in sheet["panels"]:
                    if "image" in p:
                        continue
                    name = p["id"]
                    if not re.fullmatch(r"[\w-]{1,80}", name):
                        raise ValueError("Invalid panel name")
                    key = f"{i}/{name}"
                    row = rows[key]
                    if row["contents_sha256"] != p["embedded"]["contents_sha256"]:
                        raise ValueError(
                            f"{key}: changed after build, review version before recovery"
                        )
                    project = output / f"embedded_{name}.opju"
                    binary = contents(z.read(row["ole"]))
                    if not binary.startswith(b"CPYUA"):
                        raise ValueError("Unsupported Origin storage")
                    with project.open("xb") as saved:
                        saved.write(binary)
                    if "numbers_sha256" not in p["check"]:
                        checks[key] = (
                            "stream extracted, external graph datasets unverified"
                        )
                        continue
                    src = Path(report["source_base"]) / p["source"]
                    if digest(src.read_bytes()) != p["source_sha256"]:
                        raise ValueError(f"{key}: source changed")
                    reopen(op, project, p["graph"])
                    data = recover_table(op, src, p)
                    np.savetxt(
                        output / f"values_{name}.csv", data, delimiter=",", fmt="%.17g"
                    )
                    checks[key] = dict(compared=int(data.size), equal=True)
        dump(output / "verification.json", checks)
    finally:
        op.exit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name, args in [
        ("inventory", "project"),
        ("compare", "before after"),
        ("build", "config folder"),
        ("recover", "folder output"),
        ("inspect", "pptx"),
        ("replace", "base donor pairs output"),
    ]:
        p = sub.add_parser(name)
        if name == "replace":
            p.add_argument("--donor-box", action="store_true")
        for field in args.split():
            p.add_argument(field, type=Path)
    a = parser.parse_args()
    if a.action == "inventory":
        print(json.dumps(inventory(a.project), ensure_ascii=False, indent=2))
    elif a.action == "compare":
        print(json.dumps(compare(a.before, a.after), ensure_ascii=False, indent=2))
    elif a.action == "build":
        build(a.config, a.folder)
    elif a.action == "recover":
        recover(a.folder, a.output)
    elif a.action == "inspect":
        print(json.dumps(scan(a.pptx), indent=2, ensure_ascii=False))
    else:
        if a.output.suffix.lower() != ".pptx":
            parser.error("Provide a new .pptx path")
        result = replace(
            a.base, a.donor, read(a.pairs), a.output, donor_box=a.donor_box
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
