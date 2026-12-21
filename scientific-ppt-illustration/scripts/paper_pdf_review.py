# SPDX-License-Identifier: MIT
"""Inspect publication PDFs and optionally extract accessible page components."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata

import pymupdf

from paper_pdf_style import style


def _normal(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def _image(info):
    a, b, c, d, *_ = info["transform"]
    dims = [info["width"], info["height"]]
    lengths = [math.hypot(a, b), math.hypot(c, d)]
    return {
        "xref": info["xref"],
        "box_pt": info["bbox"],
        "pixels": dims,
        "ppi": [
            round(n * 72 / size, 1) if size else None for n, size in zip(dims, lengths)
        ],
    }


def _runs(page):
    payload = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
    for block in payload["blocks"]:
        for line in block["lines"]:
            if not line["spans"]:
                continue
            primary = max(line["spans"], key=lambda s: s["size"])
            for span in line["spans"]:
                if not span["text"].strip():
                    continue
                family, size, bold = style(span)
                shift = round(primary["origin"][1] - span["origin"][1], 3)
                position = None
                if (
                    line["dir"] == (1, 0)
                    and size < primary["size"]
                    and abs(shift) > 0.1
                ):
                    position = "superscript" if shift > 0 else "subscript"
                yield dict(
                    text=span["text"],
                    box_pt=span["bbox"],
                    font=span["font"],
                    family=family,
                    size_pt=size,
                    bold=bold,
                    rgb=f"{span['color']:06X}",
                    position_hint=position,
                )


def _compare(word, text, hints):
    from manuscript_objects import _archive, _visible, MAIN
    from native_scripts import M, W
    from office_output import xml

    _, raw, archive = _archive(word)
    with archive:
        body = xml(archive.read(MAIN)).find(W + "body")
    rows = []
    scripts = Counter()
    symbols = Counter()
    for number, p in enumerate(body.iter(W + "p"), 1):
        if any(n.tag in {W + "del", W + "moveFrom"} for n in p.iterancestors()):
            continue
        plain = []
        for n in _visible(p):
            if n.tag not in {W + "t", M + "t", M + "chr"}:
                continue
            if next(n.iterancestors(W + "p"), None) is not p:
                continue
            token = _normal(
                n.get(M + "val", "") if n.tag == M + "chr" else n.text or ""
            )
            if not token:
                continue
            symbols.update(
                ch
                for ch in token
                if unicodedata.category(ch) in {"Sm", "Sk"}
                or "GREEK" in unicodedata.name(ch, "")
                or ch in "°Å%→"
            )
            if n.tag == W + "t":
                plain.append(token)
                prop = n.getparent().find(W + "rPr/" + W + "vertAlign")
                level = prop.get(W + "val") if prop is not None else None
            else:
                # Keep the ordinary text on either side of an inline equation
                # separate: the intervening math has its own PDF reading order.
                if plain:
                    rows.append((number, "".join(plain)))
                    plain.clear()
                level = next(
                    (
                        {M + "sub": "subscript", M + "sup": "superscript"}[x.tag]
                        for x in n.iterancestors()
                        if x.tag in {M + "sub", M + "sup"}
                    ),
                    None,
                )
            if level in {"subscript", "superscript"}:
                scripts[level, token] += 1
        value = "".join(plain)
        if value:
            rows.append((number, value))
    missing = []
    for value, count in Counter(v for _, v in rows).items():
        observed = text.count(value)
        if observed < count:
            missing.append(
                dict(
                    paragraphs=[i for i, v in rows if v == value],
                    sample=value[:96],
                    expected=count,
                    observed=observed,
                )
            )
    return {
        "source_sha256": sha256(raw).hexdigest(),
        "paragraphs_checked": len({i for i, _ in rows}),
        "unmatched_text": missing,
        "symbol_deficits": [
            dict(symbol=c, expected=n, observed=text.count(c))
            for c, n in symbols.items()
            if text.count(c) < n
        ],
        "script_deficits": [
            dict(position=k, text=s, expected=n, observed=hints[k, s])
            for (k, s), n in scripts.items()
            if hints[k, s] < n
        ],
        "script_instances_checked": sum(scripts.values()),
    }


def review(path, *, word=None, min_pt=None, min_ppi=None, extract=None, pages=None):
    """Summarize the entire paper. Optional page selection affects extraction only."""
    for limit in [min_pt, min_ppi]:
        if limit is not None and (
            type(limit) not in {int, float} or not math.isfinite(limit) or limit <= 0
        ):
            raise ValueError("Use positive finite thresholds")
    destination = Path(extract).absolute() if extract is not None else None
    if destination and (destination.exists() or destination.is_symlink()):
        raise FileExistsError(destination)
    raw = Path(path).read_bytes()
    report = {
        "source_sha256": sha256(raw).hexdigest(),
        "min_pt": min_pt,
        "min_ppi": min_ppi,
        "pages": [],
        "review": [],
    }
    text = []
    hints = Counter()
    with (
        pymupdf.open(stream=raw, filetype="pdf") as doc,
        TemporaryDirectory(dir=destination.parent if destination else None) as tmp,
    ):
        if not doc.is_pdf or doc.needs_pass:
            raise ValueError("Use a readable PDF")
        if pages is not None and (
            not destination
            or not pages
            or any(type(i) is not int or not 1 <= i <= len(doc) for i in pages)
        ):
            raise ValueError(
                "Extraction requires existing one-based pages and a new folder"
            )
        for number, page in enumerate(doc, 1):
            runs = list(_runs(page))
            drawings = page.get_cdrawings()
            counts = Counter((s["family"], s["size_pt"]) for s in runs)
            fonts = [
                dict(xref=xref, name=name, format=ext, embedded=ext not in ("", "n/a"))
                for xref, ext, _, name, *_ in page.get_fonts()
            ]
            images = [_image(i) for i in page.get_image_info(xrefs=True)]
            record = dict(
                page=number,
                fonts=fonts,
                spans=[
                    dict(family=f, size_pt=s, count=n) for (f, s), n in counts.items()
                ],
                vector_paths=len(drawings),
                stroke_pt=sorted(
                    {
                        round(d["width"], 3)
                        for d in drawings
                        if d.get("width") is not None
                    }
                ),
                images=images,
            )
            report["pages"].append(record)
            notes = report["review"]
            if not runs:
                notes.append(dict(page=number, issue="no_accessible_text"))
            for f in fonts:
                if not f["embedded"]:
                    notes.append(
                        dict(page=number, issue="check_font_embedding", font=f["name"])
                    )
            for run in runs:
                token = _normal(run["text"])
                text.append(token)
                if run["position_hint"]:
                    hints[run["position_hint"], token] += 1
                if re.search(r"[\uFFFD\x00\uE000-\uF8FF]", token):
                    notes.append(dict(page=number, issue="check_glyph", span=run))
                if min_pt and run["size_pt"] < min_pt:
                    notes.append(dict(page=number, issue="small_type", span=run))
            for image in images:
                if None in image["ppi"] or (min_ppi and min(image["ppi"]) < min_ppi):
                    notes.append(
                        dict(page=number, issue="image_resolution", image=image)
                    )
            if destination and (pages is None or number in pages):
                folder = Path(tmp) / f"page-{number}"
                folder.mkdir()
                for name, data in [
                    ("paths", drawings),
                    ("text", runs),
                    ("images", images),
                ]:
                    (folder / (name + ".json")).write_text(
                        json.dumps(data, ensure_ascii=False, allow_nan=False),
                        encoding="utf-8",
                    )
                for xref in {im["xref"] for im in images if im["xref"]}:
                    asset = doc.extract_image(xref)
                    if asset and asset["ext"].isalnum():
                        (folder / f"image-{xref}.{asset['ext']}").write_bytes(
                            asset["image"]
                        )
                    else:
                        notes.append(
                            dict(page=number, issue="image_unavailable", xref=xref)
                        )
        if word:
            result = report["word"] = _compare(word, "".join(text), hints)
            for key in ["unmatched_text", "symbol_deficits", "script_deficits"]:
                if result[key]:
                    report["review"].append(dict(issue=key, count=len(result[key])))
        if destination:
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(destination)
            Path(tmp).rename(destination)
    return report


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("pdf", type=Path)
    args.add_argument("--word", type=Path)
    args.add_argument("--min-pt", type=float)
    args.add_argument("--min-ppi", type=float)
    args.add_argument("--extract", type=Path)
    args.add_argument("--page", type=int, action="append")
    args.add_argument("--output", type=Path)
    cfg = args.parse_args()
    if cfg.output and (cfg.output.exists() or cfg.output.is_symlink()):
        raise FileExistsError(cfg.output)
    result = review(
        cfg.pdf,
        word=cfg.word,
        min_pt=cfg.min_pt,
        min_ppi=cfg.min_ppi,
        extract=cfg.extract,
        pages=cfg.page,
    )
    data = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
    if cfg.output:
        with cfg.output.open("x", encoding="utf-8") as f:
            f.write(data + "\n")
    else:
        print(data)


if __name__ == "__main__":
    main()
