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
        for row in path:
            op={'moveTo':'M','lnTo':'L','cubicBezTo':'C','quadBezTo':'Q','close':'Z'}[row.tag.rsplit('}',1)[-1]]
            pts=[]
            for p in row:
                local=(x+int(p.get('x'))/int(path.get('w'))*w,y+int(p.get('y'))/int(path.get('h'))*h)
                pts.extend(self.to_page(local))
            self.commands.append((op,*pts))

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
        max_error=total=0.;worst={};weight=0.;seam=gap=0.;seam_point=()
        def point(t,theta):return tuple(v*scale for v in projection(tube,camera,t,theta))
        def compare(a,b,left,right):
            nonlocal seam,seam_point
            for i in range(129):
                p=tuple(x+i/128*(y-x) for x,y in zip(a,b));e=max(abs(x-y) for x,y in zip(left.color(p),right.color(p)))
                if e>seam:seam=e;seam_point=p
        for index,((a,b),local) in enumerate(bands):
            if len(local)==2:local.sort(key=lambda s:s.interval[2])
            p00,p10,p11=point(0,a),point(1,a),point(1,b)
            orientation=cross(sub(p11,p00),sub(p10,p00));sum_error=0.;count=0
            if len(local)==2:
                # Independent native cut endpoints: A closes along the
                # diagonal; B's first line follows that same diagonal.
                aa=(local[0].commands[0][1:],local[0].commands[-2][-2:])
                bb=(local[1].commands[0][1:],local[1].commands[1][1:])
                gap=max(gap,*(hypot(x[0]-y[0],x[1]-y[1]) for x,y in zip(aa,bb)))
                compare(*tuple(tuple((x+y)/2 for x,y in zip(p,q)) for p,q in zip(aa,bb)),local[0],local[1])
            if index:
                compare(point(0,a),point(1,a),bands[index-1][1][-1],local[0])
                left=bands[index-1][1][-1];right=local[0]
                for target in (point(0,a),point(1,a)):
                    ends=lambda s:[c[-2:] for c in s.commands if len(c)>1]
                    nearest=lambda s:min(ends(s),key=lambda p:hypot(p[0]-target[0],p[1]-target[1]))
                    p,q=nearest(left),nearest(right);gap=max(gap,hypot(p[0]-q[0],p[1]-q[1]))
            for i in range(dense):
                t=i/(dense-1)
                for j in range(dense):
                    theta=a+(b-a)*j/(dense-1);p=point(t,theta)
                    which=0 if len(local)==1 or cross(sub(p11,p00),sub(p,p00))*orientation>=0 else 1
                    actual=local[which].color(p);expected=reference_rgb(tube,camera,style,theta)
                    e=max(abs(x-y) for x,y in zip(actual,expected));sum_error+=e*e;count+=1
                    if e>max_error:max_error=e;worst={'t':t,'theta':theta,'point':p,'RGB_error':e,'leaf':local[which].name}
            total+=sum_error/count*(b-a);weight+=b-a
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
            for row in shape.commands:
                if row[0] in ('M','L'):current=row[1:]
                elif row[0]=='C':
                    controls=(current,row[1:3],row[3:5],row[5:7])
                    for k in range(17):
                        f=k/16;weights=((1-f)**3,3*(1-f)**2*f,3*(1-f)*f*f,f**3)
                        p=tuple(sum(w*v[i] for w,v in zip(weights,controls)) for i in (0,1))
                        arc_residual=max(arc_residual,min(ring_distance(p,0),ring_distance(p,1)))
                    current=row[-2:]
        record={'name':name,'mode':'shared' if shared else 'legacy','max_RGB':max_error,'RMS_RGB':(total/weight)**.5,
                'shared_boundary_RGB':seam,'native_boundary_endpoint_gap_px':gap,'worst_sample':worst,'worst_seam_point':seam_point,
                'native_arc_projected_circle_distance_measured_px':arc_residual,
                'costs':costs,'scope':'finite independently decoded OOXML RGB model; not PowerPoint pixels'}
        if shared:
            assert max_error<=12 and record['RMS_RGB']<=3 and seam<=2,record
            assert costs['color_patches']<=48 and costs['shapes_including_group']<=56 and costs['path_commands']<=1200 and costs['gradient_stops']<=512
            assert all(len(s.stops)<=33 for s in all_shapes)
            assert arc_residual<.005*scale
        result.append(record)
    return result
