# SPDX-License-Identifier: MIT
"""Analytic opaque surface fixtures; no experimental or simulation claims."""
from spatial_geometry import Camera,Mesh,MeshLayer,transform_points


def ribbons():
    horizontal=Mesh(((-2.5,-.55,-1), (2.5,-.55,1),(2.5,.55,1),(-2.5,.55,-1)),((0,1,2,3),))
    vertical=Mesh(((-.6,-2.2,1.1),(.6,-2.2,1.1),(.6,2.2,-1.1),(-.6,2.2,-1.1)),((0,1,2,3),))
    return (MeshLayer('Rising ribbon',horizontal,'719CAC'),MeshLayer('Falling ribbon',vertical,'BC7964'))


def box(center,rotation,size):
    a,b,c=(v/2 for v in size)
    vertices=((-a,-b,-c),(a,-b,-c),(a,b,-c),(-a,b,-c),(-a,-b,c),(a,-b,c),(a,b,c),(-a,b,c))
    faces=((0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(3,7,6,2),(0,4,7,3))
    return Mesh(transform_points(vertices,rotation=rotation,translation=center),faces)


def polyhedra():
    return (MeshLayer('Blue prism',box((-.55,0,0),(8,12,5),(2.4,1.8,1.5)),'719CAC'),
            MeshLayer('Ochre prism',box((.6,.2,.2),(-14,-18,21),(2.,1.65,1.7)),'BC7964'))


def aperture(hole):
    vertices=tuple((x,y,.6) for x,y in ((-2,-2),(2,-2),(2,2),(-2,2),(-hole,-hole),(hole,-hole),(hole,hole),(-hole,hole)))
    frame=Mesh(vertices,((0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)))
    rear=Mesh(((-2.5,-2.5,-.8),(2.5,-2.5,-.8),(2.5,2.5,-.8),(-2.5,2.5,-.8)),((0,1,2,3),))
    strip=Mesh(((-.28,-2.4,-.9),(.28,-2.4,-.9),(.28,2.4,1.5),(-.28,2.4,1.5)),((0,1,2,3),))
    return (MeshLayer('Rear panel',rear,'A4B5BE'),MeshLayer('Aperture frame',frame,'719CAC'),
            MeshLayer('Crossing strip',strip,'BC7964'))


def cases():
    return (
      ('crossed-ribbons-a',ribbons(),Camera(azimuth=0,elevation=0,scale=78),
       'Two intersecting opaque sheets; local depth order reverses within the overlap.'),
      ('crossed-ribbons-b',ribbons(),Camera(azimuth=19,elevation=13,scale=78),
       'Same sheets and colors under a rotated orthographic view.'),
      ('intersecting-prisms-a',polyhedra(),Camera(azimuth=24,elevation=19,scale=95),
       'Two embedded convex surface layers intentionally intersect; no solid union is inferred.'),
      ('intersecting-prisms-b',polyhedra(),Camera(azimuth=57,elevation=29,scale=95),
       'Second view tests face switches and partially hidden source edges.'),
      ('layered-aperture-a',aperture(.75),Camera(azimuth=0,elevation=0,scale=75),
       'Rear panel, open frame and tilted strip; holes and islands remain native compound paths.'),
      ('layered-aperture-b',aperture(1.05),Camera(azimuth=14,elevation=11,scale=75),
       'Larger aperture and rotated view; visibility follows the actual surface openings.')
    )
