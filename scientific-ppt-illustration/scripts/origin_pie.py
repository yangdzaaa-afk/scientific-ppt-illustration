# SPDX-License-Identifier: MIT
"""Build one native Origin pie from confirmed category counts in a new OPJU."""

import base64
import json
import math
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from lxml import etree as ET


def validate(recipe, request=""):
    if not isinstance(recipe, dict) or set(recipe) != {"categories", "counts", "colors", "dimension"}:
        raise ValueError("Supply categories, counts, colors and dimension")
    names, counts, colors = (recipe[k] for k in ("categories", "counts", "colors"))
    if not all(isinstance(seq, list) for seq in (names, counts, colors)) or not (
            2 <= len(names) <= 26 and len(names) == len(counts) == len(colors)):
        raise ValueError("Supply matching lists of 2 to 26 categories, counts and colors")
    if any(not isinstance(n, str) or not n.strip() for n in names) or len({n.strip() for n in names}) != len(names):
        raise ValueError("Use distinct nonempty categories")
    if any(type(n) is not int or not 0 < n < 2**53 for n in counts):
        raise ValueError("Use positive integer counts")
    if any(not isinstance(c, str) or not re.fullmatch("#[0-9a-fA-F]{6}", c) for c in colors):
        raise ValueError("Use #RRGGBB colors")
    if len({c.lower() for c in colors}) != len(colors):
        raise ValueError("Use distinct slice colors")
    dimension = recipe["dimension"]
    if dimension not in ("2d", "3d"):
        raise ValueError("dimension must be 2d or 3d")
    for match in re.finditer(r"((?:不要|不用|禁止|别)(?:画|做|用)?)?(立体|3d|三维|平面|2d|二维)", request, re.IGNORECASE):
        wanted = "3d" if match[2].lower() in {"立体", "3d", "三维"} else "2d"
        if (dimension == wanted) == bool(match[1]):
            raise ValueError("Check requested pie dimension")
    return [{"key": chr(65 + i), "category": n.strip(), "count": count,
             "percent": 100 * count / sum(counts), "color": color.upper()}
            for i, (n, count, color) in enumerate(zip(names, counts, colors))]


def _format(op, path, *, apply=False):
    op.set_lt_str("spiPieXml", str(path))
    op.lt_float(f'spi_pie_format("%(spiPieXml$)",{int(apply)})')
    if not apply:
        return ET.parse(str(path), ET.XMLParser(resolve_entities=False, no_network=True))


def build(source, destination, *, request=""):
    from origin_session import origin_session
    from semantic_palette import evaluate_palette

    recipe = json.loads(Path(source).read_text(encoding="utf-8-sig"))
    rows = validate(recipe, request)
    screen = evaluate_palette({r["key"]: r["color"] for r in rows})
    distance = screen["minimum_pair_ciede2000"]
    low_contrast = [p["pair"] for p in screen["pairs"]
                    if p["minimum"] < screen["screening_thresholds"]["minimum_pair_ciede2000"]]
    target = Path(destination).absolute()
    if target.suffix.lower() != ".opju" or target.exists() or target.is_symlink():
        raise ValueError("Supply a new .opju output")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp)
        candidate = folder / "pie.opju"
        with origin_session() as op:
            op.new()
            sheet = op.new_sheet("w")
            book = sheet.get_book().name
            sheet.cols = 4
            columns = ["key", "count", "percent", "category"]
            for i, field in enumerate(columns):
                sheet.from_list(i, [row[field] for row in rows], field.title())
            sheet.cols_axis("x", 0, 0)
            graph = op.new_graph(template="Pie2D")
            name = graph.name
            layer = graph[0]
            layer.add_plot(sheet, coly=1, colx=0, type=225)
            layer.rescale()
            graph.activate()
            layer.activate()
            op.set_lt_str("spiPieSource", str(Path(__file__).resolve().with_suffix(".c")))
            if op.lt_float('run.LoadOC("%(spiPieSource$)",16)') != 0:
                raise RuntimeError("Cannot load Origin pie format helper")
            tree = _format(op, folder / "initial.xml")
            palette = b"".join(bytes.fromhex(row["color"][1:] + "01") for row in rows)
            tilted = recipe["dimension"] == "3d"
            fields = {"Pattern/Fill/FillColorListValues": base64.b64encode(palette).decode(),
                      "Geometry/Angle": 60 if tilted else 90, "Geometry/Thickness": 15 if tilted else 0,
                      "Labels/Wedge": 1, "Labels/Categories": 1}
            for key, value in fields.items():
                field = tree.find("Root/" + key)
                if field is None:
                    raise RuntimeError("Missing Origin pie option: " + key)
                field.text = str(value)
            path = folder / "style.xml"
            tree.write(str(path), encoding="UTF-8", xml_declaration=True)
            _format(op, path, apply=True)
            layer.label("Legend").show = False
            layer.lt_exec("layer.x.showaxes=3;layer.y.showaxes=3;layer.x.showlabels=0;"
                          "layer.y.showlabels=0;layer.x.ticks=0;layer.y.ticks=0;"
                          "layer.x2.ticks=0;layer.y2.ticks=0;doc -uw;")
            # LabTalk string variables are persisted in the project.
            op.set_lt_str("spiPieXml", "")
            op.set_lt_str("spiPieSource", "")
            if not op.save(str(candidate)):
                raise RuntimeError("Cannot save Origin pie")
            op.new()
            if not op.open(str(candidate)):
                raise RuntimeError("Cannot reopen Origin pie")
            graph = op.find_graph(name)
            graph.activate()
            graph[0].activate()
            if len(graph[0].plot_list()) != 1 or graph[0].label("Legend").show:
                raise RuntimeError("Unexpected pie plot count or stale template legend")
            actual = _format(op, folder / "readback.xml")
            for key, value in fields.items():
                text = actual.findtext("Root/" + key)
                if text is None or (text != value if isinstance(value, str) else float(text) != value):
                    raise RuntimeError(f"Origin pie format mismatch: {key} {text!r}")
            sheet = op.find_sheet("w", f"[{book}]1")
            for i, field in enumerate(columns):
                values = sheet.to_list(i)
                if len(values) != len(rows) or any(
                        not math.isclose(value, row[field], rel_tol=1e-12) if field == "percent"
                        else value != row[field] for value, row in zip(values, rows)):
                    raise RuntimeError("Origin pie column mismatch: " + field)
        os.link(candidate, target)
    return {"graph": name, "total": sum(recipe["counts"]), "key": rows,
            "dimension": recipe["dimension"], "readback": "counts_and_format",
            "minimum_pair_ciede2000": distance,
            "review_color_pairs": low_contrast,
            "visual_validation": "not_run", "review_required": True}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output), indent=2))
