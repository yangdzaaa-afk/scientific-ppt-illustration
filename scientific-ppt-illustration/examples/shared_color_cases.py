# SPDX-License-Identifier: MIT
"""Reuse existing scientific figures; extra cases isolate color-field geometry."""
from oblique_tube_cases import cases as figure_cases
from oblique_tube_surface import ObliqueTube
from spatial_geometry import Camera
from surface_shading import SurfaceStyle


def diagnostic_cases():
    return (
        {'name':'rotated-cylinder','title':'Rotated cylinder / one shared transverse field','kind':'diagnostic',
         'subtitle':'Same analytic cylinder, camera and shader; no physical optical calibration',
         'tubes':(('Cylinder',ObliqueTube(7.2,.9,.9),Camera(azimuth=42,elevation=39,origin=(600,335),scale=53),
                   SurfaceStyle(base='668FAB',light=(.3,.7,1),specular=.3,shininess=42)),),'labels':()},
        {'name':'shared-boundary','title':'Tapered surface / shared boundary field','kind':'diagnostic',
         'subtitle':'Shared source-angle nodes and curved triangles; opaque native gradient patches',
         'tubes':(('Taper',ObliqueTube(7.1,.72,1.02),Camera(azimuth=35,elevation=24,origin=(600,335),scale=53),
                   SurfaceStyle(base='3F7E95',light=(-.25,.7,1),ambient=.34,specular=.22,shininess=32)),),'labels':()},
    )


def cases():return (*figure_cases(),*diagnostic_cases())


def projection(tube,camera,t,theta):
    """Independent expansion of the declared circular surface and camera."""
    from math import cos,sin,radians
    r=tube.radius_start+t*(tube.radius_end-tube.radius_start)
    x=tube.center[0]+tube.length*(t-.5);y=tube.center[1]+r*cos(theta);z=tube.center[2]+r*sin(theta)
    a,e=radians(camera.azimuth),radians(camera.elevation)
    return (camera.origin[0]+camera.scale*(x*cos(a)-z*sin(a)),
            camera.origin[1]+camera.scale*(x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e)))


def reference_rgb(tube,camera,style,theta):
    """Independent Lambert/half-vector arithmetic; no production shade call."""
    from math import cos,sin,radians,hypot
    base=tuple(int(style.base[i:i+2],16) for i in (0,2,4))
    if style.mode=='flat':return base
    slope=(tube.radius_end-tube.radius_start)/tube.length;n=(-slope,cos(theta),sin(theta));length=hypot(*n);n=tuple(v/length for v in n)
    a,e=radians(camera.azimuth),radians(camera.elevation);view=(sin(a)*cos(e),sin(e),cos(a)*cos(e))
    half=tuple(a+b for a,b in zip(style.light,view));length=hypot(*half)
    dot=max(0,sum(a*b for a,b in zip(n,style.light)));intensity=style.ambient+(1-style.ambient)*dot
    peak=max(0,sum(a*b/length for a,b in zip(n,half)))**style.shininess if length>1e-12 else 0
    return tuple(c*intensity+(255-c*intensity)*style.specular*peak for c in base)


N={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


class XMLGradient:
    """Decode real native fill, viewport, grid and group transforms."""
    def __init__(self,shape):
        import json
        from math import radians,cos,sin
        self.shape=shape;self.name=shape.find('p:nvSpPr/p:cNvPr',N).get('name')
        metadata=shape.xpath('.//*[local-name()="metadata"]');self.metadata=json.loads(metadata[0].text)
        self.interval=tuple(self.metadata['parameter_interval'])
        tr=shape.find('p:spPr/a:xfrm',N);off,ext=tr.find('a:off',N),tr.find('a:ext',N)
        self.box=(int(off.get('x'))/10160,int(off.get('y'))/10160,int(ext.get('cx'))/10160,int(ext.get('cy'))/10160)
        self.groups=[]
        for group in shape.iterancestors('{'+N['p']+'}grpSp'):
            tr=group.find('p:grpSpPr/a:xfrm',N);o,e,co,ce=(tr.find('a:'+tag,N) for tag in ('off','ext','chOff','chExt'))
            if tr.get('rot') is not None:raise AssertionError('oracle scope is untranslated/uniform-scaled groups, no rotations')
            self.groups.append((int(o.get('x'))/10160,int(o.get('y'))/10160,int(e.get('cx'))/int(ce.get('cx')),
                                int(e.get('cy'))/int(ce.get('cy')),int(co.get('x'))/10160,int(co.get('y'))/10160))
        fill=shape.find('p:spPr/a:gradFill',N);lin=fill.find('a:lin',N)
        assert lin.get('scaled')=='0'
        angle=radians(int(lin.get('ang'))/60000);self.axis=cos(angle),sin(angle)
        x,y,w,h=self.box;values=[self.axis[0]*u+self.axis[1]*v for u,v in ((x,y),(x+w,y),(x,y+h),(x+w,y+h))]
        self.lo,self.hi=min(values),max(values);self.stops=[]
        for stop in fill.find('a:gsLst',N):
            color=stop.find('a:srgbClr',N);alpha=color.find('a:alpha',N)
            assert alpha is None or int(alpha.get('val'))==100000
            value=color.get('val');self.stops.append((int(stop.get('pos'))/100000,tuple(int(value[i:i+2],16) for i in (0,2,4))))
        assert all(a[0]<b[0] for a,b in zip(self.stops,self.stops[1:]))
        path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',N);self.commands=[]
        self.raw_commands=[]
        self.raw_frame=(tuple(int(v.get(k)) for v,keys in ((off,('x','y')),(ext,('cx','cy'))) for k in keys),int(path.get('w')),int(path.get('h')))
        self.raw_frame=(tuple(self.raw_frame[0]),*self.raw_frame[1:])
        for row in path:
            op={'moveTo':'M','lnTo':'L','cubicBezTo':'C','quadBezTo':'Q','close':'Z'}[row.tag.rsplit('}',1)[-1]]
            pts=[]
            for p in row:
                from fractions import Fraction
                local=(float((Fraction(int(off.get('x')))+Fraction(int(p.get('x'))*int(ext.get('cx')),int(path.get('w'))))/10160),
                       float((Fraction(int(off.get('y')))+Fraction(int(p.get('y'))*int(ext.get('cy')),int(path.get('h'))))/10160))
                pts.extend(self.to_page(local))
            self.commands.append((op,*pts))
            self.raw_commands.append((op,*(int(p.get(k)) for p in row for k in ('x','y'))))
        def subpaths(rows):
            result=[];active=[]
            for row in rows:
                active.append(row)
                if row[0]=='Z':result.append(tuple(active));active=[]
            assert not active
            return tuple(result)
        self.subpaths=subpaths(self.commands);self.raw_subpaths=subpaths(self.raw_commands)

    def to_page(self,p):
        x,y=p
        for ox,oy,sx,sy,cx,cy in self.groups:x,y=ox+(x-cx)*sx,oy+(y-cy)*sy
        return x,y

    def color(self,p):
        x,y=p
        for ox,oy,sx,sy,cx,cy in reversed(self.groups):x,y=cx+(x-ox)/sx,cy+(y-oy)/sy
        t=max(0,min(1,(self.axis[0]*x+self.axis[1]*y-self.lo)/(self.hi-self.lo)))
        for (a,ca),(b,cb) in zip(self.stops,self.stops[1:]):
            if t<=b:
                f=(t-a)/(b-a);return tuple(v+f*(w-v) for v,w in zip(ca,cb))
        return self.stops[-1][1]


def xml_oracle(slide_xml,components,*,scale=1.,dense=41):
    """Measure source shader vs actual encoded gradient, including boundaries.

    Inputs provide only source tube/camera/style and root names. Field plans,
    producer model evidence, NativeFieldFill and source shade are not used.
    """
    from lxml import etree
    from math import hypot
    tree=etree.fromstring(slide_xml);result=[]
    def sub(a,b):return a[0]-b[0],a[1]-b[1]
    def cross(a,b):return a[0]*b[1]-a[1]*b[0]
    for name,tube,camera,style in components:
        all_shapes=[XMLGradient(s) for s in tree.findall('.//p:sp',N) if
                    s.find('p:nvSpPr/p:cNvPr',N).get('name','').startswith(name+' / ')]
        fields=[s for s in all_shapes if s.metadata['role'].startswith(('lateral-gradient','shared-field'))]
        assert fields
        shared=fields[0].metadata['role'].startswith('shared-field')
        bands={}
        for s in fields:bands.setdefault(s.interval[:2],[]).append(s)
        bands=sorted(bands.items());low,high=bands[0][0][0],bands[-1][0][1]
        max_error=total=0.;ideal_max=ideal_total=encoding_difference=0.;worst={};weight=0.;seam=gap=0.;seam_point=()
        def point(t,theta):return tuple(v*scale for v in projection(tube,camera,t,theta))
        def compare(a,b,left,right):
            nonlocal seam,seam_point
            for i in range(129):
                p=tuple(x+i/128*(y-x) for x,y in zip(a,b));e=max(abs(x-y) for x,y in zip(left.color(p),right.color(p)))
                if e>seam:seam=e;seam_point=p
        for index,((a,b),local) in enumerate(bands):
            if len(local)==2:local.sort(key=lambda s:s.interval[2])
            p00,p10,p11=point(0,a),point(1,a),point(1,b)
            if len(local[0].interval)>3 and local[0].interval[3]:p00,p10,p11=point(1,a),point(0,a),point(0,b)
            orientation=cross(sub(p11,p00),sub(p10,p00));sum_error=sum_ideal=0.;count=0
            if len(local)==2:
                # Independent native cut endpoints: A closes along the
                # diagonal; B's first line follows that same diagonal.
                def lines(shape):
                    result=[];start=current=None
                    for row in shape.subpaths[0]:
                        if row[0]=='M':start=current=row[1:]
                        elif row[0]=='L':result.append((current,row[1:]));current=row[1:]
                        elif row[0]=='C':current=row[-2:]
                        elif row[0]=='Z':
                            if current!=start:result.append((current,start))
                    return result
                pairs=[(p,q) for p in lines(local[0]) for q in lines(local[1]) if p==tuple(reversed(q))]
                if pairs:aa,bb=pairs[0][0],tuple(reversed(pairs[0][1]))
                else:
                    aa=(local[0].subpaths[0][0][1:],local[0].subpaths[0][-2][-2:])
                    bb=(local[1].subpaths[0][0][1:],local[1].subpaths[0][1][1:])
                gap=max(gap,*(hypot(x[0]-y[0],x[1]-y[1]) for x,y in zip(aa,bb)))
                compare(*tuple(tuple((x+y)/2 for x,y in zip(p,q)) for p,q in zip(aa,bb)),local[0],local[1])
            if index:
                compare(point(0,a),point(1,a),bands[index-1][1][-1],local[0])
                left=bands[index-1][1][-1];right=local[0]
                for target in (point(0,a),point(1,a)):
                    ends=lambda s:[c[-2:] for c in s.subpaths[0] if len(c)>1]
                    nearest=lambda s:min(ends(s),key=lambda p:hypot(p[0]-target[0],p[1]-target[1]))
                    p,q=nearest(left),nearest(right);gap=max(gap,hypot(p[0]-q[0],p[1]-q[1]))
            for i in range(dense):
                t=i/(dense-1)
                for j in range(dense):
                    theta=a+(b-a)*j/(dense-1);p=point(t,theta)
                    which=0 if len(local)==1 or cross(sub(p11,p00),sub(p,p00))*orientation>=0 else 1
                    actual=local[which].color(p);expected=reference_rgb(tube,camera,style,theta)
                    e=max(abs(x-y) for x,y in zip(actual,expected));sum_error+=e*e;count+=1
                    if shared:
                        def affine(points,values):
                            u,v,w=(sub(points[1],points[0]),sub(points[2],points[0]),sub(p,points[0]));det=cross(u,v)
                            return values[0]+cross(w,v)/det*(values[1]-values[0])+cross(u,w)/det*(values[2]-values[0])
                        if tube.radius_start==tube.radius_end:
                            from math import asin
                            u=affine((point(0,low),point(1,low),point(1,high)),(-1,-1,1))
                            estimate=(low+high)/2+asin(max(-1,min(1,u)))
                        elif len(local[0].interval)>3 and local[0].interval[3]:
                            estimate=affine((point(0,a),point(1,a),point(0,b)),(a,a,b)) if which==0 else affine((point(1,a),point(1,b),point(0,b)),(a,b,b))
                        else:
                            estimate=affine((point(0,a),point(1,a),point(1,b)),(a,a,b)) if which==0 else affine((point(0,a),point(1,b),point(0,b)),(a,b,b))
                        ideal=reference_rgb(tube,camera,style,max(a,min(b,estimate)))
                        ie=max(abs(x-y) for x,y in zip(ideal,expected));ideal_max=max(ideal_max,ie);sum_ideal+=ie*ie
                        encoding_difference=max(encoding_difference,max(abs(x-y) for x,y in zip(ideal,actual)))
                    if e>max_error:max_error=e;worst={'t':t,'theta':theta,'point':p,'RGB_error':e,'leaf':local[which].name}
            total+=sum_error/count*(b-a);ideal_total+=sum_ideal/count*(b-a);weight+=b-a
        costs={'shapes_including_group':len(all_shapes)+1,'path_commands':sum(len(s.commands) for s in all_shapes),
               'gradient_stops':sum(len(s.stops) for s in all_shapes),'color_patches':len(fields)}
        arc_residual=0.
        def ring_distance(p,t):
            from math import pi,atan2,cos,sin
            p0,px,py=point(t,0),point(t,pi),point(t,pi/2)
            center=tuple((a+b)/2 for a,b in zip(p0,px));u=sub(p0,center);v=sub(py,center);w=sub(p,center)
            det=cross(u,v);aa,bb=cross(w,v)/det,cross(u,w)/det;theta=atan2(bb,aa)
            q=tuple(c+x*cos(theta)+y*sin(theta) for c,x,y in zip(center,u,v))
            return hypot(p[0]-q[0],p[1]-q[1])
        for shape in all_shapes:
            current=None
            for row in shape.subpaths[0]:
                if row[0] in ('M','L'):current=row[1:]
                elif row[0]=='C':
                    controls=(current,row[1:3],row[3:5],row[5:7])
                    for k in range(17):
                        f=k/16;weights=((1-f)**3,3*(1-f)**2*f,3*(1-f)*f*f,f**3)
                        p=tuple(sum(w*v[i] for w,v in zip(weights,controls)) for i in (0,1))
                        arc_residual=max(arc_residual,min(ring_distance(p,0),ring_distance(p,1)))
                    current=row[-2:]
        record={'name':name,'mode':'shared' if shared else 'legacy','max_RGB':max_error,'RMS_RGB':(total/weight)**.5,
                'ideal_scalar_shader_max_RGB':ideal_max if shared else None,
                'ideal_scalar_shader_RMS_RGB':(ideal_total/weight)**.5 if shared else None,
                'encoded_vs_ideal_scalar_shader_max_RGB':encoding_difference if shared else None,
                'shared_boundary_RGB':seam,'native_boundary_endpoint_gap_px':gap,'worst_sample':worst,'worst_seam_point':seam_point,
                'native_arc_projected_circle_distance_measured_px':arc_residual,
                'native_control_bounds_px':(min(row[i] for s in all_shapes for row in s.commands for i in range(1,len(row),2)),
                    min(row[i] for s in all_shapes for row in s.commands for i in range(2,len(row),2)),
                    max(row[i] for s in all_shapes for row in s.commands for i in range(1,len(row),2)),
                    max(row[i] for s in all_shapes for row in s.commands for i in range(2,len(row),2))),
                'costs':costs,'scope':'finite independently decoded OOXML RGB model; not PowerPoint pixels'}
        roots=tree.findall('.//p:grpSp',N)
        root=next((g for g in roots if g.find('p:nvGrpSpPr/p:cNvPr',N).get('name')==name),None)
        if root is not None:
            import json
            meta=root.xpath('./p:nvGrpSpPr/p:cNvPr//*[local-name()="metadata"]',namespaces=N)
            geometry_mode=json.loads(meta[0].text).get('geometry_mode') if meta else 'independent'
            record['geometry_mode']=geometry_mode
            if geometry_mode in ('common-frame','shared-grid','shared-grid-cover'):
                record['native_partition']=partition_oracle(all_shapes)
            if geometry_mode=='shared-grid-cover':record['native_cover']=cover_oracle(all_shapes)
        if shared:
            assert max_error<=12 and record['RMS_RGB']<=3 and seam<=2,record
            assert costs['color_patches']<=48 and costs['shapes_including_group']<=56 and costs['path_commands']<=1200 and costs['gradient_stops']<=512
            assert all(len(s.stops)<=33 for s in all_shapes)
            assert arc_residual<.005*scale
        result.append(record)
    return result


def partition_oracle(shapes):
    """Exact integer oriented-edge proof from final PPTX, not source plans.

    Identical internal L edges cancel in opposite direction. Remaining cubic
    controls/outer lines must be exactly the underlay contour. This certifies
    represented boundary matching; it does not certify antialias pixel cover.
    """
    from collections import Counter
    fields=[s for s in shapes if s.metadata['role'].startswith('shared-field')]
    under=next(s for s in shapes if s.metadata['role']=='lateral-underlay')
    assert fields
    same_frame=all(s.raw_frame==under.raw_frame for s in fields)
    if not same_frame:
        assert all(s.raw_frame[0][0]%10==s.raw_frame[0][1]%10==0 and
                   s.raw_frame[0][2]==s.raw_frame[1]*10 and s.raw_frame[0][3]==s.raw_frame[2]*10 for s in (*fields,under))
    def absolute(shape,point):
        from fractions import Fraction
        (x,y,w,h),gw,gh=shape.raw_frame
        return Fraction(x)+Fraction(point[0]*w,gw),Fraction(y)+Fraction(point[1]*h,gh)
    def edges(shape):
        result=[];current=start=None
        for row in shape.raw_subpaths[0]:
            if row[0]=='M':current=start=absolute(shape,row[1:])
            elif row[0]=='L':
                target=absolute(shape,row[1:])
                if target!=current:result.append(('L',current,target))
                current=target
            elif row[0]=='C':
                points=tuple(absolute(shape,row[i:i+2]) for i in (1,3,5));result.append(('C',current,*points));current=points[-1]
            elif row[0]=='Z':
                if current!=start:result.append(('L',current,start))
                current=start
            else:raise AssertionError('partition contract only accepts M/L/C/Z')
        return result
    def reverse(edge):return (edge[0],*reversed(edge[1:]))
    remaining=Counter();paired=0
    for shape in fields:
        for edge in edges(shape):
            opposite=reverse(edge)
            if remaining[opposite]:
                remaining[opposite]-=1;paired+=1
                if not remaining[opposite]:del remaining[opposite]
            else:remaining[edge]+=1
    outer=Counter(edges(under));assert remaining==outer,{'remaining':list((remaining-outer).elements()),'missing':list((outer-remaining).elements())}
    assert all(count==1 for count in outer.values())
    # Matched integer control sequences + common xfrm/grid imply equal entire
    # line/cubic loci after all common group transforms, not endpoint-only fit.
    return {'protocol':'exact_integer_oriented_boundary_partition_v1','paired_internal_edges':paired,
        'external_edges':sum(outer.values()),'all_side_frame_grid_identical':same_frame,
        'all_side_global_coordinate_map_identical':True,
        'local_grid_step_EMU':None if same_frame else 10,
        'unmatched_internal_edges':0,'outer_edge_control_difference':0,'represented_internal_gap_width_px':0,
        'represented_internal_overlap_width_px':0,'outer_padding_px':0,
        'scope':'exact final integer M/L/C boundary cancellation in supported patch topology; Office antialias coverage not verified'}


def cover_oracle(shapes):
    """Independent decoded-path polygon/ink measurements, no producer records."""
    fields=[s for s in shapes if s.metadata['role'].startswith('shared-field')]
    def flatten(path):
        out=[];current=None
        for row in path:
            if row[0]=='M':current=row[1:];out.append(current)
            elif row[0]=='L':current=row[1:];out.append(current)
            elif row[0]=='C':
                controls=(current,row[1:3],row[3:5],row[5:7])
                for i in range(1,129):
                    t=i/128;weights=((1-t)**3,3*(1-t)**2*t,3*(1-t)*t*t,t**3)
                    out.append(tuple(sum(w*p[k] for w,p in zip(weights,controls)) for k in (0,1)))
                current=row[-2:]
        return out
    bases=[flatten(s.subpaths[0]) for s in fields];records=[];max_difference=0.
    def inside(point,poly):
        answer=False
        for a,b in zip(poly,poly[1:]+poly[:1]):
            if (a[1]>point[1])!=(b[1]>point[1]) and point[0]<(b[0]-a[0])*(point[1]-a[1])/(b[1]-a[1])+a[0]:answer=not answer
        return answer
    for i,shape in enumerate(fields):
        targets=shape.metadata.get('coverage_targets',[]);assert len(targets)==len(shape.subpaths)-1
        for target,path in zip(targets,shape.subpaths[1:]):
            assert i<target<len(fields);assert all(r[0] in ('M','L','Z') for r in path)
            polygon=flatten(path);area=abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(polygon,polygon[1:]+polygon[:1])))/2
            def straight(s):
                result=[];current=start=None
                for row in s.subpaths[0]:
                    if row[0]=='M':current=start=row[1:]
                    elif row[0]=='L':result.append((current,row[1:]));current=row[1:]
                    elif row[0]=='C':current=row[-2:]
                    elif row[0]=='Z':
                        if current!=start:result.append((current,start))
                return result
            shared=[edge for edge in straight(shape) if tuple(reversed(edge)) in straight(fields[target])]
            assert len(shared)==1
            a,b=shared[0];dx,dy=b[0]-a[0],b[1]-a[1];length=(dx*dx+dy*dy)**.5
            distances=[-(dx*(p[1]-a[1])-dy*(p[0]-a[0]))/length for p in polygon]
            along=[((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(length*length) for p in polygon]
            for a,b in zip(polygon,polygon[1:]+polygon[:1]):
                for j in range(33):
                    t=j/32;p=tuple(x+t*(y-x) for x,y in zip(a,b))
                    assert inside(p,bases[i]) or inside(p,bases[target]),('cover outside decoded incident polygons',i,target,p)
                    max_difference=max(max_difference,max(abs(x-y) for x,y in zip(shape.color(p),fields[target].color(p))))
            records.append({'owner':shape.name,'later_target':fields[target].name,'area_px2':area,'vertices':len(polygon),
                'max_into_later_patch_px':max(distances),'max_back_into_owner_px':-min(distances),
                'covered_edge_fraction':max(along)-min(along)})
    result={'cover_subpaths':len(records),'extra_native_shapes':0,'area_sum_px2':sum(r['area_px2'] for r in records),
        'max_concealed_owner_target_RGB':max_difference,'sampled_outside_incident_base_paths':0,'records':records,
        'scope':'decoded final polygon containment/ink sampling; concealed overlap is beneath later opaque target; not a pixel blend model'}
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
    except ImportError:return result
    base_polygons=[Polygon(p) for p in bases];cover_polygons=[];outside=0.
    for i,shape in enumerate(fields):
        for target,path in zip(shape.metadata.get('coverage_targets',[]),shape.subpaths[1:]):
            polygon=Polygon(flatten(path));assert polygon.is_valid
            outside=max(outside,polygon.difference(base_polygons[i].union(base_polygons[target])).area)
            cover_polygons.append(polygon)
    union=unary_union(base_polygons);combined=unary_union([*base_polygons,*cover_polygons])
    missing=union.difference(combined).area;expansion=combined.difference(union).area
    base_overlap=sum(p.area for p in base_polygons)-union.area
    assert outside<1e-7 and expansion<1e-7 and missing<1e-7 and abs(base_overlap)<1e-7,(outside,expansion,missing,base_overlap)
    result['independent_geometry']={'oracle':'GEOS on 128-sample decoded native cubics','max_cover_outside_incident_area_px2':outside,
        'union_outer_expansion_area_px2':expansion,'union_missing_area_px2':missing,'base_partition_overlap_area_px2':base_overlap,
        'covered_ink_area_px2':sum(p.area for p in cover_polygons)}
    return result
