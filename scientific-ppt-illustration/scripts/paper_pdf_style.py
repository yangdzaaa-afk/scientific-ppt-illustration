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
        role_fonts = {"caption": Counter(), "heading": Counter(), "body": Counter()}
        figure_roles = {"caption": Counter(), "heading": Counter(), "body": Counter()}
        figure_fonts = {"caption": Counter(), "heading": Counter(), "body": Counter()}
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
            image_rects = [pymupdf.Rect(item["bbox"]) for item in page.get_image_info()]
            drawings = page.get_drawings()
            drawing_boxes = [item["rect"] for item in drawings if not item["rect"].is_empty]
            vector_box = pymupdf.Rect(drawing_boxes[0]) if drawing_boxes else None
            for box in drawing_boxes[1:]:
                vector_box |= box
            vector_fraction = (
                vector_box.get_area() / (rect.width * rect.height)
                if vector_box
                else 0
            )
            if vector_fraction < 0.05 or vector_fraction > 0.8:
                vector_box = None
            elif vector_box is not None:
                vector_box.x0 = max(rect.x0, vector_box.x0 - 8)
                vector_box.y0 = max(rect.y0, vector_box.y0 - 8)
                vector_box.x1 = min(rect.x1, vector_box.x1 + 8)
                vector_box.y1 = min(rect.y1, vector_box.y1 + 8)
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
                center = pymupdf.Point((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
                in_figure = any(image.contains(center) for image in image_rects) or (
                    vector_box is not None and vector_box.contains(center)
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
                    role_fonts[role][
                        (family, round(span["size"], 1), bool(span["flags"] & 16))
                    ] += max(1, len(span["text"].strip()))
                    if in_figure:
                        figure_roles[role][round(span["size"], 1)] += max(
                            1, len(span["text"].strip())
                        )
                        figure_fonts[role][
                            (family, round(span["size"], 1), bool(span["flags"] & 16))
                        ] += max(1, len(span["text"].strip()))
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
            "text_role_fonts": {
                role: [
                    {
                        "family": family,
                        "size_pt": size,
                        "bold": bold,
                        "text_weight": count,
                    }
                    for (family, size, bold), count in values.most_common(12)
                ]
                for role, values in role_fonts.items()
            },
            "figure_text_role_sizes": {
                role: [
                    {"size_pt": size, "text_weight": count}
                    for size, count in values.most_common(8)
                ]
                for role, values in figure_roles.items()
            },
            "figure_text_role_fonts": {
                role: [
                    {
                        "family": family,
                        "size_pt": size,
                        "bold": bold,
                        "text_weight": count,
                    }
                    for (family, size, bold), count in values.most_common(12)
                ]
                for role, values in figure_fonts.items()
            },
            "text_colors": [
                {"color": value, "text_weight": count}
                for value, count in colors.most_common(12)
            ],
            "vector_colors": [
                {"color": value, "path_weight": count}
                for value, count in vector_colors.most_common(12)
            ],
            "pages": page_rows,
            "scope": (
                "PDF layout cues only; confirm selected figures visually before reuse"
            ),
        }
    finally:
        doc.close()


def origin_profile(report):
    """Translate observed PDF text into conservative Origin type metrics."""
    sizes = report.get("figure_text_role_sizes", {})
    body = [row["size_pt"] for row in sizes.get("body", [])]
    heading = [row["size_pt"] for row in sizes.get("heading", [])]
    fonts = report.get("figure_text_role_fonts", {})
    candidates = [row for role in ("body", "heading") for row in fonts.get(role, [])]
    profile = {}
    if candidates:
        profile["font"] = max(candidates, key=lambda row: row["text_weight"])["family"]
    if body:
        profile["tick_pt"] = float(median(body))
    if heading:
        profile["title_pt"] = float(median(heading))
    elif body:
        profile["title_pt"] = float(median(body) * 1.2)
    return profile


def load_origin_style(path, pages=None):
    report = extract(path, pages=pages)
    profile = origin_profile(report)
    return profile, {
        "source": report["source"],
        "pages": report["analyzed_pages"],
        "applied": profile,
        "scope": (
            report["scope"]
            if profile
            else "No extractable text inside figure regions; project defaults retained"
        ),
    }


def apply_to_request(config, path):
    """Apply an explicitly selected PDF as inherited Origin typography."""
    selected = config.get("learn_pages")
    if selected is not None and (
        not isinstance(selected, list)
        or not selected
        or any(type(page) is not int or page < 1 for page in selected)
        or len(set(selected)) != len(selected)
    ):
        raise ValueError("learn_pages must contain unique 1-based page numbers")
    observed, evidence = load_origin_style(
        path, pages=None if selected is None else [page - 1 for page in selected]
    )
    config["profile"] = observed | config.get("profile", {})
    config["learned_pdf_style"] = evidence
    config.pop("learn_pages", None)
    return config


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
