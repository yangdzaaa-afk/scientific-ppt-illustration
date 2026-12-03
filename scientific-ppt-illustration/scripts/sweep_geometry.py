# SPDX-License-Identifier: MIT
"""Parallel-transport sweeps for bounded, open, sampled spatial paths.

The result is a shared-vertex triangle Mesh for spatial_geometry.draw_mesh.
This module supplies drawing geometry, not CAD solids, fluid simulation or
self-intersection repair. Closed paths require a frame-closure solver and are
deliberately rejected. Model units are determined by the caller.
"""
from dataclasses import dataclass
from itertools import islice
from math import acos, cos, hypot, pi, radians, sin
from numbers import Real

from drawingml import finite_numbers
from spatial_geometry import Mesh


def _bounded(value, limit, name):
    try:
        result = tuple(islice(iter(value),limit+1))
    except TypeError as error:
        raise ValueError(name + ' must be a coordinate sequence') from error
    if len(result) > limit:
        raise ValueError(name + ' exceeds its input budget')
    return result


def _vector(value, size, name):
    value = _bounded(value,size,name)
    if len(value) != size:
        raise ValueError(name + f' needs {size} coordinates')
    finite_numbers(value, name)
    return value


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _cross(a, b):
    return a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]


def _subtract(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _length(value):
    finite_numbers(value, 'direction')
    result = hypot(*value)
    finite_numbers((result,), 'direction magnitude')
    return result


def _unit(value):
    magnitude = _length(value)
    if magnitude <= 1e-10:
        raise ValueError('path segments and frame directions must be nonzero')
    return tuple(component/magnitude for component in value)


def _positive_budget(value, name, minimum):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(name + f' must be an integer >= {minimum}')
    return value


def _path(path, max_points):
    max_points = _positive_budget(max_points, 'max_points', 2)
    points = tuple(_vector(point, 3, 'path point') for point in _bounded(path,max_points,'path'))
    if not 2 <= len(points) <= max_points:
        raise ValueError('path point count must be in [2, max_points]')
    if _length(_subtract(points[0], points[-1])) <= 1e-10:
        raise ValueError('closed sweep paths are not supported')
    segments = tuple(_unit(_subtract(b, a)) for a, b in zip(points, points[1:]))
    if any(_dot(a, b) <= -.95 for a, b in zip(segments, segments[1:])):
        raise ValueError('path sharply reverses direction; use a smoother sampled path')
    distances = [0.0]
    for a, b in zip(points, points[1:]):
        distances.append(distances[-1]+_length(_subtract(b, a)))
    finite_numbers(distances, 'path arc length')
    fractions = tuple(distance/distances[-1] for distance in distances)
    tangents = (segments[0], *(_unit(tuple(x+y for x, y in zip(a, b)))
                             for a, b in zip(segments, segments[1:])), segments[-1])
    return points, tangents, fractions


def _rotate(vector, axis, angle):
    """Rodrigues rotation about a unit axis; angle is radians."""
    c, s = cos(angle), sin(angle)
    cross = _cross(axis, vector)
    projection = _dot(axis, vector)*(1-c)
    return tuple(component*c+turn*s+direction*projection
                 for component, turn, direction in zip(vector, cross, axis))


@dataclass(frozen=True)
class SweepFrame:
    center: tuple
    tangent: tuple
    normal: tuple
    binormal: tuple
    fraction: float


def transport_frames(path, *, initial_normal=None, twist=0, max_points=1000):
    """Build right-handed frames without Frenet-frame flips at inflections.

    Endpoint tangents follow endpoint segments; interior tangents bisect the
    adjacent unit segment directions. The normal is minimally rotated between
    tangents, then twist degrees are added by accumulated path-length fraction.
    Supply initial_normal to keep an intentional reference under rigid rotation.
    With no normal, a least-aligned world axis gives a deterministic reference.
    """
    points, tangents, fractions = _path(path, max_points)
    finite_numbers((twist,), 'twist')
    tangent = tangents[0]
    if initial_normal is None:
        index = min(range(3), key=lambda index: abs(tangent[index]))
        initial_normal = tuple(1 if index == axis else 0 for axis in range(3))
    else:
        initial_normal = _vector(initial_normal, 3, 'initial_normal')
    along = _dot(initial_normal, tangent)
    normal = _unit(tuple(component-along*axis for component, axis in zip(initial_normal, tangent)))
    frames = []
    previous = tangent
    for center, tangent, fraction in zip(points, tangents, fractions):
        axis = _cross(previous, tangent)
        sine = _length(axis)
        cosine = max(-1, min(1, _dot(previous, tangent)))
        if cosine <= -.95:
            raise ValueError('successive frames sharply reverse; refine the path')
        if sine > 1e-12:
            normal = _rotate(normal, tuple(value/sine for value in axis), acos(cosine))
        # Numerical re-orthogonalization prevents gradual frame drift.
        along = _dot(normal, tangent)
        normal = _unit(tuple(component-along*axis for component, axis in zip(normal, tangent)))
        twisted = _rotate(normal, tangent, radians(twist*fraction))
        binormal = _unit(_cross(tangent, twisted))
        frames.append(SweepFrame(center, tangent, twisted, binormal, fraction))
        previous = tangent
    return tuple(frames)


def _section(section, segments):
    if section is None:
        _positive_budget(segments, 'segments', 3)
        if segments > 256:
            raise ValueError('segments must not exceed 256')
        return tuple((cos(2*pi*index/segments), sin(2*pi*index/segments)) for index in range(segments))
    ring = tuple(_vector(point, 2, 'section point') for point in _bounded(section,256,'section'))
    if not 3 <= len(ring) <= 256:
        raise ValueError('section requires 3 to 256 vertices without repeating its first point')
    area = sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(ring, ring[1:]+ring[:1]))
    if abs(area) <= 1e-12:
        raise ValueError('section has zero area')
    if area < 0:
        ring = (ring[0], *reversed(ring[1:]))
    extent = max(_length(point) for point in ring)
    tolerance = max(1e-12, extent*extent*1e-10)
    for a, b, c in zip(ring, ring[1:]+ring[:1], ring[2:]+ring[:2]):
        turn = (b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])
        if turn <= tolerance:
            raise ValueError('section must be strictly convex with no redundant or repeated vertices')
    # The sweep axis must lie strictly inside a convex custom section so that
    # caps and outward radial orientation have an unambiguous reference.
    for a, b in zip(ring, ring[1:]+ring[:1]):
        if (b[0]-a[0])*(-a[1])-(b[1]-a[1])*(-a[0]) <= tolerance:
            raise ValueError('custom section must contain its local origin strictly inside')
        if any((b[0]-a[0])*(point[1]-a[1])-(b[1]-a[1])*(point[0]-a[0]) < -tolerance for point in ring):
            raise ValueError('section must be a simple convex polygon')
    return ring


def _radii(radius, frames, taper):
    taper = _vector(taper, 2, 'taper')
    if min(taper) <= 0:
        raise ValueError('taper endpoint scales must be positive')
    if callable(radius):
        values = tuple(radius(frame.fraction) for frame in frames)
    elif isinstance(radius, Real):
        values = (radius,)*len(frames)
    else:
        values = _bounded(radius,len(frames),'radius sequence')
        if len(values) != len(frames):
            raise ValueError('radius count must match path points')
    finite_numbers(values, 'radius')
    if any(value <= 0 for value in values):
        raise ValueError('all sweep radii must be positive')
    result = tuple(value*(taper[0]+(taper[1]-taper[0])*frame.fraction)
                   for value, frame in zip(values, frames))
    finite_numbers(result, 'tapered radius')
    return result


def sweep_tube(path, radius=8, *, segments=16, section=None, twist=0,
               taper=(1, 1), caps=True, initial_normal=None, max_faces=4000,
               max_points=1000):
    """Sweep a circular or custom convex section into a shared-vertex Mesh.

    radius is a positive scalar, one value per sampled path point, or callable
    radius(t) for normalized accumulated path length. A custom section's local
    (u,v) coordinates are multiplied by radius; circular sections use unit
    radius. segments is ignored when section is supplied.
    taper=(start_scale,end_scale) linearly multiplies those radii.
    twist is a total angle in degrees, also distributed by path length.

    A ring is made perpendicular to every sampled tangent; there is no spline
    interpolation or geometric smoothing between input points. Add sufficient
    path samples for curvature/twist. Detected local folds and degenerate faces
    are rejected, but distant self-intersections are not found or repaired.
    caps=False leaves open ports; caps=True closes each end with a triangle fan.
    This creates a surface/solid-looking tube, not hollow wall thickness.
    """
    frames = transport_frames(path, initial_normal=initial_normal, twist=twist, max_points=max_points)
    if any(abs(twist)*(b.fraction-a.fraction) > 90 for a,b in zip(frames,frames[1:])):
        raise ValueError('twist changes by more than 90 degrees between sections; refine the path')
    ring = _section(section, segments)
    max_faces = _positive_budget(max_faces, 'max_faces', 1)
    if not isinstance(caps, bool):
        raise ValueError('caps must be bool')
    count = len(ring)
    face_count = 2*count*(len(frames)-1)+(2*count if caps else 0)
    if face_count > max_faces:
        raise ValueError('sweep exceeds face budget')
    radii = _radii(radius, frames, taper)
    vertices = []
    for frame, scale in zip(frames, radii):
        for u, v in ring:
            vertices.append(tuple(center+scale*(u*normal+v*binormal)
                                  for center, normal, binormal in zip(frame.center, frame.normal, frame.binormal)))
    faces = []
    for index in range(len(frames)-1):
        for vertex in range(count):
            a, b = index*count+vertex, index*count+(vertex+1)%count
            c, d = (index+1)*count+vertex, (index+1)*count+(vertex+1)%count
            for face in ((a, b, d), (a, d, c)):
                normal = _cross(_subtract(vertices[face[1]],vertices[face[0]]),
                                _subtract(vertices[face[2]],vertices[face[0]]))
                center = tuple(sum(vertices[item][axis] for item in face)/3 for axis in range(3))
                path_center = tuple(sum(frames[item//count].center[axis] for item in face)/3 for axis in range(3))
                radial = _subtract(center,path_center)
                if _dot(normal,radial) <= _length(normal)*_length(radial)*1e-10:
                    raise ValueError('sweep contains a degenerate or folded side face; reduce radius/twist or refine path')
                faces.append(face)
    if caps:
        for index, top in ((0,False),(len(frames)-1,True)):
            center = len(vertices); vertices.append(frames[index].center)
            for vertex in range(count):
                a, b = index*count+vertex, index*count+(vertex+1)%count
                faces.append((center,a,b) if top else (center,b,a))
    return Mesh(tuple(vertices),tuple(faces))
