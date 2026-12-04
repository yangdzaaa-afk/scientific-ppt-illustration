# SPDX-License-Identifier: MIT
"""Original conceptual bends and a same-source discrete mesh entry point.

World units are diagram/model units, not measured millimeters. The camera maps
them to logical px at 90 px/in. source_mesh is a discrete reference for the
main session's explicit Mesh shadow receiver; it is not an exact tube solid.
"""
from math import sin, cos, pi, sqrt
from curved_sweep import CurvedSweep, SweepAppearance
from spatial_geometry import Camera, Mesh


def cases():
    concepts=(
        ('transport','Curved transport line',(((-4,0),(-2,2),(2,-2),(4,0)),),.32,'789CB6'),
        ('wire','Flexible conductor bend',(((-4,0),(-2.5,2),(2.5,2),(4,0)),),.17,'BF9971'),
        ('fiber','Bent reinforcing fiber',(((-4,-.7),(-2.8,-.7),(-1.2,.7),(0,.7)),
                                         ((0,.7),(1.2,.7),(2.8,-.7),(4,-.7))),.19,'65A39B'))
    result=[]
    for identity,title,cubics,radius,rgb in concepts:
        for variant,(azimuth,elevation) in enumerate(((25,8),(-20,10)),1):
            sweep=CurvedSweep(cubics,radius*(1 if variant==1 else 1.15))
            result.append({'id':f'{identity}-{variant}','title':title,'sweep':sweep,
                'camera':Camera(azimuth=azimuth,elevation=elevation,origin=(870,300),scale=48),
                'appearance':SweepAppearance(rgb,(-.4,.7,1),.35),
                'background':'FFFFFF' if variant==1 else 'EAF1F4',
                'scientific_scope':'Original conceptual centerline and radius; no measured transport, deformation or conductivity claim.'})
    return tuple(result)


def spine_sample(sweep,segment,t):
    """Independent direct Bernstein evaluation, also used for mesh sampling."""
    c=sweep.cubics[segment];s=1-t
    xy=tuple(s**3*c[0][j]+3*s*s*t*c[1][j]+3*s*t*t*c[2][j]+t**3*c[3][j] for j in (0,1))
    d=tuple(3*(s*s*(c[1][j]-c[0][j])+2*s*t*(c[2][j]-c[1][j])+t*t*(c[3][j]-c[2][j])) for j in (0,1))
    speed=sqrt(sum(v*v for v in d));d=tuple(v/speed for v in d)
    center=tuple(o+u*xy[0]+v*xy[1] for o,u,v in zip(sweep.plane_origin,sweep.plane_u,sweep.plane_v))
    tangent=tuple(u*d[0]+v*d[1] for u,v in zip(sweep.plane_u,sweep.plane_v))
    normal=tuple(-u*d[1]+v*d[0] for u,v in zip(sweep.plane_u,sweep.plane_v))
    u,v=sweep.plane_u,sweep.plane_v
    binormal=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
    return center,tangent,normal,binormal


def source_mesh(sweep,*,longitudinal=24,radial=12):
    """Native Mesh reference from the same cubic/plane/radius for A or shadows.

    End disks are triangle fans. No geometry precision equivalence to the
    continuous envelope is claimed. Increase sampling explicitly and record it.
    """
    if type(sweep) is not CurvedSweep:raise ValueError('exact CurvedSweep required')
    if type(longitudinal) is not int or not 4<=longitudinal<=256:raise ValueError('longitudinal outside [4,256]')
    if type(radial) is not int or not 8<=radial<=64:raise ValueError('radial outside [8,64]')
    rows=[(i,k/longitudinal) for i in range(len(sweep.cubics)) for k in range(longitudinal)]
    rows.append((len(sweep.cubics)-1,1.))
    vertices=[]
    for segment,t in rows:
        center,_,normal,binormal=spine_sample(sweep,segment,t)
        for j in range(radial):
            angle=2*pi*j/radial
            vertices.append(tuple(c+sweep.radius*(n*cos(angle)+b*sin(angle)) for c,n,b in zip(center,normal,binormal)))
    faces=[]
    for i in range(len(rows)-1):
        for j in range(radial):
            a=i*radial+j;b=i*radial+(j+1)%radial;c=(i+1)*radial+j;d=(i+1)*radial+(j+1)%radial
            faces.extend(((a,b,c),(b,d,c)))
    for ring,reverse in ((0,True),(len(rows)-1,False)):
        center=len(vertices);vertices.append(spine_sample(sweep,*rows[ring])[0])
        for j in range(radial):
            a=ring*radial+j;b=ring*radial+(j+1)%radial
            faces.append((center,b,a) if reverse else (center,a,b))
    return Mesh(tuple(vertices),tuple(faces))
