# SPDX-License-Identifier: MIT
"""Analytic side-on revolution bodies and injective bent ribbon surfaces.

Retains exact projected cubic boundaries, adaptively samples them using the
existing path kernel, and fits a finite native gradient field. Geometry and
sampled shading error are separate. No arbitrary mesh reconstruction, CSG,
transparent composition or general surface visibility is implied.
"""
from dataclasses import asdict,dataclass
from itertools import islice
from math import cos,hypot,isfinite,pi,sqrt,ulp

from path_geometry import flatten_path,path_bounds,PathBudgetError,_roots
from spatial_geometry import Camera,_scene_emu,_scene_name,_vector,_scene_unit
from surface_shading import SurfaceStyle,number,shade,hex_rgb,rgb,interpolate,gradient_stops


class SurfaceError(ValueError):pass
class SurfaceBudgetError(SurfaceError):pass


def _bounded(values,n,label):
    try:result=tuple(islice(iter(values),n+1))
    except TypeError as error:raise SurfaceError(label+' must be a bounded iterable') from error
    if len(result)!=n:raise SurfaceError(label+f' requires exactly {n} values')
    return result


def _point(value):
    point=_vector(_bounded(value,3,'point'),3,'point')
    if any(abs(v)>1e5 for v in point):raise SurfaceError('surface model coordinates exceed +/-1e5')
    return point


def _parameters(t,v=0):
    number(t,'surface t',0,1);number(v,'surface v',-1,1)


def _mix(a,b,t):return tuple(x+t*(y-x) for x,y in zip(a,b))


def _value(controls,t):
    current=controls
    while len(current)>1:current=tuple(_mix(a,b,t) for a,b in zip(current,current[1:]))
    return current[0]


def _derivative(controls,t):return _value(tuple(tuple(3*(y-x) for x,y in zip(a,b)) for a,b in zip(controls,controls[1:])),t)


def _split(controls,t):
    levels=[controls]
    while len(levels[-1])>1:levels.append(tuple(_mix(a,b,t) for a,b in zip(levels[-1],levels[-1][1:])))
    return tuple(level[0] for level in levels),tuple(level[-1] for level in reversed(levels))


def _part(controls,a,b):
    left=_split(controls,b)[0]
    return _split(left,a/b)[1] if a else left


@dataclass(frozen=True)
class RadiusTube:
    """X-axis solid revolution body, r(t) cubic, x(t) linear; side view only.

    Positive radius controls certify no pinches. End disks are edge-on in
    this domain: no ellipse, bore/interior or transparent-wall claim.
    """
    length: float
    radii: tuple
    center: tuple = (0,0,0)

    def __post_init__(self):
        number(self.length,'length',1e-6,1e5)
        radii=_bounded(self.radii,4,'radius controls')
        for r in radii:number(r,'radius',1e-6,1e4)
        object.__setattr__(self,'radii',tuple(float(r) for r in radii));object.__setattr__(self,'center',_point(self.center))
    def radius(self,t):
        _parameters(t);return _value(tuple((r,) for r in self.radii),t)[0]
    def point(self,t,v):
        _parameters(t,v)
        x,y,z=self.center;r=self.radius(t)
        return (x+self.length*(t-.5),y+r*v,z+r*sqrt(max(0.,1-v*v)))
    def normal(self,t,v):
        _parameters(t,v)
        dr=_derivative(tuple((r,) for r in self.radii),t)[0]/self.length
        return _scene_unit((-dr,v,sqrt(max(0.,1-v*v))))
    def boundary(self,v):
        _parameters(0,v)
        x,y,z=self.center
        return tuple((x+self.length*(i/3-.5),y+v*r,z) for i,r in enumerate(self.radii))


@dataclass(frozen=True)
class BentRibbon:
    """Cubic centerline in an XZ plane, extruded along Y; zero thickness.

    Projected X derivative must be strictly positive in its Bernstein
    controls, certifying injectivity and a front-facing ruled surface.
    """
    controls: tuple
    width: float

    def __post_init__(self):
        points=tuple(_point(p) for p in _bounded(self.controls,4,'centerline controls'))
        if any(p[1]!=points[0][1] for p in points):raise SurfaceError('ribbon centerline must lie in a constant-Y XZ plane')
        number(self.width,'width',1e-6,1e4);object.__setattr__(self,'controls',points)
    def point(self,t,v):
        _parameters(t,v)
        x,y,z=_value(self.controls,t);return x,y+v*self.width/2,z
    def normal(self,t,v):
        _parameters(t,v)
        dx,_,dz=_derivative(self.controls,t);return _scene_unit((-dz,0,dx))
    def boundary(self,v):
        _parameters(0,v);return tuple((x,y+v*self.width/2,z) for x,y,z in self.controls)


@dataclass(frozen=True)
class SurfaceTolerance:
    screen_px: float = .12
    shade_rgb: float = 28.
    seam_rgb: float = 28.
    def __post_init__(self):
        number(self.screen_px,'screen_px',.002,2)
        number(self.shade_rgb,'shade_rgb',1,128);number(self.seam_rgb,'seam_rgb',1,128)


@dataclass(frozen=True)
class SurfaceBudget:
    max_patches: int = 64
    max_stops: int = 33
    max_work: int = 500000
    max_points: int = 20000
    max_subdivisions: int = 16000
    max_depth: int = 16
    max_commands: int = 2000
    max_shapes: int = 128
    def __post_init__(self):
        for key in self.__dataclass_fields__:
            v=getattr(self,key)
            if type(v) is not int or not 1<=v<=getattr(type(self),key):raise ValueError(key+' must be a positive int no greater than default')
        if self.max_stops<2:raise ValueError('max_stops must be >=2')


@dataclass(frozen=True)
class SurfacePatch:
    role: str
    interval: tuple
    commands: tuple
    native_commands: tuple
    viewport: tuple  # Native page x,y,width,height; from the unchanged Canvas.
    color: str
    stops: tuple = ()
    angle: int = 0
    stroke: object = None
    stroke_width: float = 0.
    control_displacement_bound_px: float = 0.


@dataclass(frozen=True)
class PreparedSurface:
    surface: object
    camera: Camera
    style: SurfaceStyle
    tolerance: SurfaceTolerance
    budget: SurfaceBudget
    patches: tuple
    outline_commands: tuple
    section_parameters: tuple
    bounds: tuple
    evidence: tuple
    @property
    def shape_count(self):return 1+len(self.patches)
    @property
    def path_commands(self):return sum(len(p.commands) for p in self.patches)
    def record(self):
        return {'protocol':'analytic_surface_vector_v1','family':type(self.surface).__name__,**asdict(self),
            'shape_count':self.shape_count,'path_commands':self.path_commands,
            'limits':('fixed_orthographic_view','side_on_revolution_or_injective_zero_thickness_ribbon',
                'sampled_RGB_shader_error_not_global_bound_or_Office_pixel_color',
                'finite_gradient_patches_not_general_visibility_CSG_or_optics',
                'independent_native_viewports_can_have_subpixel_seams_PowerPoint_check_required')}


class _Work:
    def __init__(self,budget):self.budget=budget;self.work=0;self.points=0;self.subdivisions=0
    def use(self,count=1):
        self.work+=count
        if self.work>self.budget.max_work:raise SurfaceBudgetError('surface shading/sampling work budget exceeded')
    def flatten(self,commands,tolerance):
        if self.points>=self.budget.max_points:raise SurfaceBudgetError('surface point budget exceeded')
        try:result=flatten_path(commands,tolerance=tolerance,max_points=self.budget.max_points-self.points,
                max_subdivisions=max(0,self.budget.max_subdivisions-self.subdivisions),max_depth=self.budget.max_depth)
        except PathBudgetError as error:raise SurfaceBudgetError(str(error)) from error
        self.points+=result.point_count;self.subdivisions+=result.subdivisions
        return result


def _commands(top,bottom):
    return (('M',*top[0]),('C',*sum(top[1:],())),('L',*bottom[-1]),
            ('C',*sum(tuple(reversed(bottom[:-1])),())),('Z',))


def _native(commands):
    points=tuple(tuple(row[i:i+2]) for row in commands for i in range(1,len(row),2))
    x=min(p[0] for p in points);y=min(p[1] for p in points)
    w=max(max(p[0] for p in points)-x,.1);h=max(max(p[1] for p in points)-y,.1)
    for v in (x,y,x+w,y+h):_scene_emu(v)
    ox,oy=_scene_emu(x)/10160,_scene_emu(y)/10160
    ex,ey=_scene_emu(w,True)/10160,_scene_emu(h,True)/10160
    def encode(p):return (ox+round((p[0]-x)*1000)*ex/round(w*1000),oy+round((p[1]-y)*1000)*ey/round(h*1000))
    native=tuple((row[0],*sum(tuple(encode(tuple(row[i:i+2])) for i in range(1,len(row),2)),())) for row in commands)
    displacement=max(hypot(a-b,c-d) for (a,c),(b,d) in zip(points,tuple(tuple(row[i:i+2]) for row in native for i in range(1,len(row),2))))
    displacement+=64*ulp(max(abs(v) for p in points for v in p))
    return native,(ox,oy,ex,ey),displacement


def _gradient_color(patch,point):
    if not patch.stops:return rgb(patch.color)
    x,y,w,h=patch.viewport;axis=0 if patch.angle==0 else 1
    return interpolate(patch.stops,(point[axis]-(x,y)[axis])/(w,h)[axis])


def prepare_surface(surface,camera,*,style=SurfaceStyle(),tolerance=SurfaceTolerance(),budget=SurfaceBudget()):
    """Prepare a frozen native vector plan without touching a Canvas."""
    if type(surface) not in (RadiusTube,BentRibbon):raise SurfaceError('surface requires RadiusTube/BentRibbon')
    if type(camera) is not Camera or camera.projection!='orthographic':raise SurfaceError('surface requires orthographic Camera')
    if type(style) is not SurfaceStyle or type(tolerance) is not SurfaceTolerance or type(budget) is not SurfaceBudget:
        raise SurfaceError('surface style/tolerance/budget type invalid')
    if isinstance(surface,RadiusTube) and (camera.azimuth!=0 or camera.elevation!=0):
        raise SurfaceError('RadiusTube requires side-on Camera azimuth=elevation=0; oblique end caps unsupported')
    top=tuple(camera.project(p)[:2] for p in surface.boundary(1))
    bottom=tuple(camera.project(p)[:2] for p in surface.boundary(-1))
    if any(not isfinite(v) or abs(v)>1e6 for p in top+bottom for v in p):raise SurfaceError('surface page controls exceed +/-1e6 px')
    if any(b[0]-a[0]<=.001 for a,b in zip(top,top[1:])):
        raise SurfaceError('projected centerline derivative must have strictly positive Bernstein controls; folded/cusp view rejected')
    if min(b[1]-a[1] for a,b in zip(top,bottom))<.1:raise SurfaceError('surface is back-facing/edge-on or below .1px projected width')
    outline=_commands(top,bottom);work=_Work(budget)
    flattened=work.flatten(outline,tolerance.screen_px/2);section=flattened.subpaths[0]
    area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(section.points,section.points[1:]))/2
    if not section.closed or area<=0:raise SurfaceError('surface outline closure/direction invalid')
    features=tuple(sorted(set(_roots(surface.radii) if isinstance(surface,RadiusTube) else _roots(tuple(p[2] for p in surface.controls)))))
    sections=tuple(sorted({0.,1.,*features,*(e.t0 for e in section.edges if e.command_index==1),*(e.t1 for e in section.edges if e.command_index==1)}))
    bound=max(p[0] for p in top+bottom)-min(p[0] for p in top+bottom)
    if bound<.1:raise SurfaceError('surface projected length below .1px')
    patches=[];measurements=[]
    def patch(role,interval,commands,color,stops=(),angle=0,stroke=None,width=0.):
        native,viewport,displacement=_native(commands)
        if displacement>tolerance.screen_px/2:raise SurfaceError('native control error exceeds screen tolerance allocation')
        return SurfacePatch(role,interval,commands,native,viewport,color,stops,angle,stroke,width,displacement)
    def make(a,b):
        work.use();commands=_commands(_part(top,a,b),_part(bottom,a,b));native,viewport,_=_native(commands)
        mid=(a+b)/2;axis=1 if isinstance(surface,RadiusTube) else 0
        def reference(position):
            work.use()
            if isinstance(surface,RadiusTube):
                y=viewport[1]+position*viewport[3]
                v=((camera.origin[1]-y)/camera.scale-surface.center[1])/surface.radius(mid)
                v=max(-1.,min(1.,v))
                return shade(surface.normal(mid,v),camera.view_direction,style)
            x=viewport[0]+position*viewport[2];lo,hi=a,b
            for _ in range(44):
                work.use();t=(lo+hi)/2
                if camera.project(surface.point(t,0))[0]<x:lo=t
                else:hi=t
            return shade(surface.normal((lo+hi)/2,0),camera.view_direction,style)
        if style.mode=='flat':stops=()
        else:
            try:stops=gradient_stops(reference,tolerance.shade_rgb*.18,budget.max_stops,work.use)
            except ValueError as error:raise SurfaceBudgetError(str(error)) from error
        result=patch('front-gradient' if stops else 'front-flat',(a,b),commands,style.base,stops,axis*90)
        worst=0.
        for i in range(13):
            t=a+(b-a)*i/12
            for j in range(33 if isinstance(surface,RadiusTube) else 3):
                work.use();v=cos(pi*j/32) if isinstance(surface,RadiusTube) else j-1
                actual=shade(surface.normal(t,v),camera.view_direction,style)
                estimated=_gradient_color(result,camera.project(surface.point(t,v))[:2])
                worst=max(worst,max(abs(x-y) for x,y in zip(actual,estimated)))
        return result,worst
    pending=[(0.,1.,0)]
    while pending:
        a,b,depth=pending.pop();candidate,error=make(a,b)
        if error>min(tolerance.shade_rgb*.8,tolerance.seam_rgb*.45):
            if depth>=budget.max_depth or len(patches)+len(pending)+2>budget.max_patches:
                raise SurfaceBudgetError('surface patch/depth budget cannot meet sampled shading tolerance')
            middle=(a+b)/2;pending.extend(((middle,b,depth+1),(a,middle,depth+1)))
        else:patches.append(candidate);measurements.append(error)
    patches.sort(key=lambda p:p.interval)
    seam=0.;seam_geometry=0.
    for left,right in zip(patches,patches[1:]):
        t=left.interval[1]
        for j in range(33):
            work.use();p=camera.project(surface.point(t,cos(pi*j/32)))[:2]
            seam=max(seam,max(abs(x-y) for x,y in zip(_gradient_color(left,p),_gradient_color(right,p))))
        # Paired native cut endpoints; no hidden geometry expansion.
        for a,b in ((left.native_commands[1][-2:],right.native_commands[0][1:]),
                    (left.native_commands[2][1:],right.native_commands[3][-2:])):
            seam_geometry=max(seam_geometry,hypot(a[0]-b[0],a[1]-b[1]))
    if seam>tolerance.seam_rgb:raise SurfaceError('adjacent gradient seam exceeds sampled RGB tolerance; refine or relax explicit style target')
    edge=hex_rgb(tuple(v*.45 for v in rgb(style.base)))
    underlay=patch('body-underlay',(0.,1.),outline,style.base if style.mode=='flat' else hex_rgb(tuple(v*style.ambient for v in rgb(style.base))))
    sides=(('M',*top[0]),('C',*sum(top[1:],())),('M',*bottom[0]),('C',*sum(bottom[1:],())))
    all_patches=(underlay,*patches,patch('side-outline',(0.,1.),sides,edge,stroke=edge,width=style.edge_width),
        *(patch(role,(t,t),(('M',*top[i]),('L',*bottom[i])),edge,stroke=edge,width=style.edge_width)
          for i,t,role in ((0,0.,'start-edge'),(-1,1.,'end-edge'))))
    for p in all_patches:
        if p.commands[-1][0]=='Z':
            native_flat=work.flatten(p.native_commands,tolerance.screen_px/2)
            points=native_flat.subpaths[0].points
            if sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]))<=0:
                raise SurfaceError('native surface patch collapses or changes direction')
    result=PreparedSurface(surface,camera,style,tolerance,budget,all_patches,outline,sections,path_bounds(outline),
        (('geometry','analytic projected cubics; no fitted surface'),('contour_chord_error_bound_px',flattened.max_error_bound),
         ('native_control_displacement_bound_px',max(p.control_displacement_bound_px for p in all_patches)),
         ('shade_rgb_measured',max(measurements)),('seam_rgb_measured',seam),('native_cut_endpoint_gap_measured_px',seam_geometry),
         ('gradient_regions',len(patches)),('gradient_stops',sum(len(p.stops) for p in patches)),
         ('critical_radius_or_centerline_height_parameters',features),
         ('sample_work',work.work),('sample_points',work.points),('subdivisions',work.subdivisions),
         ('ends','edge-on closed disks' if isinstance(surface,RadiusTube) else 'open edges of zero-thickness ruled sheet'),
         ('underlay','same analytic body, no padding; prevents white viewport seams, gaps still measured'),
         ('shading_error_kind','sampled_RGB_model_not_global_bound_or_Office_render')))
    if result.shape_count>budget.max_shapes:raise SurfaceBudgetError('surface shape budget exceeded')
    if result.path_commands>budget.max_commands:raise SurfaceBudgetError('surface path command budget exceeded')
    return result


def _validate_prepared(prepared):
    """Bound supplied costs, then replay every field before touching Canvas.

    Frozen dataclasses remain replaceable. Neither their type nor their
    recorded evidence establishes that a caller supplied a canonical plan.
    Replay uses the same finite preparation caps and compares the entire
    payload, including source, native paths, gradients, costs and evidence.
    """
    if type(prepared) is not PreparedSurface:raise SurfaceError('prepared must be exact PreparedSurface')
    if type(prepared.budget) is not SurfaceBudget:raise SurfaceError('prepared budget type invalid')
    budget=SurfaceBudget(**asdict(prepared.budget))
    if type(prepared.patches) is not tuple:raise SurfaceError('prepared patches must be immutable tuple')
    if 1+len(prepared.patches)>budget.max_shapes:raise SurfaceBudgetError('surface shape budget exceeded before emission')
    commands=0
    for patch in prepared.patches:
        if type(patch) is not SurfacePatch or type(patch.commands) is not tuple or type(patch.stops) is not tuple:
            raise SurfaceError('prepared patches/commands/stops must have exact immutable types')
        commands+=len(patch.commands)
        if commands>budget.max_commands:raise SurfaceBudgetError('surface path command budget exceeded before emission')
        if len(patch.stops)>budget.max_stops:raise SurfaceBudgetError('surface gradient stop budget exceeded before emission')
    # A canonical plan has one body, <=max_patches front regions and three
    # edge paths. This also bounds replay comparison of an altered payload.
    if len(prepared.patches)>budget.max_patches+4:
        raise SurfaceBudgetError('surface patch budget exceeded before emission')
    expected=prepare_surface(prepared.surface,prepared.camera,style=prepared.style,
        tolerance=prepared.tolerance,budget=budget)
    if prepared!=expected:raise SurfaceError('prepared surface differs from deterministic preparation replay')


def emit_surface(canvas,name,prepared):
    """Revalidate, then emit one native group without changing old objects."""
    _scene_name(name,'surface name')
    _validate_prepared(prepared)
    from pptx_primitives import gradient
    from edit_native import set_semantic_metadata
    tree=canvas.slide.shapes._spTree;existing=set(tree)
    try:
        shapes=[]
        for index,p in enumerate(prepared.patches):
            fill=None if p.stroke is not None else gradient([(position*100,color,100) for position,color in p.stops],p.angle) if p.stops else p.color
            shape=canvas.path(f'{name} / {p.role} {index}',list(p.commands),fill,p.stroke,p.stroke_width)
            set_semantic_metadata(shape,{'role':p.role,'surface_family':type(prepared.surface).__name__,'parameter_interval':p.interval})
            shapes.append(shape)
        group=canvas.group(name,shapes)
        set_semantic_metadata(group,{'role':'analytic_surface','protocol':'analytic_surface_vector_v1',
            'family':type(prepared.surface).__name__,'shape_count':prepared.shape_count})
        return group
    except Exception:
        for element in list(tree):
            if element not in existing:tree.remove(element)
        raise


def draw_surface(canvas,name,surface,camera,**options):return emit_surface(canvas,name,prepare_surface(surface,camera,**options))
