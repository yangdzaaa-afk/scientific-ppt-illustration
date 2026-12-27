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


def effective_ppi(pixels, transform):
    """Measure along the placed image axes; never apply a limit to rounded labels."""
    a, b, c, d, *_ = transform
    # Nonzero but parallel image axes still collapse the two-dimensional
    # placement. Do not report a usable resolution for a zero-area image.
    if not all(math.isfinite(v) for v in (a, b, c, d)) or a * d == b * c:
        return [None, None]
    return [n * 72 / size if size else None for n, size in
            zip(pixels, (math.hypot(a, b), math.hypot(c, d)))]


def _image(info):
    dims = [info["width"], info["height"]]
    return {
        "xref": info["xref"],
        "box_pt": info["bbox"],
        "transform": info["transform"],
        "pixels": dims,
        "ppi": [
            round(ppi, 1) if ppi is not None else None
            for ppi in effective_ppi(dims, info["transform"])
        ],
    }


def _runs(page, *, measured=False):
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
                    origin=span["origin"],
                    box_pt=span["bbox"],
                    font=span["font"],
                    family=family,
                    size_pt=span["size"] if measured else size,
                    bold=bold,
                    rgb=f"{span['color']:06X}",
                    position_hint=position,
                )


def _limits(page, runs):
    """Look for detached limit spans relative to the integral glyph itself."""
    operators = []
    if not any(any(c in run["text"] for c in "∫∬∭∮") for run in runs):
        return operators
    raw = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_TEXT)
    for block in raw["blocks"]:
        for line in block["lines"]:
            if line["dir"] != (1, 0):
                continue
            for span in line["spans"]:
                for char in span["chars"]:
                    if char["c"] in "∫∬∭∮":
                        operators.append(
                            dict(
                                symbol=char["c"],
                                page=page.number + 1,
                                origin=char["origin"],
                                size=span["size"],
                                limits={},
                            )
                        )
    for run in runs:
        x, y = run["origin"]
        candidates = []
        for j, operator in enumerate(operators):
            size = operator["size"]
            if not 0 < run["size_pt"] < 0.95 * size:
                continue
            a, b = operator["origin"]
            dx, dy = (x - a) / size, (y - b) / size
            if -0.3 <= dx <= 1.25 and 0.15 <= abs(dy) <= 1.55:
                candidates.append(
                    (math.hypot(dx, dy), j, "subscript" if dy > 0 else "superscript")
                )
        if candidates:
            _, idx, level = min(candidates)
            operators[idx]["limits"].setdefault(level, []).append(_normal(run["text"]))
            run["position_hint"] = None
    return operators


def _integral_checks(body, operators):
    from manuscript_objects import _visible, _text
    from native_scripts import M, W

    handled = set()
    checks = []
    for number, p in enumerate(body.iter(W + "p"), 1):
        if any(n.tag in {W + "del", W + "moveFrom"} for n in p.iterancestors()):
            continue
        for n in _visible(p):
            if n.tag != M + "nary" or next(n.iterancestors(W + "p"), None) is not p:
                continue
            char = n.find(M + "naryPr/" + M + "chr")
            symbol = char.get(M + "val") if char is not None else "∫"
            if symbol not in {"∫", "∬", "∭", "∮"}:
                continue
            op = next(
                (
                    row
                    for row in operators
                    if row["symbol"] == symbol and not row.get("used")
                ),
                None,
            )
            if op:
                op["used"] = True
            for tag, level in [("sub", "subscript"), ("sup", "superscript")]:
                arg = n.find(M + tag)
                if arg is None:
                    continue
                handled.update(arg.iter(M + "t"))
                token = _normal(_text(arg))
                hidden = n.find(M + "naryPr/" + M + tag + "Hide")
                if not token or (
                    hidden is not None
                    and hidden.get(M + "val", "1") in {"1", "true", "on"}
                ):
                    continue
                observed = op["limits"].get(level, []) if op else []
                checks.append(
                    dict(
                        paragraph=number,
                        position=level,
                        text=token,
                        symbol=symbol,
                        page=op["page"] if op else None,
                        observed_text=observed,
                        matched=observed == [token],
                    )
                )
    return handled, checks


def _compare(word, text, hints, operators, doc, report, figures):
    from manuscript_objects import _archive, _visible, MAIN
    from native_scripts import M, W
    from office_output import xml

    _, raw, archive = _archive(word)
    with archive:
        root = xml(archive.read(MAIN))
        body = root.find(W + "body")
        if figures is not None:
            from paper_pdf_figures import check_figures

            report["figures"] = check_figures(archive, root, doc, report, figures)
            report["review"].extend(
                dict(issue="figure_check", bookmark=f["bookmark"], details=f["issues"])
                for f in report["figures"]
                if f["issues"]
            )
    handled, checks = _integral_checks(body, operators)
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
            if n not in handled and level in {"subscript", "superscript"}:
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
        ]
        + [
            dict(
                position=c["position"],
                text=c["text"],
                expected=1,
                observed=0,
                paragraph=c["paragraph"],
                symbol=c["symbol"],
            )
            for c in checks
            if not c["matched"]
        ],
        "integral_limits": checks,
        "script_instances_checked": sum(scripts.values()) + len(checks),
    }


def type_source(path, expected):
    raw=Path(path).read_bytes();digest=sha256(raw).hexdigest()
    if digest!=expected:raise ValueError("PDF bytes changed after source freeze")
    try:
        with pymupdf.open(stream=raw,filetype="pdf") as doc:
            if not doc.is_pdf or doc.needs_pass or not doc.page_count:raise ValueError("Supply a readable, unlocked final PDF")
            return {"source_sha256":digest,"page_count":doc.page_count}
    except (RuntimeError,pymupdf.FileDataError) as exc:
        raise ValueError("Supply a readable, unlocked final PDF") from exc


def review(
    path,
    *,
    word=None,
    min_pt=None,
    min_ppi=None,
    extract=None,
    pages=None,
    figures=None,
):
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
    if figures is not None and not word:
        raise ValueError("Figure review requires a Word manuscript")
    if min_pt is not None:
        report["type_review_scope"]="User threshold, all pages at this PDF's own physical size. Compare unrounded extracted span point sizes; smaller scripts may be intentional. Outlined/raster text, visual legibility and source-to-host font substitution are not assessed."
    operators = []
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
            runs = list(_runs(page,measured=min_pt is not None))
            if word:
                operators.extend(_limits(page, runs))
            drawings = page.get_cdrawings()
            counts = Counter((s["family"], round(s["size_pt"],1)) for s in runs)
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
            if min_pt is not None:
                sizes=[s["size_pt"] for s in runs]
                record.update(page_mm=[round(n*25.4/72,4) for n in (page.rect.width,page.rect.height)],
                              extractable_spans=len(sizes),smallest_measured_pt=min(sizes,default=None),
                              below_user_threshold=sum(n<min_pt for n in sizes))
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
                if min_pt is not None and run["size_pt"] < min_pt:
                    notes.append(dict(page=number, issue="small_type", span=run))
            for image in images:
                actual = effective_ppi(image["pixels"], image["transform"])
                if None in actual or (min_ppi and min(actual) < min_ppi):
                    notes.append(
                        dict(page=number, issue="image_resolution", image=image, effective_ppi_unrounded=actual)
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
            result = report["word"] = _compare(
                word, "".join(text), hints, operators, doc, report, figures
            )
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
    args.add_argument("--figures", type=Path)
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
        figures=json.loads(cfg.figures.read_text("utf-8-sig")) if cfg.figures else None,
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
