# SPDX-License-Identifier: MIT
"""Batch VESTA views of supplied slabs, editable PowerPoint plates and SI copies."""

import argparse
import json
import math
import re
import subprocess
import time
from time import perf_counter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from periodic_structure import parse_poscar
from PIL import Image, ImageChops


def display_xyz(data, focus, right=None):
    """Choose periodic images only along a/b, never change the source POSCAR."""
    structure = parse_poscar(data)
    sites = structure.sites
    coords = [list(s.fractional) for s in sites]
    if focus:
        for axis in (0, 1):
            values = sorted(
                c[axis] % 1 for c, s in zip(coords, sites) if s.element in focus
            )
            if not values:
                raise ValueError("No matching focus elements")
            gap, left = max(
                (b - a, a) for a, b in zip(values, values[1:] + [values[0] + 1])
            )
            for c in coords:
                c[axis] = (c[axis] - left - gap / 2) % 1
    flip = 0
    if right:
        anchors = [c[0] for c, s in zip(coords, sites) if s.element == right]
        if len(anchors) != 1:
            raise ValueError("right_element requires one atom")
        if anchors[0] < 0.5:
            flip = 180
    lines = [str(len(sites)), "Display copy"]
    for c, s in zip(coords, sites):
        xyz = [sum(a * b for a, b in zip(c, col)) for col in zip(*structure.lattice)]
        lines.append(s.element + " " + " ".join(f"{v:.10f}" for v in xyz))
    return "\n".join(lines) + "\n", flip


def _host(exe, folder, commands, last):
    """Run a single GUI command queue. Never attach to an author's session."""
    import win32gui
    import win32process

    def windows():
        matches = []

        def collect(hwnd, _):
            title = win32gui.GetWindowText(hwnd)
            if title == "VESTA" or title.endswith(" - VESTA"):
                matches.append(
                    (win32process.GetWindowThreadProcessId(hwnd)[1], hwnd, title)
                )

        win32gui.EnumWindows(collect, None)
        return matches

    if windows():
        raise RuntimeError(
            "VESTA already open. Leave it untouched and retry when idle."
        )
    startup = subprocess.STARTUPINFO()
    startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    proc = subprocess.Popen(
        [str(exe), *commands],
        cwd=folder,
        startupinfo=startup,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 120
    try:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError("VESTA exited before export")
            if last.exists():
                try:
                    with Image.open(last) as im:
                        im.verify()
                    return
                except (OSError, SyntaxError):
                    pass
            time.sleep(0.1)
        raise TimeoutError("VESTA export timed out")
    finally:
        if proc.poll() is None:
            for pid, hwnd, title in windows():
                if pid == proc.pid and title.startswith("vsi_"):
                    win32gui.PostMessage(hwnd, 16, 0, 0)
            proc.wait(timeout=10)


def _trim(path, hide_axes):
    with Image.open(path) as original:
        image = original.convert("RGB")
    w, h = image.size
    diff = ImageChops.difference(image, Image.new("RGB", image.size, "white"))
    if hide_axes:
        # Remove only a detached lower-left axis key, never mask the slab.
        y = round(0.78 * h)
        x = round(0.22 * w)
        key = diff.crop((0, y, x, h)).getbbox()
        if key:
            l, t, r, b = key
            if not (
                0 < l < r < x
                and 0 < t < b < h - y
                and r - l < 0.15 * w
                and b - t < 0.16 * h
            ):
                raise ValueError("Model overlaps axis region. Increase width_angstrom.")
            patch = image.crop((l, y + t, r, y + b))
            colors = [c for _, c in patch.getcolors(patch.width * patch.height)]
            # An axis pointing at the viewer can be a dark dot behind its letter.
            primaries = [
                max((c[i] for c in colors if sum(c) - c[i] < 100), default=0)
                for i in range(3)
            ]
            if not (
                min(primaries) > 120
                and sorted(primaries)[1] > 190
                and any(max(c) < 35 for c in colors)
            ):
                raise ValueError("Unrecognized axis key. Use hide_axes=false.")
            diff.paste(0, (0, y, x, h))
            image.paste("white", (0, y, x, h))
    box = diff.getbbox()
    if not box or box[0] == 0 or box[1] == 0 or box[2] == w or box[3] == h:
        raise ValueError("Blank or clipped view. Increase width_angstrom.")
    return image, box


def _export_views(exe, folder, items, width, scale):
    """Queue each batch in one private VESTA window."""
    for start in range(0, len(items), 32):
        group = items[start : start + 32]
        args = []
        for item in group:
            stem = item["stem"]
            xyz = folder / f"{stem}.xyz"
            model = folder / f"{stem}.vesta"
            source = str(xyz if xyz.exists() else model)
            args.extend(["-open", source])
            if xyz.exists():
                z, x = item["angles_zx"]
                args.extend(["-rotate_z", str(z + item["flip"]), "-rotate_x", str(x)])
            png = folder / f"{stem}.png"
            args.extend(["-scale_width_to", str(width), "-flush"])
            if xyz.exists():
                args.extend(["-save", str(model)])
            args.extend(["-export_img", f"scale={scale}", str(png)])
            if item is not group[-1]:
                args.extend(["-close", source])
        _host(exe, folder, args, png)


def render(config, root, folder, items, previous=None):
    from collections import Counter
    from contextlib import nullcontext
    from hashlib import sha256

    from vesta_cache import key, record_view, renderer, reuse_view
    from vesta_native import palette, project

    exe = (root / config["vesta"]).resolve(strict=True)
    if exe.name.lower() != "vesta.exe":
        raise ValueError("Select VESTA.exe")
    source = root / config["source"]
    width = float(config["width_angstrom"])
    scale = config.get("scale", 3)
    if not 0 < width < 1e5 or type(scale) != int or not 1 <= scale <= 6:
        raise ValueError("Invalid width or scale")
    engine = renderer(exe)
    hide_axes = config.get("hide_axes", True)
    if type(hide_axes) is not bool:
        raise ValueError("hide_axes must be boolean")
    colors = palette(config.get("element_colors", {}))
    seen = set()
    changed = []
    with nullcontext(None) if source.is_dir() else ZipFile(source) as archive:
        counts = Counter(archive.namelist()) if archive else None
        for i, item in enumerate(items, 1):
            name = item["file"]
            if archive:
                info = archive.getinfo(name)
                if info.file_size > 2000000 or counts[name] != 1:
                    raise ValueError("Oversized or ambiguous member")
                raw = archive.read(info)
            else:
                path = (source / name).resolve(strict=True)
                path.relative_to(source.resolve())
                if path.stat().st_size > 2000000:
                    raise ValueError("Oversized structure")
                raw = path.read_bytes()
            stem = f"vsi_{i:03}"
            item["stem"] = stem
            item["view_settings"] = {
                "width_angstrom": width,
                "scale": scale,
                "hide_axes": hide_axes,
                "engine": engine,
            }
            sites = palette(item.get("site_colors", {}), sites=True)
            if Path(name).suffix.lower() == ".vesta":
                if any(
                    config.get(k) for k in ("focus_elements", "right_element")
                ) or any(
                    map(float, item.get("rotate_zx", config.get("rotate_zx", [0, 0])))
                ):
                    raise ValueError(
                        "VESTA projects use their saved orientation. Omit wrapping and rotation."
                    )
                data, present = project(raw, colors, sites)
                path = folder / f"{stem}.vesta"
                identity = key(
                    "project-1",
                    engine,
                    sha256(data).hexdigest(),
                    width,
                    scale,
                    hide_axes,
                )
            else:
                xyz, flip = display_xyz(
                    raw, config.get("focus_elements"), config.get("right_element")
                )
                z, x = map(
                    float, item.get("rotate_zx", config.get("rotate_zx", [0, 0]))
                )
                if not all(map(math.isfinite, (z, x))):
                    raise ValueError("Invalid orientation")
                item.update(flip=flip, angles_zx=[z, x])
                data = xyz.encode("ascii")
                present = {line.split()[0] for line in xyz.splitlines()[2:]}
                selected = {el: c for el, c in colors.items() if el in present}
                path = folder / f"{stem}.xyz"
                identity = key(
                    engine,
                    sha256(data).hexdigest(),
                    z + flip,
                    x,
                    width,
                    scale,
                    hide_axes,
                )
                if selected or sites:
                    identity = key("styled-1", identity, selected, sites)
            seen.update(present)
            item["view_key"] = identity
            item["reused"] = reuse_view(folder, item, previous or {})
            if not item["reused"]:
                path.write_bytes(data)
                changed.append(item)
    if colors.keys() - seen:
        raise ValueError(
            f"No matching element in batch: {sorted(colors.keys() - seen)}"
        )
    _export_views(exe, folder, changed, width, scale)
    repaint = []
    for item in changed:
        stem = item["stem"]
        path = folder / f"{stem}.vesta"
        model = path.read_bytes()
        if not model.startswith(b"#VESTA_FORMAT"):
            raise ValueError("Incomplete VESTA project")
        xyz = folder / f"{stem}.xyz"
        if xyz.exists():
            xyz.unlink()
            if colors or item.get("site_colors"):
                edited, _ = project(model, colors, item.get("site_colors"))
                if edited != model:
                    path.write_bytes(edited)
                    (folder / f"{stem}.png").unlink()
                    repaint.append(item)
    _export_views(exe, folder, repaint, width, scale)
    for item in changed:
        png = folder / (item["stem"] + ".png")
        im, box = _trim(png, hide_axes)
        item["viewport"] = im.size
        item["crop"] = box
        im.crop(box).save(png)
        record_view(folder, item)
    if len({item["viewport"] for item in items}) != 1:
        raise ValueError("VESTA viewport changed during batch")


def _label(slide, name, value, x, y, w, h, size, bold):
    from native_scripts import scientific_segments
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
    from pptx.util import Mm, Pt

    shape = slide.shapes.add_textbox(Mm(x), Mm(y), Mm(w), Mm(h))
    shape.name = name
    frame = shape.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = False
    p = frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    for text, level in scientific_segments(value):
        run = p.add_run()
        run.text = text
        run.font.name = "Arial"
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor(24, 32, 42)
        if level:
            run._r.get_or_add_rPr().set("baseline", str(level))


def layout(pages, folder, deck=None, columns=2, after_slide=None, *, align="center"):
    if align not in ("center", "bottom"):
        raise ValueError("align must be center or bottom")
    from pptx import Presentation
    from pptx.util import Mm

    prs = Presentation(deck)
    if any(
        slide.name in {"Figure " + p["figure"] for p in pages} for slide in prs.slides
    ):
        raise ValueError("Duplicate named figure in PPTX")
    rows = max(math.ceil(len(page["panels"]) / columns) for page in pages)
    if deck is None:
        prs.slide_width = Mm(180)
        prs.slide_height = Mm(4 + rows * 51)
    width = prs.slide_width / 36000
    height = prs.slide_height / 36000
    factor = width / 180
    cell = 180 / columns
    step = (height / factor - 4) / rows
    items = [item for page in pages for item in page["panels"]]
    sizes = [(r - l, b - t) for l, t, r, b in (item["crop"] for item in items)]
    scale = min(
        (cell - 10) / max(w for w, h in sizes), (step - 9) / max(h for w, h in sizes)
    )
    if scale <= 0:
        raise ValueError("Choose fewer rows or a taller slide")
    blank = min(prs.slide_layouts, key=lambda layout: len(layout.placeholders))
    tallest = max(h for w, h in sizes) * scale
    for page in pages:
        slide = prs.slides.add_slide(blank)
        page["slide"] = len(prs.slides)
        slide.name = "Figure " + page["figure"]
        page.update(
            page_mm=[width, height], letter_pt=11 * factor, label_pt=10 * factor
        )
        n = len(page["panels"])
        top = (height / factor - math.ceil(n / columns) * step) / 2
        for i, item in enumerate(page["panels"]):
            row, col = divmod(i, columns)
            count = min(columns, n - row * columns)
            cx = 90 + (col - (count - 1) / 2) * cell
            y = top + row * step
            l, t, r, b = item["crop"]
            w, h = (r - l) * scale, (b - t) * scale
            prefix = page["figure"] + "." + chr(97 + i)
            center_y = y + (step - 7 - h) / 2
            if align == "bottom":
                center_y += (tallest - h) / 2

            def box(*values):
                return [v * factor for v in values]

            boxes = item["boxes_mm"] = {
                "model": box(cx - w / 2, center_y, w, h),
                "letter": box(cx - cell / 2, y, 7, 6),
                "label": box(cx - cell / 2 + 1, y + step - 7, cell - 2, 6),
            }
            position = [Mm(v) for v in boxes["model"]]
            pic = slide.shapes.add_picture(
                str(folder / (item["stem"] + ".png")), *position
            )
            pic.name = prefix + ".model"
            _label(
                slide,
                prefix + ".letter",
                chr(97 + i),
                *boxes["letter"],
                page["letter_pt"],
                True,
            )
            _label(
                slide,
                prefix + ".label",
                item["label"],
                *boxes["label"],
                page["label_pt"],
                False,
            )
    if after_slide is not None:
        previous = len(prs.slides) - len(pages)
        if type(after_slide) != int or not 0 <= after_slide <= previous:
            raise ValueError("Invalid slide insertion position")
        ids = prs.slides._sldIdLst
        for i, node in enumerate(list(ids)[previous:]):
            ids.remove(node)
            ids.insert(after_slide + i, node)
            pages[i]["slide"] = after_slide + i + 1
    path = folder / "SI_Figures.pptx"
    prs.save(path)
    return path


def insert_si(pages, folder, si=None, before=None):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm, Pt
    from native_scripts import scientific_segments

    doc = Document(si)
    captions = {
        m[1].casefold()
        for p in doc.paragraphs
        if (m := re.match(r"^\s*(?:Figure|Fig\.)\s+(\w+)[.:]", p.text, re.IGNORECASE))
    }
    if any(p["figure"].casefold() in captions for p in pages):
        raise ValueError("Duplicate SI caption. Choose explicit unused numbers.")
    anchor = None
    if before:
        matches = [p for p in doc.paragraphs if p.text.strip() == before]
        if len(matches) != 1:
            raise ValueError("SI insertion paragraph must be unique")
        anchor = matches[0]
    section = doc.sections[-1]
    if anchor is not None:
        section_index = 0
        for para in doc.paragraphs:
            if para._p is anchor._p:
                break
            if para._p.pPr is not None and para._p.pPr.sectPr is not None:
                section_index += 1
        section = doc.sections[section_index]
    width = min(
        Mm(170), section.page_width - section.left_margin - section.right_margin
    )
    available = (
        section.page_height - section.top_margin - section.bottom_margin - Mm(25)
    )
    if width <= 0 or available <= 0:
        raise ValueError("No room for an SI plate")

    def paragraph():
        return (
            anchor.insert_paragraph_before()
            if anchor is not None
            else doc.add_paragraph()
        )

    for i, page in enumerate(pages):
        p = paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fmt = p.paragraph_format
        fmt.page_break_before = bool(si or i)
        fmt.keep_with_next = True
        fmt.space_before = fmt.space_after = Pt(0)
        fmt.line_spacing = 1.0
        png = folder / f"page-{page['slide']}.png"
        with Image.open(png) as im:
            placed = min(width, int(available * im.width / im.height))
        pic = p.add_run().add_picture(str(png), width=placed)
        pic._inline.docPr.set("name", "Figure " + page["figure"])
        p = paragraph()
        p.paragraph_format.keep_together = True
        p.paragraph_format.keep_with_next = False
        p.paragraph_format.space_before = Pt(5)
        p.paragraph_format.line_spacing = 1.1
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        prefix = p.add_run("Figure " + page["figure"] + ". ")
        prefix.bold = True
        for text, level in scientific_segments(page["caption"]):
            run = p.add_run(text)
            if level:
                if level < 0:
                    run.font.subscript = True
                else:
                    run.font.superscript = True
        for run in p.runs:
            run.font.name = "Times New Roman"
            run.font.size = Pt(11)
    if anchor is not None:
        anchor.paragraph_format.page_break_before = True
    doc.save(folder / "SI.docx")


def build(config, output, *, reuse=None, renderer="powerpoint", width_px=4200):
    from vesta_cache import export_plates, sources

    started = perf_counter()
    config = Path(config).resolve()
    root = config.parent
    cfg = json.loads(config.read_text(encoding="utf-8-sig"))
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if (
        type(width_px) != int
        or not 200 <= width_px <= 12000
        or renderer not in ("direct", "powerpoint")
    ):
        raise ValueError("Expected a renderer and a plate width of 200..12000 pixels")
    views, plates = sources(reuse)
    pages = cfg["pages"]
    columns = cfg.get("columns", 2)
    if type(columns) != int or not 1 <= columns <= 4 or not pages:
        raise ValueError("Supply pages and 1-4 columns")
    if len({p["figure"].casefold() for p in pages}) != len(pages):
        raise ValueError("Duplicate figure identifier")
    for p in pages:
        if (
            not p["figure"].strip()
            or not p["caption"].strip()
            or not 1 <= len(p["panels"]) <= 26
        ):
            raise ValueError("Each page needs a figure number, caption and 1-26 panels")
    items = [x for p in pages for x in p["panels"]]
    if any(not x["label"].strip() for x in items):
        raise ValueError("Supply each label")
    deck = root / cfg["pptx"] if cfg.get("pptx") else None
    si = root / cfg["si"] if cfg.get("si") else None
    output.parent.mkdir(parents=True, exist_ok=True)
    validated = perf_counter()
    with TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp) / "plates"
        folder.mkdir()
        render(cfg, root, folder, items, views)
        rendered = perf_counter()
        path = layout(
            pages,
            folder,
            deck,
            columns,
            cfg.get("after_slide"),
            align=cfg.get("align", "center"),
        )
        laid_out = perf_counter()
        reused_pages = export_plates(
            path, folder, pages, plates, deck, width_px, renderer=renderer
        )
        exported = perf_counter()
        insert_si(pages, folder, si, cfg.get("before"))
        inserted = perf_counter()
        (folder / "layout.json").write_text(
            json.dumps(pages, ensure_ascii=False, indent=2), encoding="utf8"
        )
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        folder.rename(output)
    published = perf_counter()
    return {
        "figures": len(pages),
        "renderer": renderer,
        "models": len(items),
        "reused_models": sum(p["reused"] for p in items),
        "reused_pages": reused_pages,
        "output": str(output),
        "timing_ms": {
            "validate": round((validated - started) * 1000, 3),
            "render": round((rendered - validated) * 1000, 3),
            "layout": round((laid_out - rendered) * 1000, 3),
            "export": round((exported - laid_out) * 1000, 3),
            "si": round((inserted - exported) * 1000, 3),
            "publish": round((published - inserted) * 1000, 3),
            "total": round((published - started) * 1000, 3),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--reuse",
        type=Path,
        help="Previous local output with unchanged renderer and fonts",
    )
    parser.add_argument(
        "--renderer",
        choices=("powerpoint", "direct"),
        default="powerpoint",
        help="direct exports white plates and vector labels without Office",
    )
    parser.add_argument("--width-px", type=int, default=4200)
    args = parser.parse_args()
    print(
        json.dumps(
            build(
                args.config,
                args.output,
                reuse=args.reuse,
                renderer=args.renderer,
                width_px=args.width_px,
            )
        )
    )
