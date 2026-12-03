# SPDX-License-Identifier: MIT
"""Explicit analytic charts; no mesh unwrap, visibility solver or live reflow.

All chart coordinates are normalized. See references/surface-coordinates.md
for the different angular conventions and GeometryFrame's page-space default.
Only standard-library math is used by this module and its existing sources.
"""
from dataclasses import asdict, dataclass
from math import asin, atan2, cos, hypot, isfinite, pi, radians, sin, sqrt, ulp

from material_compiler import GeometryFrame
from oblique_tube_surface import ObliqueTube
from smooth_surface import BentRibbon, RadiusTube
from spatial_geometry import Camera


class CoordinateError(ValueError):
    """Invalid chart, unsupported geometry, point or projection contract."""


class CoordinateSingularity(CoordinateError):
    """The requested chart has no unique full frame or inverse parameter."""


class CoordinateBudgetError(CoordinateError):
    """The explicitly bounded operation could not complete."""


def _number(value, label, low=-1e9, high=1e9):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise CoordinateError(f'{label} must be finite in [{low}, {high}]')
    return float(value)


def _vector(value, n, label):
    if type(value) not in (tuple, list) or len(value) != n:
        raise CoordinateError(f'{label} must be a bounded {n}-vector')
    return tuple(_number(x, label) for x in value)


def _add(a, b):
    return tuple(x+y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _mul(a, factor):
    return tuple(x*factor for x in a)


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _norm(a):
    return sqrt(_dot(a, a))


def _roundoff(*values):
    """Small arithmetic envelope in the values' units, not a geometry tolerance.

    Eight ULPs per operand form the fixed short rotation / centering envelope.
    Boundary recovery also requires an independent
    forward-world tangential check, so a large source origin cannot by itself
    authorize snapping an observable off-domain point.
    """
    return 8*sum(ulp(value) for value in values)


def _turn_with_tail(values, tails, i, j, cosine, sine):
    """Propagate each coordinate's radius through one actual rotation pair."""
    values, tails = list(values), list(tails)
    a, b, ea, eb = values[i], values[j], tails[i], tails[j]
    pa, pb, qa, qb = a*cosine, b*sine, -a*sine, b*cosine
    values[i], values[j] = pa+pb, qa+qb
    tails[i] = abs(cosine)*ea+abs(sine)*eb+_roundoff(pa,pb,values[i])
    tails[j] = abs(sine)*ea+abs(cosine)*eb+_roundoff(qa,qb,values[j])
    return tuple(values), tuple(tails)


def _inverse_pose_tail(pose, point, local):
    values = _sub(point,pose.translation)
    tails = tuple(_roundoff(p,t,d) for p,t,d in zip(point,pose.translation,values))
    rx, ry, rz = map(radians,pose.rotation)
    for i,j,angle in ((0,1,rz),(0,2,-ry),(1,2,rx)):
        values,tails = _turn_with_tail(values,tails,i,j,cos(angle),sin(angle))
    return tuple(e/pose.scale+_roundoff(v/pose.scale,p) for e,v,p in zip(tails,values,local))


def _unit(a):
    length = _norm(a)
    if not isfinite(length) or length <= 1e-14:
        raise CoordinateSingularity('zero or ill-conditioned tangent/normal')
    return _mul(a, 1/length)


def _cubic(controls, t):
    # de Casteljau, independent power-basis oracles live outside this module.
    points = tuple(controls)
    while len(points) > 1:
        points = tuple(tuple((1-t)*x+t*y for x, y in zip(a, b)) for a, b in zip(points, points[1:]))
    return points[0]


def _derivative(controls, t):
    return _cubic(tuple(_mul(_sub(b, a), 3) for a, b in zip(controls, controls[1:])), t)


@dataclass(frozen=True)
class CoordinatePose:
    """Positive uniform scale, right-handed X/Y/Z rotations, then translation.

    Rotation is in degrees about the world origin, with no hidden pivot. To
    rotate about another point, the caller supplies the corresponding offset.
    """
    translation: tuple = (0., 0., 0.)
    rotation: tuple = (0., 0., 0.)
    scale: float = 1.

    def __post_init__(self):
        object.__setattr__(self, 'translation', _vector(self.translation, 3, 'pose translation'))
        angles = _vector(self.rotation, 3, 'pose rotation')
        if any(abs(x) > 360 for x in angles):
            raise CoordinateError('pose rotation must be within +/-360 degrees')
        object.__setattr__(self, 'rotation', angles)
        object.__setattr__(self, 'scale', _number(self.scale, 'pose scale', 1e-6, 1e6))

    def rotate(self, vector, *, inverse=False):
        x, y, z = vector
        rx, ry, rz = map(radians, self.rotation)
        if inverse:
            x, y = x*cos(rz)+y*sin(rz), -x*sin(rz)+y*cos(rz)
            x, z = x*cos(ry)-z*sin(ry), x*sin(ry)+z*cos(ry)
            y, z = y*cos(rx)+z*sin(rx), -y*sin(rx)+z*cos(rx)
        else:
            y, z = y*cos(rx)-z*sin(rx), y*sin(rx)+z*cos(rx)
            x, z = x*cos(ry)+z*sin(ry), -x*sin(ry)+z*cos(ry)
            x, y = x*cos(rz)-y*sin(rz), x*sin(rz)+y*cos(rz)
        return x, y, z

    def point(self, point):
        return _add(self.rotate(_mul(point, self.scale)), self.translation)

    def inverse_point(self, point):
        return _mul(self.rotate(_sub(point, self.translation), inverse=True), 1/self.scale)


@dataclass(frozen=True)
class CoordinateBudget:
    max_samples: int = 4096
    max_candidates: int = 256
    max_inverse_iterations: int = 64

    def __post_init__(self):
        for name, cap in (('max_samples', 4096), ('max_candidates', 256), ('max_inverse_iterations', 64)):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= cap:
                raise CoordinateBudgetError(f'{name} must be an integer in [0, {cap}]; caps can only decrease')


@dataclass(frozen=True)
class SurfaceCoordinate:
    u: float
    v: float
    world: tuple
    du: tuple
    dv: tuple
    normal: tuple
    frame_u: tuple | None
    frame_v: tuple | None
    projected: tuple
    depth: float
    projected_du: tuple
    projected_dv: tuple
    facing: str
    projection_singular: bool
    singularities: tuple
    periodic_seam: bool

    def record(self):
        return asdict(self)


@dataclass(frozen=True)
class InverseCoordinate:
    u: float
    v: float
    world_residual: float
    iterations: int
    periodic_seam: bool


@dataclass(frozen=True)
class ProjectedPick:
    """Nearest declared discrete candidate, never a continuous screen inverse."""
    sample: SurfaceCoordinate
    distance_px: float
    candidate_index: int
    tested_candidates: int


@dataclass(frozen=True)
class SurfaceMap:
    """A validated analytic chart, optional pose and fixed orthographic camera.

    GeometryFrame defaults to page x-right/y-down/z-toward-viewer, matching
    emit_material. Other geometry requires an explicit existing Camera. A
    supplied Camera always uses spatial_geometry's world basis. Full sphere
    and ObliqueTube charts include back-facing points; facing is not visibility.
    """
    geometry: object
    camera: Camera | None = None
    pose: CoordinatePose = CoordinatePose()
    budget: CoordinateBudget = CoordinateBudget()

    def __post_init__(self):
        if type(self.geometry) not in (GeometryFrame, RadiusTube, BentRibbon, ObliqueTube):
            raise CoordinateError('only exact GeometryFrame, RadiusTube, BentRibbon or ObliqueTube is supported')
        # Re-run source validation; frozen dataclasses do not prove integrity.
        try:
            geometry = type(self.geometry)(**asdict(self.geometry))
        except (TypeError, ValueError) as error:
            raise CoordinateError(f'invalid source geometry: {error}') from error
        object.__setattr__(self, 'geometry', geometry)
        if type(geometry) is BentRibbon and any(b[0]-a[0] <= 1e-9 for a, b in zip(geometry.controls, geometry.controls[1:])):
            raise CoordinateError('ribbon requires strictly positive X-derivative Bernstein controls')
        if self.camera is None:
            if type(geometry) is not GeometryFrame:
                raise CoordinateError('spatial surfaces require an explicit orthographic Camera')
        else:
            if type(self.camera) is not Camera or self.camera.projection != 'orthographic':
                raise CoordinateError('only an exact orthographic Camera is supported')
            for name in ('azimuth', 'elevation', 'scale', 'focal_distance', 'near'):
                _number(getattr(self.camera, name), f'camera {name}')
            _vector(self.camera.origin, 2, 'camera origin')
            object.__setattr__(self, 'camera', Camera(**asdict(self.camera)))
        if type(self.pose) is not CoordinatePose or type(self.budget) is not CoordinateBudget:
            raise CoordinateError('exact CoordinatePose and CoordinateBudget are required')
        object.__setattr__(self, 'pose', CoordinatePose(**asdict(self.pose)))
        object.__setattr__(self, 'budget', CoordinateBudget(**asdict(self.budget)))

    @property
    def periodic_axis(self):
        if type(self.geometry) is ObliqueTube:
            return 'v'
        if type(self.geometry) is GeometryFrame and self.geometry.kind == 'sphere':
            return 'u'
        return None

    def _parameters(self, u, v, wrap):
        if type(wrap) is not bool:
            raise CoordinateError('wrap must be bool')
        u, v = _number(u, 'u', -1e6, 1e6), _number(v, 'v', -1e6, 1e6)
        values = [u, v]
        periodic = {'u': 0, 'v': 1}.get(self.periodic_axis)
        if wrap and periodic is None:
            raise CoordinateError('wrap is only available on an explicitly periodic axis')
        for i, value in enumerate(values):
            if i == periodic:
                if not wrap and not 0 <= value <= 1:
                    raise CoordinateError('periodic parameter outside [0,1]; choose wrap=True explicitly')
                values[i] = value % 1.
            elif not 0 <= value <= 1:
                raise CoordinateError('nonperiodic parameter outside [0,1]')
        seam = periodic is not None and values[periodic] == 0.
        return *values, seam

    def _local(self, u, v):
        g = self.geometry
        singularities = ()
        if type(g) is GeometryFrame:
            width, height = g.size
            if g.kind == 'plane':
                p, du, dv, n = (width*(u-.5), height*(v-.5), 0.), (width, 0., 0.), (0., height, 0.), (0., 0., 1.)
            elif g.kind == 'cylinder_side':
                angle, r = pi*(u-.5), width/2
                p = r*sin(angle), height*(v-.5), r*cos(angle)
                du, dv, n = (pi*r*cos(angle), 0., -pi*r*sin(angle)), (0., height, 0.), (sin(angle), 0., cos(angle))
            else:
                longitude, latitude, r = 2*pi*(u-.5), pi*(v-.5), width/2
                s, c = sin(latitude), cos(latitude)
                if v in (0., 1.):
                    c, s, singularities = 0., (-1. if v == 0. else 1.), ('sphere-pole',)
                p = r*sin(longitude)*c, r*s, r*cos(longitude)*c
                du = 2*pi*r*cos(longitude)*c, 0., -2*pi*r*sin(longitude)*c
                dv = -pi*r*sin(longitude)*s, pi*r*c, -pi*r*cos(longitude)*s
                n = sin(longitude)*c, s, cos(longitude)*c
            a = radians(g.rotation_deg)
            def roll(q):
                return q[0]*cos(a)-q[1]*sin(a), q[0]*sin(a)+q[1]*cos(a), q[2]
            return _add(roll(p), (*g.center, 0.)), roll(du), roll(dv), roll(n), singularities
        if type(g) is BentRibbon:
            p, du = _cubic(g.controls, u), _derivative(g.controls, u)
            p = _add(p, (0., g.width*(v-.5), 0.))
            return p, du, (0., g.width, 0.), _unit((-du[2], 0., du[0])), ()
        if type(g) is RadiusTube:
            angle = pi*(v-.5)
            r = _cubic(tuple((x,) for x in g.radii), u)[0]
            dr = _derivative(tuple((x,) for x in g.radii), u)[0]
            p = _add(g.center, (g.length*(u-.5), r*sin(angle), r*cos(angle)))
            return p, (g.length, dr*sin(angle), dr*cos(angle)), (0., pi*r*cos(angle), -pi*r*sin(angle)), _unit((-dr/g.length, sin(angle), cos(angle))), ()
        angle = 2*pi*v
        r, dr = g.radius_start+u*(g.radius_end-g.radius_start), g.radius_end-g.radius_start
        p = _add(g.center, (g.length*(u-.5), r*cos(angle), r*sin(angle)))
        return p, (g.length, dr*cos(angle), dr*sin(angle)), (0., -2*pi*r*sin(angle), 2*pi*r*cos(angle)), _unit((-dr/g.length, cos(angle), sin(angle))), ()

    def _project_vector(self, vector):
        if self.camera is None:
            return vector[:2]
        x, y, _ = self.camera.coordinates(vector)
        return x*self.camera.scale, y*self.camera.scale

    def evaluate(self, u, v, *, wrap=False, allow_singular=False):
        if type(allow_singular) is not bool:
            raise CoordinateError('allow_singular must be bool')
        u, v, seam = self._parameters(u, v, wrap)
        p, du, dv, n, singularities = self._local(u, v)
        if singularities and not allow_singular:
            raise CoordinateSingularity('sphere pole has a point/normal but no unique longitude tangent frame; use point() or allow_singular=True')
        p = self.pose.point(p)
        du, dv = self.pose.rotate(_mul(du, self.pose.scale)), self.pose.rotate(_mul(dv, self.pose.scale))
        n = _unit(self.pose.rotate(n))
        frame_u = frame_v = None
        if not singularities:
            frame_u = _unit(du)
            frame_v = _unit(_cross(n, frame_u))
        projected = (*p[:2], p[2]) if self.camera is None else self.camera.project(p)
        for value in (*p, *projected, *du, *dv):
            _number(value, 'world/projection/derivative output')
        pdu, pdv = self._project_vector(du), self._project_vector(dv)
        for value in (*pdu, *pdv):
            _number(value, 'projected derivative output')
        determinant = pdu[0]*pdv[1]-pdu[1]*pdv[0]
        rank_singular = abs(determinant) <= 1e-12*max(1., hypot(*pdu)*hypot(*pdv))
        view = (0., 0., 1.) if self.camera is None else self.camera.view_direction
        facing = _dot(n, view)
        return SurfaceCoordinate(u, v, p, du, dv, n, frame_u, frame_v, projected[:2], projected[2],
                                 pdu, pdv, 'front' if facing > 1e-12 else 'back' if facing < -1e-12 else 'tangent',
                                 rank_singular, singularities, seam)

    def point(self, u, v, *, wrap=False):
        return self.evaluate(u, v, wrap=wrap, allow_singular=True).world

    def sample_many(self, parameters, *, wrap=False, allow_singular=False):
        if type(parameters) not in (tuple, list):
            raise CoordinateBudgetError('parameters must be a finite tuple/list, not an iterator')
        if len(parameters) > self.budget.max_samples:
            raise CoordinateBudgetError('sample budget exceeded before evaluation')
        checked = tuple(_vector(p, 2, 'sample parameter pair') for p in parameters)
        return tuple(self.evaluate(*p, wrap=wrap, allow_singular=allow_singular) for p in checked)

    def sample_grid(self, us, vs, *, allow_singular=False):
        if type(us) not in (tuple, list) or type(vs) not in (tuple, list):
            raise CoordinateBudgetError('grid axes must be finite tuple/list')
        if len(us)*len(vs) > self.budget.max_samples:
            raise CoordinateBudgetError('grid sample budget exceeded before materialization')
        return self.sample_many(tuple((u, v) for u in us for v in vs), allow_singular=allow_singular)

    def pick_projected(self, point, candidates, *, max_distance_px, tie_tolerance_px=1e-7):
        """Bounded discrete nearest-candidate lookup; ties explicitly refuse.

        No hidden face culling, interpolation, optimization or continuous UV
        inverse. Back-facing candidates participate if the caller supplies them.
        """
        target = _vector(point, 2, 'projected target')
        radius = _number(max_distance_px, 'max distance', 0., 1e6)
        tie = _number(tie_tolerance_px, 'tie tolerance', 0., 1.)
        if type(candidates) not in (tuple, list) or not candidates:
            raise CoordinateBudgetError('candidates must be a nonempty finite tuple/list')
        if len(candidates) > self.budget.max_candidates:
            raise CoordinateBudgetError('candidate budget exceeded before evaluation')
        samples = self.sample_many(candidates)
        ranked = sorted((hypot(s.projected[0]-target[0], s.projected[1]-target[1]), i) for i, s in enumerate(samples))
        distance, index = ranked[0]
        if distance > radius:
            raise CoordinateError('no declared candidate within max_distance_px')
        if len(ranked) > 1 and ranked[1][0]-distance <= tie:
            raise CoordinateSingularity('projected candidate tie; supply an unambiguous candidate set')
        return ProjectedPick(samples[index], distance, index, len(samples))

    def inverse_world(self, point, *, world_tolerance=1e-7):
        """Recover a unique chart point on the declared surface, not nearest UV.

        Residual tolerance is absolute in post-pose world units. Ribbon uses a
        bounded monotone-X bisection; other maps use closed-form inverses.
        """
        point = _vector(point, 3, 'inverse world point')
        tolerance = _number(world_tolerance, 'world tolerance', 1e-12, 1e-2)
        p, g, iterations = self.pose.inverse_point(point), self.geometry, 0
        local_tails = _inverse_pose_tail(self.pose,point,p)
        if type(g) is GeometryFrame:
            centered = _sub(p, (*g.center, 0.))
            tails = tuple(e+_roundoff(a,b,c) for e,a,b,c in zip(local_tails,p,(*g.center,0.),centered))
            a = radians(g.rotation_deg)
            (x,y,z),tails = _turn_with_tail(centered,tails,0,1,cos(a),sin(a))
            width, height = g.size
            if g.kind == 'plane':
                u, v = x/width+.5, y/height+.5
                u_span, v_span = width, height
                parameter_tails = tails[:2]
            elif g.kind == 'cylinder_side':
                u, v = atan2(x, z)/pi+.5, y/height+.5
                u_span, v_span = pi*width/2, height
                parameter_tails = tails[0]+tails[2], tails[1]
            else:
                radial = hypot(x, z)
                if radial <= 1e-12*max(1., width):
                    raise CoordinateSingularity('sphere pole has no unique longitude inverse')
                u, v = (atan2(x, z)/(2*pi)+.5) % 1., atan2(y, radial)/pi+.5
                u_span, v_span = 2*pi*radial, pi*width/2
                parameter_tails = tails[0]+tails[2], sum(tails)
        elif type(g) is BentRibbon:
            lower, upper = g.controls[0][0], g.controls[-1][0]
            u_span, v_span = upper-lower, g.width
            axial_tail = local_tails[0]+_roundoff(lower,upper,p[0])
            if not lower-axial_tail <= p[0] <= upper+axial_tail:
                raise CoordinateError('point outside ribbon axial domain')
            axial = min(upper, max(lower, p[0]))
            axial_excursion = ((p[0]-lower)/u_span if p[0]<lower else
                               1+(p[0]-upper)/u_span if p[0]>upper else None)
            if axial in (lower, upper):
                u = 0. if axial == lower else 1.
            else:
                lo, hi = 0., 1.
                speed_bound = max(_norm(_mul(_sub(b, a), 3)) for a, b in zip(g.controls, g.controls[1:]))
                target_interval = min(1e-13, tolerance/(4*self.pose.scale*speed_bound))
                for iterations in range(1, self.budget.max_inverse_iterations+1):
                    mid = (lo+hi)/2
                    if _cubic(g.controls, mid)[0] < axial:
                        lo = mid
                    else:
                        hi = mid
                    if hi-lo <= target_interval:
                        break
                else:
                    raise CoordinateBudgetError('ribbon inverse iteration budget exhausted')
                u = (lo+hi)/2
            center = _cubic(g.controls, u)
            v = (p[1]-center[1])/g.width+.5
            parameter_tails = axial_tail, local_tails[1]+_roundoff(p[1],center[1],g.width)
            if axial_excursion is not None:
                u = axial_excursion
        else:
            x, y, z = _sub(p, g.center)
            tails = tuple(e+_roundoff(a,b,c) for e,a,b,c in zip(local_tails,p,g.center,(x,y,z)))
            u = x/g.length+.5
            v = atan2(y, z)/pi+.5 if type(g) is RadiusTube else (atan2(z, y)/(2*pi)) % 1.
            u_span = g.length
            v_span = pi*min(g.radii) if type(g) is RadiusTube else 2*pi*min(g.radius_start,g.radius_end)
            parameter_tails = tails[0], tails[1]+tails[2]
        raw = (u,v)
        sample = self.evaluate(min(1.,max(0.,u)), min(1.,max(0.,v)))
        for axis, value, span, tail, tangent in zip(('u','v'),raw,(u_span,v_span),parameter_tails,(sample.du,sample.dv)):
            parameter_tail = 2*tail/span + _roundoff(value,.5,1.)
            if axis != self.periodic_axis and parameter_tail >= .5:
                raise CoordinateSingularity('floating arithmetic cannot distinguish chart endpoints')
            if 0 < value < 1 or axis == self.periodic_axis:
                continue
            # First gate: only a local inverse-arithmetic tail can cross the
            # domain. The world residual tolerance never widens the UV domain.
            if max(-value,value-1) > parameter_tail:
                raise CoordinateError('point outside chart domain')
            # Second, independent gate in post-pose world coordinates. Recover
            # only an endpoint whose tangential coordinate agrees to local
            # output ULPs. This rejects source-origin-dependent ribbon snaps.
            direction = _unit(tangent)
            products = tuple(x*y for x,y in zip(_sub(point,sample.world),direction))
            tangential_gap = abs(sum(products))
            world_tail = (8*sum(abs(d)*(ulp(a)+ulp(b)) for d,a,b in zip(direction,point,sample.world))
                          + _roundoff(*products,sum(products)))
            if tangential_gap > world_tail:
                raise CoordinateError('point outside chart domain; endpoint differs in world tangent coordinate')
        residual = _norm(_sub(sample.world, point))
        if residual > tolerance:
            raise CoordinateError(f'point is off the declared surface; world residual {residual} exceeds {tolerance}')
        return InverseCoordinate(sample.u, sample.v, residual, iterations, sample.periodic_seam)
