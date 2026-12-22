# SPDX-License-Identifier: MIT
"""Emit editable OMML from a small explicit tree of mathematical expressions."""

from lxml import etree
from native_scripts import M, SPACE, scientific_segments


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


def _scripted(base, sub, sup, depth):
    """Build right-hand scripts without changing the supplied base expression."""
    if sub is None and sup is None:
        return _expression(base, depth)
    if sub is not None and sup is not None:
        tag = "sSubSup"
    elif sub is not None:
        tag = "sSub"
    else:
        tag = "sSup"
    node = etree.Element(M + tag)
    _arg(node, "e", base, depth)
    if sub is not None:
        _arg(node, "sub", sub, depth)
    if sup is not None:
        _arg(node, "sup", sup, depth)
    return [node]


def _upright(text):
    run = etree.Element(M + "r")
    props = etree.SubElement(run, M + "rPr")
    etree.SubElement(props, M + "nor")
    leaf = etree.SubElement(run, M + "t")
    leaf.set(SPACE, "preserve")
    leaf.text = text
    return run


def _chemistry(text):
    """Use the same explicit script markers as native Word and PowerPoint labels."""
    if (
        not isinstance(text, str)
        or not text.strip()
        or any(ord(ch) < 32 for ch in text)
    ):
        raise ValueError("chem requires one nonempty line of chemical notation")
    parts = list(scientific_segments(text))
    result = []
    for value, level in parts:
        if not level:
            if any(c in value for c in "{}"):
                raise ValueError("Use balanced chemical script markers")
            result.append(_upright(value))
            continue
        if not result:
            raise ValueError("Use prescript for a leading isotope or tensor index")
        base = result.pop()
        slot = "sub" if level < 0 else "sup"
        if base.tag == M + "r":
            node = etree.Element(M + ("sSub" if level < 0 else "sSup"))
            etree.SubElement(node, M + "e").append(base)
        elif base.tag == M + ("sSup" if level < 0 else "sSub"):
            node = base
            node.tag = M + "sSubSup"
        else:
            raise ValueError("Use one subscript and one superscript per chemical base")
        arg = etree.Element(M + slot)
        arg.append(_upright(value))
        node.insert(1 if level < 0 else len(node), arg)
        result.append(node)
    return result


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
    if op == "chem":
        return _chemistry(args)
    if op == "tensor":
        if (
            not isinstance(args, dict)
            or set(args) - {"base", "left_sub", "left_sup", "right_sub", "right_sup"}
            or "base" not in args
            or all(args.get(key) is None for key in ("left_sub", "left_sup", "right_sub", "right_sup"))
        ):
            raise ValueError("tensor requires base and at least one explicit index")
        right = _scripted(args["base"], args.get("right_sub"), args.get("right_sup"), depth)
        if args.get("left_sub") is None and args.get("left_sup") is None:
            return right
        node = etree.Element(M + "sPre")
        for slot, value in (("sub", args.get("left_sub")), ("sup", args.get("left_sup"))):
            if value is None:
                etree.SubElement(node, M + slot)
            else:
                _arg(node, slot, value, depth)
        e = etree.SubElement(node, M + "e")
        e.extend(right)
        return [node]
    if op == "reaction":
        if (
            not isinstance(args, dict)
            or set(args) - {"reactants", "products", "conditions", "arrow"}
            or "reactants" not in args
            or "products" not in args
            or not args["reactants"]
            or not args["products"]
        ):
            raise ValueError("reaction requires explicit reactants and products")
        arrow = args.get("arrow", "→")
        if not isinstance(arrow, str) or not arrow.strip() or any(ord(c) < 32 for c in arrow):
            raise ValueError("reaction arrow must be printable text")
        middle = arrow if args.get("conditions") is None else f"[{args['conditions']}] {arrow}"
        return _expression([args["reactants"], f" {middle} ", args["products"]], depth)
    if op == "prescript":
        if not isinstance(args, list) or len(args) != 3 or args[1:] == [None, None]:
            raise ValueError(
                "prescript requires base, left subscript and left superscript"
            )
        node = etree.Element(M + "sPre")
        for slot, arg in zip(("sub", "sup"), args[1:], strict=True):
            if arg is None:
                etree.SubElement(node, M + slot)
            else:
                _arg(node, slot, arg, depth)
        _arg(node, "e", args[0], depth)
    elif op in ARGUMENTS:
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
