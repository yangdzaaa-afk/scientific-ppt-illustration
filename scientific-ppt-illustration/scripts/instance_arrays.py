# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Bounded 2-D instance placement and seeded conceptual disk packing.

All positions share Canvas logical units (90 px/in when used with Canvas).
Placements are independent data; the module does not infer scientific positions,
atomic lattices, measured particle sizes or concentrations from random layouts.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import islice
from math import atan2, cos, degrees, hypot, isfinite, radians, sin, sqrt
from numbers import Real
from random import Random


def _finite(value, label):
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise ValueError(label + " must be finite numeric data")
    return float(value)


def _integer(value, label, minimum=1):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{label} must be an integer of at least {minimum}")
    return value


def _pair(value, label):
    try:
        values = tuple(islice(iter(value), 3))
    except TypeError as error:
        raise ValueError(label + " must contain two numeric values") from error
    if len(values) != 2:
        raise ValueError(label + " must contain two numeric values")
    return tuple(_finite(item, label) for item in values)


def _count(count, max_instances):
    _integer(max_instances, "max_instances")
    _integer(count, "count")
    if count > max_instances:
        raise ValueError("placement count exceeds max_instances budget")
    return count


@dataclass(frozen=True)
class Pose:
    """A local 2-D placement; positive degrees rotate clockwise in Canvas."""
    x: float
    y: float
    rotation: float = 0
    scale: float = 1

    def __post_init__(self):
        for key in ("x", "y", "rotation", "scale"):
            _finite(getattr(self, key), key)
        if self.scale <= 0:
            raise ValueError("scale must be positive")


@dataclass(frozen=True)
class DiskPose:
    """A complete disk in a rectangular container, in common model units."""
    x: float
    y: float
    radius: float

    def __post_init__(self):
        for key in ("x", "y", "radius"):
            _finite(getattr(self, key), key)
        if self.radius <= 0:
            raise ValueError("radius must be positive")

    def pose(self, base_radius=1):
        """Scale a factory's known base radius to this disk's drawn radius."""
        base_radius = _finite(base_radius, "base_radius")
        if base_radius <= 0:
            raise ValueError("base_radius must be positive")
        return Pose(self.x, self.y, scale=self.radius / base_radius)


class PackingError(ValueError):
    """A bounded search did not reach count; no partial packing is returned."""
    def __init__(self, requested, placed, attempts):
        self.requested, self.placed, self.attempts = requested, placed, attempts
        super().__init__(f"Disk packing reached {placed}/{requested} after {attempts} attempts; "
                         "increase bounds/budget or reduce count/radii/gap")


def rectangular_array(rows, columns, *, pitch=(40, 40), origin=(0, 0),
                      rotation=0, scale=1, max_instances=2000):
    """Row-major rectangular centers; rotation affects each unit, not the grid."""
    rows, columns = _integer(rows, "rows"), _integer(columns, "columns")
    _count(rows * columns, max_instances)
    dx, dy = _pair(pitch, "pitch")
    if dx <= 0 or dy <= 0:
        raise ValueError("pitch must be positive")
    x0, y0 = _pair(origin, "origin")
    Pose(x0, y0, rotation, scale)
    return tuple(Pose(x0 + column * dx, y0 + row * dy, rotation, scale)
                 for row in range(rows) for column in range(columns))


def hex_lattice(rows, columns, *, pitch=40, origin=(0, 0), rotation=0,
                scale=1, max_instances=2000):
    """Staggered triangular point lattice, not a generated atomic structure.

    Each row has columns centers; odd rows shift right by pitch/2. Nearest
    neighbor center spacing is pitch and row spacing is sqrt(3)*pitch/2.
    """
    rows, columns = _integer(rows, "rows"), _integer(columns, "columns")
    _count(rows * columns, max_instances)
    pitch = _finite(pitch, "pitch")
    if pitch <= 0:
        raise ValueError("pitch must be positive")
    x0, y0 = _pair(origin, "origin")
    Pose(x0, y0, rotation, scale)
    return tuple(Pose(x0 + (column + (row % 2) / 2) * pitch,
                      y0 + row * sqrt(3) * pitch / 2, rotation, scale)
                 for row in range(rows) for column in range(columns))


def radial_array(count, radius, *, center=(0, 0), start_deg=0,
                 orientation="radial", rotation_offset=0, scale=1,
                 max_instances=2000):
    """Full-circle centers with radial, tangential or fixed unit orientation."""
    _count(count, max_instances)
    radius = _finite(radius, "radius")
    if radius <= 0:
        raise ValueError("radius must be positive")
    if orientation not in {"radial", "tangential", "fixed"}:
        raise ValueError("orientation must be radial, tangential or fixed")
    x0, y0 = _pair(center, "center")
    start_deg = _finite(start_deg, "start_deg")
    rotation_offset = _finite(rotation_offset, "rotation_offset")
    Pose(x0, y0, rotation_offset, scale)
    result = []
    for index in range(count):
        angle = start_deg + 360 * index / count
        rotation = (0 if orientation == "fixed" else angle +
                    (90 if orientation == "tangential" else 0))
        result.append(Pose(x0 + radius * cos(radians(angle)),
                           y0 + radius * sin(radians(angle)),
                           rotation + rotation_offset, scale))
    return tuple(result)


def path_array(points, count, *, include_end=True, scale=1,
               rotation_offset=0, max_instances=2000, max_points=10000):
    """Place along an open 2-D polyline by equal accumulated arc length.

    At an interior vertex, orientation follows the outgoing segment; at the
    final endpoint it follows the last segment. Sharp turns are not smoothed.
    include_end=False omits the final endpoint and uses spacing length/count.
    Input is read only through max_points+1 vertices before rejecting overflow.
    """
    _count(count, max_instances)
    _integer(max_points, "max_points", minimum=2)
    if not isinstance(include_end, bool):
        raise ValueError("include_end must be boolean")
    try:
        points = tuple(islice(iter(points), max_points + 1))
    except TypeError as error:
        raise ValueError("points must be an iterable of coordinate pairs") from error
    if len(points) > max_points:
        raise ValueError("path point count exceeds max_points budget")
    points = tuple(_pair(point, "path point") for point in points)
    if len(points) < 2:
        raise ValueError("path needs at least two points")
    lengths = tuple(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))
    if any(length <= 1e-12 for length in lengths):
        raise ValueError("consecutive path vertices must differ")
    if hypot(points[-1][0] - points[0][0], points[-1][1] - points[0][1]) <= 1e-12:
        raise ValueError("path_array supports open paths; use radial_array for circles")
    rotation_offset = _finite(rotation_offset, "rotation_offset")
    Pose(*points[0], rotation_offset, scale)
    cumulative = [0.0]
    for length in lengths:
        cumulative.append(cumulative[-1] + length)
    result = []
    segment = 0
    divisor = count - 1 if include_end and count > 1 else count
    for index in range(count):
        distance = cumulative[-1] * index / divisor
        while segment < len(lengths) - 1 and cumulative[segment + 1] <= distance:
            segment += 1
        a, b = points[segment], points[segment + 1]
        fraction = (distance - cumulative[segment]) / lengths[segment]
        result.append(Pose(a[0] + (b[0] - a[0]) * fraction,
                           a[1] + (b[1] - a[1]) * fraction,
                           degrees(atan2(b[1] - a[1], b[0] - a[0])) + rotation_offset, scale))
    return tuple(result)


def pack_disks(count, *, bounds, radius_range, min_gap=0, seed=0,
               max_attempts=10000, max_instances=2000):
    """Bounded rejection packing of conceptual disks inside a rectangle.

    bounds=(left, top, width, height); radius_range=(minimum, maximum), in
    common model units. The full disk must stay inside bounds and every pair
    keeps at least min_gap between circumferences. Search is deterministic
    for a seed, but is neither optimal packing nor a measured size distribution.
    """
    _count(count, max_instances)
    _integer(max_attempts, "max_attempts")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    try:
        values = tuple(islice(iter(bounds), 5))
    except TypeError as error:
        raise ValueError("bounds must be left, top, width and height") from error
    if len(values) != 4:
        raise ValueError("bounds must be left, top, width and height")
    x0, y0, width, height = (_finite(value, "bounds") for value in values)
    lower, upper = _pair(radius_range, "radius_range")
    min_gap = _finite(min_gap, "min_gap")
    if width <= 0 or height <= 0 or lower <= 0 or upper < lower or min_gap < 0:
        raise ValueError("positive bounds/radii, ordered radius_range and nonnegative min_gap required")
    if 2 * upper > min(width, height):
        raise ValueError("every candidate radius must fit inside the rectangular bounds")
    generator = Random(seed)
    placed = []
    for attempt in range(1, max_attempts + 1):
        radius = generator.uniform(lower, upper)
        x = generator.uniform(x0 + radius, x0 + width - radius)
        y = generator.uniform(y0 + radius, y0 + height - radius)
        if any(hypot(x - disk.x, y - disk.y) < radius + disk.radius + min_gap
               for disk in placed):
            continue
        placed.append(DiskPose(x, y, radius))
        if len(placed) == count:
            return tuple(placed)
    raise PackingError(count, len(placed), max_attempts)


def _shape_count(element):
    kinds = {"sp", "pic", "cxnSp", "grpSp", "graphicFrame"}
    return sum(isinstance(node.tag, str) and node.tag.rsplit("}", 1)[-1] in kinds
               for node in element.iter())


class _ShapeTreeSnapshot:
    """Restore original XML nodes in place, including nodes moved into new groups."""
    def __init__(self, tree):
        # python-pptx subclasses override .text (for example CT_TextParagraph).
        # Access the raw XML descriptors rather than those semantic properties.
        from lxml.etree import _Element
        self.raw_text, self.raw_tail = _Element.text, _Element.tail
        self.tree = tree
        self.parent = tree.getparent()
        self.index = self.parent.index(tree) if self.parent is not None else None
        self.nodes = tuple((node, node.getparent(), node.tag, dict(node.attrib),
                            self.raw_text.__get__(node), self.raw_tail.__get__(node),
                            tuple(node)) for node in tree.iter())
        self.original_children = self.nodes[0][-1]
        self.original_child_set = set(self.original_children)

    def unchanged(self, *, allow_new=False):
        for node, parent, tag, attributes, text, tail, children in self.nodes:
            if (node.getparent() is not parent or node.tag != tag or
                    dict(node.attrib) != attributes or self.raw_text.__get__(node) != text or
                    self.raw_tail.__get__(node) != tail):
                return False
            current = tuple(node)
            if node is self.tree and allow_new:
                # New instance objects may be added alongside the originals.
                current = tuple(child for child in current if child in self.original_child_set)
            if current != children:
                return False
        return True

    def restore(self):
        # Reattaching the saved nodes removes them from any new factory group.
        # A deepcopy/replacement would leave existing Shape._element references stale.
        if self.tree.getparent() is not self.parent:
            if self.parent is None:
                current_parent = self.tree.getparent()
                if current_parent is not None:
                    current_parent.remove(self.tree)
            else:
                self.parent.insert(self.index, self.tree)
        for node, _parent, tag, attributes, text, tail, children in self.nodes:
            if node.tag != tag:
                node.tag = tag
            node.attrib.clear()
            node.attrib.update(attributes)
            self.raw_text.__set__(node, text)
            self.raw_tail.__set__(node, tail)
            for child in tuple(node):
                node.remove(child)
            node.extend(children)


class _SlideListSnapshot:
    """Keep original slide references; discard only task-created slide entries."""
    def __init__(self, presentation):
        self.tree = presentation.slides._sldIdLst
        self.entries = tuple(self.tree)
        self.attributes = tuple(dict(entry.attrib) for entry in self.entries)
        self.part = presentation.part
        self.relationship_ids = set(self.part.rels)
        self.slide_relationships = {entry.rId: self.part.rels[entry.rId] for entry in self.entries}

    def unchanged(self):
        return (tuple(self.tree) == self.entries and
                all(dict(entry.attrib) == attributes
                    for entry, attributes in zip(self.entries, self.attributes)) and
                all(self.part.rels.get(key) is relationship
                    for key, relationship in self.slide_relationships.items()))

    def restore(self):
        # An add_slide() part becomes unreachable once its presentation relation
        # is dropped. Never remove a relationship that existed before this call.
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        for key, relationship in tuple(self.part.rels.items()):
            if key not in self.relationship_ids and relationship.reltype == RT.SLIDE:
                self.part.drop_rel(key)
        for key, relationship in self.slide_relationships.items():
            self.part.rels._rels[key] = relationship
        for entry in tuple(self.tree):
            self.tree.remove(entry)
        for entry, attributes in zip(self.entries, self.attributes):
            entry.attrib.clear()
            entry.attrib.update(attributes)
            self.tree.append(entry)


def instantiate(canvas, name, poses, factory, *, max_instances=2000,
                estimated_shapes_per_instance=1, max_shapes=20000):
    """Draw validated placements and group them under a semantic name.

    factory(canvas,name,x,y,rotation,scale) must create and return exactly one
    new top-level shape or group for that instance. It must not alter existing
    user objects, a different slide or canvas.slide. Existing slide shape trees
    are restored in place on failure, including reparented nodes. Slide-list
    changes are rejected and new slide entries/relationships are removed.
    Other relationship/media changes and external factory side effects are
    outside this transaction; factories must not perform them.
    max_shapes counts groups and their nested children. The declared estimate
    is checked before drawing; actual shapes are checked after each instance.
    """
    if not isinstance(name, str) or not name.strip() or not callable(factory):
        raise ValueError("name must be nonempty and factory must be callable")
    _integer(max_instances, "max_instances")
    try:
        poses = tuple(islice(iter(poses), max_instances + 1))
    except TypeError as error:
        raise ValueError("poses must be an iterable of Pose objects") from error
    _count(len(poses), max_instances)
    _integer(estimated_shapes_per_instance, "estimated_shapes_per_instance")
    _integer(max_shapes, "max_shapes")
    if len(poses) * estimated_shapes_per_instance + 1 > max_shapes:
        raise ValueError("estimated shape count exceeds max_shapes budget")
    if any(not isinstance(pose, Pose) for pose in poses):
        raise ValueError("poses must contain validated Pose objects")
    original_slide = canvas.slide
    slide_list = _SlideListSnapshot(canvas.presentation)
    snapshots = tuple(_ShapeTreeSnapshot(slide.shapes._spTree)
                      for slide in canvas.presentation.slides)
    tree = original_slide.shapes._spTree
    if not any(snapshot.tree is tree for snapshot in snapshots):
        raise ValueError("canvas.slide must belong to canvas.presentation")

    def verify_existing():
        if canvas.slide is not original_slide:
            raise ValueError("factory must not change canvas.slide")
        if not slide_list.unchanged():
            raise ValueError("factory must not change the presentation slide list")
        for snapshot in snapshots:
            if not snapshot.unchanged(allow_new=snapshot.tree is tree):
                raise ValueError("factory must not modify or regroup existing objects or other slides")

    instances = []
    count = 1  # Include the outer semantic group.
    try:
        for index, pose in enumerate(poses, 1):
            before = set(tree)
            child_name = f"{name} / instance {index:04d}"
            shape = factory(canvas, child_name, pose.x, pose.y, pose.rotation, pose.scale)
            verify_existing()
            element = getattr(shape, "_element", None)
            if element is None or element.getparent() is not tree or set(tree) - before != {element}:
                raise ValueError("factory must return exactly its one new top-level shape or group")
            shape.name = child_name
            count += _shape_count(element)
            if count > max_shapes:
                raise ValueError("generated shape count exceeds max_shapes budget")
            instances.append(shape)
        group = canvas.group(name, instances)
        verify_existing()
        return group
    except Exception:
        for snapshot in snapshots:
            snapshot.restore()
        slide_list.restore()
        raise
    finally:
        canvas.slide = original_slide
