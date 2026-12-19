# SPDX-License-Identifier: MIT
"""Extract compact publication-scale typography and layout cues from a paper PDF."""

import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

import pymupdf

CAPTION = re.compile(
    r"^\s*(?:(?:fig(?:ure)?|scheme|table|图|表)\s*[.．]?\s*S?\s*[\dIVX一二三四五六七八九十]|(?:supplementary|extended data)\s+fig)",
    re.IGNORECASE,
)
NUMBER = re.compile(
    r"^[+−–-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+−-]?\d+|[×x]10[+−-]?\d+)?[%°]?$"
)


def color(value):
    return f"#{value & 0xFFFFFF:06X}"


def pdf_color(value):
    if isinstance(value, int):
        return color(value)
    if not value:
        return None
    if len(value) == 1:
        value = value * 3
    return "#" + "".join(
        f"{max(0, min(255, round(channel * 255))):02X}" for channel in value[:3]
    )


def weighted_median(counts):
    # Keep an observed size, weighted by the amount of supporting text.
    remaining = sum(counts.values())
    for size, n in sorted(counts.items()):
        remaining -= 2 * n
        if remaining <= 0:
            return size


def style(span):
    family = re.sub(r"^[A-Z]{6}\+", "", span["font"])
    family = re.sub(
        r"[-,](?:Bold|Italic|Regular|Roman|Oblique).*$", "", family, flags=re.IGNORECASE
    )
    family = {
        "ArialMT": "Arial",
        "TimesNewRomanPSMT": "Times New Roman",
        "TimesNewRomanPS": "Times New Roman",
        "HelveticaNeue": "Helvetica Neue",
    }.get(family, family)
    return family, round(span["size"], 1), bool(span["flags"] & 16)


def fraction(box, rect):
    return [
        round(v, 4)
        for v in (
            box.x0 / rect.width,
            box.y0 / rect.height,
            box.width / rect.width,
            box.height / rect.height,
        )
    ]


def regions(page, rect, images, vector_colors):
    """Keep nearby strokes together without bridging distinct panels or page rules."""
    strokes = []
    drawings = page.get_cdrawings()
    for path in drawings:
        for key in ("fill", "color"):
            c = pdf_color(path.get(key))
            if c:
                vector_colors[c] += 1
        r = pymupdf.Rect(path["rect"])
        if (
            r.width > 0.92 * rect.width
            or r.height > 0.88 * rect.height
            or r.get_area() > 0.7 * rect.get_area()
        ):
            continue
        if r.width >= 24 or r.height >= 24:
            # Expand hairlines slightly: PyMuPDF treats zero-height Rects as empty.
            strokes.append({"rect": r + (-0.1, -0.1, 0.1, 0.1)})
    boxes = [pymupdf.Rect(img["bbox"]) for img in images]
    if strokes:
        boxes.extend(
            page.cluster_drawings(
                clip=rect, drawings=strokes, x_tolerance=2, y_tolerance=2
            )
        )
    return len(drawings), [
        box
        for box in boxes
        if box.width >= 36
        and box.height >= 24
        and box.width < 0.93 * rect.width
        and box.height < 0.9 * rect.height
        and box.get_area() < 0.7 * rect.get_area()
    ]


def figure_labels(lines, boxes):
    """Require repeated numeric labels aligned along the same local axis."""
    matched = {}
    for frame in boxes:
        candidates = []
        ticks = {}
        for index, (text, box, vertical, spans) in enumerate(lines):
            size = max(s["size"] for s in spans)
            if (
                not 2 <= size <= 28
                or len(text) > 62
                or len(text.split()) > 9
                or text.endswith(("。", "."))
            ):
                continue
            cx, cy = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
            numeric = bool(NUMBER.fullmatch(text.replace(" ", "")))
            sides = []
            if frame.x0 - size <= cx <= frame.x1 + size:
                sides.extend(
                    [("bottom", cy - frame.y1, cx), ("top", frame.y0 - cy, cx)]
                )
            if frame.y0 - size <= cy <= frame.y1 + size:
                sides.extend(
                    [("left", frame.x0 - cx, cy), ("right", cx - frame.x1, cy)]
                )
            for side, distance, along in sides:
                if numeric and -1.8 * size <= distance <= 3 * size:
                    ticks.setdefault(side, []).append((index, distance, along, size))
                elif not numeric and -size <= distance <= 6 * size:
                    horizontal = side in ("bottom", "top")
                    if vertical == horizontal:
                        continue
                    middle = (
                        (frame.x0 + frame.x1) / 2
                        if horizontal
                        else (frame.y0 + frame.y1) / 2
                    )
                    span = frame.width if horizontal else frame.height
                    if (
                        abs(along - middle) < 0.22 * span
                        and (box.height if vertical else box.width) < 1.18 * span
                        and len(text) >= 2
                    ):
                        candidates.append((index, side, distance, abs(along - middle)))
        for side, items in ticks.items():
            group = [
                row
                for row in items
                if any(
                    abs(row[1] - other[1]) < max(row[3], other[3])
                    and abs(row[2] - other[2]) > max(row[3], other[3]) * 1.2
                    for other in items
                )
            ]
            if not group:
                continue
            for index, *_ in group:
                matched[index] = "tick"
            outer = max(row[1] for row in group)
            titles = [
                (d, offset, index)
                for index, key, d, offset in candidates
                if key == side and d > outer + 2
            ]
            if titles:
                matched[min(titles)[-1]] = "axis_title"
    return matched


def font_rows(counter, limit):
    return [
        {"family": family, "size_pt": size, "bold": bold, "text_weight": weight}
        for (family, size, bold), weight in counter.most_common(limit)
    ]


def role_report(fonts):
    sizes = {}
    for name, rows in fonts.items():
        weights = Counter()
        for (_, size, _), weight in rows.items():
            weights[size] += weight
        sizes[name] = [
            {"size_pt": size, "text_weight": weight}
            for size, weight in weights.most_common(12)
        ]
    return sizes, {name: font_rows(values, 12) for name, values in fonts.items()}


def extract(path, *, pages=None, include_samples=True):
    path = Path(path)
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    fonts = Counter()
    colors = Counter()
    vector_colors = Counter()
    roles = {k: Counter() for k in ("caption", "heading", "body")}
    figure_roles = {
        k: Counter() for k in ("caption", "heading", "body", "tick", "axis_title")
    }
    page_rows = []
    page_sizes = Counter()
    with pymupdf.open(path) as doc:
        selected = list(range(doc.page_count)) if pages is None else list(pages)
        if not selected or min(selected) < 0 or max(selected) >= doc.page_count:
            raise ValueError("Page selection is empty or outside the PDF")
        for index in selected:
            page = doc[index]
            # Text and drawing bboxes use the unrotated page coordinates.
            rect = page.rect * page.derotation_matrix
            page_sizes[round(rect.width, 1), round(rect.height, 1)] += 1
            images = page.get_image_info()
            count, boxes = regions(page, rect, images, vector_colors)
            blocks = page.get_text(
                "dict", flags=pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_IMAGES
            )["blocks"]
            size_counts = Counter()
            text_blocks = []
            for block in blocks:
                lines = []
                for line in block.get("lines", []):
                    spans = [
                        s
                        for s in line["spans"]
                        if s["text"].strip() and s.get("alpha", 255) > 0
                    ]
                    if not spans:
                        continue
                    text = "".join(s["text"] for s in spans).strip()
                    lines.append(
                        (
                            text,
                            pymupdf.Rect(line["bbox"]),
                            abs(line["dir"][1]) > 0.75,
                            spans,
                        )
                    )
                    for s in spans:
                        weight = len(s["text"].strip())
                        key = style(s)
                        fonts[key] += weight
                        colors[color(s["color"])] += weight
                        size_counts[key[1]] += weight
                if lines:
                    text_blocks.append((pymupdf.Rect(block["bbox"]), lines))
            typical = weighted_median(size_counts) or 10
            samples = []
            captions = []
            eligible = []
            for box, lines in text_blocks:
                text = " ".join(line[0] for line in lines)
                size = max(s["size"] for *_, spans in lines for s in spans)
                caption = CAPTION.match(text)
                role = (
                    "caption"
                    if caption
                    else "heading"
                    if size >= 1.16 * typical and box.y0 < rect.height * 0.38
                    else "body"
                )
                for line in lines:
                    for s in line[3]:
                        roles[role][style(s)] += len(s["text"].strip())
                    if (
                        not caption
                        and not CAPTION.match(line[0])
                        and (len(text) <= 96 or NUMBER.fullmatch(line[0]))
                    ):
                        eligible.append(line)
                if include_samples:
                    if caption and len(captions) < 12:
                        captions.append(text[:180])
                    if len(samples) < 120:
                        samples.append(
                            {
                                "role": role,
                                "box_fraction": fraction(box, rect),
                                "text_sample": text[:180],
                            }
                        )
            found = figure_labels(eligible, boxes)
            for i, role in found.items():
                spans = eligible[i][3]
                principal = max(s["size"] for s in spans)
                for s in spans:
                    if s["size"] >= 0.85 * principal:
                        figure_roles[role][style(s)] += len(s["text"].strip())
            if include_samples:
                page_rows.append(
                    {
                        "page": index + 1,
                        "size_pt": [round(rect.width, 2), round(rect.height, 2)],
                        "text_block_count": len(text_blocks),
                        "figure_caption_samples": captions,
                        "text_blocks": samples,
                        "vector_path_count": count,
                        "embedded_image_count": len(images),
                        "image_box_fractions": [
                            fraction(pymupdf.Rect(i["bbox"]), rect) for i in images[:24]
                        ],
                        "figure_box_fractions": [fraction(b, rect) for b in boxes[:24]],
                        "figure_role_counts": dict(Counter(found.values())),
                    }
                )
        total = doc.page_count

    role_sizes, role_fonts = role_report(roles)
    figure_sizes, figure_fonts = role_report(figure_roles)
    return {
        "source": {"name": path.name, "sha256": digest.hexdigest()},
        "page_count": total,
        "analyzed_pages": [i + 1 for i in selected],
        "common_page_sizes_pt": [
            {"width": w, "height": h, "count": n}
            for (w, h), n in page_sizes.most_common(8)
        ],
        "font_styles": font_rows(fonts, 24),
        "text_role_sizes": role_sizes,
        "text_role_fonts": role_fonts,
        "figure_text_role_sizes": figure_sizes,
        "figure_text_role_fonts": figure_fonts,
        "text_colors": [
            {"color": v, "text_weight": n} for v, n in colors.most_common(12)
        ],
        "vector_colors": [
            {"color": v, "path_weight": n} for v, n in vector_colors.most_common(12)
        ],
        "pages": page_rows,
        "scope": "Publication-scale labels inferred from local axis geometry. Confirm ambiguous panel layouts.",
    }


def origin_profile(report):
    """Return observed print sizes only. These are never source graph point sizes."""
    sizes = report.get("figure_text_role_sizes", {})
    fonts = report.get("figure_text_role_fonts", {})
    families = Counter()
    result = {}
    for role, key in (("tick", "tick_pt"), ("axis_title", "title_pt")):
        weights = Counter()
        for row in sizes.get(role, []):
            weights[row["size_pt"]] += row["text_weight"]
        if weights:
            result[key] = float(weighted_median(weights))
        for row in fonts.get(role, []):
            if re.fullmatch(r"[\w .-]+", row["family"]):
                families[row["family"]] += row["text_weight"]
    if families:
        result["font"] = families.most_common(1)[0][0]
    return result


def load_origin_style(path, pages=None):
    report = extract(path, pages=pages, include_samples=False)
    observed = origin_profile(report)
    return observed, {
        "source": report["source"],
        "pages": report["analyzed_pages"],
        "observed": observed,
        "scope": report["scope"]
        if observed
        else "No reliable figure-axis text found, project defaults retained.",
    }


def apply_to_request(config, path):
    """Inherit the family directly and keep print sizes separate until placement."""
    selected = config.get("learn_pages")
    if selected is not None and (
        not isinstance(selected, list)
        or not selected
        or any(type(p) is not int or p < 1 for p in selected)
        or len(set(selected)) != len(selected)
    ):
        raise ValueError("learn_pages must contain unique 1-based page numbers")
    observed, evidence = load_origin_style(
        path, pages=None if selected is None else [p - 1 for p in selected]
    )
    family = {"font": observed["font"]} if "font" in observed else {}
    metrics = {k: v for k, v in observed.items() if k != "font"}
    config["profile"] = family | config.get("profile", {})
    if metrics:
        config["publication_pt"] = metrics | config.get("publication_pt", {})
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
