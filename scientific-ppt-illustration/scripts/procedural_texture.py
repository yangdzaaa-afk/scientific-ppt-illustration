# SPDX-License-Identifier: MIT
"""Deterministic, clipped, native vector texture marks for explicit PathRegion domains.

This module produces schematic material appearance only.  It does not infer or
claim measured pore, grain, fibre, optical, or microstructure statistics.
"""
from dataclasses import dataclass
from math import cos, floor, hypot, isfinite, radians, sin
import re

from path_regions import PathRegion, RegionBudget, prepare_native, region_boolean


_MAX_COLOR = re.compile(r"^#?([0-9A-Fa-f]{6})$")
_U64 = (1 << 64) - 1


class TextureError(ValueError):
    """Invalid texture input or unsupported clipping operation."""


class TextureBudgetError(TextureError):
    """A deterministic procedural or native-output budget was exceeded."""


@dataclass(frozen=True)
class TextureBudget:
    max_segments: int = 192
    max_shapes: int = 224
    max_commands: int = 12000
    max_vertices: int = 50000
    max_work_vertices: int = 250000

    def __post_init__(self):
        limits = {
            "max_segments": (1, 512),
            "max_shapes": (2, 256),
            "max_commands": (1, 20000),
            "max_vertices": (4, 200000),
            "max_work_vertices": (8, 1000000),
        }
        for key, (low, high) in limits.items():
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise TextureBudgetError(f"{key} must be an integer in [{low},{high}]")


@dataclass(frozen=True)
class TextureSpec:
    """Style and deterministic layout parameters for one vector texture pass."""

    kind: str
    color: str
    seed: int
    angle_degrees: float
    spacing: float
    width: float
    fiber_length: float = 12.0
    fiber_gap: float = 3.0
    jitter: float = 0.0

    def __post_init__(self):
        if self.kind not in ("brushed", "fibers"):
            raise TextureError("kind must be 'brushed' or 'fibers'")
        match = _MAX_COLOR.fullmatch(self.color) if isinstance(self.color, str) else None
        if match is None:
            raise TextureError("color must be a six-digit RGB value")
        object.__setattr__(self, "color", match.group(1).upper())
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise TextureError("seed must be an integer and may not be bool")
        values = (self.angle_degrees, self.spacing, self.width,
                  self.fiber_length, self.fiber_gap, self.jitter)
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or
               not isfinite(value) for value in values):
            raise TextureError("texture parameters must be finite numbers")
        if self.spacing <= 0 or self.width <= 0 or self.width >= self.spacing:
            raise TextureError("spacing must be positive and greater than line width")
        if self.fiber_length <= 0 or self.fiber_gap <= 0 or self.jitter < 0:
            raise TextureError("fiber length/gap must be positive and jitter nonnegative")
        if self.kind == "fibers" and self.fiber_gap < 2 * self.width:
            raise TextureError("fiber gap must be at least twice the line width")
        jitter_limit = self.spacing - self.width
        if self.kind == "fibers":
            jitter_limit = min(jitter_limit, self.fiber_gap)
        if self.jitter > jitter_limit * 0.2:
            raise TextureError("jitter is too large to preserve separated texture rows")
        object.__setattr__(self, "angle_degrees", float(self.angle_degrees) % 180.0)
        for key in ("spacing", "width", "fiber_length", "fiber_gap", "jitter"):
            object.__setattr__(self, key, float(getattr(self, key)))


@dataclass(frozen=True)
class TexturePiece:
    source_index: int
    row: int
    column: int
    region: PathRegion
    commands: tuple
    area: float
    centerline: tuple


@dataclass(frozen=True)
class PreparedTexture:
    region: PathRegion
    spec: TextureSpec
    budget: TextureBudget
    candidates: tuple
    pieces: tuple
    candidate_segments: int
    shape_count: int
    path_commands: int
    source_area: float
    clipped_area: float


def _mix64(value):
    """Fixed SplitMix64 step; avoids process-randomized hash and library RNGs."""
    value = (value + 0x9E3779B97F4A7C15) & _U64
    value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & _U64
    value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & _U64
    return value ^ (value >> 31)


def _unit(seed, row, column, lane):
    value = seed & _U64
    value ^= ((row + 1) * 0xD6E8FEB86659FD93) & _U64
    value ^= ((column + 1) * 0xA5A3564E27F8862B) & _U64
    value ^= ((lane + 1) * 0x9E3779B185EBCA87) & _U64
    return (_mix64(value) >> 11) / float(1 << 53)


def _bounds(region):
    points = [point for shell, holes in region.polygons
              for ring in (shell, *holes) for point in ring]
    return (min(point[0] for point in points), min(point[1] for point in points),
            max(point[0] for point in points), max(point[1] for point in points))


def _projected_bounds(bounds, tangent, normal):
    x0, y0, x1, y1 = bounds
    corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    along = tuple(x * tangent[0] + y * tangent[1] for x, y in corners)
    across = tuple(x * normal[0] + y * normal[1] for x, y in corners)
    return min(along), max(along), min(across), max(across)


def _rectangle_region(p0, p1, width, max_vertices):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = hypot(dx, dy)
    if length <= 1e-9:
        raise TextureError("procedural segment collapsed")
    tangent = (dx / length, dy / length)
    normal = (-tangent[1], tangent[0])
    half = width / 2.0
    nx, ny = normal
    ring = ((p0[0] - half * nx, p0[1] - half * ny),
            (p1[0] - half * nx, p1[1] - half * ny),
            (p1[0] + half * nx, p1[1] + half * ny),
            (p0[0] + half * nx, p0[1] + half * ny))
    return PathRegion(((ring, ()),), (), max(4, max_vertices))


def _candidate_segments(region, spec, budget):
    bounds = _bounds(region)
    angle = radians(spec.angle_degrees)
    tangent = (cos(angle), sin(angle))
    normal = (-tangent[1], tangent[0])
    t_min, t_max, n_min, n_max = _projected_bounds(bounds, tangent, normal)
    n_span = n_max - n_min
    t_span = t_max - t_min
    if not isfinite(n_span) or not isfinite(t_span) or min(n_span, t_span) <= 0:
        raise TextureError("PathRegion has a degenerate projected extent")
    row_ratio = n_span / spec.spacing
    if not isfinite(row_ratio):
        raise TextureBudgetError("projected texture row count is nonfinite")
    # row_count=floor(row_ratio)+1, so a ratio at the segment ceiling already
    # implies one too many rows. Reject before creating or enumerating offsets.
    if row_ratio >= budget.max_segments:
        raise TextureBudgetError("texture row candidate budget exceeded")
    row_count = max(1, floor(row_ratio) + 1)

    # Fibres add a longitudinal lattice. Preflight its aggregate count before
    # the offset list is allocated; very small spacing must remain bounded even
    # when no Shapely/GEOS operation will ultimately be needed.
    maximum_length = None
    column_count = None
    if spec.kind == "fibers":
        maximum_length = min(spec.fiber_length, max(0.1, t_span * 0.82))
        requested_pitch = maximum_length + spec.fiber_gap
        longitudinal_span = t_span + spec.fiber_gap
        if (not isfinite(requested_pitch) or requested_pitch <= 0 or
                not isfinite(longitudinal_span)):
            raise TextureBudgetError("projected fiber candidate extent is nonfinite")
        column_ratio = longitudinal_span / requested_pitch
        if not isfinite(column_ratio):
            raise TextureBudgetError("projected fiber column count is nonfinite")
        max_columns = budget.max_segments // row_count
        if column_ratio >= max_columns + 1:
            raise TextureBudgetError("fiber candidate segment budget exceeded")
        column_count = max(1, floor(column_ratio))
        if row_count * column_count > budget.max_segments:
            raise TextureBudgetError("fiber candidate segment budget exceeded")

    offsets = []
    if row_count == 1:
        offsets.append((n_min + n_max) / 2.0)
    else:
        base_step = n_span / (row_count - 1)
        for row in range(row_count):
            center = n_min + row * base_step
            if 0 < row < row_count - 1 and spec.jitter:
                center += (2.0 * _unit(spec.seed, row, 0, 0) - 1.0) * spec.jitter
            offsets.append(center)
    if spec.kind == "brushed":
        padding = spec.width + 0.01
        for row, offset in enumerate(offsets):
            p0 = ((t_min - padding) * tangent[0] + offset * normal[0],
                  (t_min - padding) * tangent[1] + offset * normal[1])
            p1 = ((t_max + padding) * tangent[0] + offset * normal[0],
                  (t_max + padding) * tangent[1] + offset * normal[1])
            yield row, 0, p0, p1
        return

    # Fibres use a staggered, bounded lattice.  Their finite lengths and
    # reserved gaps keep neighbouring filled strokes from colliding.
    assert maximum_length is not None and column_count is not None
    if column_count == 1:
        centers = ((t_min + t_max) / 2.0,)
        cell_gaps = (max(0.0, t_span - maximum_length),)
    else:
        free = t_span - column_count * maximum_length - (column_count - 1) * spec.fiber_gap
        if free < -1e-9:
            raise TextureBudgetError("fiber placement exceeded available longitudinal gap")
        extra = max(0.0, free) / (column_count + 1)
        inner_gap = spec.fiber_gap + extra
        first = t_min + extra + maximum_length / 2.0
        centers = tuple(first + column * (maximum_length + inner_gap)
                        for column in range(column_count))
        cell_gaps = (inner_gap,) * column_count
    for row, offset in enumerate(offsets):
        for column, center in enumerate(centers):
            gap = cell_gaps[column]
            center_shift = ((2.0 * _unit(spec.seed, row, column, 1) - 1.0) * gap * 0.20
                            if gap else 0.0)
            length = maximum_length * (0.68 + 0.32 * _unit(spec.seed, row, column, 2))
            middle = center + center_shift
            p0 = ((middle - length / 2.0) * tangent[0] + offset * normal[0],
                  (middle - length / 2.0) * tangent[1] + offset * normal[1])
            p1 = ((middle + length / 2.0) * tangent[0] + offset * normal[0],
                  (middle + length / 2.0) * tangent[1] + offset * normal[1])
            yield row, column, p0, p1


def prepare_texture(region, spec, *, budget=None):
    """Create clipped filled line paths from an immutable composite PathRegion.

    Every stroke is represented first as a finite-width polygon and then
    intersected with the source region using the bounded native-region Boolean
    pipeline.  Concavities, holes and islands therefore clip the visible area,
    including stroke width, rather than only clipping a centerline.
    """
    if not isinstance(region, PathRegion) or region.is_empty:
        raise TextureError("region must be a nonempty explicit PathRegion")
    if not isinstance(spec, TextureSpec):
        raise TextureError("spec must be a TextureSpec")
    budget = TextureBudget() if budget is None else budget
    if not isinstance(budget, TextureBudget):
        raise TextureError("budget must be a TextureBudget")
    if region.vertex_count > budget.max_vertices:
        raise TextureBudgetError("source PathRegion exceeds texture vertex budget")
    if len(region.records) >= 64:
        raise TextureBudgetError("source PathRegion leaves no provenance slot for clipping")

    segment_specs = tuple(_candidate_segments(region, spec, budget))
    if not segment_specs:
        raise TextureError("texture pattern generated no candidate segments")
    total_work = len(segment_specs) * (region.vertex_count + 4)
    if total_work > budget.max_work_vertices:
        raise TextureBudgetError("aggregate Boolean work-vertex budget exceeded")
    region_budget = RegionBudget(max_commands=min(20000, budget.max_commands),
                                 max_points=200000, max_subdivisions=0, max_depth=0,
                                 max_subpaths=128, max_vertices=budget.max_vertices,
                                 max_work_vertices=budget.max_work_vertices,
                                 max_round_quadrants=1, max_history=64)
    pieces = []
    output_vertices = 0
    output_commands = 0
    try:
        for index, (row, column, p0, p1) in enumerate(segment_specs):
            stroke = _rectangle_region(p0, p1, spec.width, budget.max_vertices)
            clipped = region_boolean("intersection", stroke, region, budget=region_budget)
            if clipped.is_empty:
                continue
            output_vertices += clipped.vertex_count
            if output_vertices > budget.max_vertices:
                raise TextureBudgetError("aggregate clipped texture vertex budget exceeded")
            native = prepare_native(clipped, min_feature=.001,
                                    max_path_commands=budget.max_commands,
                                    budget=region_budget)
            if not native.commands:
                continue
            output_commands += len(native.commands)
            if output_commands > budget.max_commands:
                raise TextureBudgetError("native texture path-command budget exceeded")
            pieces.append(TexturePiece(index, row, column, clipped,
                                       tuple(native.commands), float(native.area_after),
                                       (tuple(p0), tuple(p1))))
            if 1 + len(pieces) > budget.max_shapes:
                raise TextureBudgetError("native texture shape budget exceeded")
    except ImportError as error:
        raise TextureError("clipped native textures require the optional Shapely/GEOS backend") from error
    except ValueError as error:
        if "budget" in str(error).lower():
            raise TextureBudgetError(f"region Boolean/native budget rejected texture: {error}") from error
        raise TextureError(f"region Boolean/native clipping rejected texture: {error}") from error
    shape_count = 1 + len(pieces)  # one semantic group plus individually editable pieces
    path_commands = sum(len(piece.commands) for piece in pieces)
    if shape_count > budget.max_shapes:
        raise TextureBudgetError("native texture shape budget exceeded")
    if path_commands > budget.max_commands:
        raise TextureBudgetError("native texture path-command budget exceeded")
    clipped_area = sum(piece.area for piece in pieces)
    if not isfinite(clipped_area) or clipped_area <= 0:
        raise TextureError("texture has no positive-area clipped output")
    return PreparedTexture(region, spec, budget, tuple(segment_specs), tuple(pieces), len(segment_specs),
                           shape_count, path_commands, float(region.area), clipped_area)


def emit_texture(canvas, name, prepared):
    """Emit editable vector paths as a semantic Canvas group with rollback."""
    if not isinstance(name, str) or not name.strip():
        raise TextureError("texture name must be nonempty")
    if type(prepared) is not PreparedTexture or type(prepared.pieces) is not tuple:
        raise TextureError("prepared texture must be an immutable PreparedTexture")
    expected = prepare_texture(prepared.region, prepared.spec, budget=prepared.budget)
    if prepared != expected:
        raise TextureError("prepared texture differs from deterministic source replay")
    if prepared.shape_count > prepared.budget.max_shapes or prepared.path_commands > prepared.budget.max_commands:
        raise TextureBudgetError("prepared texture exceeds its declared native budget")
    slide = getattr(canvas, "slide", None)
    tree = getattr(getattr(slide, "shapes", None), "_spTree", None)
    if tree is None:
        raise TextureError("canvas does not expose a PowerPoint shape tree")
    original_nodes = tuple(tree)
    original_set = set(original_nodes)
    created = []
    try:
        for piece in prepared.pieces:
            shape = canvas.path(f"{name} / strand {piece.source_index + 1:03d}",
                                list(piece.commands), prepared.spec.color, None, 0)
            created.append(shape)
        group = canvas.group(name, created)
        return group
    except Exception:
        # Only remove elements introduced by this call; retain every previous
        # shape object and restore its original top-level order if needed.
        for node in tuple(tree):
            if node not in original_set:
                parent = node.getparent()
                if parent is not None:
                    parent.remove(node)
        for index, node in enumerate(original_nodes):
            parent = node.getparent()
            if parent is not tree:
                tree.insert(min(index, len(tree)), node)
            elif tree.index(node) != index:
                tree.remove(node)
                tree.insert(min(index, len(tree)), node)
        raise


def draw_texture(canvas, name, region, spec, *, budget=None):
    """Prepare and emit a texture in one convenience call."""
    return emit_texture(canvas, name, prepare_texture(region, spec, budget=budget))
