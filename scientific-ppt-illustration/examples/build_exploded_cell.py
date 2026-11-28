# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""统一正交投影的六部件装配示例；仅为示意，不代表特定设备规格。"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pptx_primitives import Canvas, MATERIALS, project


def build_cell():
    c = Canvas()
    c.text('Title', 'Exploded flow cell', 50, 25, 1100, 50, 25)
    c.text('Scope', 'Illustrative assembly, common projection, independently editable components',
           50, 78, 1100, 40, 13)

    def point(x, y, z):
        return project((x,y,z), azimuth=55, elevation=18, origin=(1030,355))[:2]

    def polygon(vertices):
        return [('M',*vertices[0])] + [('L',*v) for v in vertices[1:]] + [('Z',)]

    outer = [(0,0),(150,0),(150,220),(0,220)]
    aperture = [(28,40),(28,180),(122,180),(122,40)]
    parts = [
        ('End plate A',0,10,MATERIALS['steel'],True),
        ('Flow frame A',200,8,MATERIALS['ptfe'],True),
        ('Gasket',400,3,'515C62',True),
        ('Membrane',600,1,('83B8C4',72),False),
        ('Flow frame B',800,8,MATERIALS['ptfe'],True),
        ('End plate B',1000,10,MATERIALS['steel'],True),
    ]
    # Both construction lines share the same assembly normal.
    for i, (x,y) in enumerate([(0,0),(150,220)]):
        c.path(f'Assembly guide {i+1}', [('M',*point(x,y,-20)),('L',*point(x,y,1040))],
               None, 'D4DDE1', .6)

    for index, (name,z,depth,fill,has_aperture) in enumerate(parts, 1):
        components = []
        back = [point(x,y,z) for x,y in outer]
        front = [point(x,y,z+depth) for x,y in outer]
        # Use projected faces throughout, rather than per-shape 3D cameras.
        for edge in (0,1):
            j = (edge+1)%4
            components.append(c.path(name+f' / edge {edge}',
                polygon([back[edge],back[j],front[j],front[edge]]), '88969D'))
        face = polygon(front)
        if has_aperture:
            face += polygon([point(x,y,z+depth) for x,y in aperture])
        components.append(c.path(name+' / face',face,fill,'75858D',.6))
        c.group(name,components)
        label_x,label_y = point(75,-30,z)
        c.text(name+' / label', f'{index}. {name}',label_x-70,label_y,155,30,11)

    c.text('Editability', 'Each component is a named group. Open the group to edit its faces.',
           50, 600, 1100, 35, 13)
    return c


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args()
    build_cell().save(args.out, overwrite=args.overwrite)


if __name__ == '__main__':
    main()
