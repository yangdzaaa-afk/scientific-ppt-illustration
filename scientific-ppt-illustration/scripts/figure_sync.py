# SPDX-License-Identifier: MIT
"""Review named PowerPoint slides beside Word originals, then build a pinned candidate."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from PIL import Image
from pptx import Presentation

from office_text import aspect_mismatch, edit_text
from powerpoint_visual_review import review
from word_figure_image import _check_working_copy, _select


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def identify(text):
    match = re.fullmatch(r"(Figure|Scheme|Fig\.?|图)\s*([1-9][0-9]*)", text.strip(), re.I)
    if match:
        return ("Scheme" if match[1].lower() == "scheme" else "Figure") + " " + match[2]


def bindings(doc, deck, labels, *, presentation=None):
    names = [identify(label) for label in labels]
    if not names or None in names or len(set(names)) != len(names):
        raise ValueError("Specify unique full labels, never a subpanel as a complete figure")
    slides = list((presentation if presentation is not None else Presentation(deck)).slides)
    rows = []
    with ZipFile(doc) as z:
        _check_working_copy(z)
        for name in names:
            ids = [i for i, slide in enumerate(slides, 1) if identify(slide.name) == name]
            if len(ids) != 1:
                raise ValueError(f"Need one saved slide named {name}, not an inferred page number")
            kind, num = name.split()
            item = _select(z, num, scheme=kind == "Scheme")
            if not item["original_part"].lower().endswith(".png"):
                raise ValueError("Only PNG-to-PNG synchronization is supported")
            rows.append(dict(item, label=name, slide=ids[0], objects=len(slides[ids[0]-1].shapes)))
    for key in ("original_part", "drawing"):
        if len({r[key] for r in rows}) != len(rows):
            raise ValueError("Shared artwork needs separate review")
    return rows


def previews(path, prefix, regions):
    with Image.open(path) as im:
        if im.format != "PNG":
            raise ValueError("Expected a genuine PNG")
        im.load()
        for i, box in enumerate(regions):
            l, t, r, b = box
            if not (0 <= l < r <= 1 and 0 <= t < b <= 1):
                raise ValueError("Expected normalized left,top,right,bottom")
            im.crop((l*im.width, t*im.height, r*im.width, b*im.height)).save(
                path.parent / f"{prefix}-roi-{i+1}.png")
        return list(im.size)


def check_aspects(rows, sizes):
    problems, compatible = [], []
    for row, size in zip(rows, sizes, strict=True):
        if aspect_mismatch(row["size"], size):
            ow, oh = row["size"]
            nw, nh = size
            delta = abs(nw * oh - nh * ow) / (nh * ow)
            problems.append(f"{row['label']}（第{row['slide']}页，Word {ow}×{oh}，PPT {nw}×{nh}，偏差 {delta:.2%}）")
        else:
            compatible.append(row["label"])
    if problems:
        subset = ("可单独审阅比例相符的 " + "、".join(compatible) + "。" if compatible else "")
        raise ValueError("宽高比偏差超过 0.5%，无法在原框无失真换图：" + "；".join(problems) +
                         "。本批保留原图，不自动拉伸或裁剪。请按原图比例制作对应图后重试。" + subset)


def prepare(doc, deck, labels, folder, regions):
    pins = [digest(doc), digest(deck)]
    presentation = Presentation(deck)
    rows = bindings(doc, deck, labels, presentation=presentation)
    widths = {}
    with ZipFile(doc) as z:
        for row in rows:
            with Image.open(BytesIO(z.read(row["original_part"]))) as original:
                widths[row["slide"]] = max(1800, original.width)
                row["dpi"] = original.info.get("dpi")
                row["size"] = list(original.size)
    # Match the host export dimensions. Do not request approval for a batch
    # that cannot pass the same pixel-aspect guard in the Word writer.
    w, h = presentation.slide_width, presentation.slide_height
    if not w or not h:
        raise ValueError("Missing slide dimensions")
    check_aspects(rows, [(width, max(1, round(width * h / w))) for width in widths.values()])
    folder.mkdir(parents=True, exist_ok=False)
    host = review(deck, folder / "slides", page_widths=widths)
    if host.get("source_sha256") != pins[1] or host.get("visual_export") != "pass" or "error" in host:
        raise ValueError(host.get("error", "Private PowerPoint verification failed"))
    # Validate actual exports too, before DPI changes or receipt publication.
    sizes = []
    for row in rows:
        with Image.open(folder / "slides" / f"page-{row['slide']}.png") as image:
            sizes.append(image.size)
    check_aspects(rows, sizes)
    with ZipFile(doc) as z:
        for row in rows:
            i = row["slide"]
            old, new = folder / f"old-{i}.png", folder / "slides" / f"page-{i}.png"
            old.write_bytes(z.read(row["original_part"]))
            row["before_px"] = previews(old, old.stem, regions)
            # Word reports crop points in the source image's physical units.
            # Preserve the intrinsic dimensions as well as the drawing XML.
            with Image.open(new) as rendered:
                dpi = row["dpi"] or (96, 96)
                adjusted = tuple(d * n / o for d,n,o in zip(dpi, rendered.size, row["size"]))
                options = {"dpi": adjusted} if row["dpi"] or list(rendered.size) != row["size"] else {}
                pixels = rendered.copy()
                pixels.info.pop("dpi", None)
            pixels.save(new, **options)
            row["after_px"] = previews(new, new.stem, regions)
            row["replacement_sha256"] = digest(new)
    if pins != [digest(doc), digest(deck)]:
        raise ValueError("Inputs changed during review")
    record = dict(pins=pins, rows=rows, regions=regions, visual_status="unconfirmed",
                  host=host, scope="Saved files only. Inspect full images and paired ROIs before approval.")
    receipt = folder / "review.json"
    receipt.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")
    return dict(review_sha256=digest(receipt), labels=[r["label"] for r in rows],
                visual_status="unconfirmed", review=str(receipt))


def candidate(doc, deck, labels, folder, approval):
    raw = (folder / "review.json").read_bytes()
    if sha256(raw).hexdigest() != approval:
        raise ValueError("Review fingerprint changed")
    record = json.loads(raw)
    rows = bindings(doc, deck, labels)
    result = folder / "candidate.docx"
    if result.exists() or len(rows) != len(record["rows"]):
        raise ValueError("Expected a new candidate and the exact reviewed scope")
    with TemporaryDirectory(dir=folder) as td:
        root = Path(td)
        snap = root / "input.docx"
        snap.write_bytes(doc.read_bytes())
        if [digest(snap), digest(deck)] != record["pins"]:
            raise ValueError("Saved versions changed")
        specs, expected = [], {}
        for row, signed in zip(rows, record["rows"], strict=True):
            if any(signed[k] != v for k, v in row.items()):
                raise ValueError("Figure binding changed")
            name = f"page-{row['slide']}.png"
            image = root / name
            image.write_bytes((folder / "slides" / name).read_bytes())
            if digest(image) != signed["replacement_sha256"]:
                raise ValueError("Reviewed render changed")
            expected[row["original_part"]] = digest(image)
            specs.append(dict(name=row["drawing"], source=str(image), expected_sha256=row["original_image_sha256"]))
        stage = root / result.name
        edit_text(snap, {"images": specs}, stage)
        with ZipFile(snap) as old, ZipFile(stage) as new:
            if set(old.namelist()) != set(new.namelist()):
                raise ValueError("Package structure changed")
            for part in old.namelist():
                if part in expected:
                    if sha256(new.read(part)).hexdigest() != expected[part]:
                        raise ValueError("Unexpected saved image")
                elif part != "docProps/core.xml" and old.read(part) != new.read(part):
                    raise ValueError("Non-target content changed")
        if [digest(doc), digest(deck)] != record["pins"]:
            raise ValueError("Inputs changed before publication")
        os.link(stage, result)
    return dict(candidate=str(result), sha256=digest(result), verified_images=len(expected),
                document_xml="byte-identical", word_render="unconfirmed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doc", type=Path, required=True)
    parser.add_argument("--deck", type=Path, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--label", action="append", required=True)
    parser.add_argument("--roi", action="append", default=[])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--allow-host", action="store_true")
    mode.add_argument("--approved-review")
    a = parser.parse_args()
    args = (a.doc.resolve(), a.deck.resolve(), a.label, a.folder.resolve())
    if args[0].suffix.lower() != ".docx" or args[1].suffix.lower() != ".pptx":
        parser.error("Supply one saved DOCX and one trusted PPTX")
    try:
        if a.allow_host:
            report = prepare(*args, [list(map(float, v.split(","))) for v in a.roi] or
                             [[0, 0, .55, .55], [.45, 0, 1, .55], [0, .45, .55, 1], [.45, .45, 1, 1]])
        else:
            if a.roi:
                parser.error("ROI selection belongs to review only")
            report = candidate(*args, a.approved_review)
        print(json.dumps(report, ensure_ascii=False))
    except (ValueError, OSError, KeyError) as error:
        parser.error(str(error))
