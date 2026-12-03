# SPDX-License-Identifier: MIT
"""Optional planar Boolean/offset calculations, emitted as native compound paths.

Input coordinates use the Canvas logical drawing units. Shapely is imported only
when a geometry is constructed or calculated. No invalid geometry is silently
repaired, and lower-dimensional results are rejected rather than discarded.
"""
from __future__ import annotations

from itertools import islice
from math import isfinite,fsum


def _backend():
    try:
        from shapely.geometry import Polygon, MultiPolygon, GeometryCollection, LineString
        from shapely.validation import explain_validity
    except ImportError as error:
        raise ImportError('planar_geometry requires optional Shapely; use a verified geometry runtime') from error
    return Polygon, MultiPolygon, GeometryCollection, LineString, explain_validity


def _number(value, label):
    try:
        valid=not isinstance(value,bool) and isinstance(value,(int,float)) and isfinite(value)
    except OverflowError:
        valid=False
    if not valid:
        raise ValueError(label+' must be finite numeric values')
    return float(value)


def _budget(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 3:
        raise ValueError('max_vertices must be an integer of at least 3')
    return value


def _pair(value, label, dimension_message):
    try:
        coordinates=tuple(islice(iter(value),3))
    except TypeError as error:
        raise ValueError(label+' '+dimension_message) from error
    if len(coordinates) != 2:
        raise ValueError(label+' '+dimension_message)
    return tuple(_number(coordinate,label) for coordinate in coordinates)


def _points(values, minimum, limit, label, *, ring=False):
    try:
        result=[]
        for point in values:
            if len(result) > limit:
                raise ValueError('vertex budget exceeded')
            result.append(_pair(point,label,'requires 2D points'))
    except (TypeError, OverflowError) as error:
        raise ValueError(label+' requires finite 2D points') from error
    if ring and len(result) >= 2 and result[0] == result[-1]:
        result.pop()
    if len(result) > limit:
        raise ValueError('vertex budget exceeded')
    if len(result) < minimum or len(set(result)) < minimum:
        raise ValueError(label+f' requires at least {minimum} distinct points')
    if any(a == b for a,b in zip(result,result[1:])):
        raise ValueError(label+' cannot contain duplicate consecutive points')
    return tuple(result)


def _signed_area(ring):
    # Translate before the cross products: multiplying absolute world
    # coordinates can cancel a small valid area, reversing a hole's winding.
    x0,y0=ring[0]
    local=tuple((x-x0,y-y0) for x,y in ring)
    try:
        value=fsum(a[0]*b[1]-b[0]*a[1] for a,b in zip(local,local[1:]+local[:1]))/2
    except (ValueError,OverflowError) as error:
        raise ValueError('Polygon area exceeds finite numerical range') from error
    if not isfinite(value):raise ValueError('Polygon area exceeds finite numerical range')
    return value


def _oriented(ring, positive):
    return ring if (_signed_area(ring) > 0) == positive else tuple(reversed(ring))


class PolygonRegion:
    """A valid 2D polygon with explicit holes; Boolean results may have islands.

    ``outer`` and each hole accept open or explicitly closed rings. The public
    ``polygons`` property returns immutable ``(outer, holes)`` tuples, never a
    Shapely object. No implicit cleanup, snapping or make_valid is performed.
    """
    __slots__=('_parts','max_vertices')

    def __init__(self, outer, holes=(), *, max_vertices=10000):
        limit=_budget(max_vertices)
        shell=_points(outer,3,limit,'outer ring',ring=True)
        interiors=[]; count=len(shell)
        for hole in holes:
            ring=_points(hole,3,limit,'hole ring',ring=True)
            count+=len(ring)
            if count > limit:
                raise ValueError('vertex budget exceeded')
            interiors.append(ring)
        Polygon,_,_,_,explain=_backend()
        geometry=Polygon(shell,interiors)
        if geometry.is_empty or not geometry.is_valid or not isfinite(geometry.area) or geometry.area <= 0:
            raise ValueError('Invalid polygon input: '+explain(geometry))
        self._parts=((_oriented(shell,True),tuple(_oriented(ring,False) for ring in interiors)),)
        self.max_vertices=limit

    @classmethod
    def empty(cls, *, max_vertices=10000):
        result=object.__new__(cls)
        result._parts=()
        result.max_vertices=_budget(max_vertices)
        return result

    @classmethod
    def _from_geometry(cls, geometry, limit):
        Polygon,MultiPolygon,_,_,explain=_backend()
        if not hasattr(geometry,'is_empty') or not hasattr(geometry,'geom_type'):
            raise ValueError('expected a Shapely polygonal geometry')
        if geometry.is_empty:
            return cls.empty(max_vertices=limit)
        if not isinstance(geometry,(Polygon,MultiPolygon)):
            raise ValueError('Non-polygonal result '+geometry.geom_type+
                             '; lower-dimensional components are not silently discarded')
        if not geometry.is_valid:
            raise ValueError('Invalid operation result: '+explain(geometry))
        geometries=(geometry,) if isinstance(geometry,Polygon) else geometry.geoms
        parts=[]; count=0
        for polygon in geometries:
            exterior=polygon.exterior.coords
            count+=len(exterior)-1
            if count>limit:raise ValueError('vertex budget exceeded by operation result')
            shell=tuple(tuple(point) for point in exterior[:-1])
            holes_list=[]
            for interior in polygon.interiors:
                coordinates=interior.coords
                count+=len(coordinates)-1
                if count>limit:raise ValueError('vertex budget exceeded by operation result')
                holes_list.append(tuple(tuple(point) for point in coordinates[:-1]))
            holes=tuple(holes_list)
            if any(len(point)!=2 for ring in (shell,*holes) for point in ring):
                raise ValueError('PolygonRegion only accepts two-dimensional geometry')
            if not isfinite(polygon.area) or any(not isfinite(value) for ring in (shell,*holes)
                                                  for point in ring for value in point):
                raise ValueError('Operation result must retain finite coordinates and area')
            parts.append((_oriented(shell,True),tuple(_oriented(hole,False) for hole in holes)))
        result=cls.empty(max_vertices=limit)
        result._parts=tuple(parts)
        return result

    @classmethod
    def from_geometry(cls, geometry, *, max_vertices=10000):
        """Create an immutable polygon snapshot; reject lower-dimensional and invalid results."""
        limit=_budget(max_vertices)
        return cls._from_geometry(geometry,limit)

    @classmethod
    def from_polygons(cls, polygons, *, max_vertices=10000):
        """Build a bounded MultiPolygon snapshot from immutable outer/hole ring pairs."""
        limit=_budget(max_vertices)
        try: iterator=iter(polygons)
        except TypeError as error:raise ValueError('polygons must be an iterable of (outer, holes) pairs') from error
        parts=[];count=0
        for item in iterator:
            if not isinstance(item,(tuple,list)) or len(item)!=2:
                raise ValueError('each polygon must contain an outer ring and hole rings')
            validated=cls(item[0],item[1],max_vertices=limit)
            shell,holes=validated.polygons[0]
            count+=len(shell)+sum(map(len,holes))
            if count>limit:raise ValueError('vertex budget exceeded')
            parts.append((shell,holes))
        if not parts:return cls.empty(max_vertices=limit)
        Polygon,MultiPolygon,_,_,explain=_backend()
        geometry=(Polygon(parts[0][0],parts[0][1]) if len(parts)==1 else
                  MultiPolygon([Polygon(shell,holes) for shell,holes in parts]))
        if not geometry.is_valid:
            raise ValueError('Invalid polygon islands: '+explain(geometry))
        return cls._from_geometry(geometry,limit)

    def to_geometry(self):
        """Return a fresh optional Shapely polygonal view of this immutable snapshot."""
        return _geometry(self)

    @property
    def polygons(self):
        return self._parts

    @property
    def area(self):
        return fsum(_signed_area(shell)+fsum(_signed_area(hole) for hole in holes)
                    for shell,holes in self._parts)

    @property
    def is_empty(self):
        return not self._parts

    @property
    def island_count(self):
        return len(self._parts)

    @property
    def hole_count(self):
        return sum(len(holes) for _,holes in self._parts)

    @property
    def vertex_count(self):
        return sum(len(shell)+sum(map(len,holes)) for shell,holes in self._parts)

    def to_commands(self, *, origin=(0,0), scale=1):
        ox,oy=_pair(origin,'origin','requires two coordinates')
        scale=_number(scale,'scale')
        if scale <= 0:
            raise ValueError('scale must be positive')
        commands=[]
        for shell,holes in self._parts:
            for ring in (shell,*holes):
                points=[(ox+x*scale,oy+y*scale) for x,y in ring]
                if any(not isfinite(value) for point in points for value in point):
                    raise ValueError('transformed coordinates must remain finite')
                commands.extend([('M',*points[0]),*[('L',*point) for point in points[1:]],('Z',)])
        return commands


def _geometry(region):
    if not isinstance(region,PolygonRegion):
        raise ValueError('expected PolygonRegion input')
    Polygon,MultiPolygon,GeometryCollection,_,_=_backend()
    if region.is_empty:
        return GeometryCollection()
    polygons=[Polygon(shell,holes) for shell,holes in region.polygons]
    geometry=polygons[0] if len(polygons)==1 else MultiPolygon(polygons)
    if not geometry.is_valid:
        raise ValueError('PolygonRegion islands overlap or touch')
    return geometry


def _limit(regions, requested):
    if not regions or any(not isinstance(region,PolygonRegion) for region in regions):
        raise ValueError('expected one or more PolygonRegion inputs')
    return _budget(requested) if requested is not None else min(region.max_vertices for region in regions)


def union(*regions, max_vertices=None):
    limit=_limit(regions,max_vertices)
    result=_geometry(regions[0])
    for region in regions[1:]:
        result=result.union(_geometry(region))
    return PolygonRegion._from_geometry(result,limit)


def intersection(a,b, *, max_vertices=None):
    limit=_limit((a,b),max_vertices)
    return PolygonRegion._from_geometry(_geometry(a).intersection(_geometry(b)),limit)


def difference(a,b, *, max_vertices=None):
    limit=_limit((a,b),max_vertices)
    return PolygonRegion._from_geometry(_geometry(a).difference(_geometry(b)),limit)


def xor(a,b, *, max_vertices=None):
    limit=_limit((a,b),max_vertices)
    return PolygonRegion._from_geometry(_geometry(a).symmetric_difference(_geometry(b)),limit)


def _buffer_options(join, quad_segs, mitre_limit):
    if join not in ('round','mitre','bevel'):
        raise ValueError('join must be round, mitre or bevel')
    if isinstance(quad_segs,bool) or not isinstance(quad_segs,int) or not 1 <= quad_segs <= 64:
        raise ValueError('quad_segs must be an integer in [1, 64]')
    mitre_limit=_number(mitre_limit,'mitre_limit')
    if mitre_limit <= 0:
        raise ValueError('mitre_limit must be positive')
    return dict(join_style=join,quad_segs=quad_segs,mitre_limit=mitre_limit)


def offset(region,distance, *, join='round',quad_segs=8,mitre_limit=5,max_vertices=None):
    limit=_limit((region,),max_vertices)
    distance=_number(distance,'distance')
    options=_buffer_options(join,quad_segs,mitre_limit)
    return PolygonRegion._from_geometry(_geometry(region).buffer(distance,**options),limit)


def stroke_to_region(polyline,width, *, cap='round',join='round',quad_segs=8,
                     mitre_limit=5,max_vertices=10000):
    limit=_budget(max_vertices)
    points=_points(polyline,2,limit,'polyline')
    width=_number(width,'width')
    if width <= 0:
        raise ValueError('width must be positive')
    if cap not in ('round','flat','square'):
        raise ValueError('cap must be round, flat or square')
    options=_buffer_options(join,quad_segs,mitre_limit)
    _,_,_,LineString,_=_backend()
    result=LineString(points).buffer(width/2,cap_style=cap,**options)
    return PolygonRegion._from_geometry(result,limit)


def simplify(region,tolerance, *, max_vertices=None):
    limit=_limit((region,),max_vertices)
    tolerance=_number(tolerance,'tolerance')
    if tolerance < 0:
        raise ValueError('tolerance must be nonnegative')
    return PolygonRegion._from_geometry(_geometry(region).simplify(tolerance,preserve_topology=True),limit)


def to_commands(region, *, origin=(0,0),scale=1):
    if not isinstance(region,PolygonRegion):
        raise ValueError('expected PolygonRegion input')
    return region.to_commands(origin=origin,scale=scale)


def draw_region(canvas,name,region,fill,stroke=None,width=1, *, origin=(0,0),scale=1):
    """Emit one native compound-path shape; an empty region emits no shape."""
    commands=to_commands(region,origin=origin,scale=scale)
    if not commands:
        return None
    # Canvas.path creates its shape before paint() validates style; check all
    # destination-independent style data here so failures leave no half-object.
    from advanced_drawingml import _checked_fill
    from pptx_primitives import U
    _checked_fill(fill); _checked_fill(stroke)
    width=_number(width,'width')
    if not 0 <= width <= 20116800/U:
        raise ValueError('width is outside the native DrawingML line-width range')
    return canvas.path(name,commands,fill,stroke,width)
