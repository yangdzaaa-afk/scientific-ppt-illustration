# SPDX-License-Identifier: MIT
"""Native comparison of exact Beziers and bounded sampled paths."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_pptx import audit
from path_geometry import flatten_path
from pptx_primitives import Canvas, transform_path


def equal_parameter_lines(commands, *, pieces_per_curve, max_points):
    """Baseline only: fixed-t sampling with no error guarantee."""
    rows = []
    current = None
    point_count = 0
    for row in commands:
        op = row[0]
        if op == 'M':
            current = tuple(row[1:])
            rows.append(('M', *current))
            point_count += 1
        elif op == 'C':
            a, b, end = (tuple(row[index:index+2]) for index in (1, 3, 5))
            for step in range(1, pieces_per_curve + 1):
                if point_count >= max_points:
                    raise ValueError('fixed-sample point budget exceeded')
                t = step / pieces_per_curve
                u = 1-t
                point = tuple(u**3*x + 3*u*u*t*y + 3*u*t*t*z + t**3*w
                              for x, y, z, w in zip(current, a, b, end))
                rows.append(('L', *point))
                point_count += 1
            current = end
        else:
            raise ValueError('benchmark baseline expects open M/C input')
    if point_count > max_points:
        raise ValueError('fixed-sample point budget exceeded')
    return tuple(rows)


def add_page(canvas, title, note):
    if len(canvas.slide.shapes):
        canvas.slide = canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    canvas.text('Title', title, 55, 28, 1090, 46, size=25)
    canvas.text('Method note', note, 57, 82, 1090, 48, size=12)


def build():
    # Backtracking and inflections make the baseline's coarse samples visible.
    local = (('M', 0, 46),
             ('C', 38, -22, 93, 111, 145, 48),
             ('C', 184, 1, 227, 97, 280, 48),
             ('C', 319, 11, 342, 88, 390, 42),
             ('C', 426, 7, 465, 89, 505, 45))
    canvas = Canvas(1200, 675)
    metrics = []
    add_page(canvas, 'Bounded flattening preserves Bezier reversals',
             'Same editable native cubic reference in every panel; warm lines are sampled paths. Tolerance is geometric error in final page logical px.')
    cases = (('Fixed t · 8 / curve', None), ('Adaptive · 0.60 px', .60), ('Adaptive · 0.12 px', .12))
    for column, (label, tolerance) in enumerate(cases):
        left = 45 + column*370
        canvas.rect('Panel '+str(column+1), left, 153, 350, 397, 'F7F9FA', 'D7E0E4')
        canvas.text('Heading '+str(column+1), label, left+18, 169, 314, 32, size=17)
        native = transform_path(local, origin=(left+21, 351), scale=.58)
        if tolerance is None:
            approximation = equal_parameter_lines(native, pieces_per_curve=8, max_points=4096)
            point_count = sum(row[0] in ('M', 'L') for row in approximation)
            subdivisions = point_count-1
            line_segments = subdivisions
            depth = None
            error = 'no bound'
            sampling = 'uniform parameter samples'
        else:
            result = flatten_path(native, tolerance=tolerance, max_points=4096,
                                  max_subdivisions=4096, max_depth=24)
            approximation = result.to_commands()
            point_count = result.point_count
            subdivisions = result.subdivisions
            line_segments = sum(len(subpath.edges) for subpath in result.subpaths)
            depth = result.depth_reached
            error = result.max_error_bound
            sampling = 'certified control-hull bound'
        canvas.path('Exact cubic '+str(column+1), native, None, '7892A0', 3.0)
        canvas.path('Sampled output '+str(column+1), approximation, None, 'D77443', 1.45)
        canvas.text('Metrics '+str(column+1),
                    f'{point_count} vertices  ·  1 path object\n{sampling}\nmax edge bound: {error if isinstance(error,str) else f"{error:.4f} px"}',
                    left+18, 449, 315, 83, size=12)
        metrics.append({'case': label, 'native_reference_commands': len(native),
                        'approximation_vertices': point_count,
                        'approximation_line_segments': line_segments,
                        'binary_subdivisions': subdivisions if tolerance is not None else None,
                        'depth_reached': depth, 'max_error_bound_logical_px': error,
                        'path_shape_objects': 2, 'path_shapes': ['exact cubic reference', 'sampled output'],
                        'sampling': sampling})
    canvas.rect('Exact path swatch', 90, 592, 28, 4, '7892A0')
    canvas.text('Exact path legend', 'Exact native cubic', 127, 578, 220, 32, size=14)
    canvas.rect('Sample path swatch', 405, 592, 28, 4, 'D77443')
    canvas.text('Sample path legend', 'Sampled native M/L', 442, 578, 260, 32, size=14)
    canvas.text('Budget note', 'Objects = PowerPoint path shapes; vertices = approximation points. Fixed-t is a comparison baseline, not a guarantee.',
                70, 630, 1080, 25, size=10)
    return canvas, metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', required=True, type=Path)
    args = parser.parse_args()
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    canvas, metrics = build()
    target = out / 'curve-geometry-benchmark.pptx'
    canvas.save(target)
    report = audit(target, require_native=True)
    if report['errors'] or report['warnings']:
        raise ValueError(f'structural audit failed: {report}')
    slide = report['slides'][0]
    native_curves = slide['counts'].get('a:cubicBezTo', 0)
    if native_curves != 12:
        raise ValueError(f'expected 12 exact native cubic segments, found {native_curves}')
    with ZipFile(target) as package:
        slide_xml = ET.fromstring(package.read('ppt/slides/slide1.xml'))
    drawing = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
    sampled_commands = len(slide_xml.findall('.//a:lnTo', drawing))
    for metric in metrics:
        if metric['path_shape_objects'] != 2:
            raise ValueError('each comparison panel must use precisely two path objects')
    if sum(metric['approximation_line_segments'] for metric in metrics) != sampled_commands:
        raise ValueError('slide DrawingML sampled line count disagrees with algorithm results')
    manifest = {'schema_version': 1, 'generator': 'examples/build_curve_geometry_benchmark.py',
                'generator_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'runtime_sha256': hashlib.sha256((ROOT/'scripts/path_geometry.py').read_bytes()).hexdigest(),
                'pptx_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                'slides': 1, 'metrics': metrics,
                'native_objects': {'total': slide['counts'].get('p:sp', 0), 'exact_cubic_segments': native_curves,
                                   'sampled_line_segments': sampled_commands,
                                   'path_objects': slide['counts'].get('a:custGeom', 0),
                                   'image_objects': report['package_image_usage']['pictures']},
                'structure_audit': {'errors': len(report['errors']), 'warnings': len(report['warnings'])},
                'powerpoint_render': 'not run by this benchmark',
                'scope': 'Developer-authored path algorithm comparison; not a PowerPoint visual verification.'}
    (out/'structure-audit.json').write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n')
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False)+'\n')
    print(f'Native cubic versus sampled-path benchmark -> {target}')
    print(json.dumps({'metrics': metrics, 'native_objects': manifest['native_objects']}, indent=2))


if __name__ == '__main__':
    main()
