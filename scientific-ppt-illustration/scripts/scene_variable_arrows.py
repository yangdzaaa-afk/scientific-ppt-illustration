# SPDX-License-Identifier: MIT
"""Explicit Scene IR: shared labels/regions -> bounded whole variable bands.

Uses the existing trusted label preparation hook, visibility router, C1 fitter
and naturalness evaluator. Each declared strategy is independently admitted,
then checked against the *whole* variable footprint. Earlier bands/heads are
real region obstacles for later arrows. No default registry or old kernel edit.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from math import fsum, hypot

from native_color_field import ColorRamp
from planar_geometry import PolygonRegion
from route_paths import NamedObstacle
from scene_label import make_label_scene_preparer, _emit as emit_labels
from scene_curve_arrows import (_parse, _json, _region_commands, _validate_label_leader_ink)
from curve_route_planner import compose_routes
from variable_arrows import (VariableArrowSpec, VariableArrowBudget, WidthProfile,
    prepare_variable_arrow, emit_variable_arrow, same, SlideAppendTransaction, cubic_route)

_LIMITS = {'max_attempts': 32, 'max_band_work': 1600000,
           'max_band_samples': 16384, 'max_band_commands': 35200}


@dataclass(frozen=True)
class VariableSceneEdge:
    edge_id: str
    source_id: str
    target_id: str
    selected_strategy: int | None
    attempts: tuple
    band: object
    reference_curve: object
    score: float | None


@dataclass(frozen=True)
class PreparedVariableScene:
    source_json: str
    parameters_json: str
    style_json: str
    translation: tuple
    scale: float
    compiler_caps: tuple
    labels: object
    obstacles: tuple
    obstacle_sources: tuple
    edges: tuple
    reservations: tuple
    bounds: tuple
    shape_count: int
    path_commands: int


def _positive_number(context, value, label, low, high):
    from scene_label import _number
    result = _number(context, value, label)
    if not low <= result <= high: raise ValueError(label+' outside variable arrow domain')
    return result


def register_variable_arrow_scene(registry, prepared_geometry, *, font_faces):
    """Opt in to ``variable_arrow_scene``. Scientific direction stays explicit.

    Base schema is curve_arrow_scene; each route also requires width_controls
    (four positive Bernstein widths), optional color_knots (u/RGB) and optional
    band_tolerance/arc_tolerance. Existing source/target obstacle exemptions are
    deliberately refused: this version protects the complete band/head equally.
    """
    label_prepare = make_label_scene_preparer(prepared_geometry, font_faces=font_faces)

    def prepare(geometry, context):
        source_json = _json(geometry); geometry = json.loads(source_json)
        raw_budgets = geometry.pop('variable_budgets', {})
        if type(raw_budgets) is not dict or set(raw_budgets)-set(_LIMITS):
            raise ValueError('unknown variable budget')
        variable_budgets = {}
        for key, cap in _LIMITS.items():
            value = raw_budgets.get(key, cap)
            if type(value) is not int or not 1 <= value <= cap: raise ValueError('invalid lowerable '+key)
            variable_budgets[key] = value
        extras = []; stripped = []
        for row in geometry.get('routes', []):
            if type(row) is not dict: raise ValueError('route object required')
            row = dict(row)
            controls = row.pop('width_controls', None)
            if type(controls) is not list or len(controls) != 4:
                raise ValueError('four explicit route width_controls required')
            controls = tuple(_positive_number(context, v, 'width control', .3, 80) for v in controls)
            if max(controls)*context.scale > 80: raise ValueError('scaled width exceeds domain')
            knots = row.pop('color_knots', [[0, '287C8E'], [.5, '4EABAB'], [1, 'E1AC58']])
            if type(knots) is not list or not 2 <= len(knots) <= 17: raise ValueError('2..17 color knots required')
            ramp = []
            for knot in knots:
                if type(knot) is not list or len(knot) != 2: raise ValueError('color knot requires u/RGB')
                ramp.append((_positive_number(context, knot[0], 'color knot', -10, 10), knot[1]))
            ramp = ColorRamp(tuple(ramp))
            tolerance = _positive_number(context, row.pop('band_tolerance', .18), 'band tolerance', .01, 1.)
            arc = _positive_number(context, row.pop('arc_tolerance', .005), 'arc tolerance', .00001, .1)
            spans = row.pop('fit_spans', 3)
            if type(spans) is not int or not 1 <= spans <= 8: raise ValueError('fit_spans outside [1,8]')
            handle = _positive_number(context, row.pop('handle_fraction', .4), 'handle fraction', .15, .45)
            if tolerance*context.scale > 1 or arc*context.scale > .1: raise ValueError('scaled tolerance exceeds domain')
            if 'width' in row: raise ValueError('variable route width comes exclusively from width_controls')
            row['width'] = max(controls)
            for port in row.get('target_ports', []):
                if {'arrow_tip', 'obstacle_id'} & set(port): raise ValueError('variable arrows do not exempt terminal ink')
            extras.append((controls, ramp, tolerance, arc, spans, handle)); stripped.append(row)
        geometry['routes'] = stripped
        base, options, curve_budgets, leader_budgets = _parse(geometry, context)
        if len(options) > 16: raise ValueError('variable scene limited to 16 arrows')
        leader_reservations = {}
        def reserve_leaders(candidates):
            calls = sum(n for _, n in candidates)
            values = {'max_leader_route_calls': calls, 'max_leader_route_nodes': 180*calls,
                      'max_leader_visibility_edges': 12000*calls, 'max_leader_search_states': 50000*calls}
            if any(values[k] > leader_budgets[k] for k in values):
                raise ValueError('leader reservation budget exhausted before layout')
            leader_reservations.update(values)
        def finish(label_geometry, shared, context):
            _validate_label_leader_ink(label_geometry.payload)
            reservations = {k: 0 for k in ('attempts', 'band_work', 'band_samples', 'band_commands')}
            aggregate = {}; edges = []; earlier = []; earlier_exact = []; drawn = (); obstacle_sources = ()
            # Each old candidate is isolated but its fixed-cap reservations are
            # accumulated here. A failed candidate never resets either budget.
            cap_names = {'route_nodes': 'max_route_nodes', 'visibility_edges': 'max_visibility_edges',
                'search_states': 'max_search_states', 'curve_evaluations': 'max_curve_evaluations',
                'curve_samples': 'max_curve_samples', 'curve_segments': 'max_curve_segments',
                'curve_commands': 'max_curve_commands', 'quality_evaluations': 'max_quality_evaluations'}
            base_caps = dict(shared.budgets) | curve_budgets
            for row, option, extra in zip(shared.routes, options, extras):
                controls, ramp, tolerance, arc, spans, handle = extra
                attempts = []; feasible = []; incomplete = False
                for index, strategy in enumerate(option.strategies[:option.max_attempts]):
                    band_budget = VariableArrowBudget()
                    reserve = {'attempts': 1, 'band_work': band_budget.max_work,
                        'band_samples': band_budget.max_samples, 'band_commands': band_budget.max_commands}
                    # Mirror the unchanged route kernel's disjoint per-call caps.
                    old_reserve = {'route_nodes': row[9], 'visibility_edges': row[10], 'search_states': row[11],
                        'curve_evaluations': option.evaluations, 'curve_samples': option.samples,
                        'curve_segments': option.segments, 'curve_commands': option.commands,
                        'quality_evaluations': option.quality_evaluations}
                    if (any(reservations[k]+v > variable_budgets['max_'+k] for k, v in reserve.items()) or
                            any(aggregate.get(k, 0)+v > base_caps[cap_names[k]] for k, v in old_reserve.items()) or
                            reservations['attempts']+1 > curve_budgets['max_attempts']):
                        attempts.append((index, 'budget_refused', 'aggregate candidate reservation exhausted', None))
                        incomplete = True; break
                    for k, v in reserve.items(): reservations[k] += v
                    for k, v in old_reserve.items(): aggregate[k] = aggregate.get(k, 0)+v
                    candidate_shared = replace(shared, routes=(row,), obstacles=shared.obstacles+tuple(earlier))
                    candidate_option = replace(option, strategies=(strategy,), max_attempts=1)
                    try:
                        routing = compose_routes(candidate_shared, (candidate_option,), context, curve_budgets,
                            draw_obstacles=geometry.get('draw_obstacles', True), selection_policy='naturalness')
                        if not drawn:
                            drawn = tuple(o for o in routing.obstacles if o.source_id.startswith('obstacle:'))
                            obstacle_sources = routing.obstacle_sources
                        edge = routing.edges[0]
                        route = next((a.route for a in edge.attempts if a.route is not None and a.route.status == 'placed'), None)
                        if route is None:
                            reason = '; '.join(a.reason or a.status for a in edge.attempts)
                            if 'budget' in reason:
                                attempts.append((index, 'budget_refused', reason, None)); incomplete = True; break
                            attempts.append((index, 'route_refused', reason, None)); continue
                        # Visibility is only an initial route proposal. The new
                        # whole-span spline is independently checked below even
                        # if the legacy short-corner fitter refused its own ink.
                        source_direction = option.source_direction
                        target_norm = hypot(*option.target_direction)
                        target_direction = tuple(v/target_norm for v in option.target_direction)
                        tip = route.points[-1]
                        head_base = tuple(v-option.head_length*context.scale*d for v, d in zip(tip, target_direction))
                        points = (*route.points[:-1], head_base)
                        points = tuple(p for i, p in enumerate(points) if not i or hypot(p[0]-points[i-1][0], p[1]-points[i-1][1]) > 1e-8)
                        shaft = cubic_route(points, source_direction, target_direction, spans=spans, handle_fraction=handle)
                        # Every text/forbidden/body contour and leader is now
                        # rechecked with the serialized *area* and head included.
                        protected = list(routing.protected_obstacles)
                        protected.extend(earlier_exact)
                        from shapely.geometry import LineString
                        for leader in shared.leaders:
                            region = LineString(leader.points).buffer(leader.width/2+.002, quad_segs=8)
                            protected.append(NamedObstacle('leader:'+leader.local_id, PolygonRegion.from_geometry(region)))
                        visual_pad = context.style['line_width']/2 if geometry.get('draw_obstacles', True) and context.style['stroke'] else 0.
                        spec = VariableArrowSpec(option.edge_id, row[1], row[2], shaft,
                            option.source_direction, option.target_direction,
                            WidthProfile(tuple(v*context.scale for v in controls)),
                            option.head_length*context.scale, option.head_width*context.scale, tip,
                            row[5]*context.scale+visual_pad, tuple(protected), ramp,
                            tolerance=tolerance*context.scale, arc_tolerance=arc*context.scale,
                            endpoint_angle_degrees=option.angle_tolerance, budget=band_budget)
                        band = prepare_variable_arrow(spec)
                        from shapely.geometry import Polygon
                        actual = PolygonRegion.from_polygons(band.native_polygons).to_geometry()
                        proximity = fsum(max(0., 1-actual.distance(o.region.to_geometry())/(20*context.scale))**2
                            for o in routing.protected_obstacles if o.source_id.startswith(('label:', 'forbidden:', 'edge:')))
                        evidence = dict(band.evidence)
                        length_interval = evidence['shaft_length_interval']
                        chord = hypot(tip[0]-shaft[0].p0[0], tip[1]-shaft[0].p0[1])
                        score = fsum(length_interval)/(2*context.scale*100)+2*evidence['total_turn_measured_radians']+4*max(0., fsum(length_interval)/(2*chord)-1)+3*proximity
                        attempts.append((index, 'feasible', None, score))
                        feasible.append((score, index, band, route, routing))
                    except (ValueError, ImportError) as error:
                        if isinstance(error, ImportError): raise
                        if 'budget exhausted' in str(error) or 'depth exhausted' in str(error):
                            attempts.append((index, 'budget_refused', str(error), None)); incomplete = True; break
                        attempts.append((index, 'band_refused', str(error), None))
                winner = None if incomplete or not feasible else min(feasible,
                    key=(lambda v: (v[0], v[1])) if geometry.get('selection_policy', 'naturalness') == 'naturalness' else (lambda v: v[1]))
                if winner:
                    score, index, band, arrow, routing = winner
                    attempts = tuple((i, 'placed' if i == index else status, reason, value) for i, status, reason, value in attempts)
                    # Previous *entire* native bands and heads, expanded by their
                    # offset/serialization allowance, protect subsequent arrows.
                    from path_regions import transform_region
                    allowance = dict(band.evidence)['offset_chord_error_bound_px']+dict(band.evidence)['native_vertex_displacement_px']
                    actual = PolygonRegion.from_polygons(band.native_polygons).to_geometry().buffer(allowance, quad_segs=8)
                    page_region = PolygonRegion.from_geometry(actual, max_vertices=5000)
                    earlier_exact.append(NamedObstacle('edge:'+option.edge_id+':actual-ink', page_region))
                    # Proposal graph uses a checked conservative low-vertex
                    # envelope. Exact full ink remains an independent final
                    # obstacle above. This never removes an occupied region.
                    coarse = actual.simplify(context.scale, preserve_topology=True).buffer(1.02*context.scale, quad_segs=2)
                    if not coarse.covers(actual): raise ValueError('prior-band proposal envelope does not cover actual ink')
                    page_region = PolygonRegion.from_geometry(coarse, max_vertices=5000)
                    local = transform_region(page_region, (1/context.scale, 0, 0, 1/context.scale,
                        -context.translation[0]/context.scale, -context.translation[1]/context.scale)).as_polygon_region()
                    earlier.append(NamedObstacle('edge:'+option.edge_id, local))
                    edges.append(VariableSceneEdge(option.edge_id, row[1], row[2], index, attempts, band, arrow, score))
                else:
                    edges.append(VariableSceneEdge(option.edge_id, row[1], row[2], None, tuple(attempts), None, None, None))
            unplaced = tuple(e.edge_id for e in edges if e.band is None)
            if unplaced and geometry.get('failure_policy', 'reject') == 'reject':
                raise ValueError('required variable bands unplaced: '+repr([(e.edge_id, e.attempts) for e in edges if e.band is None]))
            if not geometry.get('draw_obstacles', True): drawn = ()
            shapes = 1+label_geometry.shape_count+len(drawn)+sum(e.band is not None for e in edges)
            commands = label_geometry.path_commands+sum(len(_region_commands(o.region)) for o in drawn)+sum(
                dict(e.band.costs)['path_commands'] for e in edges if e.band)
            budgets = dict(shared.budgets)
            if shapes > min(context.max_shapes, budgets['max_shapes']) or commands > min(context.max_path_commands, budgets['max_path_commands']):
                raise ValueError('aggregate variable scene output cost exceeds cap')
            x, y = context.point(0, 0); right, bottom = context.point(*shared.canvas)
            reach = max(max(o.head_length+o.head_width, o.smoothing, o.lead_length) for o in options)*context.scale
            boxes = [(x-reach, y-reach, right+reach, bottom+reach), label_geometry.bounds]
            for e in edges:
                if e.band: boxes.append(e.band.bounds)
            bounds = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
            all_reservations = tuple(sorted(reservations.items()))+tuple(sorted(aggregate.items()))+tuple(sorted(leader_reservations.items()))
            payload = PreparedVariableScene(source_json, _json(context.parameters.definitions), _json(dict(context.style)),
                tuple(context.translation), context.scale, (context.max_shapes, context.max_path_commands),
                label_geometry.payload, drawn, obstacle_sources, tuple(edges), all_reservations, bounds, shapes, commands)
            return prepared_geometry(payload, bounds, commands, shapes)
        return label_prepare(base, context, preparation_hook=finish, layout_budget_hook=reserve_leaders)

    def emit(canvas, name, payload, style):
        from scene_compiler import Parameters, PreparationContext
        from edit_native import set_semantic_metadata
        from pptx_primitives import Canvas
        if not isinstance(canvas, Canvas): raise ValueError('variable scene requires Canvas')
        if type(name) is not str or not name.strip() or len(name) > 256:
            raise ValueError('bounded nonempty scene root name required')
        if any(shape.name == name for shape in canvas.slide.shapes):
            raise ValueError('variable scene root name already exists')
        if type(payload) is not PreparedVariableScene: raise ValueError('exact prepared variable scene required')
        for source in (payload.source_json, payload.parameters_json, payload.style_json):
            if type(source) is not str or len(source.encode()) > 2000000:
                raise ValueError('invalid bounded variable scene source/context')
        context = PreparationContext(Parameters(json.loads(payload.parameters_json)), payload.translation,
            payload.scale, json.loads(payload.style_json), *payload.compiler_caps)
        expected = prepare(json.loads(payload.source_json), context).payload
        if not same(payload, expected) or _json(dict(style)) != payload.style_json:
            raise ValueError('variable scene differs from complete deterministic replay/context')
        transaction = SlideAppendTransaction(canvas)
        try:
            children = []
            obstacle_sources = {'obstacle:'+identity: source for identity, source, role in payload.obstacle_sources if role == 'obstacle'}
            for obstacle in payload.obstacles:
                identity = name+'/'+obstacle.source_id
                shape = canvas.path(identity, _region_commands(obstacle.region),
                    style['fill'], style['stroke'], style['line_width'])
                set_semantic_metadata(shape, {'id': identity, 'role': 'obstacle',
                    'local_id': obstacle.source_id, 'source_id': obstacle_sources[obstacle.source_id]})
                children.append(shape)
            children.append(emit_labels(canvas, name+'/labels', payload.labels, style, {}))
            for edge in payload.edges:
                if edge.band: children.append(emit_variable_arrow(canvas, edge.band, name=name+'/edge:'+edge.edge_id+'/band'))
            group = canvas.group(name, children)
            set_semantic_metadata(group, {'role': 'variable-arrow-scene', 'source_sha256': sha256(payload.source_json.encode()).hexdigest(),
                'selected_strategies': {e.edge_id: e.selected_strategy for e in payload.edges},
                'unplaced': [e.edge_id for e in payload.edges if not e.band], 'reservations': dict(payload.reservations)})
            count = 1+len(group._element.xpath('.//p:sp | .//p:grpSp'))
            commands = len(group._element.xpath('.//a:moveTo | .//a:lnTo | .//a:cubicBezTo | .//a:quadBezTo | .//a:close'))
            if (count, commands) != (payload.shape_count, payload.path_commands): raise ValueError('native scene cost differs from preparation')
            transaction.verify((group._element,)); return group
        except Exception:
            transaction.restore(); raise
    return registry.register('variable_arrow_scene', prepare, emit)
