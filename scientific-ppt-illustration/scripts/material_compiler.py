# SPDX-License-Identifier: MIT
"""Bounded editable vector materials on explicitly declared analytic frames.

These are fixed-view art controls, not PowerPoint PBR or optical measurements.
No native scene3d/sp3d is emitted. Opacity multiplies each layer's coverage;
overlapping layers composite, so it is deliberately not a group opacity.
"""
from dataclasses import dataclass, asdict
from hashlib import sha256
import json
from math import atan2, cos, degrees, hypot, isfinite, pi, radians, sin, sqrt
from pathlib import Path
import random
import re

SCHEMA_VERSION = 1
MODEL = 'analytic-frame-vector-material-v1'
KINDS = ('plane', 'cylinder_side', 'sphere')
RECIPE_PATH = Path(__file__).resolve().parents[1] / 'assets/material-recipes-v1.json'
LIMITS = (
    'Fixed orthographic analytic frames supplied by the caller; no inferred 3D geometry.',
    'Lambert/half-vector samples and fitted native gradients are vector appearance approximations, not PowerPoint PBR.',
    'Native gradient interpolation and antialiasing are renderer dependent; no SVG/sRGB pixel equivalence.',
    'Opacity is a per-layer multiplier, not total group transmittance; overlaps composite.',
    'Contact is an editable illustrative support cue, not computed visibility or cast-shadow geometry.',
    'Texture is bounded seeded vector grain, not pores, roughness measurements or scientific data.',
)


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _number(value, label, low=-1e6, high=1e6):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(label + ' must be a finite bounded number')
    return float(value)


def _vector(value, length, label):
    if not isinstance(value, (tuple, list)) or len(value) != length:
        raise ValueError(label + ' has invalid dimensions')
    return tuple(_number(v, label) for v in value)


def _keys(value, allowed, required, label):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise ValueError('unknown or missing ' + label + ' fields')


def _recipes():
    raw = RECIPE_PATH.read_bytes()
    if len(raw) > 32768:
        raise ValueError('material recipe byte budget exceeded')
    def pairs(rows):
        result = {}
        for key, value in rows:
            if key in result:
                raise ValueError('duplicate recipe key')
            result[key] = value
        return result
    body = json.loads(raw, object_pairs_hook=pairs)
    _keys(body, ('schema_version', 'semantics', 'recipes'), ('schema_version', 'recipes'), 'recipe root')
    if (type(body['schema_version']) is not int or body['schema_version'] != 1
            or not isinstance(body['recipes'], dict)
            or set(body['recipes']) != {'metal', 'matte-polymer', 'ceramic'}):
        raise ValueError('unsupported material recipe schema')
    if 'semantics' in body and (not isinstance(body['semantics'], str) or not body['semantics'].strip()):
        raise ValueError('material recipe semantics must be nonempty text')
    for recipe in body['recipes'].values():
        _keys(recipe, ('roughness', 'specular_strength', 'highlight_width', 'edge_darkening', 'diffuse_strength', 'specular_tint'),
              ('roughness', 'specular_strength', 'highlight_width', 'edge_darkening', 'diffuse_strength', 'specular_tint'), 'recipe')
        for key, value in recipe.items():
            _number(value, key, 0, 1)
    # Cache immutable canonical source, not a shared mutable dictionary.
    return _json(body['recipes']), sha256(raw).hexdigest()


@dataclass(frozen=True)
class GeometryFrame:
    kind: str
    center: tuple
    size: tuple
    rotation_deg: float = 0

    def __post_init__(self):
        if not isinstance(self.kind, str) or self.kind not in KINDS:
            raise ValueError('unknown analytic geometry')
        object.__setattr__(self, 'center', _vector(self.center, 2, 'frame center'))
        size = _vector(self.size, 2, 'frame size')
        if min(size) < .1 or max(size) > 20000:
            raise ValueError('geometry size must be .1 to 20000 logical pixels')
        if self.kind == 'sphere' and abs(size[0] - size[1]) > 1e-10 * max(size):
            raise ValueError('orthographic sphere must have equal width and height')
        object.__setattr__(self, 'size', size)
        object.__setattr__(self, 'rotation_deg', _number(self.rotation_deg, 'frame rotation', -360, 360))

    @classmethod
    def from_record(cls, value):
        _keys(value, ('kind', 'center', 'size', 'rotation_deg'), ('kind', 'center', 'size'), 'frame')
        return cls(**value)


@dataclass(frozen=True)
class MaterialSpec:
    material: str
    base_rgb: str
    opacity: float = 100
    light_direction: tuple = (-.5, -.6, 1)
    specular_strength: float = None
    highlight_width: float = None
    edge_darkening: float = None
    roughness: float = None
    texture_strength: float = 0
    seed: int = 0
    contact_strength: float = .18

    def __post_init__(self):
        recipes = json.loads(_recipes()[0])
        if not isinstance(self.material, str) or self.material not in recipes:
            raise ValueError('unknown material recipe')
        if not isinstance(self.base_rgb, str) or not re.fullmatch(r'[0-9A-Fa-f]{6}', self.base_rgb):
            raise ValueError('base_rgb requires six hexadecimal digits')
        object.__setattr__(self, 'base_rgb', self.base_rgb.upper())
        object.__setattr__(self, 'opacity', _number(self.opacity, 'opacity', 0, 100))
        for name in ('specular_strength', 'highlight_width', 'edge_darkening', 'roughness'):
            value = getattr(self, name)
            if value is None:
                value = recipes[self.material][name]
            low = .03 if name == 'highlight_width' else 0
            high = .8 if name == 'highlight_width' else 1
            object.__setattr__(self, name, _number(value, name, low, high))
        object.__setattr__(self, 'texture_strength', _number(self.texture_strength, 'texture strength', 0, .25))
        object.__setattr__(self, 'contact_strength', _number(self.contact_strength, 'contact strength', 0, .6))
        if type(self.seed) is not int or not 0 <= self.seed < 2**32:
            raise ValueError('texture seed must be an unsigned 32 bit integer')
        light = _vector(self.light_direction, 3, 'light direction')
        length = sqrt(sum(v*v for v in light))
        if length < 1e-9:
            raise ValueError('light direction must be nonzero')
        # Keep original validated vector: normalizing twice can change the last bit.
        object.__setattr__(self, 'light_direction', light)

    @classmethod
    def from_record(cls, value):
        allowed = tuple(cls.__dataclass_fields__)
        _keys(value, allowed, ('material', 'base_rgb'), 'material')
        return cls(**value)


@dataclass(frozen=True)
class MaterialBudget:
    max_layers: int = 64
    max_shapes: int = 65
    max_path_commands: int = 1000
    max_gradient_stops: int = 600
    max_texture_marks: int = 24

    def __post_init__(self):
        for name, value in asdict(self).items():
            if type(value) is not int or not 0 <= value <= 100000:
                raise ValueError('invalid ' + name)


@dataclass(frozen=True)
class MaterialCost:
    layers: int
    shapes: int
    path_commands: int
    gradient_stops: int
    texture_marks: int


@dataclass(frozen=True)
class FillPlan:
    kind: str
    stops: tuple
    angle: float = 0
    focus: tuple = (.5, .5)

    def native(self):
        from pptx_primitives import gradient, radial_gradient
        if self.kind == 'solid':
            return (self.stops[0][1], self.stops[0][2])
        if self.kind == 'radial':
            return radial_gradient(self.stops, self.focus)
        return gradient(self.stops, self.angle)


@dataclass(frozen=True)
class MaterialLayer:
    role: str
    commands: tuple
    fill: FillPlan
    source: str


@dataclass(frozen=True)
class LayerPlan:
    frame: GeometryFrame
    spec: MaterialSpec
    layers: tuple
    cost: MaterialCost
    bounds: tuple
    budget: MaterialBudget
    recipe_sha256: str

    def record(self):
        return json.loads(_json({'schema_version': SCHEMA_VERSION, 'model': MODEL,
                                **asdict(self), 'limits': LIMITS}))

    @property
    def sha256(self):
        return sha256(_json(self.record()).encode()).hexdigest()


def _mix(a, b, amount):
    return ''.join(f'{round(int(a[i:i+2], 16)*(1-amount)+int(b[i:i+2], 16)*amount):02X}' for i in (0, 2, 4))


def _light(frame, spec):
    light = spec.light_direction
    length = sqrt(sum(v*v for v in light))
    x, y, z = (v/length for v in light)
    angle = radians(frame.rotation_deg)
    return (x*cos(angle)+y*sin(angle), -x*sin(angle)+y*cos(angle), z)


def _point(frame, x, y):
    angle = radians(frame.rotation_deg)
    return (frame.center[0]+x*cos(angle)-y*sin(angle), frame.center[1]+x*sin(angle)+y*cos(angle))


def _outline(frame, x=0, y=0, width=None, height=None, ellipse=False):
    width = frame.size[0] if width is None else width
    height = frame.size[1] if height is None else height
    a, b = width/2, height/2
    if ellipse:
        k = .5522847498307936
        rows = [('M', x+a, y), ('C', x+a, y+k*b, x+k*a, y+b, x, y+b),
                ('C', x-k*a, y+b, x-a, y+k*b, x-a, y),
                ('C', x-a, y-k*b, x-k*a, y-b, x, y-b),
                ('C', x+k*a, y-b, x+a, y-k*b, x+a, y), ('Z',)]
    else:
        rows = [('M', x-a, y-b), ('L', x+a, y-b), ('L', x+a, y+b), ('L', x-a, y+b), ('Z',)]
    commands = []
    for op, *values in rows:
        # A circle has no roll. Keep its cubic axes page aligned so Canvas's
        # control-point bounding box remains its exact diameter under any roll.
        if ellipse and width == height:
            cx, cy = _point(frame, x, y)
            points = [coordinate for i in range(0, len(values), 2)
                      for coordinate in (cx+values[i]-x, cy+values[i+1]-y)]
        else:
            points = [coordinate for i in range(0, len(values), 2) for coordinate in _point(frame, *values[i:i+2])]
        commands.append((op, *points))
    return tuple(commands)


def _roll_linear_stops(frame, stops, local_angle, page_angle):
    """Place original local material stations in the actual DrawingML fill frame.

    The rectangle's silhouette is already rolled in its path coordinates.
    Rotating only the fill direction leaves a much larger projected *bounding
    box* span, so a cylinder can lose its flanks and specular band. Project
    each original station onto the unscaled native axis; pad outside the drawn
    face with its endpoint paint. Retain the interior samples; interpolate
    only a clipped viewport boundary. Never change the silhouette or add geometry.
    """
    from native_color_field import native_frame
    theta=radians(local_angle)
    span=abs(cos(theta))*frame.size[0]+abs(sin(theta))*frame.size[1]
    x,y,w,h=native_frame(_outline(frame)).viewport
    encoded=radians((round(page_angle*60000)%21600000)/60000)
    ux,uy=cos(encoded),sin(encoded)
    native_span=abs(ux)*w+abs(uy)*h
    center=.5+((frame.center[0]-x-w/2)*ux+(frame.center[1]-y-h/2)*uy)/native_span
    lo=100*(.5-center*native_span/span)
    hi=100*(.5+(1-center)*native_span/span)
    def paint_at(p):
        if p<=stops[0][0]:return stops[0][1:]
        for l,r in zip(stops,stops[1:]):
            if l[0]<=p<r[0]:
                t=(p-l[0])/(r[0]-l[0])
                return _mix(l[1],r[1],t),l[2]+t*(r[2]-l[2])
        return stops[-1][1:]
    result=[]; previous=None
    def append(slot,source,rgb,alpha):
        nonlocal previous
        key=rgb,round(alpha*1000)
        if previous is not None and slot==previous[0]:
            if key==previous[2]:return
            if source!=previous[1]:
                raise ValueError('Distinct material stations collapse at native gradient precision')
        result.append((slot/1000,rgb,alpha));previous=(slot,source,key)
    # Nearly axial/tiny shapes can round the encoded EMU box just *inside*
    # the ideal silhouette. Clip using the existing piecewise colour/alpha
    # segment at that boundary, rather than rejecting an ordinary legal size.
    append(0,lo,*paint_at(lo))
    for pos,rgb,alpha in stops:
        if lo<pos<hi:append(round(100000*(pos-lo)/(hi-lo)),pos,rgb,alpha)
    append(100000,hi,*paint_at(hi))
    return tuple(result)


def _fit_fill(frame, stops, *, kind='linear', angle=0, focus=(.5, .5)):
    # Native gradients are aligned to a shape's page-space bounding box, not
    # an inferred 3D tangent. Convert local direction/focus explicitly.
    theta = radians(frame.rotation_deg)
    a, b = frame.size[0]/2, frame.size[1]/2
    bw = abs(a*cos(theta)) + abs(b*sin(theta))
    bh = abs(a*sin(theta)) + abs(b*cos(theta))
    if frame.kind == 'sphere':
        bw = bh = a
    fx, fy = (focus[0]-.5)*2*a, (focus[1]-.5)*2*b
    wx, wy = fx*cos(theta)-fy*sin(theta), fx*sin(theta)+fy*cos(theta)
    page_angle=(angle+frame.rotation_deg) % 360
    if kind=='linear' and frame.kind in ('plane','cylinder_side') and frame.rotation_deg%90:
        stops=_roll_linear_stops(frame,stops,angle,page_angle)
    return FillPlan(kind, tuple(stops), page_angle,
                    (.5+wx/(2*bw), .5+wy/(2*bh)))


def _check_cost(cost, budget):
    for name, value in asdict(cost).items():
        if value > getattr(budget, 'max_' + name):
            raise ValueError('material aggregate ' + name + ' budget exceeded')


def prepare_material(frame, spec, *, budget=MaterialBudget()):
    """Pure prepare; validates everything before any Canvas operation.

    cylinder_side is only the front half of a right cylinder, orthographically
    projected as a rectangular axial side band. Its ends/caps are not inferred.
    """
    if type(frame) is not GeometryFrame or type(spec) is not MaterialSpec or type(budget) is not MaterialBudget:
        raise ValueError('expected explicit GeometryFrame, MaterialSpec and MaterialBudget')
    # Revalidate callers' constructed frozen records and recipe availability.
    frame = GeometryFrame(**asdict(frame)); spec = MaterialSpec(**asdict(spec))
    recipe_text, recipe_sha = _recipes()
    recipe = json.loads(recipe_text)[spec.material]
    light = _light(frame, spec)
    lx, ly, lz = light
    hx, hy, hz = lx, ly, lz+1
    hn = sqrt(hx*hx+hy*hy+hz*hz)
    half = (hx/hn, hy/hn, hz/hn) if hn > 1e-9 else (0, 0, 0)
    base, opacity = spec.base_rgb, spec.opacity
    layers = []
    def add(role, contour, fill, source):
        positions = tuple(stop[0] for stop in fill.stops)
        if (any(not isfinite(pos) or not 0 <= pos <= 100 for pos in positions)
                or positions != tuple(sorted(positions))
                or (fill.kind != 'solid' and len(positions) < 2)):
            raise ValueError('prepared material gradient stations must be ordered within [0,100]')
        layers.append(MaterialLayer(role, contour, fill, source))
    def solid(rgb, alpha):
        return FillPlan('solid', ((0, rgb, alpha),))
    silhouette = _outline(frame, ellipse=frame.kind == 'sphere')
    if spec.contact_strength:
        # Ground cue at the declared local bottom, opposite the projected light.
        x = -lx*frame.size[0]*.08
        y = frame.size[1]*.48
        add('contact', _outline(frame, x, y, frame.size[0]*.92, frame.size[1]*.13, True),
            FillPlan('radial', ((0, _mix(base, '111B28', .72), opacity*spec.contact_strength),
                                (55, _mix(base, '111B28', .72), opacity*spec.contact_strength*.45),
                                (100, _mix(base, '111B28', .72), 0))), 'editable support cue; local bottom, no shadow ray tracing')
    add('base', silhouette, solid(base, opacity), 'caller base_rgb; declared analytic silhouette')
    dark = _mix(base, '101925', spec.edge_darkening)
    lit = _mix(base, 'FFFFFF', .28 if spec.material == 'metal' else .22)
    diffuse_alpha = opacity*recipe['diffuse_strength']
    if frame.kind == 'cylinder_side':
        stops = []
        for i in range(17):
            nx = 2*i/16-1
            nz = sqrt(max(0, 1-nx*nx))
            lambert = max(0, nx*lx+nz*lz)
            rgb = _mix(dark, lit, .18+.82*lambert)
            stops.append((i*100/16, rgb, diffuse_alpha))
        diffuse = _fit_fill(frame, stops)
        diffuse_source = '17 analytic front-cylinder normal samples: n=(u,0,sqrt(1-u²)), Lambert max(0,n·L); native linear interpolation'
    elif frame.kind == 'sphere':
        front = max(0, lz)
        stops = ((0, _mix(base, 'FFFFFF', .24+.16*front), diffuse_alpha),
                 (36, _mix(base, 'FFFFFF', .10*front), diffuse_alpha),
                 (72, base, diffuse_alpha), (100, dark, diffuse_alpha))
        diffuse = _fit_fill(frame, stops, kind='radial', focus=(.5+.30*lx, .5+.30*ly))
        diffuse_source = 'fitted sphere radial diffuse field focused toward normalized L projection; not exact Lambert per-pixel shading'
    else:
        lambert = max(0, lz)
        diffuse = solid(_mix(dark, lit, .20+.80*lambert), diffuse_alpha)
        diffuse_source = 'plane constant normal (0,0,1), Lambert max(0,Lz)'
    add('diffuse', silhouette, diffuse, diffuse_source)
    spec_rgb = _mix('FFFFFF', base, recipe['specular_tint'])
    strength = spec.specular_strength * (1-.45*spec.roughness)
    if strength and half[2] > 0:
        peak = opacity*strength
        width = spec.highlight_width*(.65+.7*spec.roughness)
        if frame.kind == 'sphere':
            px, py = half[0]*.82, half[1]*.82
            # Entire highlight ellipse stays within the projected sphere disk.
            radius = min(width, max(.025, .97-hypot(px, py)))
            contour = _outline(frame, px*frame.size[0]/2, py*frame.size[1]/2,
                               radius*frame.size[0], radius*frame.size[1]*.80, True)
            fill = FillPlan('radial', ((0, spec_rgb, peak), (36, spec_rgb, peak*.56), (100, spec_rgb, 0)))
            source = 'contained continuous highlight ellipse centered toward view/light half-vector; fitted radial falloff'
        elif frame.kind == 'cylinder_side':
            stops = []
            exponent = 2/max(.02, width)**2
            for i in range(33):
                nx = 2*i/32-1; nz = sqrt(max(0, 1-nx*nx))
                dot = max(0, nx*half[0]+nz*half[2])
                stops.append((i*100/32, spec_rgb, peak*dot**exponent))
            contour, fill = silhouette, _fit_fill(frame, stops)
            source = '33 half-vector lobe samples on analytic front-cylinder normals; art width exponent'
        else:
            direction = degrees(atan2(ly, lx)) if hypot(lx, ly) > 1e-9 else -45
            mid = 50 + min(18, hypot(lx, ly)*18)
            # Fit the symmetric band inside the finite native fill domain.
            # Wide/high-roughness highlights at grazing light otherwise place
            # the right zero-alpha station beyond 100 after successful prepare.
            spread = min(40, width*50, mid, 100-mid)
            stops = ((0, spec_rgb, 0), (mid-spread, spec_rgb, 0),
                     (mid, spec_rgb, peak*half[2]**2), (mid+spread, spec_rgb, 0), (100, spec_rgb, 0))
            contour, fill = silhouette, _fit_fill(frame, stops, angle=direction)
            source = 'art-directed planar environment reflection band aligned with projected light; not a physically varying plane normal'
        add('specular', contour, fill, source)
    if spec.edge_darkening:
        if frame.kind == 'sphere':
            rim = FillPlan('radial', ((0, dark, 0), (70, dark, 0), (100, dark, opacity*spec.edge_darkening)))
        else:
            rim = _fit_fill(frame, ((0, dark, opacity*spec.edge_darkening), (12, dark, 0),
                                    (88, dark, 0), (100, dark, opacity*spec.edge_darkening)))
        add('rim', silhouette, rim, 'edge darkening cue; editable alpha ramp, no silhouette displacement')
    texture_marks = 0
    if spec.texture_strength:
        texture_marks = max(1, round(spec.texture_strength*64))
        rng = random.Random(spec.seed)
        for i in range(texture_marks):
            if frame.kind == 'sphere':
                # Two draws per mark, no unbounded rejection sampling loop.
                radius, angle = .70*sqrt(rng.random()), 2*pi*rng.random()
                x, y = radius*cos(angle), radius*sin(angle)
            else:
                x, y = rng.uniform(-.80, .80), rng.uniform(-.80, .80)
            diameter = min(frame.size)*(.007+spec.texture_strength*.025)
            rgb = _mix(base, 'FFFFFF' if i % 2 else '14202C', .25)
            add('texture', _outline(frame, x*frame.size[0]/2, y*frame.size[1]/2, diameter*2, diameter, True),
                solid(rgb, opacity*spec.texture_strength*.42), 'seeded illustrative grain mark '+str(i)+'; no measured microstructure')
    cost = MaterialCost(len(layers), len(layers)+1, sum(len(layer.commands) for layer in layers),
                        sum(len(layer.fill.stops) for layer in layers if layer.fill.kind != 'solid'), texture_marks)
    _check_cost(cost, budget)
    # Conservative control-point box, matching Canvas.path's declared geometry.
    points = [(row[i], row[i+1]) for layer in layers for row in layer.commands for i in range(1, len(row), 2)]
    bounds = (min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points))
    if any(abs(v) > 100000 for v in bounds):
        raise ValueError('prepared material bounds exceed DrawingML safety range')
    return LayerPlan(frame, spec, tuple(layers), cost, bounds, budget, recipe_sha)


def prepare_materials(requests, *, budget=MaterialBudget()):
    """Prepare a bounded batch and enforce aggregate, not just per-item, costs."""
    if type(budget) is not MaterialBudget:
        raise ValueError('expected MaterialBudget')
    plans = []
    sums = {key: 0 for key in MaterialCost.__dataclass_fields__}
    for request in requests:
        if len(plans) >= budget.max_shapes:
            raise ValueError('material request budget exceeded')
        if not isinstance(request, (tuple, list)) or len(request) != 2:
            raise ValueError('material request must be frame/spec pair')
        plan = prepare_material(*request, budget=budget)
        for key in sums:
            sums[key] += getattr(plan.cost, key)
        _check_cost(MaterialCost(**sums), budget)
        plans.append(plan)
    if not plans:
        raise ValueError('material batch must be nonempty')
    return tuple(plans)


def emit_material(canvas, name, plan):
    """Revalidate a frozen plan then transactionally append one semantic group."""
    from lxml import etree
    from pptx_primitives import Canvas
    if not isinstance(canvas, Canvas) or not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise ValueError('expected Canvas and a bounded nonempty component name')
    if type(plan) is not LayerPlan or prepare_material(plan.frame, plan.spec, budget=plan.budget) != plan:
        raise ValueError('material plan does not match recomputed preparation')
    tree = canvas.slide.shapes._spTree
    if any(s.name == name for s in canvas.slide.shapes):
        raise ValueError('material component name already exists')
    original = tuple(tree)
    snapshots = tuple(etree.tostring(node) for node in original)
    try:
        parts = []
        for index, layer in enumerate(plan.layers):
            shape = canvas.path(f'{name} / {layer.role}-{index:02d}', layer.commands, layer.fill.native())
            info = {'schema_version': 1, 'kind': 'native_material_layer', 'role': layer.role,
                    'plan_sha256': plan.sha256, 'material': plan.spec.material, 'geometry': plan.frame.kind, 'source': layer.source}
            shape._element.xpath('.//p:cNvPr')[0].set('descr', _json(info))
            parts.append(shape)
        group = canvas.group(name, parts)
        group._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].set('descr', _json({
            'schema_version': 1, 'kind': 'native_material_component', 'plan_sha256': plan.sha256,
            'model': MODEL, 'recipe_sha256': plan.recipe_sha256, 'frame': asdict(plan.frame), 'material': asdict(plan.spec),
            'cost': asdict(plan.cost), 'limits': LIMITS}))
        if any(node.getparent() is not tree or etree.tostring(node) != blob for node, blob in zip(original, snapshots)):
            raise ValueError('material emission changed preexisting Canvas content')
        if len(group.shapes) != plan.cost.layers:
            raise ValueError('native material emission cost mismatch')
        return group
    except BaseException:
        # Restore only this Canvas transaction, including original tree order.
        for node in tuple(tree):
            if node not in original:
                tree.remove(node)
        for index, (node, blob) in enumerate(zip(original, snapshots)):
            if node.getparent() is not tree or etree.tostring(node) != blob:
                if node.getparent() is not None:
                    node.getparent().remove(node)
                tree.insert(index, etree.fromstring(blob))
        raise
