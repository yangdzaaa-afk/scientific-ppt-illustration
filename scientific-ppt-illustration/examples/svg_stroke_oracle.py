# SPDX-License-Identifier: MIT
"""Independent smooth-offset/analytic oracle; actual DrawingML path coordinates.

No importer, path_regions stroke/flatten or transform helpers are used here.
Smooth cubic offsets use derivatives, sampled local normals and independently
constructed cap arcs, transformed into world coordinates before polygon tests.
"""
from math import atan2,cos,hypot,pi,sin

from svg_clip_oracle import decode_shape,descendants,persisted_objects


def cubic_offsets(controls,radius,cap='round',steps=4096):
    from shapely.geometry import Polygon
    left=[];right=[];directions=[];centers=[]
    for i in range(steps+1):
        t=i/steps;u=1-t
        point=tuple(u**3*controls[0][j]+3*u*u*t*controls[1][j]+
            3*u*t*t*controls[2][j]+t**3*controls[3][j] for j in (0,1))
        derivative=tuple(3*u*u*(controls[1][j]-controls[0][j])+
            6*u*t*(controls[2][j]-controls[1][j])+3*t*t*(controls[3][j]-controls[2][j]) for j in (0,1))
        norm=hypot(*derivative);direction=tuple(v/norm for v in derivative)
        normal=(-direction[1],direction[0]);centers.append(point);directions.append(direction)
        left.append(tuple(point[j]+radius*normal[j] for j in (0,1)))
        right.append(tuple(point[j]-radius*normal[j] for j in (0,1)))
    if cap=='square':
        for index,sign in ((0,-1),(-1,1)):
            left[index]=tuple(left[index][j]+sign*radius*directions[index][j] for j in (0,1))
            right[index]=tuple(right[index][j]+sign*radius*directions[index][j] for j in (0,1))
    if cap=='round':
        def arc(center,start):
            return [(center[0]+radius*cos(start-pi*i/1024),center[1]+radius*sin(start-pi*i/1024)) for i in range(1,1024)]
        end_angle=atan2(directions[-1][0],-directions[-1][1])
        start_angle=atan2(-directions[0][0],directions[0][1])
        ring=left+arc(centers[-1],end_angle)+list(reversed(right))+arc(centers[0],start_angle)
    else:ring=left+list(reversed(right))
    geometry=Polygon(ring)
    if not geometry.is_valid:raise ValueError('authored oracle offset is not simple')
    return geometry


def references():
    from shapely.affinity import affine_transform
    from shapely.geometry import box,Polygon
    tube=cubic_offsets(((20,20),(20,100),(100,100),(100,20)),4)
    tube_a=tube.intersection(box(16,10,104,80))
    tube_b=tube.intersection(box(28,23,92,77))
    film=box(10,10,210,110).difference(box(80,40,140,80))
    fill=box(20,20,200,100).intersection(film)
    miter=box(14,14,206,106).difference(box(26,26,194,94)).intersection(film)
    bevel=Polygon(((14,20),(20,14),(200,14),(206,20),(206,100),(200,106),(20,106),(14,100)))
    bevel=bevel.difference(box(26,26,194,94)).intersection(film)
    windows=box(0,10,75,110).union(box(110,10,200,110))
    fiber_a=cubic_offsets(((20,60),(60,0),(120,120),(180,60)),4).intersection(windows)
    fiber_b=cubic_offsets(((20,60),(60,0),(120,120),(180,60)),4,'square').intersection(windows)
    data={
        'tube-variant-a':([('stroke',tube_a)],(2,0,0,2,100,105)),
        'tube-variant-b':([('stroke',tube_b)],(2.4,0,0,1.5,680,110)),
        'trace-variant-a':([('fill',fill),('stroke',miter)],(2,0,0,2,55,350)),
        'trace-variant-b':([('fill',fill),('stroke',bevel)],(-1.9,0,0,1.5,1120,355)),
        'fiber-variant-a':([('stroke',fiber_a)],(2,0,0,2,55,600)),
        'fiber-variant-b':([('stroke',fiber_b)],(2,.4,.3,1.5,640,600)),
    }
    return {key:[(role,affine_transform(shape,matrix)) for role,shape in shapes]
            for key,(shapes,matrix) in data.items()}


def compare(scene,compiled,case_distance_limit=.85):
    expected=references();variants={}
    def visit(node):
        source=node.get('metadata',{}).get('source_id')
        if source in expected:variants[source]=node
        for child in node.get('children',[]):visit(child)
    for node in scene['objects']:visit(node)
    records=[]
    def topology(shape):
        parts=list(shape.geoms) if shape.geom_type=='MultiPolygon' else [shape]
        return [len(parts),sum(len(p.interiors) for p in parts)]
    for key,shapes in expected.items():
        leaves=list(descendants(variants[key]))
        if len(leaves)!=len(shapes):raise ValueError('paint entity count differs for '+key)
        for leaf,(role,reference) in zip(leaves,shapes):
            actual=decode_shape(compiled.objects[leaf['id']])
            if leaf['metadata']['paint_role']!=role:raise ValueError('paint order differs for '+key)
            distance=reference.hausdorff_distance(actual);difference=reference.symmetric_difference(actual).area
            if distance>case_distance_limit or difference>reference.length*case_distance_limit+pi*case_distance_limit**2:
                raise ValueError('independent world outline differs for '+key+': '+str((distance,difference)))
            if topology(actual)!=topology(reference):raise ValueError('outline topology differs for '+key)
            records.append({'variant':key,'paint_role':role,'native_name':leaf['id'],
                'source_id':leaf['metadata']['source_id'],'reference_area':reference.area,
                'native_area':actual.area,'symmetric_difference_area':difference,
                'hausdorff_distance':distance,'islands_holes':topology(actual),
                'case_distance_limit':case_distance_limit})
    return records
