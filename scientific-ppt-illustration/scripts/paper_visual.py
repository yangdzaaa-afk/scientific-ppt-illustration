# SPDX-License-Identifier: MIT
"""Compare like-for-like panels and actual PowerPoint text geometry across decks."""

import argparse
import json
from collections import Counter
from itertools import combinations, pairwise
from pathlib import Path
from statistics import median

from paper_scope import learn


def overlap(a, b):
    x, y, w, h = a
    u, v, r, s = b
    area = min(w * h, r * s)
    if area <= 0:
        return 0
    return (
        max(0, min(x + w, u + r) - max(x, u))
        * max(0, min(y + h, v + s) - max(y, v))
        / area
    )


def text_findings(rows, width, height):
    alerts = []
    for i, a in enumerate(rows):
        x, y, w, h = a["box"]
        if min(x, y, width - x - w, height - y - h) < -1:
            alerts.append(["off slide", a["id"]])
        if a.get("overflow"):
            alerts.append(["overflow", a["id"]])
        for b in rows[i + 1 :]:
            fraction = overlap(a["box"], b["box"])
            if fraction > 0.10:
                alerts.append(["text overlap", a["id"], b["id"], round(fraction, 3)])
    return alerts


def texts(doc):
    def visit(shapes, prefix=""):
        for shape in shapes:
            if not shape.Visible:
                continue
            name = prefix + shape.Name
            if shape.Type == 6:
                yield from visit(shape.GroupItems, name + "/")
                continue
            if not shape.HasTextFrame or not shape.TextFrame.HasText:
                continue
            rng = shape.TextFrame.TextRange
            if not rng.Text.strip():
                continue
            box = [rng.BoundLeft, rng.BoundTop, rng.BoundWidth, rng.BoundHeight]
            yield {
                "id": name,
                "box": box,
                "overflow": not shape.Rotation
                and (box[2] > shape.Width + 2 or box[3] > shape.Height + 2),
            }

    return {
        slide.SlideIndex: text_findings(
            list(visit(slide.Shapes)),
            doc.PageSetup.SlideWidth,
            doc.PageSetup.SlideHeight,
        )
        for slide in doc.Slides
    }


def evaluate(data):
    reviews = []
    styles = []
    for page in data["examples"]:
        prefix = [page["deck"], page["slide"]]
        panels = page["panels"]
        for p in panels:
            key = prefix + [p["id"]]
            if p["fonts"]:
                dominant = max(p["fonts"], key=lambda f: f["runs"])
                styles.append((key, dominant))
            layers = p.get("native", {}).get("layers", [])
            for l in layers:
                legend = l.get("legend", {})
                if "review" in legend:
                    reviews.append(
                        key + [legend["review"], l["layer"], legend.get("ink")]
                    )
        frames = [p for p in panels if "frame" in p]
        for p, q in combinations(frames, 2):
            if overlap(p["frame"], q["frame"]) > 0.025:
                reviews.append(prefix + [p["id"], "axis frames overlap", q["id"]])
        start = 0
        for count in page["rows"]:
            group = [
                p
                for p in panels[start : start + count]
                if "frame" in p and len(p["native"]["layers"]) == 1
            ]
            start += count
            for p, q in pairwise(group):
                _, y, _, h = p["frame"]
                _, v, _, s = q["frame"]
                if 0.9 < h / s < 1.1 and max(abs(y - v), abs(y + h - v - s)) > 0.6:
                    reviews.append(prefix + [p["id"], "vertical alignment", q["id"]])
    if styles:
        family = Counter((f["font"], f["weight"]) for _, f in styles).most_common(1)[0][
            0
        ]
        typical = median(f["pt"] for _, f in styles)
        for key, f in styles:
            if family != (f["font"], f["weight"]):
                reviews.append(
                    key + ["dominant font or weight", f["font"], f["weight"]]
                )
            if abs(f["pt"] - typical) > max(0.8, 0.16 * typical):
                reviews.append(key + ["estimated size", f["pt"], typical])
    return reviews


def review(paths, *, native=False, previous=None):
    if len({p.name for p in paths}) != len(paths):
        raise ValueError("Supply distinct deck names")
    data = learn(paths, trusted=native, previous=previous)
    issues = evaluate(data)
    if native:
        import shutil
        from tempfile import TemporaryDirectory

        from office_session import powerpoint_session

        with powerpoint_session() as app, TemporaryDirectory() as temp:
            for i, path in enumerate(paths):
                copy = Path(temp) / f"inspect-{i}.pptx"
                shutil.copyfile(path, copy)
                doc = app.Presentations.Open(str(copy), True, False, False)
                try:
                    for page, findings in texts(doc).items():
                        for flag in findings:
                            issues.append([path.name, page, *flag])
                finally:
                    doc.Close()
                    doc = None
    return {
        "slides": len(data["examples"]),
        "native": native,
        "opened": data["opened"],
        "counts": dict(
            Counter(
                f[3]
                if len(f) > 3 and f[2] not in ("off slide", "overflow", "text overlap")
                else f[2]
                for f in issues
            )
        ),
        "review": issues,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pptx", nargs="+", type=Path)
    cli.add_argument("--native", action="store_true")
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    result = review(
        args.pptx,
        native=args.native,
        previous=json.loads(args.previous.read_text(encoding="utf8"))
        if args.previous
        else None,
    )
    with args.out.open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(
        result["slides"], "slides", result["opened"], "native probes", result["counts"]
    )
