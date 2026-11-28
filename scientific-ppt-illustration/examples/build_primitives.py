# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""通用能力试样；输出到调用方指定的新文件。"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pptx_primitives import Canvas, MATERIALS, native3d


def build_demo():
    c = Canvas()
    c.text('Title', 'Scientific illustration geometry and materials', 45, 26, 1100, 55, 25)
    plate = c.path('Machined plate with aperture', [
        ('M',90,150),('L',335,150),('Q',350,150,350,165),('L',350,410),
        ('Q',350,425,335,425),('L',90,425),('Q',75,425,75,410),('L',75,165),
        ('Q',75,150,90,150),('Z',),('M',135,215),('L',135,355),
        ('L',290,355),('L',290,215),('Z',),
    ], 'ABABAB')
    native3d(plate, depth=20, bevel=(2.5,2.5), rotation=(20,290,0))
    c.text('Caption A', 'Native extrusion + compound path', 65, 500, 375, 45, 15)
    # Rear wall -> contents -> front wall -> closure. No physical refraction.
    vessel = c.cylinder('Rear glass shell',480,185,210,250,58,('C7DBE5',18),('DCECF2',24),('86A2B1',50))
    vessel += c.cylinder('Liquid volume',492,295,186,133,49,MATERIALS['liquid'],('CBE5EC',65),('8BB1C1',50))
    vessel += c.cylinder('Metal rod',578,125,14,246,6,MATERIALS['steel'],'D5D8DA')
    vessel += c.cylinder('Front glass shell',480,185,210,250,58,MATERIALS['glass'],None,('86A2B1',50))
    vessel += c.cylinder('PTFE closure',473,166,224,35,60,MATERIALS['ptfe'],'F3F4F2','BCC3C5')
    c.group('Transparent vessel assembly', vessel)
    c.text('Caption B', 'Layered transparent curves', 475, 500, 320, 45, 15)
    c.group('Steel cylinder', c.cylinder('Steel cylinder',855,181,230,90,72,MATERIALS['steel'],'D9DDE0','8D979E'))
    c.group('Copper cylinder', c.cylinder('Copper cylinder',855,341,230,90,72,MATERIALS['copper'],'E5BA9D','A56D51'))
    c.text('Caption C', 'Reusable material presets', 844, 500, 320, 45, 15)
    return c


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args()
    build_demo().save(args.out, overwrite=args.overwrite)


if __name__ == '__main__':
    main()
