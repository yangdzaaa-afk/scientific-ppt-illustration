# SPDX-License-Identifier: MIT
"""Coordinated, finite orthographic sphere appearance in editable native layers.

Spherical normals determine view/light/half-vector and the visible highlight
domain. Native radial/linear gradients are a smooth visual proxy, not a BSDF,
PBR material, calibrated pixel shader or inverse model of arbitrary PPT art.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import acos, atan2, ceil, cos, degrees, hypot, isfinite, pi, sin, sqrt, tan
import material_compiler
from material_compiler import FillPlan, MaterialLayer, MaterialSpec
from native_color_field import ColorRamp, compile_field, native_frame

MODEL = 'coordinated-sphere-normal-domain-v3'
LIMITS = (
    'Orthographic sphere and explicitly orthogonal world view/screen-right only.',
    'Projected spherical cap controls specular support; gradient values are a visual proxy, not PowerPoint PBR.',
    'Diffuse is a radial axial term plus a meridian-sampled native linear proxy; not exact off-meridian Lambert shading.',
    'DrawingML radial/linear interpolation and color management have not been calibrated against PowerPoint pixels.',
    'Opacity multiplies each editable layer, not group transmittance. No cast shadow, texture or external occluder inference.',
    'External objects occlude only through caller-declared draw order; the cap is clipped to the visible hemisphere, not scene ray traced.',
    'Specular alpha-support scaling is an explicit empirical PowerPoint appearance proxy; default 1.0 preserves v2 stops, not a general cap-boundary model.',
)


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _number(value, label, low=-1e6, high=1e6):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(label+' must be finite bounded numeric, not bool')
    return float(value)


def _vec(value, n, label):
    if not isinstance(value, (list, tuple)) or len(value) != n:
        raise ValueError(label+' has wrong dimensions')
    return tuple(_number(v, label) for v in value)


def _dot(a, b): return sum(x*y for x, y in zip(a, b))
def _cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _unit(value):
    length = sqrt(_dot(value, value))
    if length < 1e-10:
        raise ValueError('direction must be nonzero')
    return tuple(v/length for v in value)


def _keys(value, allowed, required, label):
    if not isinstance(value, dict) or set(value)-set(allowed) or set(required)-set(value):
        raise ValueError('unknown or missing '+label+' fields')


@dataclass(frozen=True)
class SphereFrame:
    center: tuple
    radius: float
    view_direction: tuple = (0, 0, 1)
    screen_right: tuple = (1, 0, 0)

    def __post_init__(self):
        object.__setattr__(self, 'center', _vec(self.center, 2, 'sphere center'))
        object.__setattr__(self, 'radius', _number(self.radius, 'radius', 1, 10000))
        for key in ('view_direction', 'screen_right'):
            object.__setattr__(self, key, _vec(getattr(self, key), 3, key))
        if abs(_dot(_unit(self.view_direction), _unit(self.screen_right))) > 1e-10:
            raise ValueError('view and screen-right must be explicitly orthogonal')
        if any(abs(c)+self.radius > 100000 for c in self.center):
            raise ValueError('sphere exceeds native page-coordinate safety range')

    @property
    def basis(self):
        view, right = _unit(self.view_direction), _unit(self.screen_right)
        return right, _cross(view, right), view

    @classmethod
    def from_record(cls, record):
        _keys(record, cls.__dataclass_fields__, ('center', 'radius'), 'sphere frame')
        return cls(**record)


@dataclass(frozen=True)
class SphereMaterial:
    material: str
    base_rgb: str
    roughness: float = None
    light_direction: tuple = (-.5, -.6, 1)
    specular_strength: float = None
    edge_darkening: float = None
    opacity: float = 100
    specular_alpha_support_scale: float = 1.0

    def __post_init__(self):
        # Reuse accepted recipe validation/defaults, without changing its kernel.
        validated = MaterialSpec(self.material, self.base_rgb, opacity=self.opacity,
            light_direction=self.light_direction, roughness=self.roughness,
            specular_strength=self.specular_strength, edge_darkening=self.edge_darkening)
        for key in ('material', 'base_rgb', 'roughness', 'light_direction',
                    'specular_strength', 'edge_darkening', 'opacity'):
            object.__setattr__(self, key, getattr(validated, key))
        object.__setattr__(self, 'specular_alpha_support_scale',
                           _number(self.specular_alpha_support_scale,
                                   'specular alpha support scale', 1e-6, 1))

    @classmethod
    def from_record(cls, record):
        _keys(record, cls.__dataclass_fields__, ('material', 'base_rgb'), 'sphere material')
        return cls(**record)


@dataclass(frozen=True)
class SphereBudget:
    max_shapes: int = 8
    max_commands: int = 256
    max_stops: int = 160
    max_work: int = 2048

    def __post_init__(self):
        for key, value in asdict(self).items():
            if type(value) is not int or not 0 <= value <= 100000:
                raise ValueError(key+' must be a finite integer budget <=100000')


@dataclass(frozen=True)
class SphereCost:
    shapes: int
    commands: int
    stops: int
    work: int


@dataclass(frozen=True)
class SphereFill(FillPlan):
    # Canvas supports circle path fills. The sphere emitter changes only this
    # layer's native a:path to the explicitly recorded shape-domain variant.
    # PowerPoint probes show a terminal zero alpha does not itself make the
    # geometric boundary transparent; the optional empirical scale is explicit.
    path_mode: str = 'shape'


@dataclass(frozen=True)
class SpherePlan:
    frame: SphereFrame
    material: SphereMaterial
    layers: tuple
    cost: SphereCost
    bounds: tuple
    budget: SphereBudget
    canonical_source: str

    @property
    def source(self): return json.loads(self.canonical_source)

    def record(self):
        result = asdict(self)
        result.pop('canonical_source')
        return json.loads(_json({'schema_version': 1, 'model': MODEL, **result, 'source': self.source, 'limits': LIMITS}))

    @property
    def sha256(self): return sha256(_json(self.record()).encode()).hexdigest()


def _screen(frame, world):
    return tuple(_dot(world, axis) for axis in frame.basis)


def normal_at(frame, page_point):
    """Visible world normal from the same declared orthographic sphere."""
    if type(frame) is not SphereFrame:
        raise ValueError('exact SphereFrame required')
    x, y = _vec(page_point, 2, 'page point')
    x, y = (x-frame.center[0])/frame.radius, (y-frame.center[1])/frame.radius
    radial = x*x+y*y
    if radial > 1+1e-12:
        raise ValueError('page point is outside the sphere silhouette')
    z = sqrt(max(0, 1-radial))
    return tuple(x*a+y*b+z*c for a, b, c in zip(*frame.basis))


def _arc(center, u, v, start, end):
    """Projected exact conic source, cubic spans <=pi/8 (bounded 16/full turn)."""
    spans = max(1, ceil(abs(end-start)/(pi/8)))
    def p(t): return tuple(center[i]+u[i]*cos(t)+v[i]*sin(t) for i in (0, 1))
    def d(t): return tuple(-u[i]*sin(t)+v[i]*cos(t) for i in (0, 1))
    result = [('M', *p(start))]
    for i in range(spans):
        a, b = start+(end-start)*i/spans, start+(end-start)*(i+1)/spans
        k = 4/3*tan((b-a)/4)
        pa, pb, da, db = p(a), p(b), d(a), d(b)
        result.append(('C', *(pa[j]+k*da[j] for j in (0, 1)),
                       *(pb[j]-k*db[j] for j in (0, 1)), *pb))
    return result


def _cap_screen(frame, axis, threshold):
    ax, ay, az = axis
    c = threshold
    if c == 1:
        return ()
    r = hypot(ax, ay)
    s = sqrt(max(0, 1-c*c))
    cx, cy = frame.center
    radius = frame.radius
    if r < 1e-12:
        if az <= 0:
            return ()
        rows = _arc((0, 0), (s, 0), (0, s), 0, 2*pi)
    else:
        qx, qy = ax/r, ay/r
        center = (c*ax, c*ay)
        u, v = (s*az*qx, s*az*qy), (-s*qy, s*qx)
        zmid, amplitude = c*az, s*r
        if zmid >= amplitude:
            rows = _arc(center, u, v, 0, 2*pi)
        elif zmid <= -amplitude:
            return ()
        else:
            t = acos(max(-1, min(1, zmid/amplitude)))
            rows = _arc(center, u, v, t, 2*pi-t)
            # The small circle meets the visible sphere limb at q·n=c/r.
            phi = acos(max(-1, min(1, c/r)))
            limb = _arc((0, 0), (qx, qy), (-qy, qx), -phi, phi)
            rows.extend(limb[1:])
    rows.append(('Z',))
    return tuple((row[0], *(coordinate for i in range(1, len(row), 2)
                   for coordinate in (cx+radius*row[i], cy+radius*row[i+1]))) for row in rows)


def project_cap(frame, axis_world, threshold):
    """Project n·axis>=threshold intersected with n·view>=0; empty means zero area.

    threshold is [0,1]. At 1 the cap is a tangent point and intentionally empty.
    The only approximation is bounded conic-to-cubic representation, not mesh
    classification or a guessed flat highlight ellipse.
    """
    if type(frame) is not SphereFrame:
        raise ValueError('exact SphereFrame required')
    axis = _unit(_vec(axis_world, 3, 'cap axis'))
    threshold = _number(threshold, 'cap threshold', 0, 1)
    return _cap_screen(frame, _screen(frame, axis), threshold)


def _mix(a, b, t):
    return ''.join(f'{round(int(a[i:i+2],16)*(1-t)+int(b[i:i+2],16)*t):02X}' for i in (0, 2, 4))


def _check_cost(cost, budget):
    for key, value in asdict(cost).items():
        if value > getattr(budget, 'max_'+key):
            raise ValueError('sphere aggregate '+key+' budget exceeded')


def _scaled_alpha_support_stops(stops, scale):
    """Compress the alpha profile and preserve a transparent terminal shade."""
    if scale == 1:
        return stops
    scaled = tuple((position*scale, rgb, alpha) for position, rgb, alpha in stops)
    scaled += ((100.0, stops[-1][1], stops[-1][2]),)
    native_positions = tuple(round(position*1000) for position, _, _ in scaled)
    if any(left >= right for left, right in zip(native_positions, native_positions[1:])):
        raise ValueError('specular alpha support collapses gradient stations at native precision')
    if stops[-1][2] != 0 or native_positions[-1] != 100000:
        raise ValueError('specular alpha support requires a transparent terminal station')
    return scaled


def prepare_sphere(frame, material, *, budget=SphereBudget()):
    if type(frame) is not SphereFrame or type(material) is not SphereMaterial or type(budget) is not SphereBudget:
        raise ValueError('exact SphereFrame/SphereMaterial/SphereBudget required')
    recipe_before = material_compiler._recipes()[1]
    frame, material, budget = SphereFrame(**asdict(frame)), SphereMaterial(**asdict(material)), SphereBudget(**asdict(budget))
    light_world = _unit(material.light_direction)
    light = _screen(frame, light_world)
    half_raw = tuple(x+y for x, y in zip(light_world, frame.basis[2]))
    half_world = _unit(half_raw) if sqrt(_dot(half_raw, half_raw)) > 1e-9 else None
    half = _screen(frame, half_world) if half_world else None
    base, opacity, rough = material.base_rgb, material.opacity, material.roughness
    disk = _cap_screen(frame, (0, 0, 1), 0)
    dark = _mix(base, '101923', .42)
    highlight_rgb = _mix('FFFFFF', base, .35 if material.material == 'metal' else .04)
    # Shared source n=(rho*cos(phi),rho*sin(phi),sqrt(1-rho²)).
    # Axial light contribution is radial; lateral contribution is represented
    # by the native affine meridian ramp below. This decomposition is a proxy.
    radial = []
    for rho in (0, .25, .5, .75, .9, 1):
        nz = sqrt(max(0, 1-rho*rho))
        brightness = .25 + .60*max(0, light[2])*nz
        if light[2] < 0:
            brightness *= 1+light[2]*nz*.7
        radial.append((rho*100, _mix(dark, _mix(base, 'FFFFFF', .38), brightness), opacity))
    layers = [MaterialLayer('base', disk, FillPlan('radial', tuple(radial)), 'sphere radial normal Nz and axial light contribution')]
    lateral = hypot(light[0], light[1])
    samples, encoded = [], None
    if lateral > 0:
        qx, qy = light[0]/lateral, light[1]/lateral
        knots = []
        for i in range(17):
            u = -1+i/8
            nz = sqrt(max(0, 1-u*u))
            lambert = max(0, u*lateral+nz*light[2])
            value = .18+.72*lambert
            color = _mix(dark, _mix(base, 'FFFFFF', .35), value)
            knots.append((u, color))
            samples.append({'u': u, 'normal_screen': (u*qx, u*qy, nz), 'lambert': lambert, 'rgb': color})
        cx, cy = frame.center
        encoded = compile_field((qx/frame.radius, qy/frame.radius, -(qx*cx+qy*cy)/frame.radius),
                                ColorRamp(tuple(knots)), native_frame(disk))
        # A meridian's Nz changes with the arbitrary azimuth even when lateral
        # light tends to zero. Fade the whole directional proxy continuously
        # by that lateral magnitude; the radial base retains the axial term.
        diffuse = FillPlan('linear', tuple((p, rgb, opacity*.62*lateral) for p, rgb, _ in encoded.drawing_stops()), encoded.angle)
    else:
        # Zero directional amplitude has no azimuth. Same transparent limit
        # as every approaching direction, with no threshold or radial switch.
        diffuse = FillPlan('linear', ((0,base,0),(100,base,0)))
    layers.append(MaterialLayer('diffuse', disk, diffuse, '17 shared visible-normal meridian samples; alpha scaled continuously by lateral light magnitude; off-meridian proxy'))
    angle = (10+50*rough)*pi/180
    threshold = cos(angle)
    cap = _cap_screen(frame, half, threshold) if half else ()
    if cap and material.specular_strength:
        points = [(row[i], row[i+1]) for row in cap for i in range(1, len(row), 2)]
        x0, y0, x1, y1 = min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)
        if min(x1-x0, y1-y0) < .1:
            raise ValueError('visible specular domain collapses at native path precision')
        # Focus on the projected H normal; the cap support is independently
        # clipped to the visible sphere. No .82 displacement or fixed white dot.
        px, py = frame.center[0]+frame.radius*half[0], frame.center[1]+frame.radius*half[1]
        focus = (max(0, min(1, (px-x0)/(x1-x0))), max(0, min(1, (py-y0)/(y1-y0))))
        peak = opacity*material.specular_strength*(1-.72*rough)*max(0, light[2]*.4+.6)
        stops = ((0, highlight_rgb, peak), (24, highlight_rgb, peak*.88),
                 (55, highlight_rgb, peak*.42), (82, highlight_rgb, peak*.10),
                 (100, highlight_rgb, 0))
        stops = _scaled_alpha_support_stops(stops, material.specular_alpha_support_scale)
        fill = SphereFill('radial', stops, focus=focus)
        layers.append(MaterialLayer('specular', cap, fill,
            'visible spherical normal cap; empirical alpha-support scale '
            f'{material.specular_alpha_support_scale:g}; shape-domain gradient, not a general boundary model'))
    if material.edge_darkening:
        stops = []
        for rho in (0, .45, .7, .85, .94, 1):
            nz = sqrt(max(0, 1-rho*rho))
            stops.append((100*rho, dark, opacity*material.edge_darkening*(1-nz)**2))
        layers.append(MaterialLayer('rim', disk, FillPlan('radial', tuple(stops)), 'shared sphere grazing-normal edge darkening (1-Nz)^2; visual, not Fresnel coefficients'))
    # Every emitted path and stop is prevalidated; no silent native expansion.
    max_displacement = 0
    for layer in layers:
        positions = [s[0] for s in layer.fill.stops]
        if positions != sorted(positions) or any(not isfinite(p) or not 0 <= p <= 100 for p in positions):
            raise ValueError('invalid prepared sphere gradient domain')
        if any(not 0 <= stop[2] <= 100 for stop in layer.fill.stops):
            raise ValueError('invalid prepared sphere alpha')
        native = native_frame(layer.commands)
        max_displacement = max(max_displacement, native.max_control_displacement_px)
    work = len(samples)+len(radial)+sum(len(layer.commands) for layer in layers)+sum(len(layer.fill.stops) for layer in layers)
    cost = SphereCost(len(layers)+1, sum(len(l.commands) for l in layers), sum(len(l.fill.stops) for l in layers), work)
    _check_cost(cost, budget)
    if material_compiler._recipes()[1] != recipe_before:
        raise ValueError('material recipe changed during sphere preparation')
    source = {'view_world': frame.basis[2], 'right_world': frame.basis[0], 'down_world': frame.basis[1],
              'light_world': light_world, 'light_screen': light, 'half_world': half_world, 'half_screen': half,
              'specular_angle_degrees': degrees(angle), 'specular_threshold': threshold, 'specular_domain': 'n_dot_H >= threshold AND n_dot_view >= 0',
              'diffuse_samples': samples, 'diffuse_field': asdict(encoded) if encoded else None,
              'diffuse_directional_amplitude': lateral,
              'specular_alpha_support_scale': material.specular_alpha_support_scale,
              'specular_fill_domain': 'native a:path@path=shape; final stop at 100% alpha 0; mapping to the actual boundary is uncalibrated',
              'specular_alpha_support_semantics': {
                  'kind':'empirical_native_gradient_stop_position_scale',
                  'default':1.0,'native_stop_positions_percent':tuple(s[0] for l in layers if l.role=='specular' for s in l.fill.stops),
                  'evidence_scope':'0.70 accepted on PowerPoint 16.115.2: two lights/roughnesses, three materials, publication-size white/blue pages; not all caps',
                  'boundary_guarantee':False},
              'recipe_sha256': recipe_before,
              'work_semantics': 'declared scalar sample + conic command + stop work units; not wall-clock or all floating-point operations',
              'conic_cubic_radial_allowance_normalized': 1e-7,
              'native_max_control_displacement_px': max_displacement,
              'gradient_model': 'encoded-RGB native radial + affine meridian proxy; uncalibrated interpolation'}
    cx, cy = frame.center; r = frame.radius
    return SpherePlan(frame, material, tuple(layers), cost, (cx-r, cy-r, cx+r, cy+r), budget, _json(source))


def prepare_spheres(requests, *, budget=SphereBudget()):
    if type(budget) is not SphereBudget:
        raise ValueError('exact SphereBudget required')
    plans, totals = [], {key: 0 for key in SphereCost.__dataclass_fields__}
    for request in requests:
        if len(plans) >= budget.max_shapes:
            raise ValueError('sphere request budget exceeded')
        if not isinstance(request, (list, tuple)) or len(request) != 2:
            raise ValueError('sphere request must be frame/material pair')
        plan = prepare_sphere(*request, budget=budget)
        for key in totals: totals[key] += getattr(plan.cost, key)
        _check_cost(SphereCost(**totals), budget)
        plans.append(plan)
    if not plans:
        raise ValueError('sphere batch must be nonempty')
    return tuple(plans)


def emit_sphere(canvas, name, plan):
    """Append one semantic group after exact recomputation; retain old Canvas."""
    from lxml import etree
    from pptx_primitives import Canvas
    if not isinstance(canvas, Canvas) or not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise ValueError('expected Canvas and bounded nonempty name')
    if type(plan) is not SpherePlan or prepare_sphere(plan.frame, plan.material, budget=plan.budget) != plan:
        raise ValueError('sphere plan differs from source reprepare')
    if any(shape.name == name for shape in canvas.slide.shapes):
        raise ValueError('sphere component name already exists')
    tree = canvas.slide.shapes._spTree
    old = tuple(tree); blobs = tuple(etree.tostring(n) for n in old)
    def snapshot(node):
        # OOXML element subclasses can override .text with aggregate/read-only
        # convenience properties; snapshot the actual lxml text slots.
        return (node,node.tag,dict(node.attrib),etree._Element.text.__get__(node),
                etree._Element.tail.__get__(node),tuple(snapshot(child) for child in node))
    snapshots = tuple(snapshot(n) for n in old)
    def restore(state):
        node,tag,attributes,text,tail,children = state
        if node.tag!=tag:node.tag=tag
        node.attrib.clear();node.attrib.update(attributes)
        etree._Element.text.__set__(node,text)
        etree._Element.tail.__set__(node,tail)
        for child in tuple(node):node.remove(child)
        for child in children:
            restore(child)
            node.append(child[0])
    def same_subtree(state):
        node,tag,attributes,text,tail,children=state
        return (node.tag==tag and dict(node.attrib)==attributes
                and etree._Element.text.__get__(node)==text and etree._Element.tail.__get__(node)==tail
                and tuple(node)==tuple(child[0] for child in children)
                and all(same_subtree(child) for child in children))
    try:
        parts = []
        for i, layer in enumerate(plan.layers):
            shape = canvas.path(f'{name} / {layer.role}-{i:02d}', layer.commands, layer.fill.native())
            if isinstance(layer.fill,SphereFill):
                paths=shape._element.xpath('./p:spPr/a:gradFill/a:path')
                if len(paths)!=1 or layer.fill.path_mode!='shape':
                    raise ValueError('sphere shape-domain gradient was not emitted')
                paths[0].set('path',layer.fill.path_mode)
            shape._element.xpath('./p:nvSpPr/p:cNvPr')[0].set('descr', _json({'kind': 'sphere_material_layer', 'role': layer.role,
                'plan_sha256': plan.sha256, 'source': layer.source, 'model': MODEL}))
            parts.append(shape)
        group = canvas.group(name, parts)
        group._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].set('descr', _json({'kind': 'sphere_material_component',
            'plan_sha256': plan.sha256, 'model': MODEL, 'frame': asdict(plan.frame), 'material': asdict(plan.material),
            'cost': asdict(plan.cost), 'source': plan.source, 'limits': LIMITS}))
        if (tuple(tree) != (*old, group._element)
                or any(n.getparent() is not tree or etree.tostring(n) != b for n,b in zip(old,blobs))
                or not all(same_subtree(state) for state in snapshots)):
            raise ValueError('sphere emission modified preexisting Canvas content')
        return group
    except BaseException:
        for n in tuple(tree):
            if n not in old: tree.remove(n)
        for i,state in enumerate(snapshots):
            node=state[0]
            if node.getparent() is not None:node.getparent().remove(node)
            restore(state)
            tree.insert(i,node)
        raise
