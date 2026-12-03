# SPDX-License-Identifier: MIT
"""Deterministic analytic illustrations for processing regression, not data."""
from math import cos,pi,sin

from mesh_processing import MeshData


def thin_annulus(radial=4,angular=32,inner=.55,outer=1.75,thickness=.1):
    vertices=[]
    for y in (thickness/2,-thickness/2):
        for j in range(radial+1):
            radius=inner+(outer-inner)*j/radial
            for i in range(angular):vertices.append((radius*cos(2*pi*i/angular),y,radius*sin(2*pi*i/angular)))
    layer=(radial+1)*angular;faces=[]
    def at(side,j,i):return side*layer+j*angular+i%angular
    for j in range(radial):
        for i in range(angular):
            a,b,c,d=(at(0,j,i),at(0,j,i+1),at(0,j+1,i+1),at(0,j+1,i))
            faces.extend(((a,b,c),(a,c,d)))
            a,b,c,d=(v+layer for v in (a,b,c,d));faces.extend(((a,c,b),(a,d,c)))
    for i in range(angular):
        a,b,c,d=(at(0,radial,i),at(0,radial,i+1),at(1,radial,i+1),at(1,radial,i))
        faces.extend(((a,b,c),(a,c,d)))
        a,b,c,d=(at(0,0,i),at(1,0,i),at(1,0,i+1),at(0,0,i+1))
        faces.extend(((a,b,c),(a,c,d)))
    return MeshData(tuple(vertices),tuple(faces))


def smooth_particle(level=3):
    vertices=[(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)]
    faces=((0,2,4),(4,2,1),(1,2,5),(5,2,0),(4,3,0),(1,3,4),(5,3,1),(0,3,5))
    for _ in range(level):
        cache={};new=[]
        def middle(a,b):
            edge=tuple(sorted((a,b)))
            if edge not in cache:
                point=tuple((x+y)/2 for x,y in zip(vertices[a],vertices[b]));length=sum(v*v for v in point)**.5
                cache[edge]=len(vertices);vertices.append(tuple(v/length for v in point))
            return cache[edge]
        for a,b,c in faces:
            ab,bc,ca=middle(a,b),middle(b,c),middle(c,a)
            new.extend(((a,ab,ca),(ab,b,bc),(ca,bc,c),(ab,bc,ca)))
        faces=tuple(new)
    return MeshData(tuple((x*1.3,y,z*1.15) for x,y,z in vertices),faces)


def folded_material_patch(n=8):
    vertices=[]
    for j in range(n+1):
        z=-1+2*j/n
        for i in range(2*n+1):
            u=-1.6+3.2*i/(2*n);vertices.append((min(u,0),max(u,0),z))
    faces=[];materials=[]
    for j in range(n):
        for i in range(2*n):
            a=j*(2*n+1)+i;b=a+1;d=a+2*n+1;c=d+1
            faces.extend(((a,d,c),(a,c,b)))
            material='Blue region' if i<n//2 else ('Terracotta region' if i<n else 'Folded region')
            materials.extend((material,material))
    return MeshData(tuple(vertices),tuple(faces),tuple(materials))


def cases():
    return (
        ('thin-annulus',thin_annulus(),{'simplify':{'target_faces':400,'max_error':.24},'merge_coplanar':{}},
         {'azimuth':32,'elevation':28,'scale':100},'Hole radius 0.55; thickness 0.10; polygonal inner/outer rims fixed.'),
        ('smooth-particle',smooth_particle(),{'simplify':{'target_faces':256,'max_error':.32,'sharp_angle_degrees':60}},
         {'azimuth':34,'elevation':22,'scale':135},'Analytic illustrative ellipsoid; sampled error is not a Hausdorff guarantee.'),
        ('folded-material',folded_material_patch(),{'simplify':{'target_faces':112,'max_error':.42},'merge_coplanar':{}},
         {'azimuth':-35,'elevation':25,'scale':115},'Open folded sheet; 90-degree ridge and all material seam vertices fixed.')
    )
