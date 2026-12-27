# SPDX-License-Identifier: MIT
"""Small mathematical mesh-to-native-path renderer, not a solid modeller.

World Y points up. Positive camera depth points toward the viewer. Transparent
intersections, hidden-line splitting, CSG and a global PowerPoint 3-D scene are
outside this module. Coordinates are drawing/model units, not inferred sizes.
"""
from dataclasses import dataclass
from itertools import islice
from math import cos, sin, radians, sqrt, isfinite, hypot
from numbers import Real

from drawingml import finite_numbers
from mesh_face_winding import oriented as _boundary_normal


def _vector(value, length, label):
    try:
        result = tuple(value)
    except TypeError as error:
        raise ValueError(label + ' must be a coordinate sequence') from error
    if len(result) != length:
        raise ValueError(label + f' must have {length} coordinates')
    finite_numbers(result, label)
    return result


def _subtract(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _unit(vector):
    length = sqrt(_dot(vector, vector))
    if length <= 1e-12:
        raise ValueError('A direction or face normal must be nonzero')
    return tuple(value/length for value in vector)


@dataclass(frozen=True)
class Camera:
    """Shared camera for fixed-view editable 2-D output.

    In perspective the viewer is at camera depth ``focal_distance``. Points at
    distance <= ``near`` from the viewer are clipped; draw_mesh also clips
    crossing polygons. ``scale`` maps one model unit to Canvas logical pixels.
    """
    projection: str = 'orthographic'
    azimuth: float = 35
    elevation: float = 25
    origin: tuple = (0, 0)
    scale: float = 1
    focal_distance: float = 600
    near: float = 1

    def __post_init__(self):
        if self.projection not in ('orthographic', 'perspective'):
            raise ValueError('projection must be orthographic or perspective')
        object.__setattr__(self, 'origin', _vector(self.origin, 2, 'origin'))
        finite_numbers((self.azimuth, self.elevation, self.scale,
                        self.focal_distance, self.near), 'camera')
        if self.scale <= 0 or self.near <= 0 or self.focal_distance <= self.near:
            raise ValueError('scale and near must be positive; focal_distance must exceed near')

    def coordinates(self, point):
        x, y, z = _vector(point, 3, 'point')
        a, e = radians(self.azimuth), radians(self.elevation)
        return (x*cos(a)-z*sin(a),
                x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e),
                x*sin(a)*cos(e)+z*cos(a)*cos(e)+y*sin(e))

    def _screen(self, point):
        u, v, depth = point
        factor = (self.focal_distance/(self.focal_distance-depth)
                  if self.projection == 'perspective' else 1)
        return self.origin[0]+self.scale*u*factor, self.origin[1]+self.scale*v*factor, depth

    def project(self, point):
        position = self.coordinates(point)
        if self.projection == 'perspective' and self.focal_distance-position[2] <= self.near:
            return None
        return self._screen(position)

    @property
    def view_direction(self):
        a, e = radians(self.azimuth), radians(self.elevation)
        return sin(a)*cos(e), sin(e), cos(a)*cos(e)


def transform_points(points, *, pivot=(0, 0, 0), rotation=(0, 0, 0),
                     scale=1, translation=(0, 0, 0)):
    """Scale around pivot, rotate right-handed X/Y/Z in that order, translate.

    Negative scale mirrors geometry; callers must reverse face winding when
    needed. A graphical deformation does not establish measured strain.
    """
    pivot = _vector(pivot, 3, 'pivot')
    translation = _vector(translation, 3, 'translation')
    angles = _vector(rotation, 3, 'rotation')
    scales = _vector((scale,)*3 if isinstance(scale, Real) else scale, 3, 'scale')
    if 0 in scales:
        raise ValueError('scale components must be nonzero')
    original = [_vector(point, 3, 'point') for point in points]
    rx, ry, rz = map(radians, angles)
    result = []
    for point in original:
        x, y, z = ((value-center)*factor for value, center, factor in zip(point, pivot, scales))
        y, z = y*cos(rx)-z*sin(rx), y*sin(rx)+z*cos(rx)
        x, z = x*cos(ry)+z*sin(ry), -x*sin(ry)+z*cos(ry)
        x, y = x*cos(rz)-y*sin(rz), x*sin(rz)+y*cos(rz)
        result.append(tuple(value+center+offset for value, center, offset in zip((x, y, z), pivot, translation)))
    return tuple(result)


@dataclass(frozen=True)
class Mesh:
    vertices: tuple
    faces: tuple

    def __post_init__(self):
        vertices = tuple(_vector(vertex, 3, 'vertex') for vertex in self.vertices)
        faces = tuple(tuple(face) for face in self.faces)
        if not vertices or not faces:
            raise ValueError('mesh must contain vertices and faces')
        for face in faces:
            if any(isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(vertices) for index in face):
                raise ValueError('face index out of range')
            if len(face) < 3 or len(set(face)) != len(face):
                raise ValueError('a face requires at least three different vertex indices')
            normal = _unit(_cross(_subtract(vertices[face[1]], vertices[face[0]]),
                                  _subtract(vertices[face[2]], vertices[face[0]])))
            extent = max(1, *(sqrt(_dot(_subtract(vertices[index],vertices[face[0]]),
                                       _subtract(vertices[index],vertices[face[0]]))) for index in face))
            if any(abs(_dot(normal,_subtract(vertices[index],vertices[face[0]]))) > extent*1e-8 for index in face[3:]):
                raise ValueError('faces must be planar; triangulate nonplanar polygons')
        object.__setattr__(self, 'vertices', vertices)
        object.__setattr__(self, 'faces', faces)


def _scene_name(value,label):
    if not isinstance(value,str) or not value.strip():
        raise ValueError(label+' must be a nonempty string')
    if any(not (character in '\t\n\r' or 0x20<=ord(character)<=0xD7FF or
                0xE000<=ord(character)<=0xFFFD or 0x10000<=ord(character)<=0x10FFFF)
           for character in value):
        raise ValueError(label+' contains characters that cannot be encoded in XML')
    return value


def _scene_rgb(value):
    if not isinstance(value,str):raise ValueError('fill must be a six-digit RGB string')
    value=value[1:] if value.startswith('#') else value
    if len(value)!=6 or any(character not in '0123456789abcdefABCDEF' for character in value):
        raise ValueError('fill must be a six-digit RGB string')
    return value.upper()


@dataclass(frozen=True)
class MeshLayer:
    """One named opaque mesh and its RGB fill in a shared fixed-view scene."""
    name: str
    mesh: Mesh
    fill: str = 'AAB8C4'

    def __post_init__(self):
        _scene_name(self.name,'layer name')
        if not isinstance(self.mesh,Mesh):raise ValueError('layer mesh must be a Mesh')
        object.__setattr__(self,'fill',_scene_rgb(self.fill))


def revolve_profile(profile, *, segments=24, caps=True, max_faces=4000):
    """Revolve a strictly rising (radius, Y-height) profile about the Y axis.

    Radius may reach zero at either end. This is a polygonal surface of
    revolution; it does not infer vessel wall thickness or physical capacity.
    """
    profile = tuple(_vector(point, 2, 'profile') for point in profile)
    if len(profile) < 2 or any(r < 0 for r, _ in profile):
        raise ValueError('profile needs at least two nonnegative radii')
    if any(b[1] <= a[1] for a, b in zip(profile, profile[1:])):
        raise ValueError('profile heights must be strictly increasing')
    if any(r == 0 for r, _ in profile[1:-1]) or all(r == 0 for r, _ in profile):
        raise ValueError('zero radius is allowed only at profile ends')
    if isinstance(segments, bool) or not isinstance(segments, int) or not 3 <= segments <= 1000:
        raise ValueError('segments must be an integer in [3, 1000]')
    if not isinstance(caps, bool) or isinstance(max_faces, bool) or not isinstance(max_faces, int) or max_faces < 1:
        raise ValueError('caps must be bool; max_faces must be a positive integer')
    if 2*segments*(len(profile)-1)+(2*segments if caps else 0) > max_faces:
        raise ValueError('revolved surface exceeds face budget')
    vertices, rings, faces = [], [], []
    for radius, height in profile:
        ring = []
        for index in range(1 if radius == 0 else segments):
            angle = 2*3.141592653589793*index/segments
            ring.append(len(vertices)); vertices.append((radius*cos(angle), height, radius*sin(angle)))
        rings.append(ring)
    for lower, upper in zip(rings, rings[1:]):
        for index in range(segments):
            next_index = (index+1)%segments
            if len(lower) == 1:
                faces.append((lower[0], upper[index], upper[next_index]))
            elif len(upper) == 1:
                faces.append((lower[index], upper[0], lower[next_index]))
            else:
                faces.extend(((lower[index], upper[index], upper[next_index]),
                              (lower[index], upper[next_index], lower[next_index])))
    if caps:
        for ring, (_, height), top in ((rings[0], profile[0], False), (rings[-1], profile[-1], True)):
            if len(ring) == 1:
                continue
            center = len(vertices); vertices.append((0, height, 0))
            for index in range(segments):
                a, b = ring[index], ring[(index+1)%segments]
                faces.append((center, b, a) if top else (center, a, b))
    return Mesh(tuple(vertices), tuple(faces))


def loft_sections(sections, *, heights=None, caps=False, max_faces=4000):
    """Join corresponding vertices of closed 3-D section rings using triangles.

    Input rings must have equal counts, consistent winding and meaningful
    correspondence. Caps use a centroid fan and therefore require convex
    sections. 2-D (X,Z) rings require one explicit Y value per ring in heights;
    3-D rings contain their own coordinates and do not accept heights. No
    self-intersection or solid-boolean solver is provided.
    """
    try:
        sections = tuple(tuple(tuple(point) for point in section) for section in sections)
    except TypeError as error:
        raise ValueError('sections must contain coordinate rings') from error
    dimensions = {len(point) for section in sections for point in section}
    if dimensions == {2}:
        if heights is None:
            raise ValueError('2-D section rings require explicit heights')
        heights = _vector(heights, len(sections), 'heights')
        sections = tuple(tuple((point[0],height,point[1]) for point in section)
                         for section,height in zip(sections,heights))
    elif dimensions != {3} or heights is not None:
        raise ValueError('use consistent 2-D rings with heights or 3-D rings without heights')
    sections = tuple(tuple(_vector(point,3,'section vertex') for point in section) for section in sections)
    if len(sections) < 2 or len(sections[0]) < 3 or any(len(section) != len(sections[0]) for section in sections):
        raise ValueError('loft requires at least two equal-size rings of at least three 3-D points')
    if not isinstance(caps, bool) or isinstance(max_faces, bool) or not isinstance(max_faces, int) or max_faces < 1:
        raise ValueError('caps must be bool; max_faces must be a positive integer')
    if caps:
        for ring in (sections[0],sections[-1]):
            normal = _unit(_cross(_subtract(ring[1],ring[0]),_subtract(ring[2],ring[0])))
            extent=max(1, *(sqrt(_dot(_subtract(point,ring[0]),_subtract(point,ring[0]))) for point in ring))
            if any(abs(_dot(normal,_subtract(point,ring[0]))) > extent*1e-8 for point in ring):
                raise ValueError('loft caps require planar sections')
            for a,b in zip(ring,ring[1:]+ring[:1]):
                if any(_dot(_cross(_subtract(b,a),_subtract(point,a)),normal) < -extent*extent*1e-8 for point in ring):
                    raise ValueError('loft caps require consistently wound convex sections')
    count = len(sections[0])
    if 2*count*(len(sections)-1)+(2*count if caps else 0) > max_faces:
        raise ValueError('loft exceeds face budget')
    vertices = [point for section in sections for point in section]
    faces = []
    for level in range(len(sections)-1):
        for index in range(count):
            a, b = level*count+index, level*count+(index+1)%count
            c, d = (level+1)*count+index, (level+1)*count+(index+1)%count
            faces.extend(((a, c, d), (a, d, b)))
    if caps:
        for level, top in ((0, False), (len(sections)-1, True)):
            center = len(vertices)
            vertices.append(tuple(sum(point[axis] for point in sections[level])/count for axis in range(3)))
            for index in range(count):
                a, b = level*count+index, level*count+(index+1)%count
                faces.append((center, b, a) if top else (center, a, b))
    return Mesh(tuple(vertices), tuple(faces))


def _clip_near(points, camera):
    if camera.projection == 'orthographic':
        return points
    limit = camera.focal_distance-camera.near
    inside = [p[2] < limit for p in points]
    if sum(a != b for a,b in zip(inside,inside[1:]+inside[:1])) > 2:
        raise ValueError('Multiple near-plane spans may split a concave face; triangulate the authored face first')
    output = []
    for a, b in zip(points, points[1:]+points[:1]):
        inside_a, inside_b = a[2] < limit, b[2] < limit
        if inside_a:
            output.append(a)
        if inside_a != inside_b:
            fraction = (limit-a[2])/(b[2]-a[2])
            point = tuple(x+fraction*(y-x) for x, y in zip(a, b))
            output.append(point)
    return output


def draw_mesh(canvas, name, mesh, camera, *, fill='AAB8C4', light=(-1, 1, 2),
              ambient=.35, cull_backfaces=True, max_shapes=1000, seam_width=.4):
    """Return a semantic group of native paths, sorted far-to-near.

    Flat Lambert shading and centroid depth sorting suit nonintersecting,
    opaque surfaces. They cannot solve intersecting polygons, translucent
    ordering, cast shadows or exact hidden-line removal. Near clipping trims
    visible polygons without generating a new solid cross-section cap.
    seam_width is a same-fill-color outline in Canvas logical pixels [0,.5]
    that covers subpixel gaps between opaque faces; zero disables it. It can
    expand a silhouette by at most half its width and must not be applied to
    translucent faces, whose overlapping fills/outlines would darken seams.
    """
    if not isinstance(mesh, Mesh) or not isinstance(camera, Camera):
        raise ValueError('mesh and camera must be Mesh and Camera instances')
    if not isinstance(fill, str) or len(fill.lstrip('#')) != 6:
        raise ValueError('fill must be a six-digit RGB string')
    try:
        rgb = tuple(int(fill.lstrip('#')[index:index+2], 16) for index in (0, 2, 4))
    except ValueError as error:
        raise ValueError('fill must be a six-digit RGB string') from error
    light = _unit(_vector(light, 3, 'light'))
    finite_numbers((ambient,), 'ambient')
    finite_numbers((seam_width,), 'seam_width')
    if not 0 <= seam_width <= .5:
        raise ValueError('seam_width must be in [0, .5] Canvas logical pixels')
    if not 0 <= ambient <= 1 or not isinstance(cull_backfaces, bool):
        raise ValueError('ambient must be in [0,1]; cull_backfaces must be bool')
    if isinstance(max_shapes, bool) or not isinstance(max_shapes, int) or max_shapes < 1:
        raise ValueError('max_shapes must be a positive integer')
    prepared = []; winding_budget = [2_000_000]
    for index, face in enumerate(mesh.faces):
        vertices = [mesh.vertices[item] for item in face]
        normal = _unit(_cross(_subtract(vertices[1], vertices[0]), _subtract(vertices[2], vertices[0])))
        normal = _boundary_normal(vertices, normal, winding_budget)
        if cull_backfaces:
            direction = camera.view_direction
            if camera.projection == 'perspective':
                center = tuple(sum(point[axis] for point in vertices)/len(vertices) for axis in range(3))
                direction = _subtract(tuple(value*camera.focal_distance for value in direction), center)
            if _dot(normal, direction) <= 1e-12:
                continue
        clipped = _clip_near([camera.coordinates(point) for point in vertices], camera)
        if len(clipped) < 3:
            continue
        projected = [camera._screen(point) for point in clipped]
        area = sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(projected, projected[1:]+projected[:1]))
        if abs(area) <= 1e-9:
            continue
        brightness = ambient+(1-ambient)*max(0, _dot(normal, light))
        shade = ''.join(f'{round(component*brightness):02X}' for component in rgb)
        commands = [('M', *projected[0][:2]), *[('L', *point[:2]) for point in projected[1:]], ('Z',)]
        prepared.append((sum(point[2] for point in clipped)/len(clipped), index, commands, shade))
    if len(prepared) > max_shapes:
        raise ValueError('rendered mesh exceeds shape budget')
    if not prepared:
        raise ValueError('mesh has no visible faces in this camera')
    shapes = [canvas.path(f'{name} / face {index}', commands, shade,
                          stroke=shade if seam_width else None, width=seam_width)
              for _, index, commands, shade in sorted(prepared)]
    return canvas.group(name, shapes)


def _scene_budget(value,label):
    if isinstance(value,bool) or not isinstance(value,int) or value<1:
        raise ValueError(label+' must be a positive integer')
    return value


def _scene_emu(value,positive=False):
    finite_numbers((value,),'scene display coordinate')
    encoded=value*10160  # Same 90 logical px/in mapping as Canvas.
    if not isfinite(encoded):raise ValueError('scene display coordinate exceeds EMU range')
    encoded=round(encoded)
    if not (1 if positive else -27273042329600)<=encoded<=27273042316900:
        raise ValueError('scene display coordinate exceeds EMU range or collapses')
    return encoded


def _scene_bounds(points):
    xs,ys=zip(*points)
    left,top,right,bottom=min(xs),min(ys),max(xs),max(ys)
    width,height=right-left,bottom-top
    if 0<width<.1 or 0<height<.1:
        raise ValueError('scene face extent is smaller than the Canvas .1 px path viewport')
    for value in (left,top,right,bottom):_scene_emu(value)
    _scene_emu(max(width,.1),True);_scene_emu(max(height,.1),True)
    local=[(round((x-left)*1000),round((y-top)*1000)) for x,y in points]
    if len(set(local))<3 or not sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(local,local[1:]+local[:1])):
        raise ValueError('scene face collapses at local path precision')
    return left,top,right,bottom


def _scene_unit(vector):
    finite_numbers(vector,'scene vector')
    largest=max(abs(value) for value in vector)
    if largest==0:raise ValueError('scene direction or face normal must be nonzero')
    scaled=tuple(value/largest for value in vector)
    length=hypot(*scaled)
    return tuple(value/length for value in scaled)


@dataclass(frozen=True)
class PreparedMeshScene:
    """Immutable projected paths, sorted far-to-near, with exact output costs.

    Each face is (depth, layer_name, face_index, commands, shaded_rgb). Bounds
    describe the projected paths, excluding the optional seam stroke.
    """
    faces: tuple
    bounds: tuple
    seam_width: float

    @property
    def shape_count(self):return len(self.faces)+1

    @property
    def path_commands(self):return sum(len(face[3]) for face in self.faces)


def prepare_mesh_scene(layers,camera,*,light=(-1,1,2),ambient=.35,
                       cull_backfaces=True,max_shapes=5000,seam_width=.4,
                       max_layers=32,max_faces=100000,max_path_commands=None):
    """Preflight and project a scene without creating or modifying a Canvas.

    The centroid painter order is suitable for nonintersecting surfaces with
    unambiguous depth order. It does not split intersecting polygons or solve
    cyclic occlusion, transparency, exact hidden surfaces, or cast shadows.
    Layer labels survive in each path name; individual layer groups would
    prevent the cross-layer face interleaving required by this representation.
    max_shapes includes the outer scene group; max_faces bounds input work.
    max_path_commands optionally bounds M/L/Z commands after near clipping.
    """
    if not isinstance(camera,Camera):raise ValueError('camera must be a Camera')
    _scene_budget(max_shapes,'max_shapes');_scene_budget(max_layers,'max_layers')
    _scene_budget(max_faces,'max_faces')
    if max_path_commands is not None:_scene_budget(max_path_commands,'max_path_commands')
    try:layers=tuple(islice(iter(layers),max_layers+1))
    except TypeError as error:raise ValueError('layers must be an iterable of MeshLayer') from error
    if not layers or len(layers)>max_layers:raise ValueError('scene layer count exceeds budget or is empty')
    if any(not isinstance(layer,MeshLayer) for layer in layers):raise ValueError('layers must contain MeshLayer')
    if len({layer.name for layer in layers})!=len(layers):raise ValueError('scene layer names must be unique')
    if sum(len(layer.mesh.faces) for layer in layers)>max_faces:raise ValueError('scene exceeds input face budget')
    finite_numbers((ambient,seam_width),'scene style')
    if not 0<=ambient<=1 or not 0<=seam_width<=.5 or not isinstance(cull_backfaces,bool):
        raise ValueError('ambient must be [0,1], seam_width [0,.5], and cull_backfaces bool')
    try:light=tuple(islice(iter(light),4))
    except TypeError as error:raise ValueError('light must contain three coordinates') from error
    light=_scene_unit(_vector(light,3,'light'))
    prepared=[];bounds=[];path_count=0;winding_budget=[2_000_000]
    for layer_index,layer in enumerate(layers):
        rgb=tuple(int(layer.fill[index:index+2],16) for index in (0,2,4))
        for face_index,face in enumerate(layer.mesh.faces):
            vertices=[layer.mesh.vertices[index] for index in face]
            u=_subtract(vertices[1],vertices[0]);v=_subtract(vertices[2],vertices[0])
            finite_numbers((*u,*v),'scene face vectors')
            # Scale each edge before crossing to avoid squared-length overflow.
            normal=_boundary_normal(vertices,_scene_unit(_cross(_scene_unit(u),_scene_unit(v))),winding_budget)
            if cull_backfaces:
                direction=camera.view_direction
                if camera.projection=='perspective':
                    center=tuple(sum(point[axis]/len(vertices) for point in vertices) for axis in range(3))
                    direction=_subtract(tuple(value*camera.focal_distance for value in direction),center)
                if _dot(normal,_scene_unit(direction))<=1e-12:continue
            transformed=[camera.coordinates(point) for point in vertices]
            for point in transformed:finite_numbers(point,'scene camera coordinates')
            clipped=_clip_near(transformed,camera)
            if len(clipped)<3:continue
            projected=[camera._screen(point) for point in clipped]
            for point in projected:finite_numbers(point,'scene projection')
            points=[point[:2] for point in projected]
            # Translate the shoelace products to avoid large-origin cancellation.
            local=[(x-points[0][0],y-points[0][1]) for x,y in points]
            area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(local,local[1:]+local[:1]))
            if not isfinite(area):raise ValueError('scene projected face area overflows')
            if abs(area)<=1e-9:continue
            bounds.append(_scene_bounds(points))
            brightness=ambient+(1-ambient)*max(0,_dot(normal,light))
            shade=''.join(f'{round(component*brightness):02X}' for component in rgb)
            commands=(('M',*points[0]),*(('L',*point) for point in points[1:]),('Z',))
            path_count+=len(commands)
            if max_path_commands is not None and path_count>max_path_commands:
                raise ValueError('scene exceeds path command budget')
            depth=sum(point[2]/len(clipped) for point in clipped)
            prepared.append((depth,layer_index,face_index,commands,shade))
            if len(prepared)+1>max_shapes:raise ValueError('scene exceeds shape budget')
    if not prepared:raise ValueError('scene has no visible faces in this camera')
    left=min(item[0] for item in bounds);top=min(item[1] for item in bounds)
    right=max(item[2] for item in bounds);bottom=max(item[3] for item in bounds)
    _scene_emu(right-left,True);_scene_emu(bottom-top,True)
    faces=tuple((depth,layers[layer_index].name,face_index,commands,shade)
                for depth,layer_index,face_index,commands,shade in sorted(prepared))
    return PreparedMeshScene(faces,(left,top,right,bottom),seam_width)


def emit_mesh_scene(canvas,name,prepared):
    """Emit one preflighted native group; roll back only new top-level XML."""
    _scene_name(name,'scene name')
    if not isinstance(prepared,PreparedMeshScene):raise ValueError('prepared must be a PreparedMeshScene')
    tree=canvas.slide.shapes._spTree;existing=set(tree)
    try:
        shapes=[canvas.path(f'{name} / {layer_name} / face {face_index}',list(commands),shade,
                            stroke=shade if prepared.seam_width else None,width=prepared.seam_width)
                for _,layer_name,face_index,commands,shade in prepared.faces]
        return canvas.group(name,shapes)
    except Exception:
        for element in list(tree):
            if element not in existing:tree.remove(element)
        raise


def draw_mesh_scene(canvas,name,layers,camera,*,light=(-1,1,2),ambient=.35,
                    cull_backfaces=True,max_shapes=5000,seam_width=.4,
                    max_layers=32,max_faces=100000,max_path_commands=None):
    """Prepare and emit one shared-camera scene; existing call syntax is kept."""
    _scene_name(name,'scene name')
    prepared=prepare_mesh_scene(layers,camera,light=light,ambient=ambient,
        cull_backfaces=cull_backfaces,max_shapes=max_shapes,seam_width=seam_width,
        max_layers=max_layers,max_faces=max_faces,max_path_commands=max_path_commands)
    return emit_mesh_scene(canvas,name,prepared)
