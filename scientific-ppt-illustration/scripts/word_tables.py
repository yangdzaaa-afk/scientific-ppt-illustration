# SPDX-License-Identifier: MIT
"""Apply a publication table style to authored Word table cells."""

from math import isfinite

from lxml import etree
from native_scripts import W


def _child(parent, name, *, before=()):
    node = parent.find(W + name)
    if node is None:
        index = next(
            (
                i
                for i, child in enumerate(parent)
                if child.tag in {W + k for k in before}
            ),
            len(parent),
        )
        node = etree.Element(W + name)
        parent.insert(index, node)
    return node


def _properties(node, name):
    existing = node.find(W + name)
    if existing is None:
        existing = etree.Element(W + name)
        index = (
            1 if name == "trPr" and len(node) and node[0].tag == W + "tblPrEx" else 0
        )
        node.insert(index, existing)
    return existing


def _size(value):
    if (
        type(value) not in (float, int)
        or not isfinite(value)
        or not 0.25 <= value <= 12
    ):
        raise ValueError("Border weight must be 0.25–12 pt")
    return str(round(value * 8))


def _border(parent, name, size=None):
    node = etree.SubElement(parent, W + name, {W + "val": "single" if size else "nil"})
    if size:
        node.set(W + "sz", size)
        node.set(W + "color", "auto")


def three_line(
    table, *, header_rows=1, numeric_columns=(), rule_pt=1, header_rule_pt=0.5
):
    """Keep cell contents and merges, replacing only table rules and alignment."""
    rows = table.findall(W + "tr")
    if type(header_rows) is not int or not 1 <= header_rows < len(rows):
        raise ValueError("A three-line table needs header rows followed by data")
    if any(
        node.tag
        in {
            W + tag
            for tag in (
                "tblPrChange",
                "trPrChange",
                "tcPrChange",
                "cellIns",
                "cellDel",
                "cellMerge",
            )
        }
        for node in table.iter()
    ):
        raise ValueError("Resolve pending structural revisions in the selected table")
    if not isinstance(numeric_columns, (list, tuple)) or any(
        type(n) is not int or n < 1 for n in numeric_columns
    ):
        raise ValueError("Use one-based numeric_columns")
    grid = table.find(W + "tblGrid")
    width = 0 if grid is None else len(grid.findall(W + "gridCol"))
    if numeric_columns and max(numeric_columns) > width:
        raise ValueError("numeric_columns exceeds the Word table grid")
    outer, middle = _size(rule_pt), _size(header_rule_pt)
    props = _properties(table, "tblPr")
    borders = _child(
        props,
        "tblBorders",
        before=(
            "shd",
            "tblLayout",
            "tblCellMar",
            "tblLook",
            "tblCaption",
            "tblDescription",
        ),
    )
    borders.clear()
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        _border(borders, edge, outer if edge in {"top", "bottom"} else None)

    for index, row in enumerate(rows):
        tr = _properties(row, "trPr")
        head = index < header_rows
        flag = tr.find(W + "tblHeader")
        if head:
            _child(
                tr,
                "tblHeader",
                before=("tblCellSpacing", "jc", "hidden", "ins", "del", "trPrChange"),
            ).set(W + "val", "1")
        elif flag is not None:
            tr.remove(flag)
        overrides = row.find(W + "tblPrEx/" + W + "tblBorders")
        if overrides is not None:
            overrides.getparent().remove(overrides)
        before = tr.find(W + "gridBefore")
        column = 1 if before is None else 1 + int(before.get(W + "val", "0"))
        for cell in row.findall(W + "tc"):
            tc = _properties(cell, "tcPr")
            span = tc.find(W + "gridSpan")
            n = int(span.get(W + "val", "1")) if span is not None else 1
            old = tc.find(W + "tcBorders")
            if old is not None:
                tc.remove(old)
            if index == header_rows - 1:
                cell_borders = _child(
                    tc,
                    "tcBorders",
                    before=(
                        "shd",
                        "noWrap",
                        "tcMar",
                        "textDirection",
                        "tcFitText",
                        "vAlign",
                        "hideMark",
                    ),
                )
                _border(cell_borders, "bottom", middle)
            if not head and n == 1 and column in numeric_columns:
                for para in cell.findall(W + "p"):
                    ppr = _properties(para, "pPr")
                    if ppr.find(W + "pPrChange") is not None:
                        raise ValueError(
                            "Resolve pending paragraph format revisions before aligning values"
                        )
                    _child(
                        ppr,
                        "jc",
                        before=(
                            "textDirection",
                            "textAlignment",
                            "textboxTightWrap",
                            "outlineLvl",
                            "divId",
                            "cnfStyle",
                            "rPr",
                            "sectPr",
                            "pPrChange",
                        ),
                    ).set(W + "val", "right")
            column += n
