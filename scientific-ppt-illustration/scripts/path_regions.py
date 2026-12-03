# SPDX-License-Identifier: MIT
"""Optional bounded curve -> area -> Boolean -> native path pipeline.

All inputs share one declared coordinate space. Sampling and circular polygon
errors are separate from GEOS arithmetic, topology, and native quantization.
No implicit closure, make_valid, snapping or discarded low-dimensional pieces.
Shapely is loaded only by an operation, never by importing this module.
"""
from dataclasses import dataclass
from hashlib import sha256
from math import copysign, fsum, hypot, isfinite, pi, sin, cos

import planar_geometry as planar
from path_geometry import flatten_path, _commands

EMU_COORDINATE_LIMIT = 27273042316900
COORDINATE_LIMIT = EMU_COORDINATE_LIMIT / 10160


@dataclass(frozen=True)
class RegionBudget:
    max_commands: int = 20000
    max_points: int = 10000
    max_subdivisions: int = 20000
    max_depth: int = 32
    max_subpaths: int = 128
    max_vertices: int = 10000
    max_work_vertices: int = 200000
    max_round_quadrants: int = 256
    max_history: int = 64

    def __post_init__(self):
        caps = {'max_commands': (1, 20000), 'max_points': (1, 200000),
                'max_subdivisions': (0, 200000), 'max_depth': (0, 52),
                'max_subpaths': (1, 128), 'max_vertices': (3, 200000),
                'max_work_vertices': (3, 1000000), 'max_round_quadrants': (1, 256),
                'max_history': (1, 64)}
        for key, (low, high) in caps.items():
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise ValueError(f'{key} must be an integer in [{low}, {high}]')


@dataclass(frozen=True)
class RegionRecord:
    operation: str
    source_digest: str
    parameters: tuple = ()
    input_commands: int = 0
    sampled_points: int = 0
    subdivisions: int = 0
    closed_subpaths: tuple = ()
    curve_tolerance: float = 0.0
    curve_error_bound: float = 0.0
    round_tolerance: float = 0.0
    round_error_bound: float = 0.0
    combined_error_bound: float | None = None
    bound_scope: str = 'none'
    topology_scope: str = 'validated sampled polygons only; curve topology is not certified'
    notes: tuple = ()

    def __post_init__(self):
        object.__setattr__(self,'parameters',tuple((key,_freeze(value)) for key,value in self.parameters))
        object.__setattr__(self,'closed_subpaths',tuple(self.closed_subpaths))
        object.__setattr__(self,'notes',tuple(self.notes))


@dataclass(frozen=True)
class PathRegion:
    """Immutable snapshot, interoperable with existing PolygonRegion inputs."""
    polygons: tuple
    records: tuple
    max_vertices: int

    def __post_init__(self):
        try:
            parts=tuple((tuple(tuple(point) for point in shell),
                         tuple(tuple(tuple(point) for point in hole) for hole in holes))
                        for shell,holes in self.polygons)
            records=tuple(self.records)
        except (TypeError,ValueError) as error:
            raise ValueError('PathRegion requires immutable polygon rings and record tuples') from error
        if isinstance(self.max_vertices,bool) or not isinstance(self.max_vertices,int) or self.max_vertices<3:
            raise ValueError('PathRegion max_vertices must be an integer of at least 3')
        if len(records)>64 or any(not isinstance(record,RegionRecord) for record in records):
            raise ValueError('PathRegion provenance history is invalid or overbudget')
        count=0
        for shell,holes in parts:
            if len(shell)<3 or any(len(hole)<3 for hole in holes) or any(
                    len(point)!=2 for ring in (shell,*holes) for point in ring):
                raise ValueError('PathRegion rings require three or more 2D points')
            _check_points((*shell,*(point for hole in holes for point in hole)))
            if shell[0]==shell[-1] or any(a==b for ring in (shell,*holes)
                                          for a,b in zip(ring,ring[1:]+ring[:1])):
                raise ValueError('PathRegion stores open rings without duplicate edges')
            if len(set(shell))<3 or any(len(set(hole))<3 for hole in holes):
                raise ValueError('PathRegion rings require three distinct points')
            if planar._signed_area(shell)<=0 or any(planar._signed_area(hole)>=0 for hole in holes):
                raise ValueError('PathRegion shell/hole winding is not normalized')
            count+=len(shell)+sum(map(len,holes))
            if any(len(hole)<3 for hole in holes):
                raise ValueError('PathRegion holes require three or more points')
        if count>self.max_vertices:
            raise ValueError('PathRegion vertex budget exceeded')
        object.__setattr__(self,'polygons',parts)
        object.__setattr__(self,'records',records)

    def as_polygon_region(self):
        return planar.PolygonRegion.from_polygons(self.polygons,max_vertices=self.max_vertices)

    @property
    def area(self):
        return self.as_polygon_region().area

    @property
    def is_empty(self):
        return not self.polygons

    @property
    def island_count(self):
        return len(self.polygons)

    @property
    def hole_count(self):
        return sum(len(holes) for _, holes in self.polygons)

    @property
    def vertex_count(self):
        return sum(len(shell) + sum(map(len, holes)) for shell, holes in self.polygons)


@dataclass(frozen=True)
class NativeRegionPath:
    commands: tuple
    quantized_polygons: tuple
    bounds: tuple | None
    area_before: float
    area_after: float
    vertex_count: int
    path_count: int
    max_vertex_displacement: float
    minimum_clearance: float | None
    provenance: tuple


def _number(value, name, *, positive=False):
    value = planar._number(value, name)
    if positive and value <= 0:
        raise ValueError(name + ' must be positive')
    return value


def _freeze(value):
    if isinstance(value,(tuple,list)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value,dict):
        return tuple(sorted((key,_freeze(item)) for key,item in value.items()))
    if isinstance(value,set):
        return tuple(sorted(_freeze(item) for item in value))
    return value


def _digest(value):
    return sha256(repr(value).encode('utf-8')).hexdigest()


def _budget(value):
    if value is None:
        return RegionBudget()
    if not isinstance(value, RegionBudget):
        raise ValueError('budget must be RegionBudget')
    return value


def _check_points(points):
    if any(not isfinite(v) or abs(v) > COORDINATE_LIMIT for p in points for v in p):
        raise ValueError('region coordinate exceeds finite DrawingML range')


def _parts(geometry, budget, *, work_vertices=0):
    Polygon, MultiPolygon, _, _, _ = planar._backend()
    if geometry.is_empty:
        return ()
    if not isinstance(geometry, (Polygon, MultiPolygon)):
        raise ValueError('Non-polygonal result '+geometry.geom_type+
                         '; lower-dimensional components are not silently discarded')
    polygons = (geometry,) if isinstance(geometry, Polygon) else geometry.geoms
    count, geometry_vertices = 0, 0
    for polygon in polygons:
        # Snapshot rings omit GEOS's repeated closing coordinate. The public
        # returned-vertex budget uses the same convention as vertex_count.
        count += len(polygon.exterior.coords)-1
        count += sum(len(hole.coords)-1 for hole in polygon.interiors)
        geometry_vertices += len(polygon.exterior.coords)
        geometry_vertices += sum(len(hole.coords) for hole in polygon.interiors)
        if count > budget.max_vertices:
            raise ValueError('vertex budget exceeded by operation result')
        if work_vertices+geometry_vertices > budget.max_work_vertices:
            raise ValueError('geometry intermediate vertex budget exceeded')
    region = planar.PolygonRegion.from_geometry(geometry,max_vertices=budget.max_vertices)
    for shell, holes in region.polygons:
        for ring in (shell, *holes):
            _check_points(ring)
    return region.polygons


def _geometry(value):
    if not isinstance(value,(PathRegion,planar.PolygonRegion)):
        raise ValueError('expected PathRegion or PolygonRegion input')
    region=value.as_polygon_region() if isinstance(value,PathRegion) else value
    geometry=region.to_geometry()
    if not geometry.is_empty and not geometry.is_valid:
        raise ValueError('invalid PolygonRegion operand')
    return geometry


def _flatten(commands, tolerance, budget):
    # Validate/count before curve work, including a hard cap on pathological
    # numbers of one-point subpaths. The rows are still consumed only once.
    rows = _commands(commands, budget.max_commands)
    subpath_count = sum(row[0] == 'M' for row in rows)
    if subpath_count > budget.max_subpaths:
        raise ValueError('subpath budget exceeded')
    result = flatten_path(rows, tolerance=tolerance, max_commands=budget.max_commands,
                          max_points=budget.max_points, max_subdivisions=budget.max_subdivisions,
                          max_depth=budget.max_depth)
    for subpath in result.subpaths:
        _check_points(subpath.points)
    return result, rows


def _record(result, operation, parameters, *, source_commands, **kwargs):
    # Edge provenance includes command indices but Z need not create an edge.
    # The digest identifies the sampled input, with every segment's provenance.
    return RegionRecord(operation, _digest(source_commands), parameters,
                        input_commands=len(source_commands), sampled_points=result.point_count,
                        subdivisions=result.subdivisions,
                        closed_subpaths=tuple(s.closed for s in result.subpaths),
                        curve_tolerance=result.tolerance, curve_error_bound=result.max_error_bound,
                        **kwargs)


def fill_path(commands, *, tolerance, fill_rule='nonzero', budget=None):
    """Closed, simple, mutually nontouching rings -> nonzero/evenodd area.

    Nested/disjoint rings are supported at arbitrary depth within budgets.
    Self-crossings, touching/crossing/coincident rings, degenerate rings, open
    contours and move-only runs are rejected, without repair or implicit Z.
    The sampled topology is validated; its equivalence to curve topology is
    NOT inferred from the flattening tolerance.
    """
    budget = _budget(budget)
    if not isinstance(fill_rule, str) or fill_rule not in ('nonzero', 'evenodd'):
        raise ValueError('fill_rule must be nonzero or evenodd')
    flat, source_commands = _flatten(commands, tolerance, budget)
    Polygon, _, GeometryCollection, _, explain = planar._backend()
    rings, signs = [], []
    for subpath in flat.subpaths:
        points = subpath.points
        if not subpath.closed:
            raise ValueError('filled paths require explicit closed subpaths')
        if len(points) < 4 or points[0] != points[-1] or len(set(points[:-1])) < 3:
            raise ValueError('degenerate filled subpath')
        if any(a == b for a, b in zip(points, points[1:])):
            raise ValueError('zero-length edge in filled subpath')
        polygon = Polygon(points)
        if not polygon.is_valid or polygon.area <= 0 or not polygon.boundary.is_simple:
            raise ValueError('self-crossing or invalid filled ring: ' + explain(polygon))
        rings.append(polygon)
        signs.append(1 if planar._signed_area(points[:-1]) > 0 else -1)
    for i, a in enumerate(rings):
        for b in rings[i+1:]:
            if a.boundary.intersects(b.boundary):
                raise ValueError('filled rings cross, touch or coincide; explicit area construction required')
    parents = []
    for i, ring in enumerate(rings):
        containers = [j for j, candidate in enumerate(rings) if j != i and candidate.contains(ring)]
        parents.append(min(containers, key=lambda j: rings[j].area) if containers else None)
    bands = []
    work = flat.point_count
    for i, ring in enumerate(rings):
        winding, depth, parent = signs[i], 1, parents[i]
        while parent is not None:
            winding += signs[parent]
            depth += 1
            parent = parents[parent]
        filled = winding != 0 if fill_rule == 'nonzero' else depth % 2 == 1
        if filled:
            band = ring
            for child, parent in enumerate(parents):
                if parent == i:
                    band = band.difference(rings[child])
            work += sum(len(p.exterior.coords) + sum(len(h.coords) for h in p.interiors)
                        for p in (band.geoms if band.geom_type == 'MultiPolygon' else (band,)))
            if work > budget.max_work_vertices:
                raise ValueError('fill intermediate vertex budget exceeded')
            bands.append(band)
    from shapely.ops import unary_union
    geometry = unary_union(bands) if bands else GeometryCollection()
    record = _record(flat, 'fill', (('fill_rule', fill_rule),), source_commands=source_commands,
                     combined_error_bound=flat.max_error_bound,
                     bound_scope='source curves to pre-fill sampled contours only; not resulting fill boundary, topology or Boolean result')
    return PathRegion(_parts(geometry, budget, work_vertices=work), (record,), budget.max_vertices)


def _round_segments(radius, tolerance, budget):
    # Inscribed regular disks: exact sagitta r*(1-cos(pi/n)) in stable form.
    for q in range(1, budget.max_round_quadrants+1):
        error = 2*radius*sin(pi/(8*q))**2
        if error <= tolerance:
            return 4*q, error
    raise ValueError('round segment budget cannot meet round_tolerance')


def stroke_path(commands, width, *, tolerance, round_tolerance, cap='round',
                join='round', miter_limit=5, budget=None):
    """Expand in input space; transform this AREA afterwards if required.

    Uses finite segment rectangles and explicit join/cap polygons. Round
    disks have an independent sagitta budget, not an arbitrary buffer default.
    miter joins exceeding the ratio limit fall back to bevel. Zero edges are
    removed with a count; wholly zero-length runs are rejected. At a 180-degree
    reversal round joins use a disk; bevel/miter leave a flat turnback.

    For round joins/caps the set distance to the continuous curve's disk sweep
    is at most curve_error + disk_error (before GEOS/PPT arithmetic). Other
    styles are DEFINED on the sampled polyline; no universal ideal-curve
    outline error is claimed. Closed paths have joins and no caps.
    """
    budget = _budget(budget)
    width = _number(width, 'width', positive=True)
    round_tolerance = _number(round_tolerance, 'round_tolerance', positive=True)
    miter_limit = _number(miter_limit, 'miter_limit', positive=True)
    if width > COORDINATE_LIMIT or miter_limit < 1:
        raise ValueError('width out of range or miter_limit below 1')
    if not isinstance(cap, str) or cap not in ('butt', 'round', 'square'):
        raise ValueError('cap must be butt, round or square')
    if not isinstance(join, str) or join not in ('miter', 'round', 'bevel'):
        raise ValueError('join must be miter, round or bevel')
    flat, source_commands = _flatten(commands, tolerance, budget)
    Polygon, _, GeometryCollection, _, _ = planar._backend()
    radius = width/2
    rounded = join == 'round' or cap == 'round'
    n, disk_error = _round_segments(radius, round_tolerance, budget) if rounded else (0, 0.0)
    pieces, work, zero_edges, turnbacks, bevel_fallbacks = [], 0, 0, 0, 0

    def add(points):
        nonlocal work
        work += len(points)
        if work > budget.max_work_vertices:
            raise ValueError('stroke intermediate vertex budget exceeded')
        _check_points(points)
        polygon = Polygon(points)
        if not polygon.is_valid or polygon.area <= 0:
            raise ValueError('stroke primitive degenerated at coordinate precision')
        pieces.append(polygon)

    def disk(point):
        # Check before allocating a disk; never create unbounded curve fragments.
        if work+n > budget.max_work_vertices:
            raise ValueError('stroke intermediate vertex budget exceeded')
        add(tuple((point[0]+radius*cos(2*pi*i/n), point[1]+radius*sin(2*pi*i/n)) for i in range(n)))

    def shifted(point, normal, factor):
        return tuple(v + factor*radius*d for v, d in zip(point, normal))

    for subpath in flat.subpaths:
        points = []
        for point in subpath.points:
            if points and point == points[-1]:
                zero_edges += 1
            else:
                points.append(point)
        closed = subpath.closed
        if closed and len(points) > 1 and points[-1] == points[0]:
            points.pop()
        if len(points) < (3 if closed else 2):
            raise ValueError('zero-length or degenerate stroke subpath')
        segments = list(zip(points, points[1:] + points[:1] if closed else points[1:]))
        directions, normals = [], []
        for a, b in segments:
            dx, dy = b[0]-a[0], b[1]-a[1]
            length = hypot(dx, dy)
            if not length or not isfinite(length):
                raise ValueError('stroke segment cannot be normalized')
            u = (dx/length, dy/length)
            normal = (-u[1], u[0])
            directions.append(u)
            normals.append(normal)
            add((shifted(a, normal, 1), shifted(b, normal, 1),
                 shifted(b, normal, -1), shifted(a, normal, -1)))
        for i in (range(len(points)) if closed else range(1, len(points)-1)):
            previous, following = (i-1) % len(segments), i % len(segments)
            u, v = directions[previous], directions[following]
            cross = u[0]*v[1]-u[1]*v[0]
            dot = u[0]*v[0]+u[1]*v[1]
            if dot < -1+1e-12:
                turnbacks += 1
            if join == 'round':
                disk(points[i])
                continue
            if abs(cross) < 1e-12:
                continue
            side = -copysign(1, cross)
            a, b = shifted(points[i], normals[previous], side), shifted(points[i], normals[following], side)
            if join == 'miter':
                t = ((b[0]-a[0])*v[1]-(b[1]-a[1])*v[0])/cross
                miter = (a[0]+t*u[0], a[1]+t*u[1])
                ratio = hypot(miter[0]-points[i][0], miter[1]-points[i][1])/radius
                if isfinite(ratio) and ratio <= miter_limit:
                    add((points[i], a, miter, b))
                    continue
                bevel_fallbacks += 1
            add((points[i], a, b))
        if not closed:
            if cap == 'round':
                disk(points[0]); disk(points[-1])
            elif cap == 'square':
                for point, u, normal, sign in ((points[0], directions[0], normals[0], -1),
                                               (points[-1], directions[-1], normals[-1], 1)):
                    extended = shifted(point, u, sign)
                    add((shifted(point, normal, 1), shifted(extended, normal, 1),
                         shifted(extended, normal, -1), shifted(point, normal, -1)))
    from shapely.ops import unary_union
    geometry = unary_union(pieces) if pieces else GeometryCollection()
    universal = join == 'round' and (cap == 'round' or all(s.closed for s in flat.subpaths))
    record = _record(flat, 'stroke', (('width', width), ('cap', cap), ('join', join),
                                      ('miter_limit', miter_limit), ('disk_segments', n),
                                      ('work_vertices', work), ('zero_edges_removed', zero_edges),
                                      ('turnbacks', turnbacks), ('bevel_fallbacks', bevel_fallbacks)),
                     source_commands=source_commands,
                     round_tolerance=round_tolerance, round_error_bound=disk_error,
                     combined_error_bound=flat.max_error_bound+disk_error if universal else None,
                     bound_scope='round disk sweep set distance before GEOS/PPT arithmetic' if universal
                     else 'sampled centerline and disk approximation separately; no ideal-curve stroke bound')
    return PathRegion(_parts(geometry, budget, work_vertices=work), (record,), budget.max_vertices)


def _records(value):
    return value.records if isinstance(value, PathRegion) else (
        RegionRecord('polygon_operand', _digest(value.polygons), topology_scope='validated polygon operand'),)


def region_boolean(operation, a, b, *, budget=None):
    """PolygonRegion/PathRegion Boolean, preserving empty and rejecting ANY
    nonempty lower-dimensional component, including mixed GeometryCollections.
    No inherited curve error bound is claimed for a topology-changing Boolean.
    """
    budget = _budget(budget)
    if not isinstance(operation, str) or operation not in ('intersection', 'difference', 'union', 'xor'):
        raise ValueError('unsupported region Boolean operation')
    ga, gb = _geometry(a), _geometry(b)
    if a.vertex_count+b.vertex_count > budget.max_work_vertices:
        raise ValueError('Boolean input vertex budget exceeded')
    records = tuple(dict.fromkeys((*_records(a), *_records(b))))
    if len(records)+1 > budget.max_history:
        raise ValueError('operation provenance history budget exceeded')
    method = 'symmetric_difference' if operation == 'xor' else operation
    geometry = getattr(ga, method)(gb)
    record = RegionRecord(operation, _digest(tuple(r.source_digest for r in records)),
                          topology_scope='validated result of sampled polygon Boolean',
                          notes=('input sampling bounds retained in history; no post-Boolean curve error guarantee',))
    return PathRegion(_parts(geometry, budget,
        work_vertices=a.vertex_count+b.vertex_count), (*records, record), budget.max_vertices)


def transform_region(region, matrix, *, budget=None):
    """Affine transform the expanded AREA. Nonuniform scales therefore produce
    a transformed stroke, not a new constant-width stroke in destination space.
    Error is not propagated through Booleans or automatically rescaled.
    """
    budget = _budget(budget)
    if not isinstance(matrix, (tuple, list)) or len(matrix) != 6:
        raise ValueError('matrix requires six finite values [a,b,c,d,e,f]')
    a, b, c, d, e, f = tuple(_number(v, 'matrix') for v in matrix)
    determinant = a*d-b*c
    if not isfinite(determinant) or determinant == 0:
        raise ValueError('matrix must be finite and invertible')
    from shapely.affinity import affine_transform
    geometry = affine_transform(_geometry(region), (a, c, b, d, e, f))
    records = _records(region)
    if len(records)+1 > budget.max_history:
        raise ValueError('operation provenance history budget exceeded')
    record = RegionRecord('transform', _digest(matrix), (('matrix', tuple(matrix)),),
                          topology_scope='validated affine-transformed sampled region',
                          notes=('prior error bounds are in their original coordinate space',))
    return PathRegion(_parts(geometry, budget,
        work_vertices=region.vertex_count), (*records, record), budget.max_vertices)


def prepare_native(region, *, min_feature=.001, max_path_commands=20000, budget=None):
    """Validate the exact Canvas.path integer grid AND reconstructed EMU mapping.

    Coordinates are already final. Check winding, distinct vertices, ring and
    island relationships, minimum_clearance and object/command costs before
    any shape is created. min_feature is a conservative vertex/segment
    clearance threshold, not a full wall-thickness definition. No repair.
    """
    budget = _budget(budget)
    min_feature = _number(min_feature, 'min_feature', positive=True)
    if isinstance(max_path_commands, bool) or not isinstance(max_path_commands, int) or not 1 <= max_path_commands <= 200000:
        raise ValueError('max_path_commands must be an integer in [1,200000]')
    geometry = _geometry(region)
    parts = _parts(geometry, budget)
    records = _records(region)
    if not parts:
        return NativeRegionPath((), (), None, 0, 0, 0, 0, 0, None, records)
    points = tuple(p for shell, holes in parts for ring in (shell, *holes) for p in ring)
    left, top, right, bottom = geometry.bounds
    width, height = right-left, bottom-top
    if min(width, height) < .1:
        raise ValueError('region is smaller than Canvas .1 px path viewport')
    Polygon, MultiPolygon, _, _, _ = planar._backend()
    quantized, commands, displacement = [], [], 0.0
    local_w, local_h = round(width*1000), round(height*1000)
    extent_emu = (round(width*10160), round(height*10160))
    origin_emu = (round(left*10160), round(top*10160))
    if (any(not 0 < value <= EMU_COORDINATE_LIMIT for value in extent_emu) or
            any(abs(value) > EMU_COORDINATE_LIMIT for value in origin_emu)):
        raise ValueError('native shape origin or extent exceeds DrawingML range')
    extent_x, extent_y = (value/10160 for value in extent_emu)
    origin_x, origin_y = (value/10160 for value in origin_emu)
    for shell, holes in parts:
        native_rings = []
        for index, ring in enumerate((shell, *holes)):
            local = tuple((round((x-left)*1000), round((y-top)*1000)) for x, y in ring)
            if len(set(local)) != len(local) or any(a == b for a, b in zip(local, local[1:]+local[:1])):
                raise ValueError('region vertices collapse at native precision')
            if (planar._signed_area(local) > 0) != (index == 0):
                raise ValueError('region winding changes at native precision')
            mapped = tuple((origin_x+x*extent_x/local_w, origin_y+y*extent_y/local_h) for x, y in local)
            displacement = max(displacement, *(hypot(a[0]-b[0], a[1]-b[1]) for a, b in zip(mapped, ring)))
            native_rings.append(mapped)
            if len(commands)+len(ring)+1 > max_path_commands:
                raise ValueError('native path command budget exceeded')
            commands.extend((('M', *ring[0]), *(('L', *point) for point in ring[1:]), ('Z',)))
        polygon = Polygon(native_rings[0], native_rings[1:])
        if not polygon.is_valid or polygon.area <= 0 or not polygon.boundary.is_simple:
            raise ValueError('region topology collapses at native precision')
        quantized.append(polygon)
    combined = quantized[0] if len(quantized) == 1 else MultiPolygon(quantized)
    if not combined.is_valid or not combined.boundary.is_simple:
        raise ValueError('native islands touch or overlap')
    clearance = combined.minimum_clearance
    if not isfinite(clearance) or clearance < min_feature:
        raise ValueError('native minimum feature clearance below requested min_feature')
    polygons = _parts(combined,budget,work_vertices=len(points))
    return NativeRegionPath(tuple(commands), polygons, (left, top, right, bottom),
                            geometry.area, combined.area, len(points), sum(1+len(h) for _, h in parts),
                            displacement, clearance, records)


def draw_path_region(canvas, name, region, fill, stroke=None, width=1, **native_options):
    """Preflight everything before creating one native compound path shape."""
    native = prepare_native(region, **native_options)
    if not native.commands:
        return None
    from advanced_drawingml import _checked_fill
    _checked_fill(fill); _checked_fill(stroke)
    width = _number(width, 'width')
    if not 0 <= width <= 20116800/10160:
        raise ValueError('native line width outside DrawingML range')
    return canvas.path(name, list(native.commands), fill, stroke, width)
