# SPDX-License-Identifier: MIT
"""Authored illustrative relations; no chemical pathway/flux is inferred."""
from dataclasses import replace

from curve_arrows import CubicSegment
from native_color_field import ColorRamp
from variable_arrows import VariableArrowSpec, WidthProfile


def build_cases():
    result = []
    for kind in ('interface', 'device', 'network'):
        for variant in (0, 1):
            if kind == 'interface':
                height = 22+variant*16
                shaft = (CubicSegment((32., 170.), (135., float(height)),
                                      (300., float(height)), (403., 170.)),)
                width = (3., 6., 18.+variant*4, 11.)
                directions = ((103., height-170.), (103., 170.-height))
                labels = ('Reactant pool', 'Product pool', 'Protected catalyst interface')
                body = ((185., 132.), (255., 132.), (255., 205.), (185., 205.))
            elif kind == 'device':
                delta = variant*16
                shaft = (CubicSegment((32., 175.), (100., 175.), (150., 125.+delta), (218., 125.+delta)),
                         CubicSegment((218., 125.+delta), (286., 125.+delta), (335., 68.), (403., 68.)))
                width = (4., 17.+variant*2, 9., 5.)
                directions = ((1., 0.), (1., 0.))
                labels = ('Inlet reservoir', 'Outlet reservoir', 'Membrane transport window')
                body = ((155., 170.), (290., 170.), (290., 215.), (155., 215.))
            else:
                shaft = (CubicSegment((32., 165.), (154., 165.), (278., 65.+variant*18), (400., 65.+variant*18)),)
                width = (12., 22., 4.+variant, 3.)
                directions = ((1., 0.), (1., 0.))
                labels = ('Excitation input', 'Readout channel', 'Protected functional region')
                body = ((200., 165.), (275., 165.), (275., 215.), (200., 215.))
            ramp = ColorRamp(((0., '28627B'), (.35, '2C9B9B'), (.7, '6ABBB2'), (1., 'D89847')))
            spec = VariableArrowSpec(kind+'-'+str(variant+1), kind+':source', kind+':target', shaft,
                *directions, width=WidthProfile(width), head_length=23., head_width=29.,
                ramp=ramp, tolerance=.22, arc_tolerance=.01)
            result.append({'id': spec.route_id, 'kind': kind, 'variant': variant,
                'spec': spec, 'labels': labels, 'body': body,
                'title': {'interface':'Conversion over a protected interface',
                          'device':'Continuous-width device transport',
                          'network':'Tapered signal transfer'}[kind]})
    return tuple(result)


def transform_spec(spec, scale, translation):
    def point(p): return tuple(a*scale+b for a, b in zip(p, translation))
    shaft = tuple(CubicSegment(*(point(p) for p in (c.p0, c.p1, c.p2, c.p3))) for c in spec.shaft)
    return replace(spec, shaft=shaft, width=WidthProfile(tuple(v*scale for v in spec.width.controls)),
        head_length=spec.head_length*scale, head_width=spec.head_width*scale,
        tip=None if spec.tip is None else point(spec.tip), clearance=spec.clearance*scale,
        tolerance=spec.tolerance*scale, arc_tolerance=spec.arc_tolerance*scale,
        paint_axis=None if spec.paint_axis is None else tuple(point(p) for p in spec.paint_axis))


def mechanism_scene():
    """One shared-source complete schematic with text, a true hole and two arrows."""
    def label(identity, source, text, xy):
        return {'id': identity, 'source_id': source, 'text': text, 'anchor': xy,
            'fixed_top_left': xy, 'font': {'family': 'sans'}, 'size': 10}
    def route(identity, source, target, start, end, controls):
        return {'id': identity, 'source_id': source, 'target_id': target,
            'source_ports': [{'point': start}], 'target_ports': [{'point': end}],
            'source_direction': [1, 0], 'target_direction': [1, 0], 'width_controls': controls,
            'head_length': 16, 'head_width': 14, 'clearance': 4, 'smoothing': 12,
            'lead_length': 22, 'curve_tolerance': .1, 'band_tolerance': .3,
            'fit_spans': 3, 'handle_fraction': .4,
            'strategies': [{'routing_margin': v} for v in (10, 25)],
            'max_nodes': 480, 'max_visibility_edges': 200000, 'max_search_states': 25000}
    geometry = {'canvas': [620, 340],
        'obstacles': [{'id': 'interface', 'source_id': 'material:interface',
            'outer': [[230, 115], [390, 115], [390, 225], [230, 225]],
            'holes': [[[275, 145], [345, 145], [345, 195], [275, 195]]]}],
        'labels': [label('feed', 'pool:feed', 'Reactant feed', [10, 12]),
            label('product', 'pool:product', 'Converted pool', [495, 12]),
            label('secondary', 'pool:secondary', 'Secondary output', [475, 290]),
            label('interface-text', 'material:interface', 'Catalyst interface', [245, 245]),
            label('parameters', 'parameters:author', 'T = 298 K; p = 1 bar (authored)', [155, 310])],
        'routes': [route('conversion', 'pool:feed', 'pool:product', [30, 145], [590, 110], [2, 4, 7, 5]),
                   route('transfer', 'pool:feed', 'pool:secondary', [30, 205], [590, 260], [6, 8, 3, 2])],
        'curve_budgets': {'max_curve_samples': 8192}}
    return {'schema_version': 1, 'page': {'width': 1100, 'height': 720}, 'parameters': {},
        'style': {'fill': 'BCD0D5', 'stroke': '5C7A89', 'line_width': .8, 'text_color': '244655'},
        'objects': [{'id': 'title', 'type': 'text', 'geometry': {'x': 45, 'y': 25, 'width': 1000,
            'height': 45, 'text': 'Coupled conversion and transfer around a true aperture'}, 'style': {'font_size': 23}},
            {'id': 'mechanism', 'type': 'variable_arrow_scene',
             'transform': {'translate': [55, 100], 'scale': 1.55}, 'geometry': geometry}],
        'metadata': {'scope': 'authored schematic directions and relative widths; not kinetic data'}}
