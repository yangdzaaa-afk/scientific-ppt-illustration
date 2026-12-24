# SPDX-License-Identifier: MIT
"""Review small runs and offset text boxes before converting to native scripts."""

import hashlib
import re

from native_scripts import A, M, W, _align, protected_runs

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
TOKEN = re.compile(r"(?:[+−-]?\d{1,3}[+−-]?|[+−-]|[ijknxyz]|max|min|ads|cat|ref|eq)")


def number(value):
    try:
        return int(value or 0)
    except ValueError:
        return 0


def size(r, ns):
    if ns == A:
        return number(r.find(ns + "rPr").get("sz"))
    s = r.find(W + "rPr/" + W + "sz")
    return number(s.get(W + "val")) if s is not None else 0


def plain(r, ns):
    if r is None or r.tag != ns + "r" or [c.tag for c in r] != [ns + "rPr", ns + "t"]:
        return False
    props = r[0]
    return not any(
        props.find(W + k) is not None for k in ("rPrChange", "vertAlign", "vanish")
    ) and not any(c.tag in (A + "hlinkClick", A + "hlinkMouseOver") for c in props)


def offset(r, ns):
    if ns == A:
        return number(r[0].get("baseline"))
    pos = r[0].find(W + "position")
    return number(pos.get(W + "val")) if pos is not None else 0


def runs(root):
    blocked = protected_runs(root)
    for p in root.iter(A + "p", W + "p"):
        ns = A if p.tag == A + "p" else W
        if any(
            t.tag
            in (M + "oMath", M + "oMathPara", W + "ins", W + "del", W + "fldSimple")
            for t in p.iterancestors()
        ):
            continue
        if any(
            p.find(".//" + t) is not None
            for t in (W + "fldChar", W + "instrText", A + "fld", W + "ins", W + "del")
        ):
            continue
        for r in p.findall(ns + "r"):
            base = r.getprevious()
            if r in blocked or base in blocked:
                continue
            if not plain(r, ns) or not plain(base, ns) or offset(base, ns):
                continue
            text, suffix = base[1].text or "", r[1].text or ""
            if (
                not text.endswith(tuple(")]"))
                and not text[-1:].isalpha()
                and not text.endswith("10")
            ):
                continue
            if not TOKEN.fullmatch(suffix):
                continue
            nominal, actual = size(base, ns), size(r, ns)
            shift = offset(r, ns)
            small = 0 < actual <= nominal * 0.85
            if not nominal or not (small or shift):
                continue
            if ns == A and shift in (-25000, 30000) and not small:
                continue
            yield ns, base, r, None, shift, "offset" if shift else "small"


def boxes(root):
    # Merge only independent, unrotated, single-run text boxes on the slide.
    if root.tag != P + "sld" or any(
        root.find(".//" + P + k) is not None for k in ("timing", "cxnSp", "extLst")
    ):
        return
    rects = []
    for shape in root.findall(P + "cSld/" + P + "spTree/" + P + "sp"):
        nv = shape.find(P + "nvSpPr/" + P + "cNvSpPr")
        x = shape.find(P + "spPr/" + A + "xfrm")
        props = shape.find(P + "spPr")
        body = shape.find(P + "txBody/" + A + "bodyPr")
        if (
            nv is None
            or nv.get("txBox") not in ("1", "true")
            or x is None
            or x.attrib
            or body is None
            or body.get("vert", "horz") != "horz"
            or body.get("rot", "0") != "0"
            or any(
                c.tag not in (A + "xfrm", A + "prstGeom", A + "noFill") for c in props
            )
            or any(
                shape.find(".//" + tag) is not None
                for tag in (
                    A + "hlinkClick",
                    A + "hlinkMouseOver",
                    P + "ph",
                    A + "fld",
                    A + "br",
                )
            )
        ):
            continue
        paras = shape.findall(P + "txBody/" + A + "p")
        if len(paras) != 1 or len(paras[0].findall(A + "r")) != 1:
            continue
        par = paras[0].find(A + "pPr")
        if par is not None and par.get("algn", "l") != "l":
            continue
        r = paras[0].find(A + "r")
        if not plain(r, A) or not size(r, A) or offset(r, A):
            continue
        pos, ext = x.find(A + "off"), x.find(A + "ext")
        if pos is None or ext is None:
            continue
        left, top, width, height = [
            int(k) for k in (pos.get("x"), pos.get("y"), ext.get("cx"), ext.get("cy"))
        ]
        em = size(r, A) * 127
        if 0 < height <= 2 * em and width > 0:
            rects.append((r, shape, ext, left, top + height / 2, width, em))
    pairs = []
    for child, box, _, x, y, width, sz in rects:
        if not TOKEN.fullmatch(child[1].text or "") or width > 4 * sz:
            continue
        for base, _, ext, bx, by, bw, em in rects:
            if (
                (base[1].text or "")[-1:].isalpha()
                and sz <= 0.85 * em
                and -0.12 * em <= x - bx - bw <= 0.32 * em
                and 0.12 * em <= abs(y - by) <= 0.7 * em
            ):
                pairs.append(
                    (A, base, child, (box, ext, x + width - bx), by - y, "box")
                )
    for pair in pairs:
        if sum(p[1] is pair[1] or p[2] is pair[2] for p in pairs) == 1:
            yield pair


def review_part(tree, part, data, report, choices):
    stamp = hashlib.sha256(data).hexdigest()[:16]
    root = tree.getroot()
    changed = False
    for i, (ns, base, child, merge, shift, kind) in enumerate(
        [*runs(root), *boxes(root)]
    ):
        key = f"{part}@{stamp}/{i}"
        report[key] = {
            "kind": kind,
            "base": base[1].text,
            "token": child[1].text,
            "suggested": ("super" if shift > 0 else "sub") if shift else None,
        }
        if key not in choices:
            continue
        mode = choices[key]
        if mode not in ("sub", "super"):
            raise ValueError("Choose sub or super")
        props = child[0]
        if ns == A:
            props.set("sz", str(size(base, ns)))
        else:
            pos = props.find(W + "position")
            if pos is not None:
                props.remove(pos)
            for tag in ("sz", "szCs"):
                s = props.find(W + tag)
                if s is not None:
                    s.set(W + "val", str(size(base, ns)))
        _align(props, ns, 30000 if mode == "super" else -25000)
        if merge:
            box, ext, width = merge
            ext.set("cx", str(width))
            base.addnext(child)
            box.getparent().remove(box)
        changed = True
    return changed
