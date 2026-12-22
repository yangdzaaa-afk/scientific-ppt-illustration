# SPDX-License-Identifier: MIT
"""Restore one downsampled PDF image from an explicitly identified Word figure."""

import argparse
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pymupdf
from paper_pdf_review import _image
from PIL import Image, ImageChops, ImageStat


def _digest(data):
    return sha256(data).hexdigest()


def _structure(doc):
    return [
        (
            page.rect,
            page.rotation,
            page.get_text(),
            page.get_cdrawings(),
            [(i["bbox"], i["transform"]) for i in page.get_image_info()],
        )
        for page in doc
    ]


def _pixels(doc, xref):
    data = doc.extract_image(xref)
    if not data or data.get("smask"):
        raise ValueError("Choose a self-contained image without masks")
    return Image.open(BytesIO(data["image"])).convert("RGB")


def placements(doc):
    return [
        (p.number, j, i)
        for p in doc
        for j, i in enumerate(p.get_image_info(xrefs=True))
    ]


def compare_image(doc, xref, image, *, local_check=False):
    """Require the same opaque figure at higher resolution before substitution."""
    if image.mode != "RGB" or image.format != "PNG" or "transparency" in image.info:
        raise ValueError("Choose an opaque RGB PNG")
    if any(
        doc.xref_get_key(xref, k)[0] != "null"
        for k in ["Mask", "SMask", "ImageMask", "OC"]
    ):
        raise ValueError("Image masks and optional layers require manual review")
    old = _pixels(doc, xref)
    if (
        image.width <= old.width
        or image.height <= old.height
        or abs(image.height * old.width / image.width - old.height) > 2
    ):
        raise ValueError("Expected a higher resolution image of the same shape")
    resized = image.resize(old.size, Image.Resampling.LANCZOS)
    delta = ImageChops.difference(old, resized)
    rms = max(ImageStat.Stat(delta).rms)
    if local_check:
        # Office JPEG chroma subsampling can dominate the full-size difference
        # along atom edges. Check local means too so a small recolored atom
        # cannot hide behind a modest whole-image RMS.
        size = tuple(max(1, round(n / 5)) for n in old.size)
        local = ImageStat.Stat(
            ImageChops.difference(old.resize(size), resized.resize(size))
        )
        if max(local.rms) > 5 or max(v[1] for v in local.extrema) > 32:
            raise ValueError("Local picture content differs from the selected figure")
    if rms > (14 if local_check else 12):
        raise ValueError("Image content differs from the selected figure")
    return rms


def replace_verified(doc, original, replacements):
    """Verify all image pixels, text, paths and placements after a single write."""
    from collections import Counter

    counts = Counter(i["xref"] for n, j, i in original)
    before = _structure(doc)
    updated = set()
    for n, j, prior in original:
        if (n, j) not in replacements:
            continue
        xref = prior["xref"]
        if not xref or counts[xref] != 1:
            raise ValueError("Choose an image placed exactly once")
        data, image = replacements[n, j]
        # A standard Office RGB stream needs no new page XObjects. Keep the
        # original reference, interpolation setting and content stream.
        if (
            doc.xref_get_key(xref, "ColorSpace") == ("name", "/DeviceRGB")
            and doc.xref_get_key(xref, "BitsPerComponent") == ("int", "8")
            and all(
                doc.xref_get_key(xref, k)[0] == "null"
                for k in ("Decode", "DecodeParms", "SMaskInData")
            )
            and not image.info.get("icc_profile")
        ):
            doc.xref_set_key(xref, "Width", str(image.width))
            doc.xref_set_key(xref, "Height", str(image.height))
            doc.update_stream(xref, image.tobytes())
        else:
            doc[n].replace_image(xref, stream=data)
        updated.add((n, j))
    if updated != replacements.keys():
        raise ValueError("Missing image placement")
    revised = doc.tobytes(garbage=4, deflate=True)
    with pymupdf.open(stream=revised, filetype="pdf") as check:
        post = placements(check)
        if before != _structure(check) or len(post) != len(original):
            raise ValueError("Page geometry, text, vectors or image placements changed")
        final = {}
        for (a, b, prev), (c, d, now) in zip(original, post, strict=True):
            if (a, b) != (c, d):
                raise ValueError("Image order changed")
            if (a, b) in replacements:
                _, image = replacements[a, b]
                final[a, b] = now
                if (
                    image.size != (now["width"], now["height"])
                    or _pixels(check, now["xref"]).tobytes() != image.tobytes()
                ):
                    raise ValueError("Original image pixels did not survive export")
            elif prev["digest"] != now["digest"]:
                raise ValueError("Neighbouring image changed")
    return revised, final


def restore(pdf, word, output, *, xref, bookmark, pdf_sha256, image_sha256):
    """Replace a uniquely placed raster only after checking both revision pins."""
    from manuscript_objects import media_part

    output = Path(output)
    if output.suffix.lower() != ".pdf" or output.exists() or output.is_symlink():
        raise ValueError("Use a new PDF output")
    raw = Path(pdf).read_bytes()
    if _digest(raw) != pdf_sha256:
        raise ValueError("PDF fingerprint mismatch")
    docx = Path(word).read_bytes()
    part = media_part(word, bookmark)
    with ZipFile(BytesIO(docx)) as archive:
        data = archive.read(part)
    if _digest(data) != image_sha256 or Path(word).read_bytes() != docx:
        raise ValueError("Word image fingerprint mismatch")
    image = Image.open(BytesIO(data))
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        if (
            not doc.is_pdf
            or doc.needs_pass
            or doc.is_form_pdf
            or doc.get_sigflags() > 0
        ):
            raise ValueError("Choose an unsigned PDF without forms or password")
        if type(xref) is not int or xref <= 0:
            raise ValueError("Choose an embedded image xref")
        original = placements(doc)
        selected = [(n, j, i) for n, j, i in original if i["xref"] == xref]
        if len(selected) != 1:
            raise ValueError("Choose an image placed exactly once")
        n, j, prior = selected[0]
        rms = compare_image(doc, xref, image)
        revised, after = replace_verified(doc, original, {(n, j): (data, image)})
        final = after[n, j]
    if Path(pdf).read_bytes() != raw or Path(word).read_bytes() != docx:
        raise ValueError("A source changed during restoration")
    with output.open("xb") as stream:
        stream.write(revised)
    return dict(
        pdf_sha256=pdf_sha256,
        word_sha256=_digest(docx),
        image_sha256=image_sha256,
        output_sha256=_digest(revised),
        bookmark=bookmark,
        part=part,
        page=n + 1,
        before=_image(prior),
        after=_image(final),
        max_channel_rms=round(rms, 3),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("word", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--xref", type=int, required=True)
    parser.add_argument("--bookmark", required=True)
    parser.add_argument("--pdf-sha256", required=True)
    parser.add_argument("--image-sha256", required=True)
    print(json.dumps(restore(**vars(parser.parse_args())), indent=2))


if __name__ == "__main__":
    main()
