# SPDX-License-Identifier: MIT
"""Locate and compare explicitly numbered items in exported manuscript PDFs."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

import pymupdf

from paper_pdf_style import regions


LABEL = re.compile(
    r"^\s*(?P<kind>fig(?:ure)?|table|scheme|equation|图|表)\.?\s*"
    r"(?P<id>S?\d+(?:[.-]\d+)*[A-Za-z]?)\s*[.．:：–—]\s*(?P<title>\S.*)$",
    re.I,
)
KIND = {"fig": "figure", "图": "figure", "表": "table"}


def _key(kind, number):
    label = kind.casefold()
    return f"{KIND.get(label, label)} {number.casefold()}"


def _box(rect):
    return [round(v, 3) for v in rect]


def _candidates(caption, page, figures, family, neighbours):
    compare = []
    for box, source in figures:
        span = min(caption.x1, box.x1) - max(caption.x0, box.x0)
        if span <= 0 or span < min(caption.width, box.width) * 0.4:
            continue
        if box.y1 <= caption.y0:
            gap, side = caption.y0 - box.y1, "above"
        elif box.y0 >= caption.y1:
            gap, side = box.y0 - caption.y1, "below"
        else:
            continue
        # Keep nearby alternatives visible. A table caption is usually above
        # its table, while artwork captions commonly follow the figure.
        fence = any(
            (
                box.y1 <= other.y0 <= caption.y0
                if side == "above"
                else caption.y1 <= other.y0 <= box.y0
            )
            and min(other.x1, box.x1) > max(other.x0, box.x0)
            for other in neighbours
        )
        if not fence and gap <= min(page.height / 12, 48):
            score = gap + (
                5 if side == ("above" if family == "table" else "below") else 0
            )
            compare.append(
                (
                    score,
                    {
                        "box_pt": _box(box),
                        "source": source,
                        "side": side,
                        "gap_pt": round(gap, 2),
                    },
                )
            )
    compare.sort(key=lambda pair: pair[0])
    return [r for _, r in compare]


def _deduplicate(images, artwork):
    results = [(r, "image") for r in images]
    for box in artwork:
        if box.get_area() and not any(
            (box & r).get_area() / max(box.get_area(), r.get_area()) > 0.94
            for r, _ in results
        ):
            results.append((box, "vectors"))
    return results


def _table_rules(page, caption, next_caption_y):
    lines = []
    for info in page.get_cdrawings():
        rule = pymupdf.Rect(info["rect"])
        if (
            caption.y1 <= rule.y0 < next_caption_y
            and rule.height <= 2.5
            and rule.width > 0
        ):
            lines.append(rule)
    joined = []
    for line in sorted(lines, key=lambda box: (round(box.y0, 1), box.x0)):
        if (
            joined
            and abs(line.y0 - joined[-1].y0) <= 0.3
            and -0.3 <= line.x0 - joined[-1].x1 <= 2
        ):
            old = joined[-1]
            joined[-1] = pymupdf.Rect(
                min(line.x0, old.x0),
                min(line.y0, old.y0),
                max(line.x1, old.x1),
                max(line.y1, old.y1),
            )
        else:
            joined.append(line)
    results = []
    for head in joined:
        if not (
            0 <= head.y0 - caption.y1 < 30
            and head.width >= 48
            and min(head.x1, caption.x1) > max(head.x0, caption.x0)
        ):
            continue
        matching = [
            tail
            for tail in joined
            if 12 < tail.y0 - head.y0 <= 300
            and abs(tail.x0 - head.x0) <= 2
            and abs(tail.x1 - head.x1) <= 2
        ]
        if matching:
            tail = matching[-1]
            rect = pymupdf.Rect(
                min(head.x0, tail.x0), head.y0, max(head.x1, tail.x1), tail.y1
            )
            results.append((rect, "table_rules"))
    return results


def locate(path, *, labels=None, pages=None):
    """Return caption coordinates and ranked neighbouring image/vector regions."""
    wanted = None if labels is None else {label.casefold() for label in labels}
    records = []
    with pymupdf.open(path) as doc:
        selected = range(1, len(doc) + 1) if pages is None else pages
        for number in selected:
            if type(number) is not int or not 1 <= number <= len(doc):
                raise ValueError("Supply existing one-based PDF pages")
            page = doc[number - 1]
            bound = page.rect * page.derotation_matrix
            captions = []
            for x0, y0, x1, y1, text, *_ in page.get_text(
                "blocks", flags=pymupdf.TEXTFLAGS_TEXT
            ):
                first = text.splitlines()[0] if text else ""
                match = LABEL.fullmatch(first)
                if match:
                    key = _key(match["kind"], match["id"])
                    captions.append(
                        (key, pymupdf.Rect(x0, y0, x1, y1), " ".join(text.split()))
                    )
            if not captions:
                continue
            info = page.get_image_info()
            images = [
                pymupdf.Rect(row["bbox"])
                for row in info
                if row["width"] >= 40 and row["height"] >= 40
            ]
            _, shapes = regions(page, bound, info, Counter())
            # regions includes raster boxes. Use containment deduplication to
            # keep the actual image classification when both refer to one box.
            art = _deduplicate(images, shapes)
            for key, box, caption in captions:
                if wanted is not None and key not in wanted:
                    continue
                kind = key.split()[0]
                neighbours = [other for _, other, _ in captions if other is not box]
                choices = art
                if kind == "table":
                    limit = min(
                        (other.y0 for other in neighbours if other.y0 > box.y1),
                        default=bound.y1,
                    )
                    choices = _table_rules(page, box, limit)
                elif kind == "equation":
                    choices = []
                records.append(
                    {
                        "label": key,
                        "page": number,
                        "caption": caption,
                        "caption_box_pt": _box(box),
                        "artwork_candidates": _candidates(
                            box, bound, choices, kind, neighbours
                        ),
                    }
                )
    return {
        "source_sha256": sha256(Path(path).read_bytes()).hexdigest(),
        "items": records,
        "missing": []
        if wanted is None
        else sorted(wanted - {r["label"] for r in records}),
    }


def _clip(page, coords):
    rect = pymupdf.Rect(coords)
    bound = page.rect * page.derotation_matrix
    if not rect.is_valid or rect.is_empty or not bound.contains(rect):
        raise ValueError("Clip must be inside the PDF page in unrotated points")
    # Clip text positions and rotation on an isolated page object.
    page.set_rotation(0)
    return rect


def export(path, page_number, coords, output):
    """Copy a rectangular region as a PDF, preserving accessible vector/text content."""
    output = Path(output)
    if output.suffix.lower() != ".pdf" or output.exists() or output.is_symlink():
        raise ValueError("Supply a new PDF output path")
    with pymupdf.open(path) as source, pymupdf.open() as target:
        if type(page_number) is not int or not 1 <= page_number <= len(source):
            raise ValueError("Supply an existing one-based PDF page")
        page = source[page_number - 1]
        clip = _clip(page, coords)
        sheet = target.new_page(width=clip.width, height=clip.height)
        sheet.show_pdf_page(sheet.rect, source, page_number - 1, clip=clip)
        with output.open("xb") as stream:
            stream.write(target.tobytes(garbage=4, deflate=True))


def compare(before, after, selection, revised):
    """Compare selected regions in two final PDFs, independent of pagination."""
    from PIL import Image, ImageChops, ImageStat

    def snapshot(filename, region):
        with pymupdf.open(filename) as doc:
            page_number, coords = region
            if type(page_number) is not int or not 1 <= page_number <= len(doc):
                raise ValueError("Supply an existing one-based PDF page")
            page = doc[page_number - 1]
            clip = _clip(page, coords)
            pix = page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2),
                clip=clip,
                alpha=False,
                colorspace=pymupdf.csRGB,
            )
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            text = " ".join(page.get_text("text", clip=clip).split())
            return image, text, [clip.width, clip.height]

    left, a, size_a = snapshot(before, selection)
    right, b, size_b = snapshot(after, revised)
    difference = ImageChops.difference(
        left.resize((512, 512), Image.Resampling.LANCZOS),
        right.resize((512, 512), Image.Resampling.LANCZOS),
    )
    return {
        "same_visible_text": a == b,
        "prior_text": a,
        "final_text": b,
        "size_pt": [[round(n, 3) for n in size] for size in (size_a, size_b)],
        "mean_rgb_difference": round(
            sum(ImageStat.Stat(difference).mean) / (255 * 3), 6
        ),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    loc = commands.add_parser("locate")
    loc.add_argument("pdf", type=Path)
    loc.add_argument("--label", action="append")
    loc.add_argument("--page", type=int, action="append")
    crop = commands.add_parser("export")
    crop.add_argument("pdf", type=Path)
    crop.add_argument("page", type=int)
    crop.add_argument("output", type=Path)
    crop.add_argument("--box", type=float, nargs=4, required=True)
    delta = commands.add_parser("compare")
    delta.add_argument("before", type=Path)
    delta.add_argument("after", type=Path)
    delta.add_argument("--before-region", nargs=5, type=float, required=True)
    delta.add_argument("--after-region", nargs=5, type=float, required=True)
    args = cli.parse_args()
    if args.command == "export":
        export(args.pdf, args.page, args.box, args.output)
        return
    if args.command == "locate":
        result = locate(args.pdf, labels=args.label, pages=args.page)
    else:
        a, b = args.before_region, args.after_region
        if a[0] % 1 or b[0] % 1:
            raise ValueError("Page numbers must be integers")
        result = compare(
            args.before, args.after, (int(a[0]), a[1:]), (int(b[0]), b[1:])
        )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
