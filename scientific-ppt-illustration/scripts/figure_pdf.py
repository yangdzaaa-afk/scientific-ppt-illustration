# SPDX-License-Identifier: MIT
"""Retain original raster detail in native PowerPoint figure exports."""

from collections import Counter
from io import BytesIO

import pymupdf
from origin_package import A, P, R, digest, relationships, xml
from paper_pdf_restore import compare_image, placements, replace_verified
from PIL import Image


def _picture(pic, *, namespace=P):
    """Allow only ordinary, uncropped, untransformed rectangular pictures."""
    fill = pic.find(namespace + "blipFill")
    shape = pic.find(namespace + "spPr")
    if fill is None or shape is None or pic.find(namespace + "style") is not None:
        return None
    if any(node.tag not in (A + "xfrm", A + "prstGeom") for node in shape):
        return None
    if (
        shape.find(A + "prstGeom") is None
        or shape.find(A + "prstGeom").get("prst") != "rect"
    ):
        return None
    transform = shape.find(A + "xfrm")
    if transform is None or transform.attrib:
        return None
    if any(node.tag not in (A + "blip", A + "stretch", A + "srcRect") for node in fill):
        return None
    crop = fill.find(A + "srcRect")
    if crop is not None and any(s != "0" for s in crop.attrib.values()):
        return None
    stretch = fill.find(A + "stretch/" + A + "fillRect")
    if stretch is None or any(s != "0" for s in stretch.attrib.values()):
        return None
    blip = fill.find(A + "blip")
    if (
        blip is None
        or len(blip)
        or R + "link" in blip.attrib
        or R + "embed" not in blip.attrib
    ):
        return None
    off, ext = transform.find(A + "off"), transform.find(A + "ext")
    if off is None or ext is None:
        return None
    x, y, w, h = (
        int(v) / 12700
        for v in [off.get("x"), off.get("y"), ext.get("cx"), ext.get("cy")]
    )
    return blip.get(R + "embed"), (x, y, x + w, y + h)


def _matches(info, box):
    a, b, c, d, _, _ = info["transform"]
    if a <= 0 or d <= 0 or b or c:
        return False
    # Office rounds its PDF page size and drawing coordinates separately.
    return all(abs(v - t) < 0.16 for v, t in zip(info["bbox"], box, strict=True))


def _original(archive, part):
    if (
        not part.lower().endswith(".png")
        or archive.getinfo(part).file_size > 100_000_000
    ):
        raise ValueError("Not a bounded PNG")
    data = archive.read(part)
    image = Image.open(BytesIO(data))
    if (
        image.width * image.height > 50_000_000
        or image.getexif().get(274, 1) != 1
        or image.info.get("icc_profile")
        or getattr(image, "is_animated", False)
    ):
        raise ValueError("Image size, orientation or profile needs review")
    return data, image


def restore_pictures(pdf, archive, slide):
    """Return a verified PDF and an explicit result per top-level PPT picture."""
    pics = xml(archive, slide).findall(P + "cSld/" + P + "spTree/" + P + "pic")
    if not pics:
        return pdf, []
    rels = relationships(archive, slide)
    results = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        if (
            len(doc) != 1
            or doc.needs_pass
            or doc[0].rotation
            or doc.is_form_pdf
            or doc.get_sigflags() > 0
        ):
            raise ValueError("Expected a single plain PowerPoint figure page")
        original = placements(doc)
        counts = Counter(info["xref"] for _, _, info in original)
        candidates = []
        for pic in pics:
            identity = pic.find(P + "nvPicPr/" + P + "cNvPr")
            result = {
                "name": identity.get("name", "") if identity is not None else "",
                "status": "host",
            }
            results.append(result)
            plain = _picture(pic)
            if plain is None:
                result["reason"] = "crop, transform, style or non-standard picture"
                continue
            rid, box = plain
            target, kind = rels.get(rid, (None, None))
            if not target or kind != "image" or target not in archive.namelist():
                result["reason"] = "no embedded source"
                continue
            found = [(j, info) for _, j, info in original if _matches(info, box)]
            if len(found) != 1:
                result["reason"] = "no unique image at this position"
                continue
            j, info = found[0]
            candidates.append((j, info, target, result))

        boxes = Counter(j for j, *_ in candidates)
        updates = {}
        for j, info, target, result in candidates:
            xref = info["xref"]
            result["host_pixels"] = [info["width"], info["height"]]
            if boxes[j] != 1 or not xref or counts[xref] != 1:
                result["reason"] = "shared or ambiguous image"
                continue
            if (
                info["cs-name"] != "DeviceRGB"
                or doc.xref_get_key(xref, "Decode")[0] != "null"
            ):
                result["reason"] = "unverified color space or mapping"
                continue
            try:
                data, image = _original(archive, target)
                result["source_pixels"] = list(image.size)
                rms = compare_image(doc, xref, image, local_check=True)
            except (OSError, ValueError, Image.DecompressionBombError) as error:
                result["reason"] = str(error)
                continue
            updates[0, j] = data, image
            result.update(
                status="original",
                part=target,
                sha256=digest(data),
                max_channel_rms=round(rms, 3),
            )
        if not updates:
            return pdf, results
        revised, _ = replace_verified(doc, original, updates)
    return revised, results


def publication_page(raw, width_mm, author):
    """Apply one uniform scale to the native page without reflowing its objects."""
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(BytesIO(raw))
    if reader.is_encrypted or len(reader.pages) != 1:
        raise ValueError("Expected a single unencrypted PowerPoint export")
    writer = PdfWriter()
    page = writer.add_page(reader.pages[0])
    if page.rotation or page.mediabox.left or page.mediabox.bottom:
        raise ValueError("Unexpected PowerPoint page coordinates")
    page.scale_by(width_mm * 72 / 25.4 / float(page.mediabox.width))
    metadata = reader.metadata or {}
    writer.add_metadata(
        {
            "/Author": author,
            "/Creator": metadata.get("/Creator") or "Microsoft PowerPoint",
            "/Producer": metadata.get("/Producer") or "Microsoft PowerPoint",
        }
    )
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _measure(page):
    from paper_pdf_review import _image
    from paper_pdf_style import NUMBER

    sizes = Counter()
    numeric = Counter()
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                value = span["text"].strip()
                if not value:
                    continue
                pt = round(span["size"], 3)
                sizes[pt] += 1
                if NUMBER.fullmatch(value):
                    numeric[pt] += 1
    drawings = page.get_cdrawings()
    # PPI uses only the transform and dimensions. Avoid decoding and hashing
    # every high-resolution image a second time on each cached page.
    images = [_image({"xref": 0, **i}) for i in page.get_image_info()]
    return {
        "width_mm": round(page.rect.width * 25.4 / 72, 4),
        "height_mm": round(page.rect.height * 25.4 / 72, 4),
        "vector_paths": len(drawings),
        "stroke_pt": sorted(
            {round(d["width"], 3) for d in drawings if d.get("width") is not None}
        ),
        "text_sizes": [
            {"pt": size, "runs": n, "numeric": numeric[size]}
            for size, n in sorted(sizes.items())
        ],
        "images": [{"pixels": i["pixels"], "ppi": i["ppi"]} for i in images],
    }


def _raster(page, folder, formats, dpi, author):
    from PIL.PngImagePlugin import PngInfo

    w, h = (round(n * dpi / 72) for n in (page.rect.width, page.rect.height))
    if not w or not h or w * h > 70_000_000:
        raise ValueError("Excessive or empty raster dimensions")
    matrix = pymupdf.Matrix((w - 0.01) / page.rect.width, (h - 0.01) / page.rect.height)
    pix = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csRGB, alpha=False)
    if (pix.width, pix.height) != (w, h):
        raise ValueError("Unexpected rendered size")
    rgb = Image.frombytes("RGB", (w, h), pix.samples)
    del pix
    meta = PngInfo()
    meta.add_text("Author", author)
    for fmt in formats:
        path = folder.with_suffix("." + fmt)
        opts = (
            {"pnginfo": meta}
            if fmt == "png"
            else {"compression": "tiff_lzw", "tiffinfo": {315: author}}
        )
        rgb.save(path, dpi=(dpi, dpi), **opts)
        with Image.open(path) as check:
            if (
                check.size != (w, h)
                or check.mode != "RGB"
                or abs(check.info["dpi"][0] - dpi) > 0.1
            ):
                raise ValueError("Raster read-back mismatch")
    return {"pixels": [w, h], "dpi": dpi}


def deliver(data, base, width_mm, formats, dpi, author):
    """Use one PDF as the source of the supplementary PNG and TIFF as well."""
    from delivery_check import require

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if (
            len(doc) != 1
            or doc.needs_pass
            or abs(doc[0].rect.width * 25.4 / 72 - width_mm) > 0.02
        ):
            raise ValueError("Unexpected print width or page count")
        result = _measure(doc[0])
        if "pdf" in formats:
            base.with_suffix(".pdf").write_bytes(data)
        raster = [fmt for fmt in formats if fmt != "pdf"]
        if raster:
            result["raster"] = _raster(doc[0], base, raster, dpi, author)
    result["files"] = {
        fmt: require(base.with_suffix("." + fmt), publication=True) for fmt in formats
    }
    return result
