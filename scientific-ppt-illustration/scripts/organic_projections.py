# SPDX-License-Identifier: MIT
"""Explicit conformational diagrams, not chemical records or energy calculations.

Angles for Newman views run clockwise from 12 o'clock looking front to back.
Ring numbers begin at the right tip, then run along the nearer edge to the left.
No handedness, protonation, stereochemical assignment or contact is inferred.
"""

from math import cos, hypot, isfinite, radians, sin, sqrt
from unicodedata import east_asian_width

from chemdraw_ole import SchemeScale
from chemistry import formula_runs
from edit_native import set_semantic_metadata
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx_primitives import U, el, project

INK = "18262B"
BACK = "566B76"
MARK = "006C73"
PT = 90 / 72


def example_pages():
    """JSON-ready pages accepted at either scheme size. All are schematic."""
    return [
        {
            "kind": "projections",
            "title": "Six-membered rings",
            "note": "C1 is the right tip. The near edge runs from C2 to C3.",
            "entries": [
                {
                    "kind": "chair",
                    "caption": "Chair   /   axial up",
                    "substitutions": [
                        {
                            "vertex": 1,
                            "position": "axial",
                            "face": "up",
                            "label": "CH_{3}",
                        }
                    ],
                },
                {
                    "kind": "chair",
                    "caption": "Chair   /   equatorial down",
                    "substitutions": [
                        {
                            "vertex": 1,
                            "position": "equatorial",
                            "face": "down",
                            "label": "CH_{3}",
                        }
                    ],
                },
                {
                    "kind": "boat",
                    "caption": "Boat   /   flagpole pair",
                    "substitutions": [
                        {"vertex": i, "position": "flagpole", "label": "H"}
                        for i in (1, 4)
                    ],
                },
            ],
        },
        {
            "kind": "projections",
            "title": "Newman projections",
            "note": "View from front to back. Angles refer to the two methyl groups.",
            "entries": [
                {
                    "kind": "newman",
                    "caption": caption,
                    "front": ["CH_{3}", "H", "H"],
                    "back": ["CH_{3}", "H", "H"],
                    "dihedral": angle,
                }
                for angle, caption in [(60, "Gauche"), (180, "Anti")]
            ],
        },
        {
            "kind": "projections",
            "title": "Interaction diagrams",
            "note": "Schematic contacts only. Lengths do not represent measured distances.",
            "entries": [
                {
                    "kind": "interaction",
                    "interaction": "hydrogen_bond",
                    "labels": ["CH_{3}O", "H", "NH_{3}"],
                    "caption": "Hydrogen bond",
                },
                {
                    "kind": "interaction",
                    "interaction": "partial_bond",
                    "labels": ["C^{δ+}", "Cl^{δ−}"],
                    "caption": "Partial bond",
                },
            ],
        },
    ]


def _label(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or "\n" in value
        or "\r" in value
    ):
        raise ValueError("Provide a nonempty single-line projection label")
    return value


def _extent(value, pt):
    # Conservative label footprint for simple chemical symbols and short text.
    parts = formula_runs(_label(value), auto_subscripts=False)
    em = sum(
        (
            1
            if east_asian_width(ch) in "WF"
            else 0.32
            if ch in " ilI.,"
            else 0.76
            if ch.isupper()
            else 0.59
        )
        * (0.8 if run.baseline else 1)
        for run in parts
        for ch in run.text
    )
    return (em + 0.28) * pt * PT, 1.42 * pt * PT


def _text(c, name, value, x, y, pt, color=INK, bold=False, left=False):
    w, h = _extent(value, pt)
    # Use a wide text frame so PowerPoint never compresses a scientific run.
    frame = 800 - x - 15 if left else min(2 * min(x, 800 - x), w + 20)
    obj = c.formula_text(
        name,
        value,
        x if left else x - frame / 2,
        y - h / 2,
        frame,
        h,
        pt,
        color,
        font_name="Arial",
        bold=bold,
        auto_subscripts=False,
    )
    tf = obj.text_frame
    tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = False
    tf.paragraphs[0].alignment = PP_ALIGN.LEFT if left else PP_ALIGN.CENTER
    return obj


class _Drawing:
    """Plan a centred, editable entry before modifying the presentation."""

    def __init__(self, scheme, factor):
        self.bond = scheme.bond_pt * PT * factor
        self.line = scheme.line_pt * PT * factor
        self.pt = scheme.label_pt * factor
        self.elements = []
        self.boxes = []

    def segment(self, name, p, q, color=INK, weight=1, dash=None):
        self.elements.append(("line", name, (p, q, color, self.line * weight, dash)))
        self.boxes.append(
            (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
        )

    def circle(self, name, r, fill):
        self.elements.append(("circle", name, (r, fill)))
        self.boxes.append((-r, -r, r, r))

    def label(self, name, value, x, y, color=INK):
        w, h = _extent(value, self.pt)
        box = x - w / 2, y - h / 2, x + w / 2, y + h / 2
        for (kind, _, _), other in zip(reversed(self.elements), reversed(self.boxes)):
            if kind != "text":
                break
            if (
                min(box[2], other[2]) - max(box[0], other[0]) > 0
                and min(box[3], other[3]) - max(box[1], other[1]) > 0
            ):
                raise ValueError(
                    "Overlapping substituent labels; shorten the labels or change the view"
                )
        self.elements.append(("text", name, (value, x, y, color)))
        self.boxes.append(box)

    def layout(self, cx, span):
        x0 = min(b[0] for b in self.boxes)
        y0 = min(b[1] for b in self.boxes)
        x1 = max(b[2] for b in self.boxes)
        y1 = max(b[3] for b in self.boxes)
        if x1 - x0 > span - 14 or y1 - y0 > 292:
            raise ValueError("Reduce magnification or use fewer entries on the page")
        self.offset = (cx - (x0 + x1) / 2, 205 - (y0 + y1) / 2)

    def emit(self, c):
        dx, dy = self.offset
        for kind, name, args in self.elements:
            if kind == "text":
                value, x, y, col = args
                _text(c, name, value, x + dx, y + dy, self.pt, col)
            elif kind == "circle":
                r, fill = args
                c.ellipse(name, dx - r, dy - r, 2 * r, 2 * r, fill, INK, self.line)
            else:
                p, q, color, w, dash = args
                line = c.path(
                    name,
                    [("M", dx + p[0], dy + p[1]), ("L", dx + q[0], dy + q[1])],
                    None,
                    color,
                    w,
                )
                line._element.spPr.ln.set("cap", "rnd")
                if dash:
                    line._element.spPr.ln.append(el("prstDash", val=dash))


def ring_vertices(kind):
    """Ideal equal-length C-C vectors. Folding the second end gives the boat."""
    if kind not in ("chair", "boat"):
        raise ValueError("Expected chair or boat")
    h, z = sqrt(2) / 3, sqrt(2 / 3)
    return (
        (5 / 6, h, 0),
        (0.5, 0, z),
        (-0.5, 0, z),
        (-5 / 6, h if kind == "boat" else -h, 0),
        (-0.5, 0, -z),
        (0.5, 0, -z),
    )


def substituent_vector(kind, s):
    """Tetrahedral substituent direction relative to a fixed numbered view."""
    sites = ring_vertices(kind)
    v = s.get("vertex")
    if type(v) != int or not 1 <= v <= 6:
        raise ValueError("Ring vertex must be 1..6")
    i = v - 1
    position = s.get("position")
    if kind == "boat":
        if v not in (1, 4) or position not in ("flagpole", "outward") or "face" in s:
            raise ValueError(
                "Boat supports only explicit flagpole or outward at 1 and 4"
            )
        sign = 1 if v == 1 else -1
        return (-sign / 3, sqrt(8) / 3, 0) if position == "flagpole" else (sign, 0, 0)
    if position not in ("axial", "equatorial"):
        raise ValueError("Declare axial or equatorial explicitly")
    sign = 1 if i % 2 == 0 else -1
    up = (sign == 1) == (position == "axial")
    if s.get("face") != ("up" if up else "down"):
        raise ValueError(
            "Chair face must match alternating axial directions, with C1 axial up"
        )
    axis = (-sign / 3, sign * sqrt(8) / 3, 0)
    if position == "axial":
        return axis
    # In a tetrahedral frame the four unit vectors sum to zero.
    return tuple(
        2 * sites[i][j] - sites[i - 1][j] - sites[(i + 1) % 6][j] - axis[j]
        for j in range(3)
    )


def _ring(d, item):
    kind = item["kind"]
    coord = ring_vertices(kind)

    def xy(v):
        x, y, _ = project(v, azimuth=-10 if kind == "chair" else 0, elevation=13)
        # Oblique drawing convention: keep the chair axis vertical and
        # separate fore and aft bonds. A boat has no common axial direction.
        if kind == "chair":
            x += v[1] * cos(radians(10)) / sqrt(8)
            y += 0.115 * x
        return x * d.bond * 1.48, y * d.bond * 1.77

    points = list(map(xy, coord))
    for i in (4, 3, 5, 0, 2, 1):
        j = (i + 1) % 6
        d.segment(
            f"C{i + 1}–C{j + 1}",
            points[i],
            points[j],
            BACK if i == 4 else INK,
            1.65 if i == 1 else 1,
        )
    labels = []
    seen = set()
    if not isinstance(item.get("substitutions", []), list):
        raise TypeError("Provide a list of explicit substitutions")
    for s in item.get("substitutions", []):
        if (
            not isinstance(s, dict)
            or "label" not in s
            or set(s) - {"vertex", "label", "position", "face"}
        ):
            raise ValueError("Provide vertex, position, label and chair face")
        vector = substituent_vector(kind, s)
        key = s["vertex"], s["position"]
        if key in seen:
            raise ValueError("Duplicate substituent direction")
        seen.add(key)
        name = f"C{key[0]} {key[1]}"
        p = points[key[0] - 1]
        x, y = xy(vector)
        length = hypot(x, y)
        u, v = x / length, y / length
        cross = kind == "chair" and key in ((3, "axial"), (6, "axial"))
        extension = d.bond * (1.17 if cross else 0.83)
        q = p[0] + u * extension, p[1] + v * extension
        if cross:
            # Only C3 and C6 axial rays cross the other layer in this view.
            a, b = (points[4], points[5]) if key[0] == 3 else (points[1], points[2])
            crossing = a[1] + (b[1] - a[1]) * (p[0] - a[0]) / (b[0] - a[0])
            gap = max(2 * d.line, 0.085 * d.bond)
            if key[0] == 3:
                d.segment(
                    "Front axial clearance",
                    (p[0], crossing - gap),
                    (p[0], crossing + gap),
                    "FFFFFF",
                    3,
                )
            else:
                d.segment(name + " rear", p, (p[0], crossing - gap), MARK)
                p = (p[0], crossing + gap)
        d.segment(name, p, q, MARK)
        w, h = _extent(s["label"], d.pt)
        offset = (
            min(
                w / (2 * abs(u)) if u else float("inf"),
                h / (2 * abs(v)) if v else float("inf"),
            )
            + 2
        )
        labels.append(
            (name + " label", s["label"], q[0] + offset * u, q[1] + offset * v, MARK)
        )
    for values in labels:
        d.label(*values)


def _newman(d, item):
    angle = item.get("dihedral")
    if type(angle) not in (int, float) or not isfinite(angle):
        raise ValueError("Explicit finite dihedral in degrees required")
    labels = []
    r = 0.47 * d.bond
    eclipse = angle % 120 == 0
    for side, offset in (("back", angle), ("front", 0)):
        values = item.get(side)
        if not isinstance(values, list) or len(values) != 3:
            raise ValueError("Provide three labels each for front and back")
        if side == "front":
            d.circle("Rear carbon", r, "FFFFFF")
        for i, value in enumerate(values):
            phi = radians(offset + 120 * i)
            u, v = sin(phi), -cos(phi)
            rear = side == "back"
            start = r if rear else 0
            end = 1.28 * d.bond
            name = f"{side.capitalize()} {i + 1}"
            col = BACK if rear else INK
            d.segment(name, (u * start, v * start), (u * end, v * end), col)
            if eclipse:
                # Preserve exact alignment. Extending an extra line beyond a
                # front label could suggest that the groups bond to each other.
                if rear:
                    continue
                j = (i - int(angle // 120)) % 3
                value = _label(value) + " / " + _label(item["back"][j])
            w, h = _extent(value, d.pt)
            reach = end + abs(u) * w / 2 + abs(v) * h / 2 + 2
            labels.append((name + " label", value, u * reach, v * reach, col))
    d.circle("Front carbon", 0.068 * d.bond, INK)
    for values in labels:
        d.label(*values)
    return f"{angle:g}°" + ("   (front / back)" if eclipse else "")


def _interaction(d, item):
    mode = item.get("interaction")
    labels = item.get("labels")
    if mode not in ("hydrogen_bond", "partial_bond", "contact") or not isinstance(
        labels, list
    ):
        raise ValueError("Declare interaction and labels")
    if mode == "hydrogen_bond":
        if len(labels) != 3 or labels[1] != "H":
            raise ValueError("Specify donor, explicit H and acceptor")
    elif len(labels) != 2:
        raise ValueError("Specify exactly two endpoints")
    x = 0
    centers = []
    for i, label in enumerate(labels):
        w, _ = _extent(label, d.pt)
        centers.append(x + w / 2)
        x += w
        if i < len(labels) - 1:
            donor = mode == "hydrogen_bond" and i == 0
            end = x + d.bond * (0.69 if donor else 1.07)
            d.segment(
                "D–H" if donor else mode,
                (x, 0),
                (end, 0),
                INK if donor else MARK,
                dash=None
                if donor
                else ("dash" if mode == "partial_bond" else "sysDot"),
            )
            x = end
    for i, (label, x) in enumerate(zip(labels, centers)):
        d.label(f"Endpoint {i + 1}", label, x, 0)


def render_projections(canvas, page, scheme):
    """Render into the current 800 × 450 slide. Return one group per entry."""
    if page.get("kind") != "projections" or not isinstance(scheme, SchemeScale):
        raise ValueError("Expected a projections page and SchemeScale")
    if (canvas.presentation.slide_width, canvas.presentation.slide_height) != (
        800 * U,
        450 * U,
    ):
        raise ValueError("Projections require an 800 × 450 canvas")
    entries = page.get("entries")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 3:
        raise ValueError("Provide one to three projection entries")
    factor = page.get(
        "magnification", max(1, min(3, 42 / scheme.bond_pt, 20 / scheme.label_pt))
    )
    if type(factor) not in (int, float) or not isfinite(factor) or factor <= 0:
        raise ValueError("Magnification must be positive")
    title = _label(page.get("title"))
    note = page.get("note")
    if _extent(title, 18)[0] > 744 or note and _extent(note, 11)[0] > 744:
        raise ValueError("Shorten the page title or note")
    plan = []
    span = 762 / len(entries)
    for i, item in enumerate(entries):
        d = _Drawing(scheme, factor)
        kind = item.get("kind")
        allowed = {
            "chair": {"substitutions"},
            "boat": {"substitutions"},
            "newman": {"front", "back", "dihedral"},
            "interaction": {"interaction", "labels"},
        }
        if kind not in allowed or set(item) - allowed[kind] - {"kind", "caption"}:
            raise ValueError("Unsupported projection or unrecognized entry field")
        angle = {
            "chair": _ring,
            "boat": _ring,
            "newman": _newman,
            "interaction": _interaction,
        }[kind](d, item)
        caption = item.get("caption", "")
        if angle:
            caption = (caption + "   " if caption else "") + angle
        if caption and _extent(caption, 12)[0] > span - 10:
            raise ValueError("Shorten the entry caption")
        cx = 19 + span * (i + 0.5)
        d.layout(cx, span)
        plan.append((item, d, cx, caption))
    _text(canvas, "Title", title, 27, 30, 18, bold=True, left=True)
    groups = []
    for i, (item, d, cx, caption) in enumerate(plan, 1):
        start = len(canvas.slide.shapes)
        d.emit(canvas)
        if caption:
            _text(canvas, "Caption", caption, cx, 371, 12)
        group = canvas.group(
            f"{item['kind'].capitalize()} {i}", list(canvas.slide.shapes)[start:]
        )
        set_semantic_metadata(
            group,
            {"role": "projection schematic", "entry": item, "magnification": factor},
        )
        groups.append(group)
    if note:
        _text(canvas, "Note", note, 27, 421, 11, BACK, left=True)
    return groups
