# SPDX-License-Identifier: MIT
"""Independent authored-source oracle and native DrawingML contour decoder.

This intentionally does not call SVG parsing, path_regions, or the importer's
matrix code. Cubic bands and circles are densely evaluated from their formulas.
GEOS performs independent polygon comparisons, not an SVG display comparison.
"""
from math import cos,sin,pi

from pptx_primitives import U


def descendants(node):
    if node['type']!='group':yield node
    for child in node.get('children',[]):yield from descendants(child)


def persisted_objects(path):
    """Reopen the saved package and index real shapes by deterministic name."""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from types import SimpleNamespace
    objects={}
    def visit(shapes):
        for shape in shapes:
            objects[shape.name]=shape
            if shape.shape_type==MSO_SHAPE_TYPE.GROUP:visit(shape.shapes)
    presentation=Presentation(path)
    visit(presentation.slides[0].shapes)
    return SimpleNamespace(objects=objects)


def decode_shape(shape):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    path=shape._element.xpath('.//a:custGeom/a:pathLst/a:path')[0]
    width,height=float(path.get('w')),float(path.get('h'));rings=[];points=[]
    for row in path:
        tag=row.tag.rsplit('}',1)[-1]
        if tag=='close':rings.append(points);points=[];continue
        if tag not in ('moveTo','lnTo'):raise ValueError('clipped output is not a native polygon contour')
        point=row[0]
        points.append((shape.left/U+int(point.get('x'))/width*shape.width/U,
                       shape.top/U+int(point.get('y'))/height*shape.height/U))
    shells=[];holes=[]
    for ring in rings:
        area=sum(x*v-u*y for (x,y),(u,v) in zip(ring,ring[1:]+ring[:1]))/2
        (shells if area>0 else holes).append(Polygon(ring))
    geometry=unary_union(shells)
    if holes:geometry=geometry.difference(unary_union(holes))
    return geometry


def reference_cases(samples=4096):
    from shapely.geometry import Polygon,box
    from shapely.affinity import affine_transform,rotate,scale,translate
    # y(t) on the top boundary; x(t)=240t. Lower boundary is y(t)+40.
    band=[]
    for i in range(samples+1):
        t=i/samples;u=1-t
        band.append((240*t,15*u**3-60*u*u*t+150*u*t*t+15*t**3))
    flow=Polygon(band+[(x,y+40) for x,y in reversed(band)])
    a=flow.intersection(box(20,0,220,90));b=flow.intersection(box(48,-100,204,200))
    # Independently compose authored transforms, with no SVG-transform helpers.
    a=translate(scale(translate(a,10,8),1.6,1.6,origin=(0,0)),80,120)
    b=translate(scale(rotate(translate(b,10,8),-4,origin=(120,40)),1.44,1.28,origin=(0,0)),670,120)
    cases={'microchannel-variant-a':[a],'microchannel-variant-b':[b]}
    sheet=box(0,0,240,100).difference(box(40,35,80,65).union(box(160,35,200,65)))
    layers=[sheet,box(0,0,240,25),box(0,75,240,100)]
    cases['film-variant-a']=[translate(rotate(scale(layer,1.5,1.5,origin=(0,0)),8,origin=(120,50)),100,355) for layer in layers]
    cases['film-variant-b']=[translate(scale(layer,-1.35,1.2,origin=(0,0)),1060,355) for layer in layers]
    window=box(20,0,220,90).difference(box(95,28,125,62))
    ellipse=Polygon([(155+115.92*cos(2*pi*i/samples),45+41.28*sin(2*pi*i/samples)) for i in range(samples)])
    first=[];second=[]
    for y in (20,70):
        for x in (35,95,155,215,275):
            disk=Polygon([(x+18*cos(2*pi*i/samples),y+18*sin(2*pi*i/samples)) for i in range(samples)])
            for target,clip,sx,sy,tx,ty in ((first,window,1.5,1.5,70,625),(second,ellipse,1.4,1.15,655,625)):
                region=disk.intersection(clip)
                if not region.is_empty:target.append(affine_transform(region,(sx,0,0,sy,tx,ty)))
    cases['particles-variant-a']=first;cases['particles-variant-b']=second
    return cases


def compare(scene,compiled,tolerance):
    expected=reference_cases();variant_nodes={}
    def visit(node):
        identity=node.get('metadata',{}).get('source_id')
        if identity in expected:variant_nodes[identity]=node
        for child in node.get('children',[]):visit(child)
    for node in scene['objects']:visit(node)
    records=[]
    for identity,references in expected.items():
        nodes=list(descendants(variant_nodes[identity]))
        if len(nodes)!=len(references):raise ValueError('unexpected clipped leaf count for '+identity)
        for node,reference in zip(nodes,references):
            actual=decode_shape(compiled.objects[node['id']])
            distance=actual.hausdorff_distance(reference)
            difference=actual.symmetric_difference(reference).area
            # SVG circular arcs are converted to cubic Beziers before flattening.
            # Allow .01 px separately for that conversion plus native rounding.
            limit=tolerance+.01
            if distance>limit or difference>reference.length*limit+pi*limit**2:
                raise ValueError('independent source/native mismatch '+identity+': '+str((distance,difference)))
            def counts(geometry):
                parts=geometry.geoms if geometry.geom_type=='MultiPolygon' else [geometry]
                return len(parts),sum(len(p.interiors) for p in parts)
            if counts(actual)!=counts(reference):raise ValueError('native topology mismatch '+identity)
            records.append({'variant':identity,'scene_id':node['id'],'source_id':node['metadata'].get('source_id'),
                'reference_area':reference.area,'native_area':actual.area,
                'symmetric_difference_area':difference,'hausdorff_distance':distance,
                'comparison_distance_limit':limit,'islands_holes':counts(actual)})
    return records
