# SPDX-License-Identifier: MIT
"""Editable orthographic oblique views of a straight circular frustum.

This is a finite illustration compiler for a convex, opaque, linearly tapered
surface of revolution. It derives the two analytic tangent generators from
the camera direction, approximates projected circular arcs by native cubics,
and shades narrow front-side strips with native DrawingML gradients. It is not
a general sweep, visibility solver, transparent material, or ray tracer.
"""
from dataclasses import asdict, dataclass
from math import acos, asin, atan2, ceil, cos, hypot, isfinite, pi, radians, sin, tan, ulp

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


def prepare_oblique_tube(tube,camera,*,style=SurfaceStyle(),tolerance=ObliqueTubeTolerance(),budget=ObliqueTubeBudget(),color_mode='legacy',shared_options=None):
    if color_mode=='shared':
        return _prepare_shared(tube,camera,style,tolerance,budget,SharedTubeOptions() if shared_options is None else shared_options)
    if color_mode!='legacy' or shared_options is not None:raise ObliqueTubeError('color_mode must be legacy/shared; shared_options requires shared mode')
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
    if type(prepared) is PreparedSharedObliqueTube:
        return _validate_shared(prepared)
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
        if type(prepared) is PreparedSharedObliqueTube:
            set_semantic_metadata(group,{'role':'analytic_oblique_tube','protocol':'analytic_oblique_shared_field_v1',
                'near_end':prepared.near_end,'shape_count':prepared.shape_count,'gradient_stops':prepared.gradient_stops})
        return group
    except Exception:
        for element in list(tree):
            if element not in existing:tree.remove(element)
        raise


def draw_oblique_tube(canvas,name,tube,camera,**options):
    return emit_oblique_tube(canvas,name,prepare_oblique_tube(tube,camera,**options))


@dataclass(frozen=True)
class SharedTubeOptions:
    max_patches: int=48
    max_stops: int=33
    max_total_stops: int=512
    max_samples: int=500000
    max_model_error: float=12.
    max_rms_error: float=3.
    max_seam_error: float=2.
    ramp_error: float=1.

    def __post_init__(self):
        for key,low,cap in (('max_patches',2,48),('max_stops',4,33),('max_total_stops',8,512),('max_samples',1,500000)):
            value=getattr(self,key)
            if type(value) is not int or not low<=value<=cap:raise ObliqueTubeBudgetError(key+' outside shared field cap')
        for key,low,cap in (('max_model_error',.5,12),('max_rms_error',.5,3),('max_seam_error',.01,2),('ramp_error',.5,1)):
            number(getattr(self,key),key,low,cap)


@dataclass(frozen=True)
class PreparedSharedObliqueTube(PreparedObliqueTube):
    options: SharedTubeOptions
    color_fields: tuple
    shared_knots: tuple
    sample_work: int

    @property
    def shape_count(self):return len(self.layers)+1

    @property
    def gradient_stops(self):return sum(len(layer.fill.stops) for layer in self.layers)

    def record(self):
        return {'protocol':'analytic_oblique_shared_field_v1',**asdict(self),'shape_count':self.shape_count,
            'path_commands':self.path_commands,'gradient_stops':self.gradient_stops,
            'limits':('opaque_linear_frustum_orthographic_only','sampled_encoded_RGB_model_not_Office_pixels',
                      'independent_native_viewports_can_retain_antialias_seams','no_gamma_or_renderer_calibration')}


def _prepare_shared(tube,camera,style,tolerance,budget,options):
    from native_color_field import FieldBudget,ColorFieldBudgetError,fit_ramp,compile_field,native_frame,affine_from_vertices
    if type(options) is not SharedTubeOptions:raise ObliqueTubeError('exact SharedTubeOptions required')
    options=SharedTubeOptions(**asdict(options))
    if type(tube) is not ObliqueTube or type(camera) is not Camera or camera.projection!='orthographic' or type(style) is not SurfaceStyle or type(tolerance) is not ObliqueTubeTolerance or type(budget) is not ObliqueTubeBudget:
        raise ObliqueTubeError('shared field requires exact supported tube/camera/style/tolerance/budget')
    ObliqueTube(**asdict(tube));Camera(**asdict(camera));SurfaceStyle(**asdict(style));ObliqueTubeTolerance(**asdict(tolerance));ObliqueTubeBudget(**asdict(budget))
    view=camera.view_direction;radial=hypot(view[1],view[2]);az,el=radians(camera.azimuth),radians(camera.elevation)
    if radial<=1e-6 or hypot(cos(az),sin(az)*sin(el))<=.02 or abs(view[0])<=.04:
        raise ObliqueTubeError('shared field camera is axial/collapsed or end face is edge-on')
    ratio=tube.slope*view[0]/radial
    if not -1<ratio<1:raise ObliqueTubeError('shared field has no stable lateral silhouette')
    mid=atan2(view[2],view[1]);half=acos(ratio);low,high=mid-half,mid+half;near=1 if view[0]>0 else 0
    for t in (0.,1.):
        box=_bounds(_ellipse_commands(tube,camera,t,tolerance))
        if min(box[2]-box[0],box[3]-box[1])<.1:raise ObliqueTubeError('shared field end ellipse below native extent')
    p00,p10,p01=(_theta_point(tube,camera,t,theta) for t,theta in ((0.,low),(1.,low),(0.,high)))
    silhouette=(('M',*p00),('L',*p10),*_arc_commands(tube,camera,1.,low,high,tolerance),
                ('L',*p01),*_arc_commands(tube,camera,0.,high,low,tolerance),('Z',))
    underlay=hex_rgb(tuple(v*(1 if style.mode=='flat' else style.ambient) for v in rgb(style.base)))
    background=_layer('lateral-underlay',silhouette,TubeGradient(0,((0,underlay,100),(100,underlay,100))),interval=(0.,1.))
    cap_color=hex_rgb(shade((1. if near==1 else -1.,0.,0.),view,style))
    cap=_layer('near-end-face',_ellipse_commands(tube,camera,near,tolerance),TubeGradient(0,((0,cap_color,100),(100,cap_color,100))),style.base,style.edge_width,(near,near))
    work=0;colors={}
    def charge():
        nonlocal work
        work+=1
        if work>options.max_samples:raise ObliqueTubeBudgetError('shared color sample budget exceeded')
    def color(theta):
        charge()
        if theta not in colors:colors[theta]=hex_rgb(shade(tube.normal(theta),camera.view_direction,style))
        return rgb(colors[theta])
    field_budget=FieldBudget(max_stops=options.max_stops,max_knots=options.max_stops-2)
    def make_fill(commands,field,ramp):
        fill=compile_field(field,ramp,native_frame(commands),budget=field_budget)
        return fill
    def layer(commands,fill,role,interval):
        return _layer(role,commands,TubeGradient(fill.angle,fill.drawing_stops()),interval=interval,angle=fill.angle)
    def point(t,theta):return _theta_point(tube,camera,t,theta)
    def cross(a,b):return a[0]*b[1]-a[1]*b[0]
    def sub(a,b):return a[0]-b[0],a[1]-b[1]
    def sample(interval,fields):
        a,b=interval;p00,p10,p11=point(0,a),point(1,a),point(1,b)
        orientation=cross(sub(p11,p00),sub(p10,p00));worst=total=0.;count=0
        for i in range(25):
            t=i/24
            for j in range(25):
                theta=a+(b-a)*j/24;p=point(t,theta);charge()
                index=0 if len(fields)==1 or cross(sub(p11,p00),sub(p,p00))*orientation>=0 else 1
                expected=shade(tube.normal(theta),camera.view_direction,style);actual=fields[index].color(p)
                error=max(abs(x-y) for x,y in zip(actual,expected));worst=max(worst,error);total+=error*error;count+=1
        return worst,total/count
    def band(a,b):
        p00,p10,p11,p01=point(0,a),point(1,a),point(1,b),point(0,b)
        commands_a=(('M',*p00),('L',*p10),*_arc_commands(tube,camera,1.,a,b,tolerance),('Z',))
        commands_b=(('M',*p00),('L',*p11),('L',*p01),*_arc_commands(tube,camera,0.,b,a,tolerance),('Z',))
        ramp=fit_ramp(color,(a,b),error=options.ramp_error,budget=field_budget,charge=charge)
        fields=(make_fill(commands_a,affine_from_vertices((p00,p10,p11),(a,a,b)),ramp),
                make_fill(commands_b,affine_from_vertices((p00,p11,p01),(a,b,b)),ramp))
        measurement=sample((a,b),fields)
        return (a,b,(commands_a,commands_b),fields,measurement)
    constant=tube.radius_start==tube.radius_end
    if constant:
        # Transverse coordinate is sin(theta-mid): exactly independent of the
        # projected cylinder axis. One whole curved path, no strip seams.
        mid=(low+high)/2
        field=affine_from_vertices((point(0,low),point(1,low),point(1,high)),(-1.,-1.,1.))
        def cylinder_band(a,b):
            ramp=fit_ramp(lambda u:color(mid+asin(max(-1.,min(1.,u)))),
                          (sin(a-mid),sin(b-mid)),error=options.ramp_error,budget=field_budget,charge=charge)
            if a==low and b==high:path=background.commands
            else:
                path=(('M',*point(0,a)),('L',*point(1,a)),*_arc_commands(tube,camera,1.,a,b,tolerance),
                      ('L',*point(0,b)),*_arc_commands(tube,camera,0.,b,a,tolerance),('Z',))
            fill=make_fill(path,field,ramp)
            return (a,b,(path,),(fill,),sample((a,b),(fill,)))
        maker=cylinder_band;units=1;initial=1
    else:
        maker=band;units=2;initial=min(6,options.max_patches//2,budget.max_strips//2)
    stop_limited=0
    def attempt(a,b):
        nonlocal stop_limited
        try:return maker(a,b)
        except ColorFieldBudgetError as error:
            if 'knot cap' not in str(error) and 'stop cap' not in str(error):raise
            stop_limited+=1
            # Stop refinement has exhausted its finite cap. Spatial refinement
            # is the next explicit option, still charged to the same budgets.
            return (a,b,(),(),(float('inf'),float('inf')))
    blocks=[attempt(low+(high-low)*i/initial,low+(high-low)*(i+1)/initial) for i in range(initial)]
    while True:
        worst=max(b[4][0] for b in blocks)
        rms=(sum(b[4][1]*(b[1]-b[0]) for b in blocks)/(high-low))**.5
        if worst<=options.max_model_error*.85 and rms<=options.max_rms_error*.85:break
        if units*(len(blocks)+1)>min(options.max_patches,budget.max_strips):
            raise ObliqueTubeBudgetError(f'shared patch cap cannot meet encoded color target: max={worst:.6g}, rms={rms:.6g}, patches={units*len(blocks)}')
        index=max(range(len(blocks)),key=lambda i:(blocks[i][4][0],blocks[i][1]-blocks[i][0],-i))
        a,b,*_=blocks.pop(index);middle=(a+b)/2;blocks[index:index]=[attempt(a,middle),attempt(middle,b)]
    fields=[];layers=[background];seam=0.;worst_location=()
    def seam_line(a,b,left,right):
        nonlocal seam,worst_location
        for i in range(65):
            charge();f=i/64;p=(a[0]+f*(b[0]-a[0]),a[1]+f*(b[1]-a[1]))
            error=max(abs(x-y) for x,y in zip(left.color(p),right.color(p)))
            if error>seam:seam=error;worst_location=p
    for i,block in enumerate(blocks):
        a,b,commands,local,_=block
        for j,(path,fill) in enumerate(zip(commands,local)):
            layers.append(layer(path,fill,f'shared-field-{i+1:02d}-{j+1}',(a,b,j)));fields.append(fill)
        if len(local)==2:seam_line(point(0,a),point(1,b),local[0],local[1])
        if i:seam_line(point(0,a),point(1,a),blocks[i-1][3][-1],local[0])
    layers.append(cap);layers=tuple(layers)
    count=len(fields);stops=sum(len(l.fill.stops) for l in layers);commands=sum(len(l.commands) for l in layers)
    if count>min(options.max_patches,budget.max_strips) or len(layers)+1>budget.max_shapes or commands>budget.max_commands or stops>options.max_total_stops:
        raise ObliqueTubeBudgetError(f'shared native aggregate cap exceeded: patches={count}, shapes={len(layers)+1}, commands={commands}, stops={stops}')
    worst=max(b[4][0] for b in blocks);rms=(sum(b[4][1]*(b[1]-b[0]) for b in blocks)/(high-low))**.5
    if worst>options.max_model_error or rms>options.max_rms_error or seam>options.max_seam_error:
        raise ObliqueTubeError(f'shared encoded target not met: max={worst:.6g}, rms={rms:.6g}, seam={seam:.6g}')
    points=[tuple(row[i:i+2]) for l in layers for row in l.commands for i in range(1,len(row),2)]
    bounds=(min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points))
    evidence=(('projection','affine orthographic Camera.project'),('side_silhouette','normal dot view=0; analytic tangent generators'),
        ('theta_visible',(low,high)),('near_end',near),('arc_cubic_max_span_degrees',tolerance.max_arc_degrees),
        ('native_control_displacement_bound_px',max(l.control_displacement_bound_px for l in layers)),
        ('color_mode','shared'),('encoded_model_max_RGB',worst),('encoded_model_RMS_RGB',rms),
        ('encoded_shared_boundary_RGB',seam),('worst_seam_page_point',worst_location),('shared_color_patches',count),
        ('exact_shapes_including_group',len(layers)+1),('exact_gradient_stops',stops),('shared_sample_work',work),
        ('stop_cap_spatial_refinements',stop_limited),
        ('field_construction','whole affine transverse cylinder or C0 source-angle curved triangles'),
        ('measured_scope','finite encoded RGB model only; PowerPoint pixels uncalibrated'))
    used_knots=tuple(sorted(set(knot for fill in fields for knot in fill.ramp.knots)))
    return PreparedSharedObliqueTube(tube,camera,style,tolerance,budget,(low,high),near,layers,bounds,
        evidence,options,tuple(fields),used_knots,work)


def _validate_shared(prepared):
    from dataclasses import fields,is_dataclass
    if type(prepared.options) is not SharedTubeOptions or type(prepared.layers) is not tuple or type(prepared.color_fields) is not tuple:
        raise ObliqueTubeError('invalid immutable shared plan')
    options=SharedTubeOptions(**asdict(prepared.options))
    if len(prepared.layers)>options.max_patches+2 or len(prepared.color_fields)>options.max_patches or type(prepared.shared_knots) is not tuple or len(prepared.shared_knots)>options.max_samples:
        raise ObliqueTubeBudgetError('shared prepared collection cap exceeded')
    stops=commands=0
    for layer in prepared.layers:
        if type(layer) is not TubeLayer or type(layer.commands) is not tuple or type(layer.fill) is not TubeGradient or type(layer.fill.stops) is not tuple:
            raise ObliqueTubeError('shared immutable layer payload invalid')
        stops+=len(layer.fill.stops);commands+=len(layer.commands)
        if stops>options.max_total_stops or commands>1200 or len(layer.fill.stops)>options.max_stops:
            raise ObliqueTubeBudgetError('shared prepared native cost cap exceeded')
    expected=prepare_oblique_tube(prepared.tube,prepared.camera,style=prepared.style,tolerance=prepared.tolerance,
        budget=prepared.budget,color_mode='shared',shared_options=options)
    def same(a,b):
        if type(a) is not type(b):return False
        if is_dataclass(b):return all(same(getattr(a,f.name),getattr(b,f.name)) for f in fields(b))
        if type(b) is tuple:return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
        return a==b
    if not same(prepared,expected):raise ObliqueTubeError('shared plan differs from deterministic preparation replay')
