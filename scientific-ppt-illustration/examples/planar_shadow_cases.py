# SPDX-License-Identifier: MIT
"""Six schematic same-geometry/camera/light A/B cases; no measured dimensions."""
from math import cos, sin, pi

from planar_geometry import PolygonRegion
from planar_shadows import ReceiverPlane, ShadowOccluder, ShadowLight, ShadowStyle
from spatial_geometry import Camera, Mesh


def box(x,y,z,dx,dy,dz):
    vertices=tuple((x+a*dx,y+b*dy,z+c*dz) for a,b,c in ((0,0,0),(1,0,0),(1,1,0),(0,1,0),(0,0,1),(1,0,1),(1,1,1),(0,1,1)))
    return Mesh(vertices,((0,3,2,1),(4,5,6,7),(0,1,5,4),(3,7,6,2),(0,4,7,3),(1,2,6,5)))


def particle(x,y,z,r):
    vertices=((x+r,y,z),(x-r,y,z),(x,y+r,z),(x,y-r,z),(x,y,z+r),(x,y,z-r))
    return Mesh(vertices,((2,0,4),(2,4,1),(2,1,5),(2,5,0),(3,4,0),(3,1,4),(3,5,1),(3,0,5)))


def tube(x,y,z,length,r,segments=10):
    vertices=tuple((x+side*length,y+r*cos(2*pi*i/segments+.13),z+r*sin(2*pi*i/segments+.13)) for side in (0,1) for i in range(segments))
    faces=[tuple(reversed(range(segments))),tuple(range(segments,2*segments))]
    faces += [(i,(i+1)%segments,(i+1)%segments+segments,i+segments) for i in range(segments)]
    return Mesh(vertices,tuple(faces))


def cases():
    result=[]
    light=ShadowLight(((-.5,1,-.25),(-.25,1,-.25),(0,1,-.25)))
    for variant in (0,1):
        domain=PolygonRegion(((-3.5,-2.5),(3.5,-2.5),(3.5,2.5),(-3.5,2.5)))
        objects=(('Catalyst A',particle(-1.35,.63,-.2,.63),'C58A43'),
                 ('Catalyst B',particle(.15,.55+variant*.8,.25,.55),'91A3B4'),
                 ('Catalyst C',particle(1.25,.45,-.55,.45),'789D9D'))
        result.append({'id':'supported-particles-'+str(variant+1),'title':'Supported catalyst particles',
            'subtitle':('Contact particles' if not variant else 'One lifted particle; wider discrete penumbra'),
            'receiver':ReceiverPlane(),'domain':domain,'objects':objects,'light':light,
            'style':ShadowStyle('243D50',.35),'background':'FFFFFF' if not variant else 'E8F0F4',
            'receiver_rgb':'D2DDE3','camera':Camera(azimuth=-24+variant*12,elevation=31,origin=(310,365),scale=45),
            'label':'Opaque catalyst particles','label_world':(-1.35,1.26,-.2)})
        gap=.4+variant*.9
        objects=(('Suspended tube',tube(-2.3,.42+gap,-.1,4.3,.42),'739BA8'),
                 ('Bridge terminal',box(1.4,.42+gap,-.65,.65,.6,1.1),'B88955'))
        result.append({'id':'suspended-bridge-'+str(variant+1),'title':'Suspended conduit and terminal',
            'subtitle':f'Conduit gap {gap:.1f} schematic units; common directional samples',
            'receiver':ReceiverPlane(),'domain':domain,'objects':objects,'light':light,
            'style':ShadowStyle('233D4E',.36),'background':'FFFFFF' if not variant else 'EAF0E8',
            'receiver_rgb':'DAE0D5','camera':Camera(azimuth=-20,elevation=34+variant*8,origin=(310,365),scale=45),
            'label':'Suspended conduit','label_world':(-.5,.84+gap,-.1)})
        first=PolygonRegion(((-3.4,-2.3),(2.2,-2.3),(2.2,2.3),(-3.4,2.3)),
                            (((-.2,-.8),(-.2,.65),(1.25,.65),(1.25,-.8)),))
        island=PolygonRegion(((2.55,-1.9),(3.4,-1.9),(3.4,1.9),(2.55,1.9)))
        domain=PolygonRegion.from_polygons(first.polygons+island.polygons)
        objects=(('Sensor plate',box(-1.4,1.1+variant*.4,-.7,2.9,.17,1.35),'A697B7'),
                 ('Contact post',box(-2.6,0,-1.3,.55,1.27+variant*.4,.55),'8EACB5'),
                 ('Probe beam',tube(-1.9,1.65+variant*.4,.4,4.85,.18),'C89C65'))
        result.append({'id':'perforated-receiver-'+str(variant+1),'title':'Sensor above a perforated receiver',
            'subtitle':'Receiver aperture and separate island clip every coverage level',
            'receiver':ReceiverPlane(),'domain':domain,'objects':objects,'light':light,
            'style':ShadowStyle('2F3C50',.38),'background':'FFFFFF' if not variant else 'ECE9F2',
            'receiver_rgb':'DCD4E6','camera':Camera(azimuth=-28+variant*16,elevation=36,origin=(310,365),scale=45),
            'label':'Opaque sensor plate','label_world':(0,1.27+variant*.4,-.7)})
    return tuple(result)


def occluders(case):
    return tuple(ShadowOccluder(name,mesh,'schematic:'+name) for name,mesh,_ in case['objects'])
