# SPDX-License-Identifier: MIT
"""Preserve vector paths while recovering searchable text in fresh Origin PDFs."""

import re
from functools import lru_cache


def _codes(font):
    """Read the explicit /s<decimal Unicode value> labels used by Origin."""
    if "/Encoding" not in font:
        return {}
    encoding = font["/Encoding"]
    if not isinstance(encoding, dict) or "/Differences" not in encoding:
        return {}
    chars = font["/CharProcs"]
    code = None
    mapping = {}
    for item in encoding["/Differences"]:
        if isinstance(item, int):
            code = int(item)
            continue
        match = re.fullmatch(r"/s([0-9]{1,7})", str(item))
        if (
            not match
            or code is None
            or code in mapping
            or not 0 <= code <= 255
            or item not in chars
        ):
            return {}
        cp = int(match[1])
        if cp > 0x10FFFF or not chr(cp).isprintable():
            return {}
        mapping[code] = (chr(cp), item)
        code += 1
    return mapping


def _cmap(mapping):
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /Adobe-Identity-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<00> <FF>",
        "endcodespacerange",
    ]
    keys = sorted(mapping)
    for i in range(0, len(keys), 100):
        block = keys[i : i + 100]
        lines.append(f"{len(block)} beginbfchar")
        for code in block:
            text = mapping[code][0].encode("utf-16-be").hex().upper()
            lines.append(f"<{code:02X}> <{text}>")
        lines.append("endbfchar")
    lines.extend(
        ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end", ""]
    )
    return "\n".join(lines).encode("ascii")


def _individual(page):
    """Width adjustments must never shift a subsequent character."""
    from pypdf.errors import PdfReadError

    try:
        stream = page.get_contents()
        if stream is None or len(stream.get_data()) > 8_000_000:
            return False
        ready = False
        seen = False
        for args, op in stream.operations:
            if op in (b"TJ", b"'", b'"', b"Do"):
                return False
            if op in (b"BT", b"Tm", b"Td", b"TD", b"T*"):
                ready = True
            if op == b"Tj":
                if not ready or len(args) != 1 or len(args[0].original_bytes) != 1:
                    return False
                seen = True
                ready = False
        return seen
    except (PdfReadError, AttributeError, TypeError, ValueError):
        return False


def _procedures(font, mapping):
    """Use each Type 3 glyph's own horizontal advance, in glyph units."""
    first, last = int(font["/FirstChar"]), int(font["/LastChar"])
    widths = []
    for code in range(first, last + 1):
        name = mapping[code][1]
        raw = font["/CharProcs"][name].get_data()
        tokens = raw[:256].split()
        if (
            len(tokens) < 3
            or tokens[1] != b"0"
            or not (tokens[2] == b"d0" or len(tokens) > 6 and tokens[6] == b"d1")
        ):
            return None
        if not tokens[0].isdigit() or int(tokens[0]) > 65535:
            return None
        widths.append(int(tokens[0]))
    return widths


# Resolve known faces explicitly. Never use a PDF resource name as a path.
_FACES = {
    "ArialMT": "arial.ttf",
    "Arial-BoldMT": "arialbd.ttf",
    "Arial-ItalicMT": "ariali.ttf",
    "Arial-BoldItalicMT": "arialbi.ttf",
    "TimesNewRomanPSMT": "times.ttf",
    "TimesNewRomanPS-BoldMT": "timesbd.ttf",
    "TimesNewRomanPS-ItalicMT": "timesi.ttf",
    "TimesNewRomanPS-BoldItalicMT": "timesbi.ttf",
    "Calibri": "calibri.ttf",
    "Calibri-Bold": "calibrib.ttf",
    "Calibri-Italic": "calibrii.ttf",
    "Calibri-BoldItalic": "calibriz.ttf",
}


@lru_cache(maxsize=16)
def _windows_widths(face):
    if face not in _FACES:
        return None
    try:
        from fontTools.ttLib import TTFont, TTLibError
    except ImportError:
        return None
    from pathlib import Path

    from font_metrics import DEFAULT_ROOTS

    for root in DEFAULT_ROOTS:
        path = Path(root) / _FACES[face]
        if not path.is_file():
            continue
        try:
            with TTFont(path, lazy=True) as tt:
                if tt["name"].getDebugName(6) != face:
                    continue
                cmap = tt.getBestCmap()
                if not cmap:
                    continue
                units = tt["head"].unitsPerEm
                metrics = tt["hmtx"]
                widths = []
                for i in range(256):
                    char = bytes([i]).decode("cp1252", errors="replace")
                    glyph = cmap.get(ord(char)) if char != "\ufffd" else None
                    widths.append(
                        round(metrics[glyph][0] * 1000 / units) if glyph else 0
                    )
                return tuple(widths)
        except (TTLibError, OSError, KeyError, ValueError, ZeroDivisionError):
            continue
    return None


def _simple_widths(font):
    if (
        font.get("/Encoding") != "/WinAnsiEncoding"
        or font.get("/FirstChar") != 0
        or font.get("/LastChar") != 0
        or "/FontDescriptor" not in font
        or len(font["/Widths"]) != 1
    ):
        return None
    desc = font["/FontDescriptor"]
    face = font.get("/BaseFont")
    if (
        not face
        or desc.get("/FontName") != face
        or any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3"))
    ):
        return None
    return _windows_widths(str(face).removeprefix("/"))


def improve(writer, page):
    """Operate only on a new, single-page Origin export owned by writer."""
    from pypdf.errors import PdfReadError
    from pypdf.generic import ArrayObject, DecodedStreamObject, NameObject, NumberObject

    stats = {
        "unicode_fonts": 0,
        "unicode_glyphs": 0,
        "type3_widths": 0,
        "truetype_widths": 0,
    }
    if "/Resources" not in page or "/Font" not in page["/Resources"]:
        return stats
    independent = _individual(page)
    for resource in page["/Resources"]["/Font"].values():
        try:
            font = resource.get_object()
            if "/ToUnicode" in font:
                continue
            kind = font.get("/Subtype")
            if kind == "/Type3":
                mapping = _codes(font)
                first, last = int(font["/FirstChar"]), int(font["/LastChar"])
                if (
                    not mapping
                    or not 0 <= first <= last <= 255
                    or set(mapping) != set(range(first, last + 1))
                ):
                    continue
                cmap = DecodedStreamObject()
                cmap.set_data(_cmap(mapping))
                font[NameObject("/ToUnicode")] = writer._add_object(cmap)
                stats["unicode_fonts"] += 1
                stats["unicode_glyphs"] += len(mapping)
                widths = _procedures(font, mapping) if independent else None
            elif kind == "/TrueType" and independent:
                widths = _simple_widths(font)
            else:
                continue
            if widths:
                font[NameObject("/Widths")] = ArrayObject(
                    NumberObject(v) for v in widths
                )
                if kind == "/TrueType":
                    font[NameObject("/LastChar")] = NumberObject(255)
                    stats["truetype_widths"] += 1
                else:
                    stats["type3_widths"] += 1
        except (
            PdfReadError,
            AttributeError,
            TypeError,
            KeyError,
            ValueError,
            IndexError,
            OverflowError,
        ):
            # Unknown resource dictionaries are still valid native exports.
            continue
    return stats
