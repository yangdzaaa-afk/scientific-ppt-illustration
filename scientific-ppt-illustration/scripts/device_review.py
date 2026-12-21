# SPDX-License-Identifier: MIT
"""Capture or compare real renders of an identical PPTX. Never infer a pass from font names."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from origin_package import P, xml
from PIL import Image, ImageFilter


def signature(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def capture(deck, output, device, images=None):
    if not device.strip():
        raise ValueError("Label the actual host and renderer")
    before = signature(deck)
    with ZipFile(deck) as z:
        count = len(xml(z, "ppt/presentation.xml").find(P + "sldIdLst"))
    if not count:
        raise ValueError("No slides")
    output.mkdir(exist_ok=False, parents=True)
    if images is None:
        import shutil
        from tempfile import TemporaryDirectory
        from office_session import powerpoint_session

        with powerpoint_session() as app, TemporaryDirectory() as temp:
            origin = "PowerPoint " + str(app.Version)
            copy = Path(temp) / "working.pptx"
            shutil.copyfile(deck, copy)
            doc = app.Presentations.Open(str(copy), True, False, False)
            try:
                for i in range(1, count + 1):
                    doc.Slides(i).Export(
                        str((output / f"{i}.png").resolve()), "PNG", 1920
                    )
            finally:
                doc.Close()
                doc = None
    else:
        files = list(images.glob("*.png"))

        def page(p):
            match = re.search(r"(\d+)$", p.stem)
            if not match:
                raise ValueError("Use numeric slide suffixes")
            return int(match[1])

        if sorted(map(page, files)) != list(range(1, count + 1)):
            raise ValueError("Need exactly one PNG per slide")
        for p in files:
            (output / f"{page(p)}.png").write_bytes(p.read_bytes())
        origin = "supplied PNGs"
    if before != signature(deck):
        raise ValueError("Source changed")
    hashes = []
    for i in range(1, count + 1):
        p = output / f"{i}.png"
        with Image.open(p) as im:
            im.verify()
        hashes.append(signature(p))
    report = {"source": before, "device": device, "renderer": origin, "pages": hashes}
    (output / "capture.json").write_text(
        json.dumps(report, ensure_ascii=False), encoding="utf8"
    )
    return report


def diff(a, b):
    if abs((a.width / a.height) / (b.width / b.height) - 1) > 0.003:
        return {"review": ["aspect ratio mismatch"]}
    size = (min(a.width, b.width, 1920), 0)
    size = (size[0], round(size[0] * a.height / a.width))

    def pixels(im):
        return np.asarray(
            im.convert("RGB")
            .resize(size, Image.Resampling.LANCZOS)
            .filter(ImageFilter.GaussianBlur(1)),
            dtype=np.int16,
        )

    left, right = pixels(a), pixels(b)
    changed = np.max(np.abs(left - right), axis=2) > 48
    regions = []
    for j, row in enumerate(np.array_split(changed, min(12, size[1]), axis=0)):
        for i, tile in enumerate(np.array_split(row, min(16, size[0]), axis=1)):
            if tile.mean() > 0.025:
                regions.append([i + 1, j + 1])
    review = []
    if changed.mean() > 0.001 or regions:
        review.append("visible difference")
    if min(np.ptp(left), np.ptp(right)) < 8:
        review.append("blank or low contrast")
    return {"fraction": float(changed.mean()), "cells_16x12": regions, "review": review}


def compare(first, second):
    a, b = [
        json.loads((p / "capture.json").read_text(encoding="utf8"))
        for p in (first, second)
    ]
    if (
        a["source"] != b["source"]
        or len(a["pages"]) != len(b["pages"])
        or not a["pages"]
    ):
        raise ValueError("Use the same deck and all pages")
    rows = []
    for i, hashes in enumerate(zip(a["pages"], b["pages"]), 1):
        paths = [d / f"{i}.png" for d in (first, second)]
        if tuple(map(signature, paths)) != hashes:
            raise ValueError("Capture changed")
        with Image.open(paths[0]) as x, Image.open(paths[1]) as y:
            rows.append({"slide": i, **diff(x, y)})
    return {
        "devices": [a["device"], b["device"]],
        "source": a["source"],
        "pages": rows,
        "review": [r["slide"] for r in rows if r["review"]],
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    save = sub.add_parser("capture")
    save.add_argument("deck", type=Path)
    save.add_argument("output", type=Path)
    save.add_argument("--device", required=True)
    save.add_argument("--images", type=Path)
    check = sub.add_parser("compare")
    check.add_argument("first", type=Path)
    check.add_argument("second", type=Path)
    check.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.mode == "capture":
        print(
            len(capture(args.deck, args.output, args.device, args.images)["pages"]),
            "slides",
        )
    else:
        report = compare(args.first, args.second)
        with args.output.open("x", encoding="utf8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("Review slides", report["review"])
