# SPDX-License-Identifier: MIT
"""Read observed structure and display dimensions without invoking ChemDraw."""

from hashlib import sha256
from math import dist, isfinite
from statistics import median
from struct import unpack_from

from chemdraw_identity import read_identity
from chemdraw_ole import SCALE_NS
from chemdraw_storage import CDX_HEADER


def records(data, *, offsets=False):
    """Read the bounded property subset used for CDX labels and bond geometry."""
    if not data.startswith(CDX_HEADER) or data[22:24] != b"\x00\x80":
        raise ValueError("invalid CDX document")
    pos, stack = 22, []
    while pos + 2 <= len(data):
        (tag,) = unpack_from("<H", data, pos)
        pos += 2
        if tag == 0:
            if not stack:
                break
            stack.pop()
            if not stack:
                return
        elif tag >= 0x8000:
            if pos + 4 > len(data) or len(stack) >= 128:
                raise ValueError("invalid CDX object")
            stack.append((tag, int.from_bytes(data[pos : pos + 4], "little")))
            pos += 4
            yield (stack, tag, b"", pos) if offsets else (stack, tag, b"")
        else:
            if not stack or pos + 2 > len(data):
                raise ValueError("invalid CDX property")
            n = int.from_bytes(data[pos : pos + 2], "little")
            pos += 2
            if n == 65535:
                n = int.from_bytes(data[pos : pos + 4], "little")
                pos += 4
            if pos + n > len(data):
                raise ValueError("truncated CDX property")
            item = stack, tag, data[pos : pos + n]
            yield (*item, pos) if offsets else item
            pos += n
    raise ValueError("unterminated CDX document")


def describe(data):
    labels, points, bonds, sizes = [], {}, {}, []
    atoms = 0
    line = None
    for stack, tag, raw in records(data):
        kind, idx = stack[-1]
        # Ignore fragments nested inside abbreviated atom labels.
        if sum(k == 0x8003 for k, _ in stack) > 1:
            continue
        if tag == 0x8004:
            atoms += 1
        elif tag == 0x200 and kind == 0x8004 and len(raw) == 8:
            points[idx] = [p / 65536 for p in unpack_from("<ii", raw)]
        elif tag in (0x604, 0x605) and kind == 0x8005:
            bonds.setdefault(idx, {})[tag] = int.from_bytes(raw, "little")
        elif tag == 0x807 and len(stack) == 1:
            line = int.from_bytes(raw, "little") / 65536
        elif tag == 0x700 and kind == 0x8006:
            count = int.from_bytes(raw[:2], "little")
            end = 2 + count * 10
            if end > len(raw):
                raise ValueError("invalid CDX text runs")
            for i in range(count):
                sizes.append(
                    int.from_bytes(raw[8 + 10 * i : 10 + 10 * i], "little") / 20
                )
            labels.append(raw[end:].decode("utf8", errors="replace"))
    result = {"cdx_sha256": sha256(data).hexdigest()}
    if not bonds and len(labels) == 1 and labels[0] and atoms <= 1:
        # Do not infer connectivity from a label, even when software offers a guess.
        result.update(kind="label", text=labels[0], smiles=None)
    else:
        result.update(kind="molecule", **read_identity(data))
    lengths = [
        dist(points[b[0x604]], points[b[0x605]])
        for b in bonds.values()
        if b.get(0x604) in points and b.get(0x605) in points
    ]
    return result, {
        "bond": median(lengths) if lengths else None,
        "label": median(sizes) if sizes else None,
        "line": line,
    }


def display(frame, storage, emf, dimensions):
    """Read scaled drawing metrics. A native EMF frame gives an estimate only."""
    sx, sy = frame.cx / 12700, frame.cy / 12700
    for parent in frame.iterancestors():
        if parent.tag.endswith("}grpSp"):
            transform = parent.find("./{*}grpSpPr/{*}xfrm")
            if transform is None:
                return {"source": "unmeasured group"}
            ext, child = transform.find("{*}ext"), transform.find("{*}chExt")
            sx *= int(ext.get("cx")) / int(child.get("cx"))
            sy *= int(ext.get("cy")) / int(child.get("cy"))
    details = frame.find(".//" + SCALE_NS + "drawing")
    if details is not None:
        if sha256(emf).hexdigest() != details.get("preview") or sha256(
            storage
        ).hexdigest() != details.get("storage"):
            return {"source": "stale preview or storage"}
        w, h = (float(details.get(k)) for k in ("width", "height"))
        dimensions = {k: float(details.get(k)) for k in ("bond", "label", "line")}
        source = "drawing"
    elif emf[40:44] == b" EMF" and dimensions.get("line"):
        l, t, r, b = unpack_from("<4i", emf, 24)
        w, h = (r - l) * 72 / 2540, (b - t) * 72 / 2540
        source = "native estimate"
    else:
        return {"source": "unmeasured"}
    if any(not isfinite(v) or v <= 0 for v in (w, h, sx, sy)):
        raise ValueError("invalid drawing dimensions")
    x, y = sx / w, sy / h
    return {
        "source": source,
        "distortion": round(max(x / y, y / x) - 1, 5),
        **{k + "_pt": round(v * (x + y) / 2, 4) for k, v in dimensions.items() if v},
    }


def compare_scales(decks, *, tolerance=0.05):
    """Identify outliers across decks, including repeated structures."""
    if not 0 <= tolerance < 1:
        raise ValueError("expected relative tolerance in [0,1)")
    rows = {
        f"{deck}/{key}": row
        for deck, items in decks.items()
        for key, row in items.items()
    }
    issues = {}
    typical = {}
    for field in ("bond_pt", "label_pt", "line_pt"):
        values = {
            k: r["display"][field] for k, r in rows.items() if field in r["display"]
        }
        if values:
            typical[field] = median(values.values())
            for k, v in values.items():
                if abs(v / typical[field] - 1) > tolerance:
                    issues.setdefault(k, []).append(field)
    repeated = {}
    for k, r in rows.items():
        d = r["display"]
        if d.get("distortion", 0) > tolerance:
            issues.setdefault(k, []).append("distortion")
        if (
            "bond_pt" not in d
            and r["kind"] == "molecule"
            or d["source"].startswith("stale")
        ):
            issues.setdefault(k, []).append("unverified scale")
        if r["smiles"]:
            repeated.setdefault(r["smiles"], []).append(k)
    for keys in repeated.values():
        values = [rows[k]["display"].get("bond_pt") for k in keys]
        if all(values) and max(values) / min(values) - 1 > tolerance:
            for k in keys:
                issues.setdefault(k, []).append("repeated structure")
    return {"median": typical, "review": issues}
