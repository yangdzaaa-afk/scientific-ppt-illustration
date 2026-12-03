# SPDX-License-Identifier: MIT
"""Editable orthographic oblique views of a straight circular frustum.

This is a finite illustration compiler for a convex, opaque, linearly tapered
surface of revolution. It derives the two analytic tangent generators from
the camera direction, approximates projected circular arcs by native cubics,
and shades narrow front-side strips with native DrawingML gradients. It is not
a general sweep, visibility solver, transparent material, or ray tracer.
"""
from dataclasses import asdict, dataclass
from math import acos, atan2, ceil, cos, hypot, isfinite, pi, radians, sin, tan, ulp

from spatial_geometry import Camera, _scene_emu, _scene_name, _scene_unit
from surface_shading import SurfaceStyle, number, shade, hex_rgb, rgb


class ObliqueTubeError(ValueError):
    pass


class ObliqueTubeBudgetError(ObliqueTubeError):
    pass


@dataclass(frozen=True)
class ObliqueTube:
    length: float
    radius_start: float
    radius_end: float
    center: tuple = (0., 0., 0.)

    def __post_init__(self):
        number(self.length, 'length', 1e-6, 1e5)
        number(self.radius_start, 'radius_start', 1e-6, 1e4)
        number(self.radius_end, 'radius_end', 1e-6, 1e4)
        try:
            center = tuple(self.center)
        except TypeError as error:
            raise ObliqueTubeError('center must be a finite 3-vector') from error
        if len(center) != 3 or any(type(v) not in (int, float) or not isfinite(v) or abs(v) > 1e5 for v in center):
            raise ObliqueTubeError('center must be a finite 3-vector within +/-1e5')
        object.__setattr__(self, 'length', float(self.length))
        object.__setattr__(self, 'radius_start', float(self.radius_start))
        object.__setattr__(self, 'radius_end', float(self.radius_end))
        object.__setattr__(self, 'center', tuple(float(v) for v in center))

    @property
    def slope(self):
        return (self.radius_end - self.radius_start) / self.length

    def radius(self, t):
        number(t, 't', 0., 1.)
        return self.radius_start + t * (self.radius_end - self.radius_start)

    def point(self, t, theta):
        number(t, 't', 0., 1.)
        if type(theta) not in (int, float) or not isfinite(theta):
            raise ObliqueTubeError('theta must be finite')
        x, y, z = self.center
        r = self.radius(t)
        return (x + self.length * (t - .5), y + r * cos(theta), z + r * sin(theta))

    def normal(self, theta):
        if type(theta) not in (int, float) or not isfinite(theta):
            raise ObliqueTubeError('theta must be finite')
        return _scene_unit((-self.slope, cos(theta), sin(theta)))


@dataclass(frozen=True)
class ObliqueTubeBudget:
    max_strips: int = 48
    max_commands: int = 1200
    max_shapes: int = 56

    def __post_init__(self):
        for key in self.__dataclass_fields__:
            value = getattr(self, key)
            if type(value) is not int or not 1 <= value <= getattr(type(self), key):
                raise ObliqueTubeError(f'{key} must be a positive int no greater than default')
        if self.max_strips < 4:
            raise ObliqueTubeError('max_strips must be >=4')


@dataclass(frozen=True)
class ObliqueTubeTolerance:
    max_arc_degrees: float = 8.

    def __post_init__(self):
        number(self.max_arc_degrees, 'max_arc_degrees', 1., 20.)


@dataclass(frozen=True)
class TubeLayer:
    role: str
    commands: tuple
    fill: object
    stroke: object = None
    stroke_width: float = 0.
    interval: tuple = ()
    native_gradient_angle: int = 0
    control_displacement_bound_px: float = 0.


@dataclass(frozen=True)
class TubeGradient:
    angle: int
    stops: tuple


@dataclass(frozen=True)
class PreparedObliqueTube:
    tube: ObliqueTube
    camera: Camera
    style: SurfaceStyle
    tolerance: ObliqueTubeTolerance
    budget: ObliqueTubeBudget
    theta_visible: tuple
    near_end: int
    layers: tuple
    bounds: tuple
    evidence: tuple

    @property
    def shape_count(self):
        return len(self.layers)

    @property
    def path_commands(self):
        return sum(len(layer.commands) for layer in self.layers)

    def record(self):
        return {'protocol': 'analytic_oblique_tube_vector_v1', **asdict(self),
                'shape_count': self.shape_count, 'path_commands': self.path_commands,
                'limits': ('opaque_convex_linear_radius_frustum_only', 'finite_orthographic_camera_only',
                           'native_cubic_circle_arc_approximation', 'sampled_projected_ring_mesh_error_is_measured_not_global_bound',
                           'native_gradient_RGB_model_not_PowerPoint_pixel_calibration',
                           'no_transparency_general_sweep_perspective_or_self_occlusion')}


def _project(camera, point):
    projected = camera.project(point)
    if projected is None:
        raise ObliqueTubeError('orthographic projection unexpectedly clipped')
    return projected[:2]


def _theta_point(tube, camera, t, theta):
    return _project(camera, tube.point(t, theta))


def _arc_controls(tube, camera, t, a, b):
    """One affine image of a circular arc cubic; caller limits the angle span."""
    delta = b - a
    k = 4. / 3. * tan(delta / 4.)
    r = tube.radius(t)
    x, y, z = tube.center
    cx = x + tube.length * (t - .5)
    p0 = _project(camera, (cx, y + r*cos(a), z + r*sin(a)))
    p3 = _project(camera, (cx, y + r*cos(b), z + r*sin(b)))
    c1 = _project(camera, (cx, y + r*(cos(a)-k*sin(a)), z + r*(sin(a)+k*cos(a))))
    c2 = _project(camera, (cx, y + r*(cos(b)+k*sin(b)), z + r*(sin(b)-k*cos(b))))
    return p0, c1, c2, p3


def _arc_commands(tube, camera, t, start, stop, tolerance):
    radius = tube.radius(t)
    # Small-arc radial error is assessed against dense samples after creation;
    # this angle cap bounds the standard circular-arc cubic approximation.
    max_delta = tolerance.max_arc_degrees*pi/180.
    count = max(1, int(abs(stop-start)/max_delta + .999999999))
    result = []
    for index in range(count):
        a = start + (stop-start)*index/count
        b = start + (stop-start)*(index+1)/count
        p0,c1,c2,p3 = _arc_controls(tube,camera,t,a,b)
        result.append(('C',*c1,*c2,*p3))
    return tuple(result)


def _ellipse_commands(tube, camera, t, tolerance):
    max_delta=tolerance.max_arc_degrees*pi/180.
    count=ceil(2*pi/max_delta)
    arcs=[]
    for index in range(count):
        a=2*pi*index/count;b=2*pi*(index+1)/count
        _,c1,c2,p3=_arc_controls(tube,camera,t,a,b)
        arcs.append(('C',*c1,*c2,*p3))
    start=_theta_point(tube,camera,t,0.)
    return (('M',*start),*arcs,('Z',))


def _bounds(commands):
    points=[tuple(row[i:i+2]) for row in commands for i in range(1,len(row),2)]
    return min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)


def _native(commands):
    points=tuple(tuple(row[i:i+2]) for row in commands for i in range(1,len(row),2))
    x0=min(p[0] for p in points);y0=min(p[1] for p in points)
    w=max(max(p[0] for p in points)-x0,.1);h=max(max(p[1] for p in points)-y0,.1)
    for value in (x0,y0,x0+w,y0+h):_scene_emu(value)
    ox,oy=_scene_emu(x0)/10160,_scene_emu(y0)/10160
    ex,ey=_scene_emu(w,True)/10160,_scene_emu(h,True)/10160
    def encode(point):
        return (ox+round((point[0]-x0)*1000)*ex/round(w*1000),
                oy+round((point[1]-y0)*1000)*ey/round(h*1000))
    native=tuple((row[0],*sum(tuple(encode(tuple(row[i:i+2])) for i in range(1,len(row),2)),())) for row in commands)
    displacement=max(hypot(a-b,c-d) for (a,c),(b,d) in zip(points,tuple(tuple(row[i:i+2]) for row in native for i in range(1,len(row),2))))
    displacement+=64*ulp(max(abs(v) for p in points for v in p))
    return native,displacement


def _layer(role,commands,fill,stroke=None,width=0.,interval=(),angle=0):
    native,displacement=_native(commands)
    return TubeLayer(role,tuple(commands),fill,stroke,width,tuple(interval),angle,displacement)


def _color_gradient(tube,camera,style,theta_a,theta_b,axis):
    values=[]
    for fraction in (0.,.5,1.):
        theta=theta_a+(theta_b-theta_a)*fraction
        color=hex_rgb(shade(tube.normal(theta),camera.view_direction,style))
        values.append((round(fraction*100,4),color,100))
    p0=_theta_point(tube,camera,.5,theta_a)[axis]
    p1=_theta_point(tube,camera,.5,theta_b)[axis]
    if p1<p0:
        values=sorted(((100-position,color,alpha) for position,color,alpha in values),key=lambda row:row[0])
    return TubeGradient(0 if axis==0 else 90,tuple(values))


def prepare_oblique_tube(tube,camera,*,style=SurfaceStyle(),tolerance=ObliqueTubeTolerance(),budget=ObliqueTubeBudget()):
    if type(tube) is not ObliqueTube:raise ObliqueTubeError('tube must be exact ObliqueTube')
    if type(camera) is not Camera or camera.projection!='orthographic':raise ObliqueTubeError('tube requires an orthographic Camera')
    if type(style) is not SurfaceStyle or type(tolerance) is not ObliqueTubeTolerance or type(budget) is not ObliqueTubeBudget:
        raise ObliqueTubeError('style/tolerance/budget type invalid')
    az=radians(camera.azimuth);el=radians(camera.elevation)
    view=(sin(az)*cos(el),sin(el),cos(az)*cos(el))
    radial=hypot(view[1],view[2])
    if radial<=1e-6 or hypot(cos(az),sin(az)*sin(el))<=.02:
        raise ObliqueTubeError('camera is axial or has collapsed projected axis')
    if abs(view[0])<=.04:
        raise ObliqueTubeError('viewed end face is edge-on; finite oblique end face required')
    threshold=tube.slope*view[0]
    ratio=threshold/radial
    if not -1.<ratio<1.:
        raise ObliqueTubeError('camera sees no stable lateral silhouette for this taper')
    center_theta=atan2(view[2],view[1]);half=acos(ratio)
    theta_low=center_theta-half;theta_high=center_theta+half
    near_end=1 if view[0]>0 else 0
    for t in (0.,1.):
        ring=_ellipse_commands(tube,camera,t,tolerance);box=_bounds(ring)
        if box[2]-box[0]<.1 or box[3]-box[1]<.1:
            raise ObliqueTubeError('projected end ellipse collapses below native extent')
    arc_count=max(1,int((theta_high-theta_low)/(tolerance.max_arc_degrees*pi/180.)+.999999999))
    if arc_count>budget.max_strips:raise ObliqueTubeBudgetError('angular strip budget exceeded')
    layers=[]
    # Only the front-facing end disk is visible on a convex opaque frustum.
    cap_color=hex_rgb(shade((1. if near_end==1 else -1.,0.,0.),camera.view_direction,style))
    angular_axis=0 if abs(_theta_point(tube,camera,.5,theta_high)[0]-_theta_point(tube,camera,.5,theta_low)[0]) >= abs(_theta_point(tube,camera,.5,theta_high)[1]-_theta_point(tube,camera,.5,theta_low)[1]) else 1
    p00=_theta_point(tube,camera,0.,theta_low);p10=_theta_point(tube,camera,1.,theta_low)
    p11=_theta_point(tube,camera,1.,theta_high);p01=_theta_point(tube,camera,0.,theta_high)
    silhouette=(('M',*p00),('L',*p10),*_arc_commands(tube,camera,1.,theta_low,theta_high,tolerance),
                ('L',*p01),*_arc_commands(tube,camera,0.,theta_high,theta_low,tolerance),('Z',))
    underlay=hex_rgb(tuple(channel*(1. if style.mode=='flat' else style.ambient) for channel in rgb(style.base)))
    layers.append(_layer('lateral-underlay',silhouette,
        TubeGradient(0,((0,underlay,100),(100,underlay,100))),None,0.,(0.,1.),0))
    for index in range(arc_count):
        a=theta_low+(theta_high-theta_low)*index/arc_count
        b=theta_low+(theta_high-theta_low)*(index+1)/arc_count
        # Generator edges are exactly linear in t for an affine radius profile.
        p00=_theta_point(tube,camera,0.,a);p10=_theta_point(tube,camera,1.,a)
        p11=_theta_point(tube,camera,1.,b);p01=_theta_point(tube,camera,0.,b)
        commands=(('M',*p00),('L',*p10),*_arc_commands(tube,camera,1.,a,b,tolerance),
                  ('L',*p01),*_arc_commands(tube,camera,0.,b,a,tolerance),('Z',))
        fill=_color_gradient(tube,camera,style,a,b,angular_axis)
        layers.append(_layer(f'lateral-gradient-{index+1:02d}',commands,fill,
                             None,0.,(a,b),fill.angle))
    ellipse=_ellipse_commands(tube,camera,near_end,tolerance)
    layers.append(_layer('near-end-face',ellipse,TubeGradient(0,((0,cap_color,100),(100,cap_color,100))),
                         style.base,style.edge_width,(near_end,near_end),0))
    if len(layers)>budget.max_shapes:raise ObliqueTubeBudgetError('tube shape budget exceeded')
    command_count=sum(len(layer.commands) for layer in layers)
    if command_count>budget.max_commands:raise ObliqueTubeBudgetError('tube path-command budget exceeded')
    points=[tuple(row[i:i+2]) for layer in layers for row in layer.commands for i in range(1,len(row),2)]
    bounds=(min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points))
    evidence=(('projection','affine orthographic Camera.project'),('side_silhouette','normal dot view=0; analytic tangent generators'),
        ('theta_visible',(theta_low,theta_high)),('near_end',near_end),('arc_cubic_max_span_degrees',tolerance.max_arc_degrees),
        ('native_control_displacement_bound_px',max(layer.control_displacement_bound_px for layer in layers)),
        ('same-contour_underlay','ambient/base fill behind independent angular viewports; no padding'),
        ('shape_count',len(layers)),('path_commands',command_count),('shading','per-strip native linear DrawingML RGB approximation'),
        ('self_occlusion','convex linear-radius frustum only; no general visibility'))
    prepared=PreparedObliqueTube(tube,camera,style,tolerance,budget,(theta_low,theta_high),near_end,tuple(layers),bounds,evidence)
    return prepared


def _validate_prepared(prepared):
    if type(prepared) is not PreparedObliqueTube:raise ObliqueTubeError('prepared must be exact PreparedObliqueTube')
    if type(prepared.budget) is not ObliqueTubeBudget:raise ObliqueTubeError('prepared budget type invalid')
    budget=ObliqueTubeBudget(**asdict(prepared.budget))
    if type(prepared.layers) is not tuple or len(prepared.layers)>budget.max_shapes:
        raise ObliqueTubeBudgetError('invalid prepared layer tuple/shape budget')
    command_count=0
    for layer in prepared.layers:
        if type(layer) is not TubeLayer or type(layer.commands) is not tuple or type(layer.fill) is not TubeGradient:
            raise ObliqueTubeError('prepared layers/commands/gradients must have exact immutable types')
        if type(layer.fill.stops) is not tuple or len(layer.fill.stops)>3:
            raise ObliqueTubeBudgetError('prepared gradient stop budget exceeded')
        command_count+=len(layer.commands)
        if command_count>budget.max_commands:raise ObliqueTubeBudgetError('prepared command budget exceeded')
    expected=prepare_oblique_tube(prepared.tube,prepared.camera,style=prepared.style,tolerance=prepared.tolerance,budget=budget)
    if prepared!=expected:raise ObliqueTubeError('prepared tube differs from deterministic preparation replay')


def emit_oblique_tube(canvas,name,prepared):
    _scene_name(name,'tube name');_validate_prepared(prepared)
    from pptx_primitives import gradient
    from edit_native import set_semantic_metadata
    tree=canvas.slide.shapes._spTree;existing=set(tree)
    try:
        shapes=[]
        for index,layer in enumerate(prepared.layers):
            shape=canvas.path(f'{name} / {layer.role} {index}',list(layer.commands),
                gradient(layer.fill.stops,layer.fill.angle),
                layer.stroke,layer.stroke_width)
            set_semantic_metadata(shape,{'role':layer.role,'surface_family':'ObliqueTube','parameter_interval':layer.interval})
            shapes.append(shape)
        group=canvas.group(name,shapes)
        set_semantic_metadata(group,{'role':'analytic_oblique_tube','protocol':'analytic_oblique_tube_vector_v1',
            'near_end':prepared.near_end,'shape_count':prepared.shape_count})
        return group
    except Exception:
        for element in list(tree):
            if element not in existing:tree.remove(element)
        raise


def draw_oblique_tube(canvas,name,tube,camera,**options):
    return emit_oblique_tube(canvas,name,prepare_oblique_tube(tube,camera,**options))
