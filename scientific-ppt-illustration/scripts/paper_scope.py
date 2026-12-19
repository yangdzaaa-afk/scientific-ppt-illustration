# SPDX-License-Identifier: MIT
"""Learn and check the organization of publication figures without copying their data."""

import argparse
import json
import re
import struct
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from origin_package import P, R, digest, relationships, scan, xml

ROLES = [
    ("impedance", r"nyquist|impedance|z[′'″]|z\\\("),
    ("xps", r"binding energy"),
    ("xrd", r"2\s*(?:theta|θ)"),
    ("vibrational", r"wavenumber|raman shift"),
    ("potential", r"potential|vs\.?\s*rhe"),
    ("kinetics", r"current density|time\s*\("),
    ("energy", r"free energy|ΔG"),
    ("absorption", r"photon energy|xanes|exafs"),
]


def words(blob):
    start = 0
    while start < len(blob):
        kind, size = struct.unpack_from("<II", blob, start)
        if size < 8 or start + size > len(blob):
            raise ValueError("Corrupt EMF")
        if kind in (83, 84) and size >= 76:
            count, pos, flags = struct.unpack_from("<III", blob, start + 44)
            n = count * (1 + (kind == 84))
            if pos + n <= size and not flags & 16:
                yield blob[start + pos : start + pos + n].decode(
                    "utf-16-le" if kind == 84 else "cp1252", "replace"
                )
        start += size


def classify(text):
    return next(
        (role for role, pattern in ROLES if re.search(pattern, text, re.IGNORECASE)),
        None,
    )


def native(op, g, tmp):
    """Read the source only in a disposable hidden project. Probe a legend-free render."""
    from origin_native import linked_right
    from origin_revision import structure

    rows = structure(op, g)
    for i, l in enumerate(g):
        l.activate()
        rows[i]["axes"] = {
            k: label.text
            for k in ("XB", "YL", "YR", "XT")
            if (label := l.label(k)) and label.text and "%(" not in label.text
        }
        for plot in rows[i]["plots"]:
            plot.pop("color_id", None)
    result = {"layers": rows, "linked_right": linked_right(g)}
    n = op.lt_float
    for i, layer in enumerate(g):
        layer.activate()
        if n("layer.unit") == 7:
            continue
        old = int(n("layer.unit"))
        try:
            op.lt_exec("layer.unit=1;doc -uw;")
            frame = [n("layer." + k) / 100 for k in ("left", "top", "width", "height")]
            if all(-1 < v < 2 for v in frame) and min(frame[2:]) > 0:
                rows[i]["frame"] = frame
            if not layer.label("Legend") or n("legend.show") != 1:
                continue
            pw, ph = n("page.width"), n("page.height")
            box = [
                n("legend." + k) / d
                for k, d in zip(("left", "top", "width", "height"), (pw, ph, pw, ph))
            ]
            if not (all(-2 < v < 3 for v in box) and min(box[2:]) > 0):
                rows[i]["legend"] = {"review": "unmeasured"}
                continue
            import numpy as np
            from PIL import Image

            fn = tmp / f"probe-{i}.png"
            if fn.exists():
                fn.unlink()
            try:
                op.lt_exec("legend.show=0;doc -uw;")
                g.save_fig(str(fn), width=1200)
            finally:
                op.lt_exec("legend.show=1;doc -uw;")
            x, y, w, h = box
            with Image.open(fn) as im:
                stripe = (
                    max(0, round(x * im.width)),
                    max(0, round(y * im.height)),
                    min(im.width, round((x + w) * im.width)),
                    min(im.height, round((y + h) * im.height)),
                )
                occupancy = None
                if stripe[2] > stripe[0] and stripe[3] > stripe[1]:
                    occupancy = round(
                        float(
                            (
                                np.asarray(im.convert("RGB").crop(stripe)).min(axis=2)
                                < 225
                            ).mean()
                        ),
                        5,
                    )
            fx, fy, fw, fh = frame
            cx = (x + w / 2 - fx) / fw
            cy = (y + h / 2 - fy) / fh
            corner = (
                ("top" if cy < 0.5 else "bottom")
                + "-"
                + ("left" if cx < 0.5 else "right")
            )
            result_legend = {"box": box, "ink": occupancy, "corner": corner}
            if min(x, y) < -0.005 or max(x + w, y + h) > 1.005:
                result_legend["review"] = "legend outside page"
            elif occupancy is None or occupancy > 0.005:
                result_legend["review"] = "legend over content"
            elif abs(cx - 0.5) < 0.18 and abs(cy - 0.5) < 0.18:
                result_legend["review"] = "centered legend"
            rows[i]["legend"] = result_legend
        finally:
            op.lt_exec(f"layer.unit={old};")
    return result


def grid(panels):
    if not panels:
        return []
    rows = []
    for panel in sorted(panels, key=lambda p: p["box"][1] + p["box"][3] / 2):
        _x, y, _w, h = panel["box"]
        if rows:
            _, t, _, b = rows[-1][0]["box"]
            if abs(y + h / 2 - t - b / 2) < 0.32 * min(h, b):
                rows[-1].append(panel)
                continue
        rows.append([panel])
    return [sorted(row, key=lambda p: p["box"][0]) for row in rows]


def recipes(path, rows):
    """Restore a verified combined chart's column roles, never its values or annotations."""
    index = path.with_name("index.json")
    if path.name.lower() != "figures.pptx" or not index.is_file():
        return {}
    doc = json.loads(index.read_text(encoding="utf-8-sig"))
    out = {}
    for page, sheet in enumerate(doc.get("figures", []), 1):
        for item in sheet.get("panels", []):
            key = f"{page}/{item.get('id')}"
            if key not in rows or item.get("kind") != "stacked_combo":
                continue
            signature = item.get("embedded", {})
            if any(
                signature.get(k) != rows[key][k]
                for k in ("contents_sha256", "emf_sha256")
            ):
                raise ValueError("Stale panel index")
            out[key] = {
                k: item[k]
                for k in ("kind", "stack", "right", "right_title", "axes")
                if k in item
            }
    return out


def learn(paths, *, trusted=False, previous=None):
    from origin_emf import preview

    examples = []
    cache = {}
    if previous:
        for page in previous["examples"]:
            for p in page["panels"]:
                if "native" in p:
                    cache[p["binding"]] = p["native"]
    sessions = 0
    with ExitStack() as stack:
        op = None
        for path in paths:
            signature = digest(path.read_bytes())
            rows = scan(path)
            patterns = recipes(path, rows)
            with ZipFile(path) as z:
                pres = "ppt/presentation.xml"
                root = xml(z, pres)
                size = [
                    int(root.find(P + "sldSz").get(k)) / 36000 for k in ("cx", "cy")
                ]
                parts = relationships(z, pres)
                for num, ref in enumerate(root.find(P + "sldIdLst"), 1):
                    part = parts[ref.get(R + "id")][0]
                    tree = xml(z, part)
                    mix = Counter(
                        o.get("progId", "").split(".")[0]
                        for o in tree.iter(P + "oleObj")
                        if not o.get("progId", "").lower().startswith("origin")
                    )
                    mix["pictures"] = len(
                        tree.findall(".//" + P + "spTree/" + P + "pic")
                    )
                    mix["groups"] = len(
                        tree.findall(".//" + P + "spTree/" + P + "grpSp")
                    )
                    panels = []
                    for key, row in rows.items():
                        if row["slide_part"] != part:
                            continue
                        blob = z.read(row["emf"])
                        x, y, width, height = row["box_mm"]
                        fonts = preview(blob, height)["estimated_fonts"]
                        text = " ".join(
                            t for t in words(blob) if re.search(r"[a-zA-Z]{2}", t)
                        )
                        panel = {
                            "id": key.split("/", 1)[1],
                            "box": [x, y, width, height],
                            "binding": row["contents_sha256"],
                            "role": classify(text),
                            "fonts": fonts[:6],
                        }
                        if key in patterns:
                            panel["recipe"] = patterns[key]
                        if trusted:
                            if op is None and panel["binding"] not in cache:
                                from origin_session import origin_session

                                tmp = Path(stack.enter_context(TemporaryDirectory()))
                                op = stack.enter_context(origin_session())
                            if panel["binding"] not in cache:
                                from origin_decks import opened

                                cache[panel["binding"]] = native(
                                    op, opened(op, z, row, tmp), tmp
                                )
                                sessions += 1
                            panel["native"] = cache[panel["binding"]]
                            layers = panel["native"]["layers"]
                            if layers and (frame := layers[0].get("frame")):
                                a, b, c, d = frame
                                panel["frame"] = [
                                    x + a * width,
                                    y + b * height,
                                    c * width,
                                    d * height,
                                ]
                            panel["role"] = panel["role"] or classify(
                                " ".join(t for l in layers for t in l["axes"].values())
                            )
                        panels.append(panel)
                    groups = grid(panels)
                    examples.append(
                        {
                            "deck": path.name,
                            "slide": num,
                            "size": size,
                            "mixed": dict(mix),
                            "rows": list(map(len, groups)),
                            "panels": [p for r in groups for p in r],
                        }
                    )
            if digest(path.read_bytes()) != signature:
                raise ValueError("Reference changed")
    count = Counter(tuple(e["rows"]) for e in examples if e["panels"])
    return {
        "examples": examples,
        "opened": sessions,
        "layouts": [{"rows": list(k), "count": v} for k, v in count.most_common()],
    }


def apply(cfg, profile):
    """Learned decisions stay below explicit project settings. Never split, relabel or sort input data."""
    from copy import deepcopy

    cfg = deepcopy(cfg)
    for sheet in cfg["figures"]:
        panels = sheet["panels"]
        if any(p.get("span", 1) != 1 for p in panels):
            continue
        roles = [classify(" ".join(p.get("axes", []))) for p in panels]
        keys = [p.get("like") for p in panels]
        candidates = []
        for example in profile["examples"]:
            refs = example["panels"]
            if len(refs) != len(panels) or not refs:
                continue
            if any(k and k != r["id"] for k, r in zip(keys, refs)):
                continue
            score = sum(
                3 if a == r["role"] else -2
                for a, r in zip(roles, refs)
                if a and r["role"]
            )
            freq = sum(
                x["count"] for x in profile["layouts"] if x["rows"] == example["rows"]
            )
            if score >= 0:
                candidates.append(((score, freq), example))
        if not candidates:
            if any(keys):
                raise ValueError("Incompatible reference panel order")
            continue
        ref = max(candidates, key=lambda item: item[0])[1]
        template = ref["panels"]
        fields = {
            key
            for section in ("project", "profile", "journal", "request")
            for obj in (cfg, sheet)
            for key in obj.get(section, {})
        }
        options = {}
        if not {"columns", "column_gaps"} & fields:
            options["columns"] = max(ref["rows"])
        frames = [p["frame"] for p in template if "frame" in p]
        if (
            frames
            and len(frames) == len(template)
            and cfg.get("purpose") != "presentation"
            and not fields
            & {"width", "height", "aspect", "frame_width", "frame_height", "page"}
            and not any(ref["mixed"].values())
        ):
            widths = [f[2] for f in frames]
            heights = [f[3] for f in frames]
            if max(widths) < min(widths) * 1.08 and max(heights) < min(heights) * 1.08:
                options.update(frame_width=median(widths), frame_height=median(heights))
        if not fields & {"gap", "compact", "column_gaps", "row_pitch", "row_gap"}:
            options["compact"] = True
        sheet["project"] = options | sheet.get("project", {})
        sheet["learned"] = {
            "reference": ref["deck"],
            "slide": ref["slide"],
            "inferred": options,
        }
        for item, p in zip(panels, template):
            if (
                item.get("like")
                and p.get("recipe")
                and not any(
                    k in item
                    for k in (
                        "stack",
                        "right",
                        "kind",
                        "template",
                        "curves",
                        "embedded_panel",
                        "image",
                        "native",
                    )
                )
            ):
                if "axes" in item and item["axes"] != p["recipe"].get("axes"):
                    raise ValueError(
                        "Confirm changed quantities before reusing an axis assignment"
                    )
                for k, v in p["recipe"].items():
                    item.setdefault(k, deepcopy(v))
            layers = p.get("native", {}).get("layers", [])
            if not layers:
                continue
            legend = layers[0].get("legend", {})
            if (
                "corner" in legend
                and "review" not in legend
                and item.get("kind", "line") in ("line", "scatter", "line_symbol")
                and not item.get("template")
                and Path(item.get("source", "")).suffix.lower()
                in (".csv", ".tsv", ".xlsx", ".txt")
                and not item.get("embedded_panel")
            ):
                item.setdefault("legend_policy", {"corner": legend["corner"]})
            if item.get("like"):
                if (
                    "series" in item
                    and not item.get("curves")
                    and len(item["series"]) != sum(len(l["plots"]) for l in layers)
                ):
                    raise ValueError(
                        "Series count differs from reference; supply an explicit redesign"
                    )
                if (
                    p["native"]["linked_right"]
                    and item.get("kind") not in ("dual_y", "stacked_combo")
                    and not item.get("embedded_panel")
                ):
                    raise ValueError(
                        "Reference uses linked axes. Specify the right-axis bindings."
                    )
    return cfg


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pptx", type=Path, nargs="+")
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--native", action="store_true")
    cli.add_argument("--previous", type=Path)
    opts = cli.parse_args()
    if opts.out.exists():
        raise FileExistsError(opts.out)
    data = learn(
        opts.pptx,
        trusted=opts.native,
        previous=json.loads(opts.previous.read_text(encoding="utf8"))
        if opts.previous
        else None,
    )
    with opts.out.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False)
    print(
        len(data["examples"]),
        "slides",
        data["opened"],
        "native probes",
        data["layouts"][:4],
    )
