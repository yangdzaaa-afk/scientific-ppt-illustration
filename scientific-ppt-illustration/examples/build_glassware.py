# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Original glassware demo: shared geometry, independent liquid/style and native marks.

All paths are authored locally. Marks are illustrative,
not a calibrated volume scale. All components use the same front view.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pptx_primitives import Canvas, transform_path


# One local geometry master. Liquid height and fill colors are separate inputs.
# Reuse endpoints AND Bezier controls at the lip/body boundary. Separate
# approximations of this curve leave seams, especially beside the spout.
RIM_FRONT = [('C',158,25,126,36,84,36),
             ('C',52,36,26,26,15,18),('C',10,14,8,13,5,18)]
LEFT_SHOULDER = [('C',10,14,20,22,20,34)]
RIGHT_SHOULDER = [('C',146,33,158,32,158,9)]
# The open body contour follows the spout into the walls; no top chord.
BODY = [('M',5,18)]+LEFT_SHOULDER+[('L',20,207),
        ('C',20,221,46,229,83,229),('C',120,229,146,221,146,207),
        ('L',146,34)]+RIGHT_SHOULDER
BODY_TOP = RIM_FRONT
LEFT_HIGHLIGHT = [('M',27,43),('C',26,95,26,175,28,205),
                  ('C',29,216,42,222,57,224)]
RIGHT_EDGE = [('M',139,43),('L',139,204),('C',138,216,120,222,107,223)]
BASE = [('M',27,211),('C',30,231,137,231,139,211)]

# Separate depth-colored regions, a joined pouring spout and thin final
# contours share the lip and wall boundaries, rather than a filled
# ellipse placed on top of the body. These are original simplified paths.
LIP_OUTER = [('M',1,20),('C',-1,15,4,8,13,4),
             ('C',29,-3,51,-9,78,-10),
             ('C',111,-11,156,-5,158,9)]+RIM_FRONT+[('Z',)]
LIP_UNDERSIDE = [('M',5,18)]+LEFT_SHOULDER+[
                 ('C',32,28,47,43,84,43),
                 ('C',120,43,136,28,146,34)]+RIGHT_SHOULDER+RIM_FRONT+[('Z',)]
# Shared front edge: the cavity and its front inner-wall band use exactly the
# same two cubics. This line stays inside the opening instead of being covered.
INNER_FRONT_EDGE = [('C',122,31,102,33,83,32),
                    ('C',57,31,34,25,23,18)]
INNER_OPENING = [('M',23,18),('C',19,15,15,12,12,13),
                 ('C',15,7,21,3,29,1),
                 ('C',49,-4,73,-5,91,-3),('C',119,-1,142,4,151,11),
                 ('C',157,16,151,21,139,25)]+INNER_FRONT_EDGE+[('Z',)]
# The inner wall is a local front-side crescent, not a second filled ellipse.
# The interior return curve is inset; both ends meet the shared front edge.
INNER_WALL = [('M',139,25)]+INNER_FRONT_EDGE+[
              ('C',39,20,60,26,83,27),
              ('C',104,28,124,26,139,25),('Z',)]
# A smaller dark accent follows the same concave front region and remains above
# its edge (screen y is downward); it narrows at each end.
INNER_DEPTH = [('M',46,26),('C',59,28,72,30,83,30),
               ('C',98,31,110,29,121,27),
               ('C',111,28,99,29,83,29),
               ('C',70,29,57,26,46,26),('Z',)]
SPOUT_FOLD = [('M',7,15),('C',10,9,17,6,24,4),
               ('C',17,7,14,10,15,13),('L',19,17),
               ('C',13,12,10,12,7,15),('Z',)]


def beaker(canvas, name, origin, scale, liquid_fraction, liquid_color, glass_color):
    """Return a semantic group with independently editable regions and marks."""
    if not 0 <= liquid_fraction <= 1:
        raise ValueError('liquid_fraction must be a height fraction in [0, 1]')
    shapes = []

    def path(label, commands, fill=None, stroke=None, width=1):
        shape = canvas.path(name+' / '+label,
                            transform_path(commands,origin=origin,scale=scale),
                            fill,stroke,width*scale)
        shapes.append(shape)
        return shape

    path('Rear glass',BODY+BODY_TOP+[('Z',)],(glass_color,18))
    if liquid_fraction:
        top=214-180*liquid_fraction
        left,right=23,143
        liquid=[('M',left,top),('Q',83,top+10,right,top),('L',143,207),
                ('C',143,219,118,225,83,225),
                ('C',48,225,23,219,23,207),('Z',)]
        path('Liquid region',liquid,(liquid_color,82))
        path('Liquid surface',[('M',left,top),('C',left,top-7,right,top-7,right,top),
                               ('C',right,top+7,left,top+7,left,top),('Z',)],
             (liquid_color,70),'FFFFFF',.9)
    path('Front contour',BODY,None,'6D8792',1.2)
    path('Front highlight',LEFT_HIGHLIGHT,None,('FFFFFF',90),3)
    path('Right edge',RIGHT_EDGE,None,('FFFFFF',70),1.5)
    path('Base',BASE,None,('FFFFFF',85),1.5)
    # The opening's layered colored surfaces
    # express visible depth. They are not a physically transparent hole.
    mouth_start=len(shapes)
    path('Lip to wall transition',LIP_UNDERSIDE,('B0E1EB',85))
    path('Lip glass',LIP_OUTER,'F1FAFC')
    path('Inner opening',INNER_OPENING,'B0E1EB')
    path('Front inner-wall band',INNER_WALL,'78C8DC')
    path('Front inner-depth band',INNER_DEPTH,'3DA6C5')
    path('Pouring spout fold',SPOUT_FOLD,'5BB9D0')
    path('Lip outer contour',LIP_OUTER,None,'607E89',.65)
    path('Lip inner highlight',INNER_OPENING,None,'FFFFFF',.8)
    mouth=canvas.group(name+' / Open mouth',shapes[mouth_start:])
    shapes[mouth_start:]=[mouth]
    # Independent subpaths keep repeated ticks in one meaningful editable object.
    ticks=[]
    for index in range(9):
        y=55+index*17
        length=19 if index%2==0 else 11
        ticks += [('M',78,y),('L',78+length,y)]
    path('Illustrative marks',ticks,None,('657D88',85),.7)
    marks_group=canvas.group(name+' / Markings',shapes[-1:])
    shapes[-1]=marks_group
    return canvas.group(name,shapes)


def build_demo():
    c=Canvas()
    c.text('Title','Editable glassware from a shared geometry',50,25,1100,60,25)
    c.text('Subtitle','Local paths define the vessel. Liquid level, color and size remain separate.',
           50,88,1100,45,15)
    variants=[('Low fill',(155,205),1.25,.20,'E898A8','ACDCE7'),
              ('Mid fill',(500,205),1.25,.50,'E2B96B','ACDCE7'),
              ('Scaled variant',(855,250),1.05,.75,'6FAFC6','ACDCE7')]
    for name,origin,scale,level,color,glass in variants:
        # Backdrop makes alpha and absence of a fixed white plate visible.
        c.rect(name+' / Background probe',origin[0]-25,origin[1]+65,
               160*scale+50,95,'F1F5F7')
        beaker(c,name,origin,scale,level,color,glass)
        c.text(name+' / Label',name,origin[0]-15,535,270,35,16)
    c.text('Scope','Illustrative marks, no volume calibration. All paths and labels remain native.',
           50,610,1100,35,13)
    return c


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True)
    parser.add_argument('--overwrite',action='store_true')
    args=parser.parse_args()
    build_demo().save(args.out,overwrite=args.overwrite)


if __name__=='__main__':
    main()
