# SPDX-License-Identifier: MIT
"""Bounded local region expressions compiled into one editable compound path.

This adapter reuses planar_geometry. It does not repair invalid polygons,
perform curve/3D Boolean operations, or preserve a live PowerPoint CSG history.
Shapely remains optional until a region object is prepared.
"""
from __future__ import annotations

from math import isfinite

from pptx_primitives import U


MAX_DEPTH = 16
MAX_NODES = 128
MAX_VERTICES = 10000
COORDINATE_LIMIT = 27273042316900 / U


def _keys(value,allowed,required,label):
    if not isinstance(value,dict) or set(value)-set(allowed) or set(required)-set(value):
        raise ValueError('region '+label+' has unknown or missing fields')


def _bounded(value,context,label):
    number=context.numeric(value)
    if not isfinite(number) or abs(number)>COORDINATE_LIMIT:
        raise ValueError('region '+label+' exceeds bounded coordinate range')
    return number


def _expression(geometry,context):
    """Validate the entire expression before calling the optional geometry kernel."""
    nodes=0;vertices=0

    def points(raw,label):
        nonlocal vertices
        if not isinstance(raw,list):raise ValueError('region '+label+' must be an array of 2D points')
        vertices+=len(raw)
        if vertices>MAX_VERTICES:raise ValueError('region total input vertex budget exceeded')
        result=[]
        for point in raw:
            if not isinstance(point,list) or len(point)!=2:
                raise ValueError('region '+label+' requires 2D points')
            result.append(tuple(_bounded(value,context,'point') for value in point))
        return tuple(result)

    def option(raw,key,allowed,default):
        value=raw.get(key,default)
        if not isinstance(value,str) or value not in allowed:
            raise ValueError('region '+key+' is unsupported')
        return value

    def buffer_options(raw):
        quad=context.numeric(raw.get('quad_segs',8))
        if quad!=int(quad) or not 1<=quad<=64:
            raise ValueError('region quad_segs must be an integer in [1, 64]')
        mitre=_bounded(raw.get('mitre_limit',5),context,'mitre_limit')
        if mitre<=0:raise ValueError('region mitre_limit must be positive')
        return {'join':option(raw,'join',('round','mitre','bevel'),'round'),
                'quad_segs':int(quad),'mitre_limit':mitre}

    def _curve(commands,context,label):
        sizes={'M':2,'L':2,'C':6,'Q':4,'Z':0}
        if not isinstance(commands,list) or not commands or len(commands)>20000:
            raise ValueError(label+' must be a bounded nonempty command array')
        result=[]
        for command in commands:
            if (not isinstance(command,list) or not command or not isinstance(command[0],str)
                    or command[0] not in sizes or len(command)!=sizes[command[0]]+1):
                raise ValueError(label+' supports only M/L/C/Q/Z commands')
            row=[command[0]]
            for index in range(1,len(command),2):
                row.extend(_bounded(value,context,label+' coordinate') for value in command[index:index+2])
            result.append(tuple(row))
        if result[0][0]!='M':raise ValueError(label+' must begin with M')
        return tuple(result)

    def visit(raw,depth):
        nonlocal nodes
        nodes+=1
        if nodes>MAX_NODES:raise ValueError('region expression node budget exceeded')
        if depth>MAX_DEPTH:raise ValueError('region expression depth budget exceeded')
        if not isinstance(raw,dict) or not isinstance(raw.get('op'),str):
            raise ValueError('region expression requires an op')
        op=raw['op']
        if op=='polygon':
            _keys(raw,('op','outer','holes'),('op','outer'),'polygon')
            outer=points(raw['outer'],'outer')
            holes=raw.get('holes',[])
            if not isinstance(holes,list) or len(holes)>MAX_VERTICES//3:
                raise ValueError('region holes must be a bounded array')
            return (op,outer,tuple(points(hole,'hole') for hole in holes))
        if op in ('union','intersection','difference','xor'):
            _keys(raw,('op','a','b'),('op','a','b'),op)
            return (op,visit(raw['a'],depth+1),visit(raw['b'],depth+1))
        if op=='offset':
            _keys(raw,('op','input','distance','join','quad_segs','mitre_limit'),
                  ('op','input','distance'),op)
            return (op,visit(raw['input'],depth+1),
                    _bounded(raw['distance'],context,'distance'),buffer_options(raw))
        if op=='stroke':
            _keys(raw,('op','points','width','cap','join','quad_segs','mitre_limit'),
                  ('op','points','width'),op)
            width=_bounded(raw['width'],context,'width')
            if width<=0:raise ValueError('region stroke width must be positive')
            return (op,points(raw['points'],'stroke points'),width,
                    {'cap':option(raw,'cap',('round','flat','square'),'round'),**buffer_options(raw)})
        if op=='curve':
            _keys(raw,('op','commands','tolerance'),('op','commands','tolerance'),op)
            tolerance=_bounded(raw['tolerance'],context,'tolerance')
            if tolerance<=0:raise ValueError('region curve tolerance must be positive')
            return (op,_curve(raw['commands'],context,'region curve'),tolerance)
        raise ValueError('unsupported region op: '+op)

    return visit(geometry,1)


def _evaluate(expression):
    import planar_geometry as planar

    def visit(node):
        op=node[0]
        if op=='polygon':result=planar.PolygonRegion(node[1],node[2],max_vertices=MAX_VERTICES)
        elif op=='curve':
            try:
                from path_geometry import flatten_path
            except ImportError as error:
                raise ImportError('region curve requires path_geometry') from error
            flattened=flatten_path(node[1],tolerance=node[2],max_points=20000,max_subdivisions=20000)
            shells=[]
            for subpath in flattened.subpaths:
                if not subpath.closed:
                    raise ValueError('region curve requires explicitly closed subpaths')
                points=tuple(subpath.points)
                if points and points[0]==points[-1]:points=points[:-1]
                if len(set(points))<3:raise ValueError('region curve subpath is degenerate')
                shells.append((points,()))
            result=planar.PolygonRegion.from_polygons(tuple(shells),max_vertices=MAX_VERTICES)
        elif op=='offset':result=planar.offset(visit(node[1]),node[2],**node[3],max_vertices=MAX_VERTICES)
        elif op=='stroke':result=planar.stroke_to_region(node[1],node[2],**node[3],max_vertices=MAX_VERTICES)
        else:result=getattr(planar,op)(visit(node[1]),visit(node[2]),max_vertices=MAX_VERTICES)
        for outer,holes in result.polygons:
            if any(not isfinite(value) or abs(value)>COORDINATE_LIMIT
                   for ring in (outer,*holes) for point in ring for value in point):
                raise ValueError('region operation output exceeds bounded coordinate range')
        return result

    return visit(expression)


def _native_path(region,context):
    """Check topology at the exact local precision used by Canvas.path()."""
    from shapely.geometry import Polygon,MultiPolygon

    transformed=[]
    for outer,holes in region.polygons:
        transformed.append((tuple(context.point(*point) for point in outer),
                            tuple(tuple(context.point(*point) for point in hole) for hole in holes)))
    points=[point for outer,holes in transformed for ring in (outer,*holes) for point in ring]
    if any(not isfinite(value) or not isfinite(value*U) or abs(value*U)>27273042316900
           for point in points for value in point):
        raise ValueError('region transformed geometry exceeds DrawingML coordinate range')
    left=min(point[0] for point in points);top=min(point[1] for point in points)
    right=max(point[0] for point in points);bottom=max(point[1] for point in points)
    width=right-left;height=bottom-top
    if min(width,height)<=0 or min(round(width*U),round(height*U))<1:
        raise ValueError('region transformed size collapses in EMU')
    # Canvas clamps each path viewport dimension to .1 px. Smaller regions
    # would be unintentionally stretched, so refuse them explicitly.
    if min(width,height)<.1:raise ValueError('region is smaller than the Canvas .1 px path viewport')
    quantized=[];commands=[]
    for outer,holes in transformed:
        rings=[]
        for ring in (outer,*holes):
            local=tuple((round((x-left)*1000),round((y-top)*1000)) for x,y in ring)
            if len(set(local))<3 or any(a==b for a,b in zip(local,local[1:]+local[:1])):
                raise ValueError('region vertices collapse at native path precision')
            rings.append(local)
            commands.extend((('M',*ring[0]),*(('L',*point) for point in ring[1:]),('Z',)))
        polygon=Polygon(rings[0],rings[1:])
        if polygon.is_empty or not polygon.is_valid or polygon.area<=0:
            raise ValueError('region topology collapses at native path precision')
        # A quantized hole must retain its opposite winding; Polygon validity
        # alone does not constrain ring direction in a nonzero fill path.
        for index,ring in enumerate(rings):
            area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:]+ring[:1]))
            if area==0 or (area>0)!=(index==0):
                raise ValueError('region winding changes at native path precision')
        quantized.append(polygon)
    if len(quantized)>1:
        combined=MultiPolygon(quantized)
        if not combined.is_valid or not combined.boundary.is_simple:
            raise ValueError('region islands touch or overlap at native path precision')
    return tuple(commands),(left,top,right,bottom)


def register_region(registry,prepared_geometry):
    """Add the built-in adapter without importing the compiler or Shapely."""
    def prepare(geometry,context):
        region=_evaluate(_expression(geometry,context))
        if region.is_empty:raise ValueError('region final result is empty')
        commands,bounds=_native_path(region,context)
        return prepared_geometry(commands,bounds,len(commands))

    return registry.register('region',prepare,
        lambda canvas,name,payload,style:canvas.path(name,list(payload),style['fill'],style['stroke'],style['line_width']))
