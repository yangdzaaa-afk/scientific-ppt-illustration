# SPDX-License-Identifier: MIT
"""Independent world-space ray/plane oracle for analytic fixture verification.

No renderer depth-plane fit, splitting or projected-face polygon is used to
compute the expected source/depth. Shapely is used only to inspect resulting
native and pre-quantization regions, never to infer the expected ray hit.
"""
from math import cos,sin,radians,hypot


def sub(a,b):return tuple(x-y for x,y in zip(a,b))
def dot(a,b):return sum(x*y for x,y in zip(a,b))
def cross(a,b):return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])


def ray_hits(layers,camera,x,y,*,depth_clip=None,cull=True):
    az,el=radians(camera.azimuth),radians(camera.elevation)
    u=(x-camera.origin[0])/camera.scale;v=(y-camera.origin[1])/camera.scale
    origin=(u*cos(az)+v*sin(az)*sin(el),-v*cos(el),-u*sin(az)+v*cos(az)*sin(el))
    direction=(sin(az)*cos(el),sin(el),cos(az)*cos(el));hits=[]
    for layer in layers:
        for index,face in enumerate(layer.mesh.faces):
            points=tuple(layer.mesh.vertices[i] for i in face)
            normal=cross(sub(points[1],points[0]),sub(points[2],points[0]));denominator=dot(normal,direction)
            if abs(denominator)<1e-12 or cull and denominator<=0:continue
            depth=dot(normal,sub(points[0],origin))/denominator
            if depth_clip and not depth_clip[0]-1e-9<=depth<=depth_clip[1]+1e-9:continue
            point=tuple(a+depth*b for a,b in zip(origin,direction))
            if all(dot(cross(sub(b,a),sub(point,a)),normal)>=-1e-10 for a,b in zip(points,points[1:]+points[:1])):
                hits.append((depth,(layer.name,index)))
    return tuple(sorted(hits,reverse=True))


def _shape(parts):
    from shapely.geometry import Polygon,MultiPolygon
    polygons=[Polygon(shell,holes) for shell,holes in parts]
    return polygons[0] if len(polygons)==1 else MultiPolygon(polygons)


def verify_visibility(layers,camera,prepared,centroid=None,*,grid=57,edge_samples=23):
    from shapely.geometry import Point,Polygon
    from shapely.ops import unary_union
    bounds=prepared.bounds;left,top,right,bottom=bounds
    exact={r.source:_shape(r.polygons) for r in prepared.visible_regions}
    native={r.source:_shape(r.native_polygons) for r in prepared.visible_regions}
    exact_union=unary_union(tuple(exact.values()));native_union=unary_union(tuple(native.values()))
    painter=[]
    if centroid:
        for _,layer,fi,commands,_ in centroid.faces:
            painter.append(((layer,fi),Polygon([row[1:] for row in commands if row[0] in ('M','L')])))
    checked=ambiguous=boundary_excluded=wrong=wrong_native=wrong_centroid=0;area_hits=0;max_depth_error=0.
    # Incommensurate offsets avoid repeatedly landing exactly on fixture edges.
    for j in range(grid):
        y=top+(j+.413)*(bottom-top)/grid
        for i in range(grid):
            x=left+(i+.317)*(right-left)/grid;point=Point(x,y)
            hits=ray_hits(layers,camera,x,y,depth_clip=prepared.depth_clip)
            if len(hits)>1 and abs(hits[0][0]-hits[1][0])<1e-7:ambiguous+=1;continue
            expected=hits[0][1] if hits else None
            # Native grid contacts inside 0.002 px are reported, not scored as
            # exact coverage changes at a shared zero-area boundary.
            if any(shape.boundary.distance(point)<.002 for shape in exact.values()):boundary_excluded+=1;continue
            actual=[source for source,shape in exact.items() if shape.contains(point)]
            actual_native=[source for source,shape in native.items() if shape.contains(point)]
            target=[] if expected is None else [expected]
            wrong+=actual!=target;wrong_native+=actual_native!=target;checked+=1;area_hits+=expected is not None
            if expected:
                face=next(f for f in prepared.projected_faces if f.source==expected)
                max_depth_error=max(max_depth_error,abs(face.depth_at(x-camera.origin[0],y-camera.origin[1])-hits[0][0]))
            if painter:
                winner=None
                for source,shape in painter:
                    if shape.contains(point):winner=source
                wrong_centroid+=winner!=expected
    edge_checked=edge_wrong=0
    for edge in prepared.edges:
        for index in range(edge_samples):
            t=(index+.379)/edge_samples
            if any(abs(t-boundary)<1e-7 for interval in edge.visible_intervals for boundary in interval):continue
            x=edge.start[0]+t*(edge.end[0]-edge.start[0]);y=edge.start[1]+t*(edge.end[1]-edge.start[1])
            depth=edge.depth_range[0]+t*(edge.depth_range[1]-edge.depth_range[0])
            hits=ray_hits(layers,camera,x,y,depth_clip=prepared.depth_clip)
            expected=not any(d>depth+1e-7 for d,source in hits if source not in edge.incident_faces)
            actual=any(a<t<b for a,b in edge.visible_intervals)
            edge_wrong+=expected!=actual;edge_checked+=1
    # Bisection of source switches on independent ray scanlines. Distances to
    # the corresponding result boundaries are measured, not global bounds.
    boundary_distances=[];outline_distances=[]
    def label(x,y):
        hits=ray_hits(layers,camera,x,y,depth_clip=prepared.depth_clip)
        return hits[0][1] if hits else None
    for axis in (0,1):
        for row in range(17):
            fixed=(top if axis==0 else left)+(row+.237)*((bottom-top) if axis==0 else (right-left))/17
            low,high=(left-.1,right+.1) if axis==0 else (top-.1,bottom+.1)
            previous=low;previous_label=label(previous,fixed) if axis==0 else label(fixed,previous)
            for col in range(1,121):
                value=low+col*(high-low)/120;current=label(value,fixed) if axis==0 else label(fixed,value)
                if current!=previous_label:
                    a,b=previous,value
                    for _ in range(35):
                        middle=(a+b)/2;mid_label=label(middle,fixed) if axis==0 else label(fixed,middle)
                        if mid_label==previous_label:a=middle
                        else:b=middle
                    p=Point((a+b)/2,fixed) if axis==0 else Point(fixed,(a+b)/2)
                    boundary_distances.append(min(shape.boundary.distance(p) for shape in native.values()))
                    if previous_label is None or current is None:
                        # An interval can contain multiple face switches.
                        # Locate occupancy separately from source identity.
                        a,b=previous,value;start_inside=previous_label is not None
                        for _ in range(35):
                            middle=(a+b)/2;inside=(label(middle,fixed) if axis==0 else label(fixed,middle)) is not None
                            if inside==start_inside:a=middle
                            else:b=middle
                        outline_point=Point((a+b)/2,fixed) if axis==0 else Point(fixed,(a+b)/2)
                        outline_distances.append(native_union.boundary.distance(outline_point))
                previous,previous_label=value,current
    return {'oracle':'independent_world_ray_plane_convex_halfspaces','grid':grid,'samples_checked':checked,
        'ambiguous_ray_ties_excluded':ambiguous,'native_boundary_samples_excluded':boundary_excluded,
        'surface_source_mismatches':wrong,'native_surface_source_mismatches':wrong_native,
        'centroid_source_mismatches':wrong_centroid,'edge_samples_checked':edge_checked,'hidden_interval_mismatches':edge_wrong,
        'max_affine_vs_ray_depth_error':max_depth_error,'sampled_visible_area_px2':area_hits/checked*(right-left)*(bottom-top),
        'exact_visible_union_area_px2':exact_union.area,'native_visible_union_area_px2':native_union.area,
        'ray_boundary_distance_measured_px':max(boundary_distances,default=0),
        'ray_outline_distance_measured_px':max(outline_distances,default=0),
        'boundary_samples':len(boundary_distances),'outline_samples':len(outline_distances),
        'limits':('sampled_ray_checks_not_global_proof','near_boundary_exclusions_reported',
                  'scanline_bisection_can_miss_thin_unsampled_features')}
