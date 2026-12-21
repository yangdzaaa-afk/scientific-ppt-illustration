# SPDX-License-Identifier: MIT
"""Emit editable OMML from a small explicit tree of mathematical expressions."""

from lxml import etree
from native_scripts import M, SPACE


# Child order follows the OMML schema. Each slot can itself be a sequence.
ARGUMENTS = {
    "frac": ("f", ("num", "den")),
    "sub": ("sSub", ("e", "sub")),
    "sup": ("sSup", ("e", "sup")),
    "subsup": ("sSubSup", ("e", "sub", "sup")),
    "root": ("rad", ("deg", "e")),
}


def _arg(parent, name, value, depth):
    node = etree.SubElement(parent, M + name)
    node.extend(_expression(value, depth + 1))


def _expression(value, depth):
    if depth > 32:
        raise ValueError("Equation nesting exceeds 32 levels")
    if isinstance(value, str) and value and all(ord(ch) >= 32 for ch in value):
        run = etree.Element(M + "r")
        text = etree.SubElement(run, M + "t")
        text.set(SPACE, "preserve")
        text.text = value
        return [run]
    if isinstance(value, list) and value:
        return [node for child in value for node in _expression(child, depth + 1)]
    if not isinstance(value, dict) or len(value) != 1:
        raise ValueError("Provide equation text, a sequence, or a single OMML operator")
    op, args = next(iter(value.items()))
    if op in ARGUMENTS:
        name, slots = ARGUMENTS[op]
        if not isinstance(args, list) or len(args) != len(slots):
            raise ValueError(f"{op} requires {len(slots)} arguments")
        node = etree.Element(M + name)
        for slot, arg in zip(slots, args, strict=True):
            _arg(node, slot, arg, depth)
    elif op == "matrix":
        if (
            not isinstance(args, list)
            or not args
            or any(not isinstance(row, list) for row in args)
        ):
            raise ValueError("matrix requires rows of expressions")
        columns = len(args[0])
        if not columns or any(len(row) != columns for row in args):
            raise ValueError("matrix requires equal nonempty rows")
        node = etree.Element(M + "m")
        for row in args:
            entry = etree.SubElement(node, M + "mr")
            for arg in row:
                _arg(entry, "e", arg, depth)
    elif op == "aligned":
        if not isinstance(args, list) or not args:
            raise ValueError("aligned requires a list of equation rows")
        node = etree.Element(M + "eqArr")
        for row in args:
            _arg(node, "e", row, depth)
    elif op == "nary":
        if (
            not isinstance(args, list)
            or len(args) != 4
            or args[0] not in ("∫", "∬", "∭", "∮", "∑", "∏", "⋃", "⋂")
        ):
            raise ValueError(
                "nary requires an operator, lower limit, upper limit and expression"
            )
        node = etree.Element(M + "nary")
        props = etree.SubElement(node, M + "naryPr")
        etree.SubElement(props, M + "chr").set(M + "val", args[0])
        etree.SubElement(props, M + "limLoc").set(M + "val", "subSup")
        for slot, arg in zip(("sub", "sup", "e"), args[1:], strict=True):
            if arg is None and slot != "e":
                etree.SubElement(props, M + slot + "Hide").set(M + "val", "1")
                etree.SubElement(node, M + slot)
            else:
                _arg(node, slot, arg, depth)
    elif op == "delim":
        if (
            not isinstance(args, list)
            or len(args) != 3
            or not all(isinstance(ch, str) and len(ch) <= 1 for ch in args[:2])
        ):
            raise ValueError(
                "delim requires opening delimiter, closing delimiter and expression"
            )
        node = etree.Element(M + "d")
        props = etree.SubElement(node, M + "dPr")
        for name, char in zip(("begChr", "endChr"), args[:2], strict=True):
            etree.SubElement(props, M + name).set(M + "val", char)
        _arg(node, "e", args[2], depth)
    else:
        raise ValueError(f"Unknown equation operator {op!r}")
    return [node]


def equation(value):
    """Create an inline m:oMath node for a Word paragraph."""
    node = etree.Element(M + "oMath")
    node.extend(_expression(value, 0))
    return node
