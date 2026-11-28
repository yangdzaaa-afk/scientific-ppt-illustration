# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Build two original native-only slides for editable material architectures.

The diagrams use schematic proportions and fixed-view 2D section profiles.
Pass --out-dir with a path that does not already exist; generation refuses to
replace any existing output directory or file.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from audit_pptx import audit
from contour_geometry import radial_paths
from material_architectures import (cap_array_positions, core_shell_section_paths,
                                    hollow_hexagon_path, honeycomb_centers,
                                    regular_hexagon_path)
from pptx import Presentation
from pptx_primitives import Canvas, MATERIALS, native3d, native_scene, transform_path


INK = '263D4A'
MUTED = '526C7A'
LINE = '718894'
PARAMETERS = {
    'illustrative_scale': 'schematic; no measured material dimensions',
    'honeycomb': {'row_lengths': [6, 6, 6, 5], 'outer_radius_px': 16,
                  'wall_thickness_px': 3.4, 'gap_px': 2.2,
                  'extrusion_pt': 38, 'editable_units': 23},
    'caps': {'rows': 4, 'columns': 6, 'diameter_px': 28,
             'spacing_px': [34, 34], 'extrusion_pt': 0,
             'top_bevel_pt': [8, 28], 'editable_units': 24},
    'core_shell': {'outer_radius_px': 92, 'interface_radius_px': 54,
                   'start_deg': 0, 'sweep_deg': 270, 'extrusion_pt': 36,
                   'construction': 'separate editable shell, core and two cut-face accents'},
    'limitations': ['fixed-view 2D contours with native PowerPoint extrusion/bevel',
                    'not a shell boolean, CAD sweep, calibrated scale or physical material model'],
}


def _heading(canvas, title, subtitle):
    canvas.text(title + ' / title', title, 42, 24, 1120, 44, 25, INK)
    canvas.text(title + ' / subtitle', subtitle, 44, 73, 1110, 44, 13, MUTED)


def _new_slide(canvas, title, subtitle):
    canvas.slide = canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    _heading(canvas, title, subtitle)


def _label(canvas, name, text, x, y, w=300, h=28, size=15, color=INK):
    canvas.text(name, text, x, y, w, h, size, color)


def _compound_path(canvas, name, path, fill, stroke=LINE, line_width=.7):
    return canvas.path(name, path, fill, stroke, line_width)


def _honeycomb(canvas, *, origin, scale=1, gap=None, depth=38, prefix='Honeycomb'):
    h = PARAMETERS['honeycomb']
    centers = honeycomb_centers(tuple(h['row_lengths']), radius=h['outer_radius_px'],
                                origin=(0, 0), gap=h['gap_px'] if gap is None else gap)
    cells = []
    for index, (cx, cy) in enumerate(centers, 1):
        commands = hollow_hexagon_path(cx, cy, h['outer_radius_px'], h['wall_thickness_px'])
        shape = _compound_path(canvas, f'{prefix} / cell {index:02d}',
                               transform_path(commands, origin=origin, scale=scale),
                               ('A7C4CC', 94), '587985', .55)
        native3d(shape, depth=depth, bevel_top=(1.5, 2.2), bevel_bottom=(1, 1.4),
                 material='softmetal', scene=False, extrusion_color='718A94')
        cells.append(shape)
    group = canvas.group(prefix + ' / independently editable cells', cells)
    native_scene(group, camera='isometricOffAxis2Right', rotation=(18, 325, 0),
                 light='threePt', direction='tl')
    return group, centers


def _cap_array(canvas, *, center, scale=1, prefix='Rounded caps'):
    settings = PARAMETERS['caps']
    positions = cap_array_positions(rows=settings['rows'], columns=settings['columns'],
                                    center=(0, 0), spacing=settings['spacing_px'])
    caps = []
    diameter = settings['diameter_px']
    for index, (cx, cy) in enumerate(positions, 1):
        x = center[0] + cx * scale - diameter * scale / 2
        y = center[1] + cy * scale - diameter * scale / 2
        shape = canvas.ellipse(f'{prefix} / cap {index:02d}', x, y,
                               diameter * scale, diameter * scale,
                               ('C3D0D4', 100), '7D9198', .55)
        native3d(shape, depth=0, bevel_top=settings['top_bevel_pt'], bevel_bottom=(0, 0),
                 material='softmetal', scene=False)
        caps.append(shape)
    group = canvas.group(prefix + ' / independently editable caps', caps)
    native_scene(group, camera='isometricOffAxis2Right', rotation=(20, 330, 0),
                 light='threePt', direction='tl')
    return group, positions


def _core_shell(canvas, *, center, scale=1, prefix='Core-shell section', depth=36,
                shell_z=0, core_z=0, cut_z=0):
    settings = PARAMETERS['core_shell']
    geometry = core_shell_section_paths(0, 0, settings['outer_radius_px'],
                                        settings['interface_radius_px'],
                                        start_deg=settings['start_deg'],
                                        sweep_deg=settings['sweep_deg'])
    shell = _compound_path(canvas, prefix + ' / shell section',
                           transform_path(geometry['shell'], origin=center, scale=scale),
                           ('91AAB3', 100), '566F79', .8)
    native3d(shell, depth=depth, bevel_top=(1.3, 2), bevel_bottom=(1, 1.3),
             material='metal', extrusion_color='708792', scene=False, z=shell_z)
    core = _compound_path(canvas, prefix + ' / core section',
                          transform_path(geometry['core'], origin=center, scale=scale),
                          ('D8B47C', 100), '876C45', .65)
    native3d(core, depth=depth, bevel_top=(1, 1.5), bevel_bottom=(.8, 1),
             material='warmMatte', extrusion_color='A88452', scene=False, z=core_z)
    accents = []
    for name in ('cut_start', 'cut_end'):
        face = _compound_path(canvas, prefix + ' / ' + name.replace('_', ' '),
                              transform_path(geometry[name], origin=center, scale=scale),
                              ('E5C99D', 100), '957B55', .45)
        native3d(face, depth=depth, bevel_top=(.6, 1), bevel_bottom=(0, 0),
                 material='matte', extrusion_color='BEA374', scene=False, z=cut_z)
        accents.append(face)
    group = canvas.group(prefix + ' / separate section regions', [shell, core, *accents])
    native_scene(group, camera='isometricOffAxis2Right', rotation=(18, 325, 0),
                 light='threePt', direction='tl')
    return group, geometry


def _slide_combined(canvas):
    _heading(canvas, 'Native material architectures',
             'Original schematic constructions: each profile is a PowerPoint shape with separately inspectable 3D formatting.')
    _label(canvas, 'Honeycomb heading', 'Hollow hexagonal support', 57, 145, 300, size=17)
    honeycomb, cells = _honeycomb(canvas, origin=(103, 232), scale=.92)
    _label(canvas, 'Honeycomb caption', f'{len(cells)} hollow cell profiles · independently editable',
           54, 408, 340, 32, 12, MUTED)
    _label(canvas, 'Caps heading', 'Rounded cap array', 440, 145, 300, size=17)
    caps, positions = _cap_array(canvas, center=(590, 279), scale=1)
    _label(canvas, 'Caps caption', f'{len(positions)} native ellipses · zero depth · round top bevel',
           418, 408, 370, 34, 12, MUTED)
    _label(canvas, 'Core shell heading', 'Core / shell section', 865, 145, 300, size=17)
    section, _ = _core_shell(canvas, center=(1015, 300), scale=1)
    _label(canvas, 'Core shell caption', 'Three-quarter 2D cutaway · separate regions',
           844, 408, 330, 34, 12, MUTED)
    _label(canvas, 'Scale boundary', 'Proportions are illustrative; cutaway regions are fixed-view contours, not boolean operations.',
           55, 512, 1100, 38, 13, MUTED)
    return {'honeycomb_cells': len(cells), 'cap_count': len(positions),
            'core_shell_regions': 4}


def _slide_edit_granularity(canvas):
    _new_slide(canvas, 'Editable granularity and section construction',
                'The same visual idea can be represented as independent parts or as one compound contour, depending on what the reader must edit.')
    _label(canvas, 'Honeycomb assembly heading', 'A · 23 individually editable cells', 55, 139, 450, size=17)
    _honeycomb(canvas, origin=(105, 218), scale=.68, prefix='Honeycomb detail', depth=24)
    _label(canvas, 'Cell detail label', 'Each cell: one compound path with a reversed inner contour',
           55, 338, 460, 42, 12, MUTED)
    _label(canvas, 'Single contour heading', 'B · one cell / one contour object', 55, 402, 450, size=17)
    cell = _compound_path(canvas, 'Single hollow hexagon / compound contour',
                          transform_path(hollow_hexagon_path(0, 0, 45, 9), origin=(150, 525)),
                          ('A7C4CC', 94), '587985', .8)
    native3d(cell, depth=22, bevel_top=(2, 3), bevel_bottom=(1, 2),
             material='softmetal', extrusion_color='718A94')
    _label(canvas, 'Single contour caption', 'One shape; one editable outer and inner profile',
           225, 492, 295, 50, 12, MUTED)

    _label(canvas, 'Caps section heading', 'C · 24 independent caps', 580, 139, 480, size=17)
    _cap_array(canvas, center=(740, 228), scale=.68, prefix='Cap edit set')
    cap = canvas.ellipse('Highlighted cap / native ellipse', 1013, 189, 44, 44,
                         ('C3D0D4', 100), '7D9198', .7)
    native3d(cap, depth=0, bevel_top=(8, 28), bevel_bottom=(0, 0), material='softmetal')
    _label(canvas, 'Single cap caption', 'Native ellipse; its bevel is independently editable.',
           855, 278, 300, 44, 11, MUTED)

    _label(canvas, 'Section edit heading', 'D · core / shell section regions', 580, 356, 480, size=17)
    settings = PARAMETERS['core_shell']
    geo = core_shell_section_paths(0, 0, settings['outer_radius_px'],
                                   settings['interface_radius_px'], start_deg=0, sweep_deg=270)
    shell = _compound_path(canvas, 'Exploded section / shell',
                           transform_path(geo['shell'], origin=(670, 474), scale=.54),
                           ('91AAB3', 100), '566F79', .7)
    native3d(shell, depth=24, bevel_top=(1, 1.5), bevel_bottom=(.7, 1),
             material='metal', scene=False)
    core = _compound_path(canvas, 'Exploded section / core',
                          transform_path(geo['core'], origin=(822, 474), scale=.54),
                          ('D8B47C', 100), '876C45', .7)
    native3d(core, depth=24, bevel_top=(1, 1.5), bevel_bottom=(.7, 1),
             material='warmMatte', scene=False)
    faces = []
    for index, name in enumerate(('cut_start', 'cut_end')):
        face = _compound_path(canvas, 'Exploded section / cut face ' + str(index + 1),
                              transform_path(geo[name], origin=(1013 + 43 * index, 474), scale=.54),
                              ('E5C99D', 100), '957B55', .7)
        native3d(face, depth=24, bevel_top=(.5, .7), bevel_bottom=(0, 0),
                 material='matte', scene=False)
        faces.append(face)
    parts = canvas.group('Exploded core-shell regions', [shell, core, *faces])
    native_scene(parts, camera='isometricOffAxis2Right', rotation=(18, 325, 0),
                 light='threePt', direction='tl')
    _label(canvas, 'Section limitation note',
           'Shell, core and cut-face accents are separate 2D profiles. Fixed-view schematic.',
           580, 571, 580, 43, 11, MUTED)
    return {'illustrated_edit_units': {'honeycomb': 23, 'cap_array': 24,
                                       'core_shell_section_regions': 4}}


def build():
    canvas = Canvas()
    manifest = {'pages': [_slide_combined(canvas), _slide_edit_granularity(canvas)],
                'parameters': PARAMETERS, 'native_only': True,
                'image_or_reference_artwork_loaded': False,
                'powerpoint_visual_verification': 'pending separate native render and inspection'}
    return canvas, manifest


def _write_json(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


def generate(out_dir):
    destination = Path(out_dir).expanduser().absolute()
    destination.mkdir(parents=True, exist_ok=False)
    pptx_path = destination / 'material-architectures.pptx'
    canvas, record = build()
    canvas.save(pptx_path)
    reopened = Presentation(pptx_path)
    if len(reopened.slides) != 2:
        raise AssertionError('expected two slides')
    structure = audit(pptx_path, require_native=True)
    if structure['errors']:
        raise AssertionError(structure['errors'])
    _write_json(destination / 'material-architectures-parameters.json', PARAMETERS)
    _write_json(destination / 'material-architectures-audit.json', structure)
    record.update({
        'generator': str(Path(__file__).resolve()),
        'generator_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'pptx': str(pptx_path), 'pptx_sha256': hashlib.sha256(pptx_path.read_bytes()).hexdigest(),
        'page_count': len(reopened.slides), 'audit_errors': structure['errors'],
        'audit_warnings': structure['warnings'], 'saved_reopened': True,
    })
    _write_json(destination / 'material-architectures-manifest.json', record)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', required=True, type=Path,
                        help='a new output directory; existing paths are refused')
    args = parser.parse_args(argv)
    manifest = generate(args.out_dir)
    print(json.dumps({'pptx': manifest['pptx'], 'pages': manifest['page_count'],
                      'audit_errors': len(manifest['audit_errors']),
                      'audit_warnings': len(manifest['audit_warnings'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
