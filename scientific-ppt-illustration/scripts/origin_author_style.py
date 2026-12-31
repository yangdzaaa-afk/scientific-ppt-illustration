"""Learn repeatable visual choices from trusted Origin graphs, without graph content."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from origin_package import digest
from origin_style import extract, load_profile

FORMAT = "origin-author-style-1"
FIELDS = ("font", "tick_pt", "title_pt", "axis_pt", "line_pt", "colors")


def _validate(values):
    if not isinstance(values, dict) or values.keys() - set(FIELDS):
        raise ValueError("Only author typography, line widths and series colors are reusable")
    result = {}
    for key, value in values.items():
        if key == "font":
            if not isinstance(value, str) or not re.fullmatch(r"[\w .-]{1,100}", value) or not value.strip():
                raise ValueError("Invalid font family")
        elif key == "colors":
            if not isinstance(value, (tuple, list)) or not value or not all(
                isinstance(c, str) and re.fullmatch("#[0-9a-fA-F]{6}", c) for c in value
            ):
                raise ValueError("Invalid author palette")
            value = tuple(dict.fromkeys(c.upper() for c in value))
        elif type(value) not in (float, int) or not 0 < value <= 144:
            raise ValueError(f"Invalid {key}")
        result[key] = value
    return result


def _observations(record):
    metrics = load_profile(record)
    values = {k: metrics[k] for k in FIELDS if k in metrics}
    plots = record.get("observed", {}).get("plots", [])
    if plots and all("color" in row for row in plots):
        values["colors"] = [row["color"] for row in plots]
    return _validate(values)


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _personal(record):
    if record.get("format") == FORMAT:
        return _validate(record["profile"])
    if record.get("format") == "origin-style-1":
        return _observations(record)
    # Accept the existing chart preset vocabulary, never its axisLabels or ranges.
    style = record.get("style", {})
    result = {
        dest: style[src] for dest, src in zip(FIELDS, (
            "fontFace", "tickLabelPt", "axisTitlePt", "axisThicknessPt", "lineWidthPt"
        )) if src in style
    }
    colors = record.get("colors", {})
    if colors:
        result["colors"] = colors.get("groupCurvePalette") or colors.get("themePalette")
    if not result:
        raise ValueError("Missing personal style")
    return _validate(result)


def build_style(references, output, preset=None):
    """Each graph has one vote per measured property. Never average conflicting styles."""
    output = Path(output)
    if output.suffix.lower() != ".json" or not references:
        raise ValueError("Supply reference graphs and a new JSON output")
    if output.exists():
        raise FileExistsError(output)
    seen, samples = set(), []
    with TemporaryDirectory() as tmp:
        for i, path in enumerate(map(Path, references)):
            if path.suffix.lower() in (".opju", ".opj"):
                dest = Path(tmp) / f"style{i}.json"
                extract(path, dest, None, 0, True)
                record = _read(dest)
            elif path.suffix.lower() == ".json":
                record = _read(path)
            else:
                raise ValueError("Use trusted Origin projects or extract-style JSON")
            identity = (record.get("source_sha256") or digest(path.read_bytes()),
                        record.get("graph"), record.get("layer", 0))
            if identity in seen:
                raise ValueError("Duplicate reference graph")
            seen.add(identity)
            samples.append(_observations(record))
    fallback = _personal(_read(Path(preset))) if preset else {}
    profile, evidence = {}, {}
    for field in FIELDS:
        votes = Counter(s[field] for s in samples if field in s)
        if votes:
            value, n = votes.most_common(1)[0]
            if n * 2 <= votes.total():
                evidence[field] = {"source": "conflict", "observations": votes.total()}
                continue
            evidence[field] = {"source": "references", "support": n, "observations": votes.total()}
        elif field in fallback:
            value = fallback[field]
            evidence[field] = {"source": "preset"}
        else:
            continue
        profile[field] = list(value) if field == "colors" else value
    if not any(v["source"] == "references" for v in evidence.values()):
        raise ValueError("No unambiguous reference properties; choose matching examples")
    record = {"format": FORMAT, "references": len(samples), "profile": profile, "evidence": evidence}
    from origin_publication import METRICS, stored_points

    planned = {}
    stored_points({k: v for k, v in profile.items() if k in METRICS}, receipt=planned)
    if planned:
        record["planned_point_storage"] = planned
    with output.open("x", encoding="utf8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2, allow_nan=False)
    return record


def bind(cfg, record):
    """Bind before inferred layout defaults, preserving explicit scopes on each panel."""
    values = _validate(record["profile"])
    named = []
    for sheet in cfg["figures"]:
        reserved = {
            k for obj in (cfg, sheet)
            for scope in ("layout_defaults", "project", "profile", "journal", "request", "publication_pt")
            for k, v in obj.get(scope, {}).items() if v is not None
        }
        if "palette" in cfg or "semantic_palette" in cfg or "series_colors" in cfg:
            reserved.add("colors")
        for panel in sheet["panels"]:
            if (panel.get("template") or panel.get("drawing")
                    or panel.get("kind", "line") not in ("line", "line_symbol", "scatter")
                    or Path(panel.get("source", "")).suffix.lower() not in (".csv", ".tsv", ".txt", ".xlsx")):
                continue
            panel["_author_style"] = {
                k: list(v) if k == "colors" else v for k, v in values.items()
                if k not in reserved and k not in panel and k not in panel.get("publication_pt", {})
            }

            if panel.get("series") and "colors" in panel["_author_style"]:
                named.append(panel)
    # Registration order is independent of subsequent column permutations.
    if named:
        names = dict.fromkeys(name for panel in named for name in panel["series"])
        palette = values["colors"]
        mapping = dict(zip(names, palette)) if len(names) <= len(palette) else {}
        for panel in named:
            panel["_author_style"].pop("colors")
            if mapping:
                panel["_author_style"]["colors"] = [mapping[name] for name in panel["series"]]


def appearance(item, count, options):
    values = _validate(item["_author_style"])
    palette = values.pop("colors", ())
    # Never repeat a small palette across a larger experiment, or displace explicit colors.
    if count and len(palette) >= count and not options.get("colors") and not item.get("colors"):
        values["colors"] = list(palette[:count])
        item["colors"] = values["colors"]
    return options | values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("references", type=Path, nargs="+")
    parser.add_argument("--preset", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build_style(args.references, args.output, args.preset)
