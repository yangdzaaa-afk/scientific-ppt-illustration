# SPDX-License-Identifier: MIT
"""Read and selectively change native Origin text without resetting layer scaling."""

import json
import math
import re
from pathlib import Path

ROLES = ("tick", "title", "colorbar", "legend", "spectrum", "formula", "panel")
TITLES = {"XB", "YL", "XT", "YR"}


def target_style(style):
    if style is None:
        path = Path(__file__).resolve().parents[1] / "assets/origin-layout.json"
        style = {
            k: v
            for k, v in json.loads(path.read_text(encoding="utf8"))["origin"].items()
            if k in {"font", "tick_pt", "title_pt", "colorbar_pt"}
        }
        style.update(
            font="Arial",
            tick_bold=False,
            title_bold=False,
            colorbar_bold=False,
            colorbar_pt=style["tick_pt"],
        )
    if not isinstance(style, dict) or not style:
        raise ValueError("Provide non-empty typography settings")
    for k, v in style.items():
        if k == "font" or k in {r + "_font" for r in ROLES}:
            ok = isinstance(v, str) and re.fullmatch(r"[\w .-]+", v)
        elif k in {f"{r}_pt" for r in ROLES}:
            ok = type(v) in (float, int) and 0 < v <= 200
        else:
            ok = k in {f"{r}_bold" for r in ROLES} and type(v) is bool
        if not ok:
            raise ValueError(f"Invalid typography setting: {k}")
    return style


def regular(text):
    # Strip only balanced bold spans, retaining nested italics, scripts and escapes.
    while r"\b(" in text:
        start = text.rindex(r"\b(")
        depth = 1
        for i in range(start + 3, len(text)):
            depth += (text[i] == "(") - (text[i] == ")")
            if depth == 0:
                text = text[:start] + text[start + 3 : i] + text[i + 1 :]
                break
        else:
            raise ValueError("Unbalanced Origin bold markup")
    return text


def inspect_graph(op, graph, style, roles, *, apply=False):
    families = {
        k: int(op.lt_float(f"font({v})"))
        for k, v in style.items()
        if k == "font" or k.endswith("_font")
    }
    if any(v <= 0 for v in families.values()):
        raise ValueError("Unknown font")
    result = {"layers": [], "differences": [], "warnings": []}
    seen = set()
    for i, layer in enumerate(graph):
        layer.activate()

        def read(key):
            value = op.lt_float(key)
            return value if math.isfinite(value) else None

        factor = read("layer.factor")
        record = {"factor": factor, "fields": {}, "custom": {}}
        result["layers"].append(record)
        if factor != 1:
            result["warnings"].append(
                f"{i}: layer.factor={factor}, check rendered size"
            )
        commands = []

        def compare(name, role, actual, record=record, i=i):
            record["fields"][name] = actual
            expected = {
                "pt": style.get(role + "_pt"),
                "bold": style.get(role + "_bold"),
                "font": families.get(role + "_font", families.get("font")),
            }
            diff = {
                k: v for k, v in expected.items() if v is not None and v != actual[k]
            }
            if diff:
                result["differences"].append([i, name, diff])
            return diff if apply else {}

        for axis in ("x", "y", "x2", "y2", "spectrum1"):
            bar = axis == "spectrum1"
            base = "spectrum1.labels." if bar else f"layer.{axis}.label."
            field = "fsize" if bar else "pt"
            pt = read(base + field)
            if pt is None:
                continue
            actual = {
                "pt": pt,
                "font": read(base + "font"),
                "bold": read(base + "bold"),
            }
            for k, v in compare(axis, "colorbar" if bar else "tick", actual).items():
                commands.append(
                    f"{base}{field if k == 'pt' else k}={int(v) if k != 'pt' else v};"
                )
        if commands:
            op.lt_exec("".join(commands))
        for obj in list(layer.obj.GraphObjects):
            name = obj.Name
            if name.startswith("_") or not obj.Text or obj.GetNumProp("show") != 1:
                continue
            key = f"{i}/{name}"
            role = roles.get(key, "title" if name in TITLES else None)
            text = obj.Text
            if name.lower() == "legend" and any(k.startswith("legend_") for k in style):
                role = roles.get(key, "legend")
            if role is None:
                record["custom"][name] = text
                continue
            if role not in ROLES:
                raise ValueError(f"Invalid role for {key}")
            seen.add(key)
            label = layer.label(name)
            plain = regular(text)
            actual = {
                "pt": label.get_float("fsize"),
                "font": label.get_int("font"),
                "bold": False
                if text == plain
                else True
                if text == rf"\b({plain})"
                else "mixed",
            }
            diff = compare(name, role, actual)
            visible = plain.replace(r"\(40)", "(").replace(r"\(41)", ")")
            if visible.count("(") != visible.count(")"):
                result["warnings"].append(f"{key}: check parentheses in {text}")
            if re.search(r"\\p\d+\(", text):
                result["warnings"].append(f"{key}: inline font scaling")
                if diff:
                    raise ValueError(f"{key}: resolve inline scaling first")
            if "bold" in diff:
                label.text = rf"\b({plain})" if diff["bold"] else plain
            if "font" in diff:
                label.set_int("font", diff["font"])
            if "pt" in diff:
                label.set_float("fsize", diff["pt"])
    if roles.keys() - seen:
        raise ValueError(f"Unknown or hidden text objects: {roles.keys() - seen}")
    graph[0].activate()
    if apply:
        op.lt_exec("doc -uw;")
    return result
