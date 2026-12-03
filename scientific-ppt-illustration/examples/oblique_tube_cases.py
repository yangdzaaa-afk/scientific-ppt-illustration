# SPDX-License-Identifier: MIT
"""Three labelled scientific concept plates for the oblique frustum compiler."""
from oblique_tube_surface import ObliqueTube
from spatial_geometry import Camera
from surface_shading import SurfaceStyle


def _camera(origin=(600,335),scale=53,azimuth=35,elevation=24):
    return Camera(azimuth=azimuth,elevation=elevation,origin=origin,scale=scale)


def cases():
    return (
        {'name':'microreactor-channel','kind':'flow','title':'Tapered microreactor channel',
         'subtitle':'Oblique orthographic view · linearly tapered opaque channel · schematic flow',
         'tubes':(('Channel body',ObliqueTube(7.1,.72,1.02),_camera(),
                  SurfaceStyle(base='3F7E95',light=(-.25,.7,1),ambient=.34,specular=.22,shininess=32,edge_width=.8)),),
         'labels':(('Inlet · 0.72 mm',(93,235),(270,277),'3E6675'),
                   ('Outlet · 1.02 mm',(908,185),(846,263),'3E6675'),
                   ('Reaction zone',(485,146),(585,250),'9A6538'),
                   ('Axial expansion',(482,514),(624,415),'607C8B'))},
        {'name':'electrode-cartridge','kind':'cartridge','title':'Electrode cartridge cross-section',
         'subtitle':'Axial support and active coating shown as separately editable native layers',
         'tubes':(('Porous support',ObliqueTube(7.2,.88,.88,center=(0,-.13,0)),_camera(scale=51,azimuth=32,elevation=27),
                  SurfaceStyle(base='84949B',light=(.4,.55,1),ambient=.38,specular=.12,shininess=20,edge_width=.7)),
                  ('Active coating',ObliqueTube(6.65,.99,.78,center=(0,-.13,0)),_camera(scale=51,azimuth=32,elevation=27),
                  SurfaceStyle(base='B66F43',light=(.4,.55,1),ambient=.34,specular=.2,shininess=26,edge_width=.85))),
         'labels':(('Porous support',(70,203),(307,294),'607C8B'),
                   ('Catalytic coating',(81,420),(371,371),'9A6538'),
                   ('Electrode lead',(912,242),(800,300),'607C8B'),
                   ('Axial feed',(522,532),(635,399),'607C8B'))},
        {'name':'filament-feedthrough','kind':'assembly','title':'Functionalized filament feed-through',
         'subtitle':'Tapered optical jacket with conductive terminal and directed transport cue',
         'tubes':(('Filament jacket',ObliqueTube(7.5,1.03,.61),_camera(scale=50,azimuth=-34,elevation=22),
                  SurfaceStyle(base='4E8194',light=(-.45,.3,1),ambient=.3,specular=.3,shininess=42,edge_width=.85)),),
         'labels':(('Functionalized inlet',(88,175),(315,275),'9A6538'),
                   ('Tapered jacket',(465,143),(578,255),'3E6675'),
                   ('Collector contact',(898,413),(820,376),'607C8B'),
                   ('Transport direction',(415,525),(588,401),'607C8B'))},
    )
