# SPDX-License-Identifier: MIT
"""Extract a compact, reusable typography and page-style profile from a paper PDF."""

import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median

import pymupdf

CAPTION = re.compile(r"^\s*(?:fig(?:ure)?|scheme|table)\s*[\dIVX]", re.IGNORECASE)


def color(value):
    return f"#{value & 0xFFFFFF:06X}"


def pdf_color(value):
    if isinstance(value, int):
        return color(value)
    if value is None or not value:
        return None
    return "#" + "".join(
        f"{max(0, min(255, round(channel * 255))):02X}" for channel in value[:3]
    )


def extract(path, *, pages=None):
    path = Path(path)
    raw = path.read_bytes()
    doc = pymupdf.open(stream=raw, filetype="pdf")
    try:
        selected = list(range(doc.page_count)) if pages is None else list(pages)
        if not selected or min(selected) < 0 or max(selected) >= doc.page_count:
            raise ValueError("Page selection is empty or outside the PDF")
        fonts = Counter()
        colors = Counter()
        vector_colors = Counter()
        roles = {"caption": Counter(), "heading": Counter(), "body": Counter()}
        page_rows = []
        page_sizes = Counter()
        all_sizes = [
            span["size"]
            for page_index in selected
            for block in doc[page_index].get_text("dict")["blocks"]
            if block.get("type") == 0
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if span.get("text", "").strip()
        ]
        typical_size = median(all_sizes) if all_sizes else 10
        for index in selected:
            page = doc[index]
            rect = page.rect
            page_sizes[(round(rect.width, 1), round(rect.height, 1))] += 1
            page_dict = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
            spans = []
            blocks = []
            for block in page_dict["blocks"]:
                if block.get("type") != 0:
                    continue
                block_spans = [
                    span
                    for line in block.get("lines", [])
                    for span in line.get("spans", [])
                    if span.get("text", "").strip()
                ]
                if not block_spans:
                    continue
                text = " ".join(s["text"].strip() for s in block_spans)
                box = block["bbox"]
                size = max(s["size"] for s in block_spans)
                role = (
                    "caption"
                    if CAPTION.match(text)
                    else "heading"
                    if box[1] < rect.height * 0.38 and size >= 1.16 * typical_size
                    else "body"
                )
                for span in block_spans:
                    family = re.sub(
                        r"[-,](?:Bold|Italic|Regular|Roman).*$", "", span["font"]
                    )
                    row = (family, round(span["size"], 1), bool(span["flags"] & 16))
                    fonts[row] += max(1, len(span["text"].strip()))
                    colors[color(span["color"])] += max(1, len(span["text"].strip()))
                    roles[role][round(span["size"], 1)] += max(
                        1, len(span["text"].strip())
                    )
                    spans.append(span)
                blocks.append(
                    {
                        "role": role,
                        "box_fraction": [
                            round(box[0] / rect.width, 4),
                            round(box[1] / rect.height, 4),
                            round((box[2] - box[0]) / rect.width, 4),
                            round((box[3] - box[1]) / rect.height, 4),
                        ],
                        "text_sample": text[:180],
                    }
                )
            drawings = page.get_drawings()
            for drawing in drawings:
                for key in ("fill", "color"):
                    value = pdf_color(drawing.get(key))
                    if value is not None:
                        vector_colors[value] += 1
            images = page.get_image_info(xrefs=True)
            page_rows.append(
                {
                    "page": index + 1,
                    "size_pt": [round(rect.width, 2), round(rect.height, 2)],
                    "text_block_count": len(blocks),
                    "figure_caption_samples": [
                        b["text_sample"] for b in blocks if b["role"] == "caption"
                    ][:12],
                    "text_blocks": blocks[:120],
                    "vector_path_count": len(drawings),
                    "embedded_image_count": len(images),
                    "image_box_fractions": [
                        [
                            round(i["bbox"][0] / rect.width, 4),
                            round(i["bbox"][1] / rect.height, 4),
                            round((i["bbox"][2] - i["bbox"][0]) / rect.width, 4),
                            round((i["bbox"][3] - i["bbox"][1]) / rect.height, 4),
                        ]
                        for i in images[:24]
                    ],
                }
            )
        font_rows = [
            {"family": family, "size_pt": size, "bold": bold, "text_weight": count}
            for (family, size, bold), count in fonts.most_common(24)
        ]
        role_rows = {
            role: [
                {"size_pt": size, "text_weight": count}
                for size, count in values.most_common(8)
            ]
            for role, values in roles.items()
        }
        return {
            "source": {"name": path.name, "sha256": sha256(raw).hexdigest()},
            "page_count": doc.page_count,
            "analyzed_pages": [i + 1 for i in selected],
            "common_page_sizes_pt": [
                {"width": w, "height": h, "count": n}
                for (w, h), n in page_sizes.most_common(8)
            ],
            "font_styles": font_rows,
            "text_role_sizes": role_rows,
            "text_colors": [
                {"color": value, "text_weight": count}
                for value, count in colors.most_common(12)
            ],
            "vector_colors": [
                {"color": value, "path_weight": count}
                for value, count in vector_colors.most_common(12)
            ],
            "pages": page_rows,
            "scope": "PDF layout cues only; confirm selected figures visually before reuse",
        }
    finally:
        doc.close()


def parse_pages(value):
    result = []
    for token in value.split(","):
        ends = token.split("-", 1)
        first = int(ends[0])
        last = int(ends[-1])
        if first < 1 or last < first:
            raise argparse.ArgumentTypeError("Use positive page numbers or ranges")
        result.extend(range(first - 1, last))
    return sorted(set(result))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--pages", type=parse_pages, help="1-based pages, for example 2-4,8"
    )
    args = parser.parse_args(argv)
    report = extract(args.pdf, pages=args.pages)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    print(f"{len(report['analyzed_pages'])} pages -> {args.output}")


if __name__ == "__main__":
    main()
