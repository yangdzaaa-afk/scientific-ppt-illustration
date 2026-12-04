# SPDX-License-Identifier: MIT
"""Six authored source families and independent source -> saved-OOXML oracle."""
from functools import lru_cache
from math import cos,sin,pi,radians,hypot
from zipfile import ZipFile
import json

from hollow_revolution import HollowProfile,HollowMaterial
from spatial_geometry import Camera

NS={'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


def cases():
    sources=(
        HollowProfile(((0,1.1,.72),(2.7,1.1,.72)),source_id='concept:conduit-1'),
        HollowProfile(((0,.8,.49),(1.3,.9,.55),(3,.78,.43)),source_id='concept:conduit-2'),
        HollowProfile(((0,1.2,.85),(2.2,.75,.4)),source_id='concept:sleeve-1'),
        HollowProfile(((0,.8,.5),(1,1.1,.8),(2.4,.9,.57)),source_id='concept:sleeve-2'),
        HollowProfile(((0,.95,0),(.3,1,.65),(2.5,1.15,.8)),floor_index=1,source_id='concept:cavity-1'),
        HollowProfile(((0,1.2,0),(.25,1.15,0),(.6,1.05,.72),(1.8,.85,.5),(2.8,1,.65)),
                      floor_index=2,source_id='concept:cavity-2'))
    titles=('Open conduit / constant wall','Open conduit / variable profile',
        'Tapered hollow sleeve','Nonconstant-radius vessel',
        'Bottomed cavity / real floor','Bottomed cavity / multiple stations')
    return tuple({'name':('conduit','sleeve','cavity')[i//2]+'-'+str(i%2+1),'title':titles[i],
        'source':source,'camera':Camera(azimuth=27 if i%2==0 else -38,elevation=36 if i%2==0 else 37,
            origin=(385,450),scale=90 if i!=5 else 78),
        'material':HollowMaterial(outer=('789BAA','9F9279','718F89')[i//2],inner='B7C7CA'),
        'background':'FFFFFF' if i%2==0 else 'EDF2EF','publication':i==5}
        for i,source in enumerate(sources))


def projected(camera,p):
    a,e=map(radians,(camera.azimuth,camera.elevation));x,y,z=p
    return (camera.origin[0]+camera.scale*(x*cos(a)-z*sin(a)),
        camera.origin[1]+camera.scale*(x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e)),
        x*sin(a)*cos(e)+y*sin(e)+z*cos(a)*cos(e))


@lru_cache(maxsize=32)
def source_faces(source,n):
    """Independent unindexed source sectors; no build_hollow_mesh calls."""
    def ring(y,r):
        cx,cy,cz=source.center
        return tuple((cx+r*cos(2*pi*j/n),cy+y,cz+r*sin(2*pi*j/n)) for j in range(n))
    result=[]
    def wall(a,b,role):
        for j in range(n):q=(j+1)%n;result.append((role,(a[j],a[q],b[q],b[j])))
    for a,b in zip(source.stations,source.stations[1:]):wall(ring(a[0],a[1]),ring(b[0],b[1]),'outer')
    for a,b in zip(source.stations[source.floor_index:],source.stations[source.floor_index+1:]):
        wall(ring(a[0],a[2]),ring(b[0],b[2]),'inner')
    for k,role in ((len(source.stations)-1,'top_rim'),*((((0,'bottom_rim'),) if source.floor_index==0 else ()))):
        y,o,i=source.stations[k];a,b=ring(y,o),ring(y,i)
        for j in range(n):q=(j+1)%n;result.append((role,(a[j],a[q],b[q],b[j])))
    if source.floor_index:
        y,o,i=source.stations[source.floor_index];result.append(('floor',ring(y,i)))
        y,o,i=source.stations[0];result.append(('bottom',ring(y,o)))
    return tuple(result)


def decode(path,prefix):
    """Saved native geometry with ancestor group mappings, no producer plan."""
    from lxml import etree
    from shapely.geometry import Polygon
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('ZIP CRC')
        tree=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    rows=[]
    for shape in tree.findall('.//p:sp',NS):
        name=shape.find('p:nvSpPr/p:cNvPr',NS).get('name','')
        if not name.startswith(prefix+' / '):continue
        meta=json.loads(shape.xpath('.//*[local-name()="metadata"]')[0].text)
        path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',NS)
        tr=shape.find('p:spPr/a:xfrm',NS);o,e=tr.find('a:off',NS),tr.find('a:ext',NS)
        rings=[];current=[]
        for row in path:
            op=row.tag.rsplit('}',1)[-1]
            if op=='close':rings.append(tuple(current));current=[];continue
            if op not in ('moveTo','lnTo'):raise AssertionError('unexpected nonpolygon command')
            p=row[0];x=(int(o.get('x'))+int(p.get('x'))*int(e.get('cx'))/int(path.get('w')))/10160
            y=(int(o.get('y'))+int(p.get('y'))*int(e.get('cy'))/int(path.get('h')))/10160
            for group in shape.iterancestors('{'+NS['p']+'}grpSp'):
                g=group.find('p:grpSpPr/a:xfrm',NS);go,ge,co,ce=(g.find('a:'+tag,NS) for tag in ('off','ext','chOff','chExt'))
                if g.get('rot'):raise AssertionError('unsupported group rotation in oracle')
                x=int(go.get('x'))/10160+(x-int(co.get('x'))/10160)*int(ge.get('cx'))/int(ce.get('cx'))
                y=int(go.get('y'))/10160+(y-int(co.get('y'))/10160)*int(ge.get('cy'))/int(ce.get('cy'))
            current.append((x,y))
        def signed(r):return sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(r,r[1:]+r[:1]))
        shells=[r for r in rings if signed(r)>0];holes=[r for r in rings if signed(r)<0]
        for shell in shells:
            rows.append((meta['role'],Polygon(shell,[h for h in holes if Polygon(shell).contains(Polygon(h).representative_point())]),meta))
    return rows


def oracle(path,source,camera,n,prefix='Hollow',grid=28):
    """Independent barycentric depth of source triangles vs saved native areas."""
    from shapely.geometry import Point,LineString
    native=decode(path,prefix);triangles=[];edges=[]
    for role,face in source_faces(source,n):
        pts=tuple(projected(camera,p) for p in face)
        edges.extend(LineString((a[:2],b[:2])) for a,b in zip(pts,pts[1:]+pts[:1]))
        for j in range(1,len(pts)-1):
            a,b,c=pts[0],pts[j],pts[j+1];den=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
            if abs(den)>1e-10:triangles.append((role,a,b,c,den))
    points=[p for _,face in source_faces(source,n) for p in [projected(camera,q) for q in face]]
    lo=min(p[0] for p in points)-1;hi=max(p[0] for p in points)+1
    top=min(p[1] for p in points)-1;bottom=max(p[1] for p in points)+1
    checked=inside=0;roles=set()
    for i in range(grid):
        for j in range(grid):
            x=lo+(hi-lo)*(j+.317)/grid;y=top+(bottom-top)*(i+.413)/grid;p=Point(x,y)
            # Both source and actual boundaries excluded. This threshold is
            # independent of declared source sagitta; oracle checks the mesh.
            if min(edge.distance(p) for edge in edges)<.012:continue
            if min((g.boundary.distance(p) for _,g,_ in native),default=100)<.012:continue
            hits=[]
            for role,a,b,c,den in triangles:
                u=((x-a[0])*(c[1]-a[1])-(y-a[1])*(c[0]-a[0]))/den
                v=((b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0]))/den
                if min(u,v,1-u-v)>=-1e-10:hits.append((a[2]+u*(b[2]-a[2])+v*(c[2]-a[2]),role))
            expected=max(hits)[1] if hits else None;actual=[role for role,g,_ in native if g.contains(p)]
            if (len(actual)!=int(bool(expected))) or (expected and actual[0]!=expected):
                raise AssertionError(('source/native visibility mismatch',source.source_id,(x,y),expected,actual))
            checked+=1
            if expected:inside+=1;roles.add(expected)
    if checked<grid*grid*.85:raise AssertionError('insufficient independently admitted probes')
    if any(meta['source_id']!=source.source_id for _,_,meta in native):raise AssertionError('source ID mismatch')
    return {'admitted_probes':checked,'covered_probes':inside,'visible_roles':sorted(roles),
        'oracle':'independent source sectors + barycentric depth -> saved OOXML native polygons; .012px boundary exclusion',
        'native_area_px2':sum(g.area for _,g,_ in native)}
