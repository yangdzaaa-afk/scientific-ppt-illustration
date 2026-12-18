# SPDX-License-Identifier: MIT
"""Check native text against real font inventories, and choose missing script slots."""

import argparse
import json
import re
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

from font_metrics import DEFAULT_ROOTS, _font_data, _has_glyph, _installed_fonts
from lxml import etree as ET

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
CHOICES = {
    "latin": ("Arial", "Liberation Sans", "Noto Sans", "DejaVu Sans"),
    "ea": (
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "PingFang SC",
        "Hiragino Sans GB",
        "SimSun",
        "DengXian",
    ),
    "cs": ("Arial", "Geeza Pro", "Noto Sans Arabic", "DejaVu Sans"),
    "symbol": (
        "Arial",
        "Segoe UI Symbol",
        "Apple Symbols",
        "Noto Sans Symbols 2",
        "DejaVu Sans",
    ),
}


def slot(c):
    n = ord(c)
    if (
        0x2E80 <= n <= 0x9FFF
        or 0xAC00 <= n <= 0xD7AF
        or 0xF900 <= n <= 0xFAFF
        or 0xFF00 <= n <= 0xFFEF
        or 0x20000 <= n <= 0x323AF
    ):
        return "ea"
    if 0x590 <= n <= 0x8FF or 0xFB1D <= n <= 0xFDFF or 0xFE70 <= n <= 0xFEFC:
        return "cs"
    if 0x2100 <= n <= 0x2BFF:
        return "symbol"
    return "latin"


@lru_cache(maxsize=1)
def faces():
    stamp = tuple(
        Path(r).stat().st_mtime_ns if Path(r).is_dir() else None for r in DEFAULT_ROOTS
    )
    return _installed_fonts(stamp)


def inventory():
    result = {}
    for face in faces():
        result.setdefault(face.family, []).append(face.style)
    return {name: sorted(set(styles)) for name, styles in result.items()}


@lru_cache(maxsize=8192)
def supports(face, char):
    stat = Path(face.path).stat()
    data, tables, _ = _font_data(face.path, face.index, stat.st_mtime_ns, stat.st_size)
    return _has_glyph(data, tables, ord(char))


def select(role, chars, devices=(), preferred=None, style="Regular"):
    """Keep a family only when its glyphs and weight are available."""
    candidates = CHOICES["latin"] + CHOICES[role] if role == "symbol" else CHOICES[role]
    names = dict.fromkeys(([preferred] if preferred else []) + list(candidates))
    for family in names:
        if any(style not in dev.get(family, ()) for dev in devices):
            continue
        for face in faces():
            if face.family != family or face.style != style:
                continue
            try:
                if all(supports(face, c) for c in set(chars) if not c.isspace()):
                    return family
            except (OSError, ValueError):
                continue
    return None


def set_script_fonts(shape, devices=(), *, explicit=False):
    """Only affect newly constructed runs, preserving native baselines."""
    try:
        if not faces() and not devices:
            return
    except (ImportError, ValueError):
        if devices:
            raise
        return
    for run in shape.xpath(".//a:r"):
        text = run.findtext(A + "t", "")
        props = run.find(A + "rPr")
        if props is None or not text:
            continue
        latin = props.find(A + "latin")
        family = latin.get("typeface") if latin is not None else None
        style = weight(props)
        for role in ("latin", "ea", "cs"):
            chars = "".join(
                c
                for c in text
                if (slot(c) if slot(c) != "symbol" else "latin") == role
                and not c.isspace()
            )
            if (
                not chars
                or (explicit and role == "latin")
                or (role != "latin" and props.find(A + role) is not None)
            ):
                continue
            if (
                role == "latin"
                and not devices
                and chars.isascii()
                and family == "Arial"
                and any(f.family == "Arial" for f in faces())
            ):
                continue
            kind = (
                "symbol"
                if role == "latin" and any(slot(c) == "symbol" for c in chars)
                else role
            )
            choice = (
                family
                if explicit and select(kind, chars, (), family, style) == family
                else select(kind, chars, devices, family, style)
            )
            if not choice and devices:
                raise ValueError(f"No common {style} font for {role} in {text[:50]}")
            if not choice:
                choice = select(kind, chars, (), family, "Regular")
            if choice:
                node = props.find(A + role)
                if node is None:
                    node = ET.SubElement(props, A + role)
                node.set("typeface", choice)
                if role == "ea" and any(0x3400 <= ord(c) <= 0x9FFF for c in chars):
                    props.set("altLang", "zh-CN")


def weight(props):
    return (
        " ".join(
            name
            for key, name in (("b", "Bold"), ("i", "Italic"))
            if props.get(key) in ("true", "1")
        )
        or "Regular"
    )


def audit(path, devices, *, origin=False):
    warnings = []
    seen = set()
    with ZipFile(path) as z:
        for name in z.namelist():
            if not re.fullmatch(r"ppt/slides/slide\d+\.xml", name):
                continue
            root = ET.fromstring(
                z.read(name), ET.XMLParser(resolve_entities=False, no_network=True)
            )
            for shape in root.iter(P + "sp"):
                label = shape.find(".//" + P + "cNvPr")
                for r in shape.iter(A + "r"):
                    props = r.find(A + "rPr")
                    if props is None:
                        props = ET.Element(A + "rPr")
                    text = r.findtext(A + "t", "")
                    style = weight(props)
                    for role in {slot(c) for c in text if not c.isspace()}:
                        chars = {c for c in text if slot(c) == role and not c.isspace()}
                        node = props.find(A + ("latin" if role == "symbol" else role))
                        family = node.get("typeface") if node is not None else None
                        if family:
                            seen.add(family)
                        issue = []
                        if not family or family.startswith("+"):
                            issue.append("inherited font")
                        else:
                            if select(role, chars, (), family, style) != family:
                                issue.append("local style or glyph unavailable")
                            issue.extend(
                                k
                                for k, d in devices.items()
                                if style not in d.get(family, ())
                            )
                        if issue:
                            warnings.append(
                                {
                                    "part": name,
                                    "shape": label.get("name")
                                    if label is not None
                                    else None,
                                    "role": role,
                                    "text": text[:45],
                                    "family": family,
                                    "style": style,
                                    "review": issue,
                                    "alternative": select(
                                        role, chars, devices.values(), None, style
                                    ),
                                }
                            )
        result = {"native_slide_fonts": sorted(seen), "review": warnings}
        if origin:
            from origin_emf import preview
            from origin_package import scan

            origins = set()
            here = inventory()
            for key, row in scan(path).items():
                emf = preview(z.read(row["emf"]), row["box_mm"][3])
                fonts = {
                    (f["font"], "Bold" if f["weight"] >= 600 else "Regular")
                    for f in emf["estimated_fonts"]
                }
                if not fonts:
                    warnings.append(
                        {
                            "part": row["emf"],
                            "shape": key,
                            "review": ["no readable EMF font records"],
                        }
                    )
                for family, style in sorted(fonts):
                    origins.add(family)
                    missing = [
                        k
                        for k, d in [("local", here), *devices.items()]
                        if style not in d.get(family, ())
                    ]
                    if missing:
                        warnings.append(
                            {
                                "part": row["emf"],
                                "shape": key,
                                "family": family,
                                "style": style,
                                "review": missing,
                            }
                        )
            result["origin_preview_fonts"] = sorted(origins)
        return result


def load_devices(paths, base=Path(".")):
    if not isinstance(paths, (list, tuple)):
        raise TypeError("Expected a list of device inventory paths")
    result = {}
    for p in paths:
        data = json.loads((base / p).read_text(encoding="utf-8-sig"))
        if (
            not isinstance(data, dict)
            or not data
            or not all(
                isinstance(v, list) and v and all(isinstance(s, str) for s in v)
                for v in data.values()
            )
        ):
            raise ValueError(f"Invalid font inventory: {p}")
        result[str(p)] = data
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pptx", type=Path, nargs="?")
    cli.add_argument("--device", type=Path, action="append", default=[])
    cli.add_argument(
        "--origin", action="store_true", help="Check Origin EMF font records too"
    )
    cli.add_argument("--out", type=Path)
    opt = cli.parse_args()
    if (opt.device or opt.origin) and not opt.pptx:
        cli.error("Provide the presentation to check")
    targets = load_devices(opt.device)
    result = audit(opt.pptx, targets, origin=opt.origin) if opt.pptx else inventory()
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if opt.out:
        with opt.out.open("x", encoding="utf8") as stream:
            stream.write(output)
    else:
        print(output)
