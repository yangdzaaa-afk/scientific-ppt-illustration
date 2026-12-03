# SPDX-License-Identifier: MIT
"""Bounded, deterministic Voronoi boundary ink for explicit polygon domains.

The jittered lattice, spacing and angle are concept-art controls, not measured
grain statistics or a physical microstructure model. No Delaunay library,
unbounded point sampler, implicit geometry repair, or image output is used.
"""
from dataclasses import dataclass
from hashlib import sha256
from math import cos, floor, hypot, isfinite, radians, sin
import re

from path_regions import PathRegion, RegionBudget, RegionRecord, prepare_native, region_boolean
from planar_geometry import PolygonRegion


class GrainError(ValueError):
    """Invalid source or unsupported/degenerate boundary geometry."""


class GrainBudgetError(GrainError):
    """A deterministic construction, clipping or native-output cap was exceeded."""


@dataclass(frozen=True)
class GrainBudget:
    max_sites: int = 160
    max_pairs: int = 12720
    max_bisector_checks: int = 2009760
    max_edges: int = 512
    max_source_vertices: int = 4096
    max_clip_work_vertices: int = 500000
    max_output_vertices: int = 50000
    max_shapes: int = 513
    max_commands: int = 15000

    def __post_init__(self):
        caps = (160, 12720, 2009760, 512, 4096, 500000, 50000, 513, 15000)
        for key, cap in zip(self.__dataclass_fields__, caps):
            value = getattr(self, key)
            if type(value) is not int or not 1 <= value <= cap:
                raise GrainBudgetError(f"{key} must be an integer in [1,{cap}]")


@dataclass(frozen=True)
class GrainSpec:
    color: str
    seed: int
    spacing: float
    width: float = 1.2
    angle_degrees: float = 0.0

    def __post_init__(self):
        match = re.fullmatch(r"#?([0-9a-fA-F]{6})", self.color) if type(self.color) is str else None
        if match is None:
            raise GrainError("color must be six-digit RGB")
        if type(self.seed) is not int or not -(1 << 63) <= self.seed < (1 << 64):
            raise GrainError("seed must be a signed 64-bit or unsigned 64-bit integer")
        for key in ("spacing", "width", "angle_degrees"):
            value = getattr(self, key)
            try:
                valid = type(value) in (int, float) and isfinite(value)
            except OverflowError:
                valid = False
            if not valid:
                raise GrainError(f"{key} must be finite numeric")
        if self.width < .1 or self.spacing <= self.width * 4:
            raise GrainError("width must be >= .1 and spacing must exceed four widths")
        object.__setattr__(self, "color", match.group(1).upper())
        object.__setattr__(self, "spacing", float(self.spacing))
        object.__setattr__(self, "width", float(self.width))
        object.__setattr__(self, "angle_degrees", float(self.angle_degrees) % 360)


@dataclass(frozen=True)
class GrainEdge:
    site_pair: tuple
    endpoints: tuple


@dataclass(frozen=True)
class GrainPiece:
    edge_index: int
    site_pair: tuple
    region: PathRegion
    commands: tuple
    area: float
    clipped_centerline_length: float


@dataclass(frozen=True)
class PreparedGrain:
    region: PathRegion
    spec: GrainSpec
    budget: GrainBudget
    sites: tuple
    edges: tuple
    pieces: tuple
    lattice_shape: tuple
    pair_candidates: int
    bisector_check_reservation: int
    clip_work_vertex_reservation: int
    source_digest: str
    shape_count: int
    path_commands: int
    output_vertices: int
    source_area: float
    boundary_area_sum: float
    centerline_length: float


def _digest(value):
    return sha256(repr(value).encode("utf-8")).hexdigest()


def _unit(seed, index, lane):
    mask = (1 << 64) - 1
    value = (seed + index * 0xD6E8FEB86659FD93 + lane * 0xA5A3564E27F8862B) & mask
    value = (value + 0x9E3779B97F4A7C15) & mask
    value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & mask
    value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & mask
    return ((value ^ (value >> 31)) >> 11) / float(1 << 53)


def _snapshot(region, budget):
    if type(region) not in (PathRegion, PolygonRegion):
        raise GrainError("region must be an explicit PolygonRegion or PathRegion")
    if region.vertex_count > budget.max_source_vertices:
        raise GrainBudgetError("source vertex budget exceeded")
    if not region.polygons:
        raise GrainError("source region must be nonempty")
    records = region.records if type(region) is PathRegion else (
        RegionRecord("polygon_operand", _digest(region.polygons)),)
    if len(records) > 62:
        raise GrainBudgetError("source provenance leaves no room for boundary and clip records")
    for shell, holes in region.polygons:
        for ring in (shell, *holes):
            if len(set(ring)) != len(ring):
                raise GrainError("source rings may not repeat vertices")
    # Revalidate the immutable snapshot as well as the public input class.
    return PathRegion(region.polygons, records, budget.max_source_vertices)


def _layout(region, spec, budget):
    """No point-list allocation or geometry backend call before full O(n^3) reservation."""
    x0 = min(x for shell, _ in region.polygons for x, _ in shell)
    x1 = max(x for shell, _ in region.polygons for x, _ in shell)
    y0 = min(y for shell, _ in region.polygons for _, y in shell)
    y1 = max(y for shell, _ in region.polygons for _, y in shell)
    origin = ((x0 + x1) / 2, (y0 + y1) / 2)
    c, s = cos(radians(spec.angle_degrees)), sin(radians(spec.angle_degrees))
    corners = tuple(((x - origin[0]) * c + (y - origin[1]) * s,
                     -(x - origin[0]) * s + (y - origin[1]) * c)
                    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    u0, u1 = min(p[0] for p in corners), max(p[0] for p in corners)
    v0, v1 = min(p[1] for p in corners), max(p[1] for p in corners)
    ratios = ((u1 - u0) / spec.spacing, (v1 - v0) / spec.spacing)
    if any(not isfinite(r) or r < 0 or r >= budget.max_sites for r in ratios):
        raise GrainBudgetError("mother-point lattice budget exceeded")
    nx, ny = (floor(r) + 3 for r in ratios)
    n = nx * ny
    pairs = n * (n - 1) // 2
    checks = pairs * (n - 2)
    if n > budget.max_sites or pairs > budget.max_pairs or checks > budget.max_bisector_checks:
        raise GrainBudgetError("mother-point / pair / bisector combination budget exceeded")
    box = (u0 - spec.spacing, v0 - spec.spacing, u1 + spec.spacing, v1 + spec.spacing)
    if not all(isfinite(value) for value in box):
        raise GrainError("finite construction box required")
    return origin, c, s, (u0, v0), (nx, ny), box, pairs, checks


def _sites(spec, start, shape):
    nx, ny = shape
    return tuple((start[0] + (column - .5 + .4 * (_unit(spec.seed, row * nx + column, 0) - .5)) * spec.spacing,
                  start[1] + (row - .5 + .4 * (_unit(spec.seed, row * nx + column, 1) - .5)) * spec.spacing)
                 for row in range(ny) for column in range(nx))


def _voronoi_edges(sites, box, spacing, budget):
    """Intersect each unique pair bisector with the box and every nearest-site half-plane."""
    edges = []
    for i, a in enumerate(sites):
        for j in range(i + 1, len(sites)):
            b = sites[j]
            dx, dy = b[0] - a[0], b[1] - a[1]
            separation = hypot(dx, dy)
            if separation < spacing * .5:
                raise GrainError("overlapping or near-duplicate mother points")
            direction = (-dy / separation, dx / separation)
            middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            low, high = float("-inf"), float("inf")
            for axis in (0, 1):
                d = direction[axis]
                if d == 0:
                    if not box[axis] <= middle[axis] <= box[axis + 2]:
                        high, low = 0., 1.
                        break
                else:
                    p, q = (box[axis] - middle[axis]) / d, (box[axis + 2] - middle[axis]) / d
                    low, high = max(low, min(p, q)), min(high, max(p, q))
            for k, other in enumerate(sites):
                if high <= low:
                    break
                if k in (i, j):
                    continue
                ox, oy = other[0] - a[0], other[1] - a[1]
                coefficient = ox * direction[0] + oy * direction[1]
                rhs = (ox * ox + oy * oy) / 2 - ox * (middle[0] - a[0]) - oy * (middle[1] - a[1])
                if coefficient == 0:
                    if rhs < 0:
                        high, low = 0., 1.
                elif coefficient > 0:
                    high = min(high, rhs / coefficient)
                else:
                    low = max(low, rhs / coefficient)
            if high <= low:
                continue  # Empty or point-only pair adjacency has no boundary length.
            if not isfinite(low + high) or high - low < spacing * 1e-9:
                raise GrainError("numerically ambiguous or tiny Voronoi edge")
            endpoints = tuple((middle[0] + t * direction[0], middle[1] + t * direction[1])
                              for t in (low, high))
            if len(edges) >= budget.max_edges:
                raise GrainBudgetError("finite Voronoi edge budget exceeded before clipping")
            edges.append(GrainEdge((i, j), endpoints))
    return tuple(edges)


def _world(point, origin, c, s):
    return (origin[0] + point[0] * c - point[1] * s,
            origin[1] + point[0] * s + point[1] * c)


def _rectangle(edge, width, digest, budget):
    a, b = edge.endpoints
    length = hypot(b[0] - a[0], b[1] - a[1])
    nx, ny = -(b[1] - a[1]) * width / (2 * length), (b[0] - a[0]) * width / (2 * length)
    ring = ((a[0] - nx, a[1] - ny), (b[0] - nx, b[1] - ny),
            (b[0] + nx, b[1] + ny), (a[0] + nx, a[1] + ny))
    record = RegionRecord("concept_voronoi_boundary", digest,
                          parameters=(("site_pair", edge.site_pair),),
                          notes=("finite-width flat-ended boundary; junction ink overlaps intentionally",))
    return PathRegion(((ring, ()),), (record,), max(4, budget.max_output_vertices))


def _clip_backend(region):
    try:
        from shapely.geometry import LineString
        geometry = region.as_polygon_region().to_geometry()
    except ImportError as error:
        raise GrainError("grain textures require the optional Shapely/GEOS backend") from error
    return LineString, geometry


def prepare_grain(region, spec, *, budget=None):
    """Plan opaque boundary ink. Width is truly intersected with holes/concavities/islands."""
    budget = GrainBudget() if budget is None else budget
    if type(budget) is not GrainBudget or type(spec) is not GrainSpec:
        raise GrainError("exact GrainSpec and GrainBudget types required")
    GrainBudget(**vars(budget))
    GrainSpec(**vars(spec))
    source = _snapshot(region, budget)
    origin, c, s, start, shape, box, pairs, checks = _layout(source, spec, budget)
    local_sites = _sites(spec, start, shape)
    local_edges = _voronoi_edges(local_sites, box, spec.spacing, budget)
    # Reserve every finite edge even when it misses the source. This precedes
    # rectangle allocation and the first import/construction/GEOS operation.
    work = len(local_edges) * (source.vertex_count + 4)
    if work > budget.max_clip_work_vertices:
        raise GrainBudgetError("aggregate clipping input-vertex budget exceeded")
    sites = tuple(_world(p, origin, c, s) for p in local_sites)
    edges = tuple(GrainEdge(e.site_pair, tuple(_world(p, origin, c, s) for p in e.endpoints))
                  for e in local_edges)
    source_digest = _digest((source.polygons, source.records, spec, sites))
    region_budget = RegionBudget(max_vertices=max(4, budget.max_output_vertices),
                                 max_work_vertices=max(4, budget.max_clip_work_vertices),
                                 max_commands=min(20000, budget.max_commands))
    pieces, vertices, commands = [], 0, 0
    try:
        LineString, domain = _clip_backend(source)
        for index, edge in enumerate(edges):
            ink = _rectangle(edge, spec.width, source_digest, budget)
            clipped = region_boolean("intersection", ink, source, budget=region_budget)
            if clipped.is_empty:
                continue
            native = prepare_native(clipped, min_feature=.001,
                                    max_path_commands=budget.max_commands, budget=region_budget)
            vertices += native.vertex_count
            commands += len(native.commands)
            if vertices > budget.max_output_vertices or commands > budget.max_commands or len(pieces) + 2 > budget.max_shapes:
                raise GrainBudgetError("aggregate native output budget exceeded")
            length = float(LineString(edge.endpoints).intersection(domain).length)
            pieces.append(GrainPiece(index, edge.site_pair, clipped, native.commands,
                                     float(native.area_after), length))
    except ImportError as error:
        raise GrainError("grain textures require the optional Shapely/GEOS backend") from error
    except ValueError as error:
        if isinstance(error, GrainError):
            raise
        cls = GrainBudgetError if "budget" in str(error).lower() else GrainError
        raise cls(f"grain clipping/native preparation rejected: {error}") from error
    if not pieces:
        raise GrainError("no positive-area boundary ink intersects the domain")
    return PreparedGrain(source, spec, budget, sites, edges, tuple(pieces), shape,
                         pairs, checks, work, source_digest, len(pieces) + 1, commands, vertices,
                         float(domain.area), sum(p.area for p in pieces),
                         sum(p.clipped_centerline_length for p in pieces))


def emit_grain(canvas, name, prepared):
    """Replay the full bounded plan before touching Canvas; rollback task-created nodes."""
    if type(name) is not str or not name.strip():
        raise GrainError("grain texture name must be nonempty")
    if type(prepared) is not PreparedGrain or any(type(getattr(prepared, key)) is not tuple
                                               for key in ("sites", "edges", "pieces")):
        raise GrainError("exact immutable PreparedGrain required")
    if len(prepared.sites) > 160 or len(prepared.edges) > 512 or len(prepared.pieces) > 512:
        raise GrainBudgetError("prepared collection cap exceeded")
    expected = prepare_grain(prepared.region, prepared.spec, budget=prepared.budget)
    if prepared != expected:
        raise GrainError("prepared grain differs from deterministic source replay")
    tree = getattr(getattr(getattr(canvas, "slide", None), "shapes", None), "_spTree", None)
    if tree is None:
        raise GrainError("canvas must expose a PowerPoint shape tree")
    original = tuple(tree)
    original_set = set(original)
    try:
        shapes = [canvas.path(f"{name} / boundary {p.site_pair[0]:03d}-{p.site_pair[1]:03d}",
                              p.commands, prepared.spec.color, None, 0) for p in prepared.pieces]
        return canvas.group(name, shapes)
    except Exception:
        for node in tuple(tree):
            if node not in original_set:
                tree.remove(node)
        for index, node in enumerate(original):
            if node.getparent() is not tree:
                tree.insert(index, node)
            elif tree.index(node) != index:
                tree.remove(node)
                tree.insert(index, node)
        raise


def draw_grain(canvas, name, region, spec, *, budget=None):
    return emit_grain(canvas, name, prepare_grain(region, spec, budget=budget))
