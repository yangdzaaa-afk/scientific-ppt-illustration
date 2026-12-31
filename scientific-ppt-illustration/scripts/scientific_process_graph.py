# SPDX-License-Identifier: MIT
"""Explicit typed process composition over existing shared labels/C1 routing.

Scientific source identities are deliberately separate from page instances.
Author-declared port corridors permit only an edge's own incident attachment;
they never alter drawn material or exempt an entire node. No chemistry,
balancing, conservation, DAG placement or physical transport is inferred.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import hypot, isfinite
import re

from planar_geometry import PolygonRegion

KINDS = ('transport', 'authored_conversion', 'reagent_entry', 'product_branch', 'recycle', 'association')
COLORS = dict(zip(KINDS, ('3D718B', 'A17643', '407F76', '657E47', '81709C', '73828A')))
PORTABLE_FONT_FIELDS = frozenset(('alias', 'family', 'style', 'index', 'sha256', 'fallback'))
_ID = re.compile(r'[A-Za-z][A-Za-z0-9_.:-]{0,39}\Z')


class ProcessGraphError(ValueError):
    pass


class ProcessGraphBudgetError(ProcessGraphError):
    pass


def _id(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProcessGraphError('bounded explicit identity required')
    return value


def _source(value):
    if type(value) is not str or not 1 <= len(value) <= 160 or any(ord(c) < 32 for c in value):
        raise ProcessGraphError('explicit bounded scientific source identity required')
    return value


def _number(value, low=0., high=100000.):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ProcessGraphError('finite non-boolean number outside domain')
    return float(value)


def _point(value):
    if type(value) not in (tuple, list) or len(value) != 2:
        raise ProcessGraphError('explicit page point required')
    return tuple(_number(v, -100000., 100000.) for v in value)


def _json(value):
    result = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    if len(result.encode()) > 2000000:
        raise ProcessGraphBudgetError('process source exceeds 2 MB')
    return result


@dataclass(frozen=True)
class GraphNode:
    instance_id: str
    source_id: str
    contour: PolygonRegion
    anchors: tuple
    fill: str = 'E1EBEE'

    def __post_init__(self):
        _id(self.instance_id); _source(self.source_id)
        if type(self.contour) is not PolygonRegion or self.contour.is_empty:
            raise ProcessGraphError('node requires a nonempty exact PolygonRegion ink contour')
        if type(self.anchors) not in (tuple, list) or not 1 <= len(self.anchors) <= 24:
            raise ProcessGraphError('bounded named node anchors required')
        rows = tuple((_id(name), _point(point)) for name, point in self.anchors)
        if len({name for name, _ in rows}) != len(rows):
            raise ProcessGraphError('duplicate node anchor')
        if type(self.fill) is not str or not re.fullmatch('[0-9A-F]{6}', self.fill):
            raise ProcessGraphError('explicit RGB node fill required')
        object.__setattr__(self, 'anchors', rows)


@dataclass(frozen=True)
class GraphPort:
    port_id: str
    node_id: str
    anchor_id: str
    escape: tuple
    corridor_radius_px: float = 12.

    def __post_init__(self):
        for value in (self.port_id, self.node_id, self.anchor_id): _id(value)
        object.__setattr__(self, 'escape', _point(self.escape))
        _number(self.corridor_radius_px, 1., 24.)


@dataclass(frozen=True)
class GraphEdge:
    edge_id: str
    source_id: str
    source_port: str
    target_port: str
    kind: str
    ink: str | None = None

    def __post_init__(self):
        for value in (self.edge_id, self.source_port, self.target_port): _id(value)
        _source(self.source_id)
        if self.kind not in KINDS or self.source_port == self.target_port:
            raise ProcessGraphError('explicit typed edge and distinct ports required')
        if self.ink is not None and (type(self.ink) is not str or not re.fullmatch('[0-9A-F]{6}', self.ink)):
            raise ProcessGraphError('explicit edge RGB required')


@dataclass(frozen=True)
class GraphLabel:
    label_id: str
    source_id: str
    text: str
    anchor: tuple
    node_id: str | None = None
    fixed_top_left: tuple | None = None
    preferred: tuple = ('N', 'S', 'E', 'W')
    min_gap: float = 6.
    size: float = 13.
    leader_anchor: tuple | None = None

    def __post_init__(self):
        _id(self.label_id); _source(self.source_id)
        if self.node_id is not None: _id(self.node_id)
        _validate_text(self)
        if self.leader_anchor is not None:
            object.__setattr__(self, 'leader_anchor', _point(self.leader_anchor))


@dataclass(frozen=True)
class GraphCondition:
    condition_id: str
    source_id: str
    owner_kind: str
    owner_id: str
    text: str
    anchor: tuple
    fixed_top_left: tuple | None = None
    preferred: tuple = ('N', 'S')
    min_gap: float = 6.
    size: float = 12.
    max_distance_px: float = 80.

    def __post_init__(self):
        _id(self.condition_id); _source(self.source_id); _id(self.owner_id)
        if self.owner_kind not in ('edge', 'node'):
            raise ProcessGraphError('condition owner_kind must be edge or node')
        _validate_text(self); _number(self.max_distance_px, 1., 200.)


def _validate_text(item):
    if type(item.text) is not str or not item.text.strip() or len(item.text) > 2000:
        raise ProcessGraphError('bounded explicit text required')
    object.__setattr__(item, 'anchor', _point(item.anchor))
    if item.fixed_top_left is not None:
        object.__setattr__(item, 'fixed_top_left', _point(item.fixed_top_left))
    if type(item.preferred) not in (tuple, list) or not 1 <= len(item.preferred) <= 8:
        raise ProcessGraphError('bounded preferred directions required')
    if any(v not in ('N', 'S', 'E', 'W', 'NE', 'NW', 'SE', 'SW') for v in item.preferred):
        raise ProcessGraphError('invalid preferred label direction')
    object.__setattr__(item, 'preferred', tuple(item.preferred))
    _number(item.min_gap, 0., 300.); _number(item.size, 8.5, 48.)


@dataclass(frozen=True)
class ProcessGraphOptions:
    width: float = 1.8
    clearance: float = 3.
    head_length: float = 10.
    head_width: float = 7.
    smoothing: float = 3.
    routing_margins: tuple = (0.,)
    per_route_nodes: int = 400
    per_route_edges: int = 100000
    per_route_states: int = 30000
    max_attachment_length: float = 180.
    max_node_cut_fraction: float = .35
    min_feature_px: float = .001
    routing_tolerance_px: float = 2.
    text_color: str = '294653'

    def __post_init__(self):
        for name, low, high in (('width', .5, 4.), ('clearance', 1., 12.), ('head_length', 5., 24.),
                               ('head_width', 4., 18.), ('smoothing', .5, 12.),
                               ('max_attachment_length', 8., 180.), ('max_node_cut_fraction', .01, .35),
                               ('min_feature_px', .001, 1.)):
            _number(getattr(self, name), low, high)
        _number(self.routing_tolerance_px, .01, 2.)
        if type(self.routing_margins) not in (tuple, list) or not 1 <= len(self.routing_margins) <= 2:
            raise ProcessGraphError('one or two explicit route candidate margins required')
        object.__setattr__(self, 'routing_margins', tuple(_number(v, 0., 8.) for v in self.routing_margins))
        for name, low, high in (('per_route_nodes', 2, 600), ('per_route_edges', 1, 100000), ('per_route_states', 1, 100000)):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ProcessGraphBudgetError('invalid per-route work cap')
        if type(self.text_color) is not str or not re.fullmatch('[0-9A-F]{6}', self.text_color):
            raise ProcessGraphError('explicit text RGB required')


@dataclass(frozen=True)
class ProcessGraphBudget:
    max_nodes: int = 12
    max_ports: int = 24
    max_edges: int = 6
    max_labels: int = 48
    max_conditions: int = 24
    max_input_vertices: int = 12000
    max_route_nodes: int = 2000
    max_visibility_edges: int = 1000000
    max_search_states: int = 1000000
    max_attempts: int = 64
    max_shapes: int = 1000
    max_commands: int = 12000

    def __post_init__(self):
        for name, field in self.__dataclass_fields__.items():
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= field.default:
                raise ProcessGraphBudgetError(name+' is only lowerable')


@dataclass(frozen=True)
class PreparedProcessGraph:
    source_json: str
    font_faces: tuple
    nodes: tuple
    ports: tuple
    edges: tuple
    conditions: tuple
    curve_scene: str
    curve_payload: object
    cost: tuple
    report_json: str
    native_nodes: tuple
    corridor_records: tuple
    style_json: str

    @property
    def report(self): return json.loads(self.report_json)
    @property
    def sha256(self): return sha256(self.source_json.encode()).hexdigest()
    @property
    def ready(self): return self.report['status'] == 'ready'

    def record(self):
        fonts = {}
        if self.curve_payload is not None:
            for text in self.curve_payload.labels.texts:
                for font in text.fonts:
                    fonts[(font.alias, font.sha256)] = {k: v for k, v in asdict(font).items() if k in PORTABLE_FONT_FIELDS}
        return {'protocol': 'explicit-scientific-process-graph-v1', 'source_sha256': self.sha256,
                'source': json.loads(self.source_json), 'cost': dict(self.cost), 'report': self.report,
                'corridors': [json.loads(v) for v in self.corridor_records],
                'portable_font_evidence': list(fonts.values()),
                'curve_scene': json.loads(self.curve_scene) if self.curve_scene else None,
                'PowerPoint': 'not run'}


def _record(nodes, ports, edges, labels, conditions, canvas, options, budget, draw_nodes):
    return {'nodes': [{'instance_id': n.instance_id, 'source_id': n.source_id,
                      'polygons': n.contour.polygons, 'max_vertices': n.contour.max_vertices,
                      'anchors': n.anchors, 'fill': n.fill} for n in nodes],
            'ports': [asdict(p) for p in ports], 'edges': [asdict(e) for e in edges],
            'labels': [asdict(l) for l in labels], 'conditions': [asdict(c) for c in conditions],
            'canvas': canvas, 'options': asdict(options), 'budget': asdict(budget), 'draw_nodes': draw_nodes}


def _restore_input(source):
    values = json.loads(source)
    if set(values) != {'nodes', 'ports', 'edges', 'labels', 'conditions', 'canvas', 'options', 'budget', 'draw_nodes'}:
        raise ProcessGraphError('invalid frozen process source fields')
    nodes = tuple(GraphNode(n['instance_id'], n['source_id'], PolygonRegion.from_polygons(
                            n['polygons'], max_vertices=n['max_vertices']),
                            n['anchors'], n['fill']) for n in values['nodes'])
    return nodes, tuple(GraphPort(**v) for v in values['ports']), tuple(GraphEdge(**v) for v in values['edges']), \
        tuple(GraphLabel(**v) for v in values['labels']), tuple(GraphCondition(**v) for v in values['conditions']), values


def _registry(font_faces):
    from scene_compiler import PreparedGeometry, default_registry
    from scene_curve_arrows import register_curve_arrow_scene
    return register_curve_arrow_scene(default_registry(), PreparedGeometry, font_faces=font_faces)


def _arrow_ink(arrow):
    from shapely.geometry import LineString, Polygon
    # The reused fitter bounds its actual curve relative to these samples;
    # add its own native quantization allowance and full visible shaft width.
    shaft = LineString(arrow.centerline_samples).buffer(arrow.width/2+arrow.curve_error_bound+arrow.native_quantization_bound,
        quad_segs=32)
    if not arrow.head_polygon:
        return shaft
    return shaft.union(Polygon(arrow.head_polygon).buffer(arrow.native_quantization_bound, quad_segs=16))


def prepare_process_graph(nodes, ports, edges, labels, conditions=(), *, canvas, font_faces,
                          options=ProcessGraphOptions(), budget=ProcessGraphBudget(), draw_nodes=False):
    """Freeze declared relations, prepare shared labels/routes, then recheck ink.

    A not_ready result preserves deterministic reasons and cannot emit. Input
    protocol/budget errors raise before routing. The source's declaration of a
    condition owner is author intent; geometric checks do not infer science.
    """
    from path_regions import prepare_native
    from scene_compiler import SceneCompiler
    from scene_curve_arrows import external_curve_geometry
    try:
        from shapely.geometry import Point, LineString, Polygon, box
        from shapely.ops import unary_union
    except ImportError as error:
        raise ImportError('scientific process preparation requires equipped Shapely geometry runtime') from error
    if type(options) is not ProcessGraphOptions or type(budget) is not ProcessGraphBudget or type(draw_nodes) is not bool:
        raise ProcessGraphError('exact process options/budget and boolean draw_nodes required')
    for values, kind, cap in ((nodes, GraphNode, budget.max_nodes), (ports, GraphPort, budget.max_ports),
                              (edges, GraphEdge, budget.max_edges), (labels, GraphLabel, budget.max_labels),
                              (conditions, GraphCondition, budget.max_conditions)):
        if type(values) not in (tuple, list) or len(values) > cap or any(type(v) is not kind for v in values):
            raise ProcessGraphBudgetError('invalid bounded typed graph collection')
    nodes, ports, edges, labels, conditions = map(tuple, (nodes, ports, edges, labels, conditions))
    if not nodes or not edges or not labels:
        raise ProcessGraphError('nonempty nodes, edges and explanatory labels required')
    canvas = _point(canvas)
    if min(canvas) <= 0 or max(canvas) > 10000:
        raise ProcessGraphError('positive finite page size required')
    if not isinstance(font_faces, dict) or not 1 <= len(font_faces) <= 8 or 'sans' not in font_faces:
        raise ProcessGraphError('caller must register a bounded sans font map')
    identities = [n.instance_id for n in nodes]; port_ids = [p.port_id for p in ports]
    edge_ids = [e.edge_id for e in edges]
    if len(set(identities)) != len(nodes) or len(set(port_ids)) != len(ports) or len(set(edge_ids)) != len(edges):
        raise ProcessGraphError('unique instance, port and edge identities required; scientific source IDs may repeat')
    label_ids = ['label:'+l.label_id for l in labels]+['condition:'+c.condition_id for c in conditions]
    if len(set(label_ids)) != len(label_ids): raise ProcessGraphError('duplicate label or condition identity')
    if sum(n.contour.vertex_count for n in nodes) > budget.max_input_vertices:
        raise ProcessGraphBudgetError('aggregate node contour vertex budget')
    attempts = len(edges)*len(options.routing_margins)
    leader_calls = sum(1 if l.fixed_top_left is not None else min(64, 8*len(l.preferred))
                       for l in labels if l.leader_anchor is not None)
    if (attempts > budget.max_attempts or attempts*options.per_route_nodes+180*leader_calls > budget.max_route_nodes or
            attempts*options.per_route_edges+12000*leader_calls > budget.max_visibility_edges or
            attempts*options.per_route_states+50000*leader_calls > budget.max_search_states):
        raise ProcessGraphBudgetError('aggregate declared candidate work exceeds process budget')
    by_node = {n.instance_id: n for n in nodes}; by_port = {p.port_id: p for p in ports}
    by_edge = {e.edge_id: e for e in edges}
    used = [p for e in edges for p in (e.source_port, e.target_port)]
    if len(set(used)) != len(used) or not set(used) <= set(port_ids):
        raise ProcessGraphError('each edge uses known, distinct named ports; explicit branches need separate ports')
    leader_ports = {}
    for label in labels:
        if label.leader_anchor is None: continue
        if label.node_id not in by_node:
            raise ProcessGraphError('a caption leader requires an explicit node instance')
        matches = [p for p in ports if p.node_id == label.node_id and p.anchor_id in dict(by_node[p.node_id].anchors)
            and dict(by_node[p.node_id].anchors)[p.anchor_id] == label.leader_anchor and p.port_id not in used]
        if len(matches) != 1:
            raise ProcessGraphError('caption leader requires one dedicated named port at its anchor')
        leader_ports[label.label_id] = matches[0].port_id; used.append(matches[0].port_id)
    if set(used) != set(port_ids):
        raise ProcessGraphError('every declared port must belong to exactly one edge or caption leader')
    for c in conditions:
        if c.owner_id not in (by_edge if c.owner_kind == 'edge' else by_node):
            raise ProcessGraphError('unknown explicit condition owner')
    if any(l.node_id is not None and l.node_id not in by_node for l in labels):
        raise ProcessGraphError('unknown caption node instance')
    original = {n.instance_id: n.contour.to_geometry() for n in nodes}
    for i, node in enumerate(nodes):
        if not box(0, 0, *canvas).covers(original[node.instance_id]):
            raise ProcessGraphError('node ink lies outside the declared canvas')
        for other in nodes[i+1:]:
            if original[node.instance_id].intersection(original[other.instance_id]).area > 1e-8:
                raise ProcessGraphError('overlapping node instances require a separate visibility/ownership protocol')
    native_nodes = tuple((n.instance_id, prepare_native(n.contour, min_feature=options.min_feature_px,
                         max_path_commands=budget.max_commands).commands) for n in nodes)
    corridors = {}; port_points = {}; cuts = {n.instance_id: [] for n in nodes}; corridor_records = []
    plain_ports = {p for e in edges if e.kind == 'association' for p in (e.source_port, e.target_port)}
    for port in ports:
        if port.node_id not in by_node or port.anchor_id not in dict(by_node[port.node_id].anchors):
            raise ProcessGraphError('port references an unknown instance/anchor')
        anchor = dict(by_node[port.node_id].anchors)[port.anchor_id]; body = original[port.node_id]
        if not body.buffer(1e-8).covers(Point(anchor)):
            raise ProcessGraphError('named port anchor is not in its original node ink')
        delta = tuple(b-a for a, b in zip(anchor, port.escape)); length = hypot(*delta)
        if not 1 <= length <= options.max_attachment_length:
            raise ProcessGraphError('bounded nonzero anchor-to-escape attachment required')
        direction = tuple(v/length for v in delta); radius = port.corridor_radius_px
        width = options.width if port.port_id in plain_ports else max(options.head_width, options.width)
        minimum = options.clearance+width/2+max(options.routing_margins)+.1
        if radius < minimum or body.distance(Point(port.escape)) < options.clearance+options.width:
            raise ProcessGraphError('port corridor or outside escape has insufficient declared clearance')
        intersection = LineString((anchor, port.escape)).intersection(body)
        if intersection.geom_type not in ('Point', 'LineString'):
            raise ProcessGraphError('attachment must leave one filled node component, not cross another island')
        start = tuple(a-radius*d for a, d in zip(anchor, direction))
        end = tuple(a+radius*d for a, d in zip(port.escape, direction)); normal = (-direction[1], direction[0])
        ring = tuple((p[0]+sign*radius*normal[0], p[1]+sign*radius*normal[1])
                     for p, sign in ((start, 1), (end, 1), (end, -1), (start, -1)))
        corridor = Polygon(ring); corridors[port.port_id] = corridor; cuts[port.node_id].append(corridor)
        port_points[port.port_id] = (anchor, direction, length)
        corridor_records.append(_json({'port_id': port.port_id, 'node_id': port.node_id,
            'anchor_id': port.anchor_id, 'anchor': anchor, 'escape': port.escape, 'direction': direction,
            'radius_px': radius, 'polygon': ring, 'original_source_id': by_node[port.node_id].source_id}))
    routed = []
    for node in nodes:
        body = original[node.instance_id]; cut = unary_union(cuts[node.instance_id])
        fraction = body.intersection(cut).area/body.area
        if fraction > options.max_node_cut_fraction:
            raise ProcessGraphError('finite attachment corridors remove too much of one routing obstacle; no whole-node exemption')
        remaining = body.difference(cut)
        if remaining.is_empty:
            raise ProcessGraphError('attachment corridors cannot remove a node')
        routed.append(('node:'+node.instance_id, 'node:'+node.instance_id, PolygonRegion.from_geometry(remaining)))
    label_rows = []
    for label in labels:
        row = {'id': 'label:'+label.label_id, 'source_id': 'text:'+label.label_id, 'text': label.text,
               'anchor': label.anchor, 'preferred': label.preferred, 'font': {'family': 'sans'},
               'size': label.size, 'min_gap': label.min_gap}
        if label.fixed_top_left is not None: row['fixed_top_left'] = label.fixed_top_left
        if label.leader_anchor is not None: row['leader_anchor'] = label.leader_anchor
        label_rows.append(row)
    for condition in conditions:
        row = {'id': 'condition:'+condition.condition_id, 'source_id': 'condition:'+condition.condition_id,
               'text': condition.text, 'anchor': condition.anchor, 'preferred': condition.preferred,
               'font': {'family': 'sans'}, 'size': condition.size, 'min_gap': condition.min_gap}
        if condition.fixed_top_left is not None: row['fixed_top_left'] = condition.fixed_top_left
        label_rows.append(row)
    routes = []
    for edge in edges:
        source, sd, sl = port_points[edge.source_port]; target, td, tl = port_points[edge.target_port]
        routes.append({'id': 'edge:'+edge.edge_id, 'source_id': 'node:'+by_port[edge.source_port].node_id,
            'target_id': 'node:'+by_port[edge.target_port].node_id,
            'source_ports': [{'point': source}], 'target_ports': [{'point': target}],
            'source_direction': sd, 'target_direction': tuple(-v for v in td),
            'width': options.width, 'clearance': options.clearance, 'head_length': options.head_length,
            'tolerance': options.routing_tolerance_px,
            'head_width': options.head_width, 'smoothing': options.smoothing, 'lead_length': max(sl, tl),
            'strategies': [{'routing_margin': v} for v in options.routing_margins],
            'max_nodes': options.per_route_nodes, 'max_visibility_edges': options.per_route_edges,
            'max_search_states': options.per_route_states, 'max_curve_evaluations': 20000,
            'max_curve_samples': 256, 'max_curve_segments': 64, 'max_curve_commands': 512,
            'directed': edge.kind != 'association', 'ink': edge.ink or COLORS[edge.kind]})
    geometry = external_curve_geometry(canvas=list(canvas), obstacle_regions=routed, labels=label_rows, routes=routes)
    geometry['failure_policy'] = 'report'
    geometry['budgets'] = {'max_route_nodes': budget.max_route_nodes, 'max_visibility_edges': budget.max_visibility_edges,
        'max_search_states': budget.max_search_states, 'max_shapes': budget.max_shapes,
        'max_path_commands': budget.max_commands}
    source_json = _json(_record(nodes, ports, edges, labels, conditions, canvas, options, budget, draw_nodes))
    scene = {'schema_version': 1, 'page': {'width': canvas[0], 'height': canvas[1]},
             'objects': [{'id': 'Graph', 'type': 'curve_arrow_scene', 'geometry': geometry,
                          'style': {'fill': 'FFFFFF', 'stroke': None, 'text_color': options.text_color}}]}
    compiler = SceneCompiler(registry=_registry(font_faces), max_shapes=budget.max_shapes, max_path_commands=budget.max_commands)
    payload = None; style = {}; report = {'status': 'not_ready', 'failures': []}; cost = ()
    try:
        prepared = compiler.prepare(scene)[3][0]
        payload = prepared.geometry.payload; style = prepared.style
        if payload.unplaced:
            report['failures'].extend('unplaced edge '+identity.removeprefix('edge:') for identity in payload.unplaced)
        inks = {e.edge_id.removeprefix('edge:'): _arrow_ink(e.arrow) for e in payload.routing.edges if e.arrow is not None}
        text_frames = {t.local_id: box(*t.text_frame) for t in payload.labels.texts}
        for identity, frame in text_frames.items():
            if any(frame.intersection(g).area > 1e-8 for g in original.values()):
                report['failures'].append('label intersects original node ink: '+identity)
        for edge in edges:
            if edge.edge_id not in inks: continue
            ink = inks[edge.edge_id]
            for node in nodes:
                permitted = [corridors[p] for p in (edge.source_port, edge.target_port) if by_port[p].node_id == node.instance_id]
                forbidden = original[node.instance_id].difference(unary_union(permitted)) if permitted else original[node.instance_id]
                if ink.intersection(forbidden).area > 1e-7:
                    report['failures'].append('edge uses nonincident node/corridor: '+edge.edge_id+' -> '+node.instance_id)
        for path in payload.labels.paths:
            if path.role != 'leader': continue
            label_id = path.local_id.removeprefix('label:')
            port_id = leader_ports[label_id]; port = by_port[port_id]
            leader_ink = LineString(path.points).buffer(path.width/2+.003, quad_segs=32)
            for node in nodes:
                forbidden = original[node.instance_id].difference(corridors[port_id]) if node.instance_id == port.node_id else original[node.instance_id]
                if leader_ink.intersection(forbidden).area > 1e-7:
                    report['failures'].append('caption leader uses nonincident node/corridor: '+label_id)
        condition_bindings = []
        for condition in conditions:
            frame = text_frames['condition:'+condition.condition_id]
            owners = inks if condition.owner_kind == 'edge' else original
            if condition.owner_id not in owners:
                report['failures'].append('condition owner was not placed: '+condition.condition_id); continue
            distance = frame.distance(owners[condition.owner_id])
            alternatives = {identity: frame.distance(other) for identity, other in owners.items() if identity != condition.owner_id}
            condition_bindings.append({'condition_id': condition.condition_id, 'owner_kind': condition.owner_kind,
                'owner_id': condition.owner_id, 'owner_distance_px': distance,
                'alternative_distances_px': alternatives, 'required_unique_margin_px': .5})
            if distance > condition.max_distance_px:
                report['failures'].append('condition exceeds declared visual-owner distance: '+condition.condition_id)
            if any(other <= distance+.5 for other in alternatives.values()):
                report['failures'].append('condition visual association is ambiguous: '+condition.condition_id)
        for text in payload.labels.texts:
            if text.local_id.startswith('label:'):
                label = next(l for l in labels if 'label:'+l.label_id == text.local_id)
                if label.node_id is not None and text_frames[text.local_id].distance(original[label.node_id]) > 200:
                    report['failures'].append('caption is too far from its declared node: '+label.label_id)
        shapes = 1+payload.shape_count+(len(nodes) if draw_nodes else 0)
        commands = payload.path_commands+(sum(len(c) for _, c in native_nodes) if draw_nodes else 0)
        if shapes > budget.max_shapes or commands > budget.max_commands:
            raise ProcessGraphBudgetError('exact aggregate native output budget exceeded')
        cost = (('shapes', shapes), ('commands', commands), ('stops', 0), ('media', 0))
        report.update({'status': 'ready' if not report['failures'] else 'not_ready',
            'unplaced': tuple(v.removeprefix('edge:') for v in payload.unplaced), 'reservations': dict(payload.routing.reservations),
            'measured': dict(payload.routing.measured),
            'combined_reservations': dict(payload.routing.combined_reservations),
            'leader_port_bindings': leader_ports,
            'condition_bindings': condition_bindings,
            'attempts': {e.edge_id.removeprefix('edge:'): [{'status': a.status, 'reason': a.reason, 'strategy': a.strategy_index,
                'nodes': a.nodes_examined, 'edges': a.edges_examined} for a in e.attempts] for e in payload.routing.edges},
            'condition_scope': 'Declared owner identity and finite visual association only; no inference of scientific correctness',
            'corridor_scope': 'Planning cuts only; final original-ink checks allow each edge only its own incident corridors'})
    except ProcessGraphBudgetError:
        raise
    except ValueError as error:
        report['failures'].append(str(error))
    return PreparedProcessGraph(source_json, tuple(sorted(font_faces.items())), nodes, ports, edges, conditions,
        _json(scene), payload, cost, _json(report), native_nodes, tuple(corridor_records), _json(style))


def _snapshot(element):
    from lxml import etree
    return tuple((n, n.tag, dict(n.attrib), etree._Element.text.__get__(n), etree._Element.tail.__get__(n), tuple(n)) for n in element.iter())


def _restore(snapshot):
    from lxml import etree
    for n, tag, attributes, text, tail, children in snapshot:
        if isinstance(tag, str): n.tag = tag
        n.attrib.clear(); n.attrib.update(attributes)
        etree._Element.text.__set__(n, text); etree._Element.tail.__set__(n, tail)
        for child in tuple(n): n.remove(child)
        for child in children: n.append(child)


def _unchanged(snapshot):
    from lxml import etree
    return all(n.tag == tag and dict(n.attrib) == attributes and etree._Element.text.__get__(n) == text
        and etree._Element.tail.__get__(n) == tail and tuple(n) == children
        for n, tag, attributes, text, tail, children in snapshot)


def emit_process_graph(canvas, name, prepared):
    """Emit one native group; draw_nodes=False composes external material ink."""
    from pptx_primitives import Canvas
    from edit_native import _identity, _metadata, set_semantic_metadata
    from scene_curve_arrows import _same
    if type(prepared) is not PreparedProcessGraph or not isinstance(canvas, Canvas) or type(name) is not str or not 1 <= len(name) <= 40:
        raise ProcessGraphError('exact prepared graph, Canvas and bounded root name required')
    if not prepared.ready:
        raise ProcessGraphError('not_ready process graph cannot emit: '+'; '.join(prepared.report['failures']))
    nodes, ports, edges, labels, conditions, values = _restore_input(prepared.source_json)
    expected = prepare_process_graph(nodes, ports, edges, labels, conditions, canvas=values['canvas'],
        font_faces=dict(prepared.font_faces), options=ProcessGraphOptions(**values['options']),
        budget=ProcessGraphBudget(**values['budget']), draw_nodes=values['draw_nodes'])
    if (not expected.ready or prepared.record() != expected.record() or
            not _same(prepared.curve_payload, expected.curve_payload) or prepared.native_nodes != expected.native_nodes or
            not _same(prepared.nodes, expected.nodes) or prepared.ports != expected.ports or
            prepared.edges != expected.edges or prepared.conditions != expected.conditions or prepared.style_json != expected.style_json):
        raise ProcessGraphError('prepared process graph differs from deterministic replay')
    if any(s.name == name for s in canvas.slide.shapes): raise ProcessGraphError('process graph root already exists')
    before = _snapshot(canvas.slide._element)
    try:
        children = []
        if values['draw_nodes']:
            for node, (_, commands) in zip(nodes, expected.native_nodes):
                shape = canvas.path(name+'/node:'+node.instance_id, commands, node.fill)
                set_semantic_metadata(shape, {'role': 'process-node', 'instance_id': node.instance_id,
                    'source_id': node.source_id, 'anchors': node.anchors,
                    'contour_sha256': sha256(_json(node.contour.polygons).encode()).hexdigest()})
                children.append(shape)
        adapter = _registry(dict(prepared.font_faces)).get('curve_arrow_scene')
        group = adapter.emit(canvas, name+'/routes', expected.curve_payload, json.loads(expected.style_json))
        children.append(group)
        edge_map = {e.edge_id: e for e in edges}; port_map = {p.port_id: p for p in ports}
        node_map = {n.instance_id: n for n in nodes}
        condition_map = {'condition:'+c.condition_id: c for c in conditions}
        label_map = {'label:'+l.label_id: l for l in labels}
        for shape in group._element.xpath('.//p:sp'):
            meta = _metadata(_identity(shape))
            if 'font_evidence' in meta:
                meta['font_evidence'] = [{k: v for k, v in row.items() if k in PORTABLE_FONT_FIELDS} for row in meta['font_evidence']]
            public_edge_id = meta.get('edge_id', '').removeprefix('edge:')
            if public_edge_id in edge_map:
                edge = edge_map[public_edge_id]; sp, tp = port_map[edge.source_port], port_map[edge.target_port]
                identity = name+'/routes/edge:'+edge.edge_id+'/'+meta['role']
                _identity(shape).set('name', identity)
                meta.update({'id': identity, 'edge_id': edge.edge_id})
                meta.update({'process_role': 'typed-edge', 'edge_kind': edge.kind, 'relation_source_id': edge.source_id,
                    'source_instance': sp.node_id, 'target_instance': tp.node_id,
                    'source_scientific_id': node_map[sp.node_id].source_id,
                    'target_scientific_id': node_map[tp.node_id].source_id,
                    'source_port': asdict(sp), 'target_port': asdict(tp),
                    'source_anchor': dict(node_map[sp.node_id].anchors)[sp.anchor_id],
                    'target_anchor': dict(node_map[tp.node_id].anchors)[tp.anchor_id]})
            elif meta.get('local_id') in condition_map:
                c = condition_map[meta['local_id']]
                meta.update({'process_role': 'condition', 'condition_id': c.condition_id,
                    'condition_source_id': c.source_id, 'owner_kind': c.owner_kind, 'owner_id': c.owner_id,
                    'owner_is_author_declaration': True})
            elif meta.get('local_id') in label_map:
                l = label_map[meta['local_id']]
                meta.update({'process_role': 'caption' if l.node_id else 'note', 'label_source_id': l.source_id,
                    'node_instance': l.node_id, 'leader_port_id': expected.report.get('leader_port_bindings', {}).get(l.label_id)})
            set_semantic_metadata(shape, meta)
        root = canvas.group(name, children)
        set_semantic_metadata(root, {'role': 'scientific-process-graph', 'source_sha256': prepared.sha256,
            'draw_nodes': values['draw_nodes'], 'cost': dict(expected.cost),
            'node_instances': [(n.instance_id, n.source_id) for n in nodes],
            'relations': [(e.edge_id, e.kind, e.source_id) for e in edges],
            'sidecar_required': 'PreparedProcessGraph.record retains explicit contours, anchors, corridors and condition declarations'})
        parent = root._element.getparent(); index = parent.index(root._element); parent.remove(root._element)
        unchanged = _unchanged(before); parent.insert(index, root._element)
        if not unchanged: raise ProcessGraphError('existing slide XML or original node identity changed')
        count = 1+len(root._element.xpath('.//p:sp | .//p:grpSp | .//p:cxnSp | .//p:pic'))
        commands = len(root._element.xpath('.//a:pathLst/a:path/*'))
        if (count, commands) != (dict(expected.cost)['shapes'], dict(expected.cost)['commands']):
            raise ProcessGraphError('process native output costs differ from preparation')
        return root
    except BaseException:
        _restore(before)
        raise
