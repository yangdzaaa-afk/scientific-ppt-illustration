# SPDX-License-Identifier: MIT
"""Compose source-derived planar material views with an explicit process graph.

This is an original authored learning example. Source units, openings and flow
relations are schematic inputs; no reaction, porosity or material balance is
inferred. The detail is a planar similarity view, not a 3D camera extraction.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'examples'))

from lxml import etree
from shapely.affinity import affine_transform
from shapely.geometry import Polygon, box
from audit_pptx import audit
from font_metrics import resolve_font
from path_regions import prepare_native
from planar_geometry import PolygonRegion
from pptx_primitives import Canvas
from source_region_views import SourceRegion, SourceFeature, Selection, View, prepare_region_views, emit_region_views
from scientific_process_graph import GraphNode, GraphPort, GraphEdge, GraphLabel, GraphCondition, prepare_process_graph, emit_process_graph
from surface_texture_cases import NS, decode_path

PAGE = (1280, 800)
SOURCE_ID = 'concept:patterned-membrane'
SELECTION_ID = 'region-P'
MATRICES = {'overview': (1.7, 0, 0, 1.7, 70, 200),
            'detail': (3., 0, 0, 3., 440, 170)}
OUTER = ((0, 0), (180, 0), (180, 75), (160, 75), (160, 95), (0, 95))
SELECTOR = ((50, 10), (120, 10), (120, 80), (50, 80))
POINT_P = (90, 20)


def write(path, value):
    with Path(path).open('x', encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write('\n')


def source_inputs(width):
    left, right = 85-width/2, 85+width/2
    hole = ((left, 26), (left, 65), (right, 65), (right, 26))
    shape = Polygon(OUTER, (hole,))
    region = PolygonRegion.from_geometry(shape)
    source = SourceRegion(source_id=SOURCE_ID, geometry=region, coordinate_kind='planar',
        units='schematic-model', features=(SourceFeature('P', POINT_P),
                                          SourceFeature('feed-port', (145, 94))),
        provenance=('author-declared planar material geometry',))
    selection = Selection(selection_id=SELECTION_ID, source_id=SOURCE_ID,
        geometry=PolygonRegion.from_geometry(Polygon(SELECTOR)),
        coordinate_kind='planar', units='schematic-model')
    views = (View(view_id='overview', source_id=SOURCE_ID, selection_id=SELECTION_ID,
                  view_kind='overview', transform=MATRICES['overview'],
                  display_scale_note='1.7 logical px per schematic source unit'),
             View(view_id='detail', source_id=SOURCE_ID, selection_id=SELECTION_ID,
                  view_kind='geometric-planar', transform=MATRICES['detail'],
                  display_scale_note='3.0 logical px per schematic source unit; 1.7647 times overview display scale'))
    return source, selection, views, shape


def label(identity, text, point, size=13, node=None):
    return GraphLabel(identity, 'text:'+identity, text, point, node_id=node,
                      fixed_top_left=point, min_gap=0, size=size)


def compose(width, background):
    source, selection, views, source_shape = source_inputs(width)
    prepared_views = prepare_region_views(source, selection, views)
    canvas = Canvas(*PAGE)
    canvas.rect('Background', 0, 0, *PAGE, background)
    material = emit_region_views(canvas, 'Material views', prepared_views)
    overview, detail = prepared_views.view('overview'), prepared_views.view('detail')
    overview_anchor = next(a for a in overview.anchors if a.feature_id == 'P')
    detail_anchor = next(a for a in detail.anchors if a.feature_id == 'P')
    assert overview_anchor.in_view and overview_anchor.in_selection
    assert detail_anchor.in_view and detail_anchor.in_selection
    p_overview, p_detail = overview_anchor.page_point, detail_anchor.page_point
    feed_anchor = next(a for a in overview.anchors if a.feature_id == 'feed-port')
    assert feed_anchor.in_view
    feed_point = feed_anchor.page_point
    overview_bounds = overview.ink_contour.to_geometry().bounds
    detail_bounds = detail.ink_contour.to_geometry().bounds

    body_specs = (('stage', (440, 520, 600, 580), 'A4BBC5'),
                  ('collected', (850, 500, 1000, 575), 'B9D1BD'))
    bodies = {}
    for name, bounds, color in body_specs:
        region = PolygonRegion.from_geometry(box(*bounds))
        native = prepare_native(region, min_feature=.01, max_path_commands=100)
        bodies[name] = region
        canvas.path('Process body / '+name, native.commands, color, None)
    nodes = (
        GraphNode('overview', SOURCE_ID, overview.ink_contour,
                  (('P', p_overview), ('out', feed_point))),
        GraphNode('detail', SOURCE_ID, detail.ink_contour, (('P', p_detail),)),
        GraphNode('stage', 'concept:processing-stage', bodies['stage'],
                  (('in', (440, 550)), ('product', (600, 550)),
                   ('return', (470, 580)))),
        GraphNode('collected', 'concept:collected-material', bodies['collected'],
                  (('in', (850, 537)), ('out', (925, 575)))),
    )
    ports = (
        GraphPort('source-P', 'overview', 'P', (overview_bounds[2]+24, p_overview[1]), 8),
        GraphPort('detail-P', 'detail', 'P', (detail_bounds[0]-40, p_detail[1]), 8),
        GraphPort('feed-out', 'overview', 'out', (feed_point[0], feed_point[1]+60), 8),
        GraphPort('stage-in', 'stage', 'in', (400, 550), 8),
        GraphPort('stage-product', 'stage', 'product', (640, 550), 8),
        GraphPort('product-in', 'collected', 'in', (810, 537), 8),
        GraphPort('product-return', 'collected', 'out', (925, 620), 8),
        GraphPort('stage-return', 'stage', 'return', (470, 620), 8),
    )
    edges = (
        GraphEdge('detail-link', 'relation:selection-P', 'source-P', 'detail-P', 'association'),
        GraphEdge('feed', 'flow:feed', 'feed-out', 'stage-in', 'transport'),
        GraphEdge('collection', 'flow:collection', 'stage-product', 'product-in', 'product_branch'),
        GraphEdge('return', 'flow:return', 'product-return', 'stage-return', 'recycle'),
    )
    labels = (
        label('title', 'Source-linked membrane views and material workflow', (44, 25), 25),
        label('subtitle', 'Authored geometry and process relations; no quantitative flow or inferred chemistry', (44, 78), 13),
        label('variant', f'Declared source opening width: {width:g} schematic units', (44, 115), 12),
        label('overview-caption', 'Membrane overview', (70, 165), 16, 'overview'),
        label('detail-caption', 'Region P / planar detail at 1.76x display scale', (590, 165), 14, 'detail'),
        label('source-caption', 'Shared source region', (70, 392), 12),
        label('stage-caption', 'Author-defined processing', (440, 485), 14, 'stage'),
        label('product-caption', 'Collected material', (850, 463), 14, 'collected'),
        label('scope', 'The opening belongs to the supplied planar material region. No 3D pore network is inferred.', (44, 765), 10),
    )
    conditions = (
        GraphCondition('detail-condition', 'condition:detail', 'edge', 'detail-link',
                       'Same selected source', (425, 190), fixed_top_left=(425, 190), min_gap=0, size=11, max_distance_px=100),
        GraphCondition('feed-condition', 'condition:feed', 'edge', 'feed',
                       'Preparation', (333, 450), fixed_top_left=(333, 450), min_gap=0, size=11, max_distance_px=100),
        GraphCondition('collection-condition', 'condition:collection', 'edge', 'collection',
                       'Collection', (685, 511), fixed_top_left=(685, 511), min_gap=0, size=11, max_distance_px=100),
        GraphCondition('return-condition', 'condition:return', 'edge', 'return',
                       'Declared recycle', (650, 655), fixed_top_left=(650, 655), min_gap=0, size=11, max_distance_px=100),
    )
    graph = prepare_process_graph(nodes, ports, edges, labels, conditions,
        canvas=PAGE, font_faces={'sans': resolve_font('Arial')}, draw_nodes=False)
    if not graph.ready:
        raise ValueError(json.dumps(graph.report, ensure_ascii=False, indent=2))
    process = emit_process_graph(canvas, 'Material process', graph)
    canvas.group('Integrated material workflow', [s for s in canvas.slide.shapes if s.name != 'Background'])
    return canvas, prepared_views, graph, source_shape


def filled(commands):
    """Independent even-depth reconstruction for valid disjoint/nested M/L/Z rings."""
    rings, current = [], []
    for command in commands:
        if command[0] == 'M':
            if current:
                rings.append(current)
            current = [command[1:]]
        elif command[0] == 'L':
            current.append(command[1:])
        elif command[0] == 'Z':
            if current:
                rings.append(current)
                current = []
        else:
            raise ValueError('Expected a native polygonal region, not a curve')
    if current:
        rings.append(current)
    result = Polygon()
    for ring in rings:
        result = result.symmetric_difference(Polygon(ring))
    return result


def inspect_material_views(path, shape):
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        assert not any(p.startswith('ppt/media/') for p in archive.namelist())
        root = etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    by_name = {node.find('p:nvSpPr/p:cNvPr', NS).get('name'): node
               for node in root.findall('.//p:sp', NS)}
    results = {}
    selected = shape.intersection(Polygon(SELECTOR))
    for name, matrix in MATRICES.items():
        a, b, c, d, e, f = matrix
        expected = affine_transform(shape if name == 'overview' else selected, (a, c, b, d, e, f))
        native_name = 'Material views / '+name+' / body'
        actual = filled(decode_path(by_name[native_name]))
        delta = expected.symmetric_difference(actual).area
        distance = expected.boundary.hausdorff_distance(actual.boundary)
        assert delta < 1.0 and distance < .01, (name, delta, distance)
        assert len(actual.interiors) == 1
        results[name] = {'area_symmetric_difference_px2': delta,
                         'boundary_distance_px': distance, 'actual_area_px2': actual.area,
                         'holes': len(actual.interiors)}
    return results


def build(out):
    out = Path(out).expanduser().absolute()
    out.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    rows = []
    for variant, width, background in (('A', 26., 'FFFFFF'), ('B', 38., 'F0F5F6')):
        canvas, views, graph, shape = compose(width, background)
        target = out / ('source-process-'+variant+'.pptx')
        canvas.save(target)
        native = audit(target, require_native=True)
        assert not native['errors'] and not native['warnings'], native
        oracle = inspect_material_views(target, shape)
        record = {'variant': variant, 'authored_opening_width': width, 'background': background,
                  'source_views': views.record(), 'process_graph': graph.record(),
                  'material_saved_oracle': oracle,
                  'scientific_scope': 'Explicit planar material geometry, selected region and authored process graph; not chemistry, transport or mass-balance simulation.'}
        write(out / ('source-process-'+variant+'-parameters.json'), record)
        write(out / ('source-process-'+variant+'-audit.json'), native)
        rows.append({'variant': variant, 'pptx': target.name, 'pptx_sha256': sha256(target.read_bytes()).hexdigest(),
                     'region_source_sha256': views.source_sha256, 'views_plan_sha256': views.sha256,
                     'graph_plan_sha256': graph.sha256,
                     'oracle': oracle, 'native_edit_root': 'Integrated material workflow'})
        print(json.dumps({'ready': str(target), 'variant': variant}), flush=True)
    assert rows[1]['oracle']['overview']['actual_area_px2'] < rows[0]['oracle']['overview']['actual_area_px2']
    assert rows[1]['oracle']['detail']['actual_area_px2'] < rows[0]['oracle']['detail']['actual_area_px2']
    write(out / 'integration-manifest.json', {
        'schema': 1, 'kind': 'original-source-region-and-process-composition', 'not_held_out': True,
        'generator_sha256': sha256(Path(__file__).read_bytes()).hexdigest(), 'page': PAGE,
        'packages': {n: importlib.metadata.version(n) for n in ('python-pptx', 'lxml', 'shapely', 'Pillow')},
        'allowed_variant_changes': ['authored source opening width', 'background'],
        'variants': rows, 'seconds': perf_counter()-started,
        'PowerPoint': 'not run by generator; main-session render/edit/save/reopen required',
        'files': {p.name: sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file()}})
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    arguments = parser.parse_args()
    build(arguments.out_dir)
