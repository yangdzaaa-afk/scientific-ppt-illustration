# SPDX-License-Identifier: MIT
"""Print VESTA-only plates from their native geometry, without automating Office."""

import os
from pathlib import Path

PT = 72 / 25.4


def fonts():
    """Use installed Arial on Windows. PyMuPDF provides a portable fallback."""
    import pymupdf

    root = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    return tuple(
        pymupdf.Font(fontfile=str(root / file))
        if (root / file).is_file()
        else pymupdf.Font(fontname=name)
        for file, name in (("arial.ttf", "helv"), ("arialbd.ttf", "hebo"))
    )


def _text(writer, value, rect, size, font):
    from native_scripts import scientific_segments

    parts = []
    for segment, level in scientific_segments(value):
        actual = size * (0.68 if level else 1)
        width = font.text_length(segment, fontsize=actual)
        parts.append((segment, actual, width, size * (level or 0) / 100000))
    total = sum(w for _, _, w, _ in parts)
    if total > rect.width:
        raise ValueError(f"VESTA label exceeds the panel width: {value!r}")
    x = (rect.x0 + rect.x1 - total) / 2
    baseline = (rect.y0 + rect.y1) / 2 + 0.34 * size
    for segment, actual, width, offset in parts:
        writer.append((x, baseline - offset), segment, font=font, fontsize=actual)
        x += width


def export(page_spec, folder, width_px, faces):
    """A white paper plate only. Never render arbitrary author PPT contents."""
    import pymupdf
    from office_output import username

    def rect(box):
        x, y, w, h = box
        return pymupdf.Rect(x * PT, y * PT, (x + w) * PT, (y + h) * PT)

    base = folder / f"page-{page_spec['slide']}"
    width, height = page_spec["page_mm"]
    if width_px**2 * height / width > 70_000_000:
        raise ValueError("Excessive VESTA plate size")
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=width * PT, height=height * PT)
        writer = pymupdf.TextWriter(page.rect)
        for i, item in enumerate(page_spec["panels"]):
            boxes = item["boxes_mm"]
            path = folder / (item["stem"] + ".png")
            page.insert_image(rect(boxes["model"]), filename=str(path))
            _text(
                writer,
                chr(97 + i),
                rect(boxes["letter"]),
                page_spec["letter_pt"],
                faces[1],
            )
            _text(
                writer,
                item["label"],
                rect(boxes["label"]),
                page_spec["label_pt"],
                faces[0],
            )
        writer.write_text(page, color=(24 / 255, 32 / 255, 42 / 255))
        pdf.set_metadata(
            {"author": username(), "title": "Figure " + page_spec["figure"]}
        )
        pdf.subset_fonts()
        pdf.save(str(base.with_suffix(".pdf")), garbage=4, deflate=True)
    with pymupdf.open(base.with_suffix(".pdf")) as doc:
        page = doc[0]
        scale = width_px / page.rect.width
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
        dpi = round(width_px * 25.4 / width)
        pix.set_dpi(dpi, dpi)
        pix.save(str(base.with_suffix(".png")))
