# SPDX-License-Identifier: MIT
"""Six paired, deterministic annotation layouts; schematic geometry only."""
from dataclasses import dataclass
from math import cos,pi,sin

from font_metrics import TextRun,measure_text,resolve_font
from label_layout import ForbiddenZone,LabelSpec
from planar_geometry import PolygonRegion,union
from route_paths import NamedObstacle,RoutePort,RouteRequest


@dataclass(frozen=True)
class Drawing:
    name: str
    region: object
    fill: str
    line: str
    width: float=1.2


def circle(cx,cy,r,n=48):
    return tuple((cx+r*cos(2*pi*i/n),cy+r*sin(2*pi*i/n)) for i in range(n))


def rectangle(x,y,w,h):
    return PolygonRegion(((x,y),(x+w,y),(x+w,y+h),(x,y+h)))


def _metrics(text,size,font,*,fallback=()):
    return measure_text(text,font,fallback_faces=fallback,size=size,padding=(2,1.5,2,1.5),
                        leading=1.12,layout_margin=max(1.8,size*.09))


def _label(id,source,text,size,anchor,font,*,dirs=('NE','NW','SE','SW'),fixed=None,leader=None):
    return LabelSpec(id,source,_metrics(text,size,font),anchor,dirs,fixed,leader,min_gap=3,
                     max_candidates=min(64,8*len(dirs)))


def _ring_case(radius=37,label_size=12):
    x,y=285,150
    shell=((x-90,y-112),(x+90,y-112),(x+90,y+112),(x-90,y+112))
    aperture=((x-radius,y-radius),(x-radius,y+radius),(x+radius,y+radius),(x+radius,y-radius))
    device=PolygonRegion(shell,(aperture,))
    # Keep the annular electrode within the explicit square aperture.
    electrode_radius=radius-3
    electrode=PolygonRegion(circle(x,y,electrode_radius),holes=(tuple(reversed(circle(x,y,electrode_radius-9))),))
    labels=(
        _label('ring','device:ring','Membrane rim',label_size,(x-90,y),resolve_font('Arial'),dirs=('W','NW','SW'),leader=(x-90,y)),
        _label('lumen','device:lumen','Core',min(label_size,7),(x,y),resolve_font('Arial'),dirs=('N','NE','E','SE','S','W')),
        _label('electrode','device:electrode','Electrode',label_size,(x+40,y+8),resolve_font('Arial'),dirs=('E','SE','S','NE')),
        _label('port','device:port','Access port',label_size,(x+90,y+85),resolve_font('Arial'),dirs=('SE','E','S'),leader=(x+90,y+75)),
    )
    return {'name':f'Hollow device / aperture {radius} / {label_size} pt',
        'canvas':(570,300),'labels':labels,
        'obstacles':(('device:rim',device),('device:electrode',electrode)),
        'forbidden':(ForbiddenZone('legend',rectangle(8,8,98,37),'device:legend'),),
        'drawings':(Drawing('device rim',device,'B6CBD0','607980',1.3),
                    Drawing('annular electrode',electrode,'DAA265','99673F',1.2)),
        'routes':(), 'title':'Hollow device: labels may use the true aperture',
        'note':'Native polygonal ring + electrode; the aperture is empty geometry, not a bounding-box cutout.'}


def _particle_case(spacing=1,label_size=10):
    centers=[];regions=[]
    xs=(105,230,355);ys=(95,207)
    radius=20
    for row,y in enumerate(ys):
        for column,x in enumerate(xs):
            cx=40+(x-40)*spacing;cy=45+(y-45)*spacing
            centers.append((cx,cy));regions.append(PolygonRegion(circle(cx,cy,radius)))
    labels=[]
    for i,(cx,cy) in enumerate(centers):
        labels.append(_label(f'grain-{i+1}',f'material:island-{i+1}',f'Island {i+1}',label_size,
                             (cx,cy),resolve_font('Arial'),dirs=('NE','NW','SE','SW','N','S','E','W')))
    zone=ForbiddenZone('scale key',rectangle(453,7,106,38),'material:legend')
    return {'name':f'Material islands / spacing {spacing:.2f} / {label_size} pt',
        'canvas':(570,300),'labels':tuple(labels),
        'obstacles':tuple((f'material:island-{i+1}',region) for i,region in enumerate(regions)),
        'forbidden':(zone,),
        'drawings':tuple(Drawing(f'Island {i+1}',region,('C6D5DD','D9C8AE','B9D0C4')[i%3],'677981',.9)
                         for i,region in enumerate(regions)),
        'routes':(),'title':'Material islands: dense annotation packing',
        'note':'Schematic islands and labels only; no atomic lattice, composition, or experimental measurements are encoded.'}


def _network_case(gap=1,*,strict=False):
    # Conceptual flow/data graph only. No chemical reaction or measured device claim.
    bases=(('source',75,125,76,46,'Source'),('mix',230,52,82,48,'Mix node'),
           ('split',230,205,82,48,'Split node'),('readout',435,125,90,48,'Readout'))
    nodes=[];drawings=[];labels=[]
    positions={}
    for identity,x,y,w,h,title in bases:
        x=75+(x-75)*gap;y=35+(y-35)*gap
        region=rectangle(x,y,w,h);positions[identity]=(x,y,w,h)
        nodes.append(NamedObstacle('network:'+identity,region))
        drawings.append(Drawing(title,region,{'source':'CED7DE','mix':'D5C5A7','split':'BBD0C3','readout':'D6B7AB'}[identity],'536871',1.1))
        anchor=(x+w/2,y+h/2);dirs={'source':('W','N','S'),'mix':('N','E','W'),'split':('S','E','W'),'readout':('E','NE','SE')}[identity]
        edge_port={'source':(x,y+h/2),'mix':(x+w/2,y),'split':(x+w/2,y+h),'readout':(x+w,y+h/2)}[identity]
        labels.append(_label(f'label:{identity}',f'network:{identity}',title,11,anchor,resolve_font('Arial'),dirs=dirs,leader=edge_port))
    def edge(source,target,rid,port='right'):
        sx,sy,sw,sh=positions[source];tx,ty,tw,th=positions[target]
        start=(sx+sw+5,sy+sh/2) if source in ('source','mix','split') else (sx+sw+5,sy+sh/2)
        end=(tx-5,ty+th/2)
        return RouteRequest(rid,'network:'+source,'network:'+target,(start,),
                            (RoutePort(end,(tx,ty+th/2),'network:'+target),))
    routes=(edge('source','mix','flow-1'),edge('source','split','flow-2'),
            edge('mix','readout','flow-3'),edge('split','readout','flow-4'))
    return {'name':f'Concept graph / spacing {gap:.2f} / '+('tight' if strict else 'relaxed'),
        'canvas':(570,300),'labels':tuple(labels),'obstacles':tuple(nodes),'forbidden':(),
        'drawings':tuple(drawings),'routes':routes,'strict_routes':strict,
        'title':'Concept network: ports, labels, and routed links',
        'note':'Illustrative data/material relationships only; no mechanism, reaction, or performance result is implied.'}


def build_cases():
    return (
        {'name':'Hollow-device annotation','variants':(_ring_case(35,11),_ring_case(43,13))},
        {'name':'Crowded material islands','variants':(_particle_case(1.0,10),_particle_case(.83,12))},
        {'name':'Scientific process/network links','variants':(_network_case(1.0),_network_case(.86,strict=True))},
    )
