# SPDX-License-Identifier: MIT
"""Authored constant-radius cases and an independent saved-native oracle.

The geometric oracle deliberately uses the independent R11 source-sector and
camera expansion, not a prepared producer plan.  Smooth colors are checked
against ray/cylinder intersections and final DrawingML stops, not the producer
shader or NativeFieldFill.color().  These are finite numerical probes of native
geometry and encoded RGB interpolation, never a PowerPoint pixel calibration.
"""
from collections import Counter
from math import cos, hypot, isfinite, radians, sin, sqrt, ulp
from zipfile import ZipFile
import json

from hollow_revolution import HollowMaterial, HollowProfile
from hollow_revolution_cases import projected, source_faces
from spatial_geometry import Camera


NS = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'}
EMU_PER_PX = 10160
ROLES = frozenset(('outer', 'inner', 'top_rim', 'bottom_rim', 'floor', 'bottom'))


def cases():
    """Three conceptual families, two source/view variants, no measured data."""
    specs = (
        ('conduit', 'Open conduit / slender through wall',
         ((0, 1.05, .78), (3.8, 1.05, .78)), 0, 27, 28, 66, '789BAA'),
        ('conduit', 'Open conduit / mirrored lower view',
         ((0, .9, .64), (3.2, .9, .64)), 0, -38, -31, 72, '789BAA'),
        ('collar', 'Thick sleeve / wide through aperture',
         ((0, 1.2, .65), (1.15, 1.2, .65)), 0, 34, 43, 72, '9F9279'),
        ('collar', 'Thick sleeve / narrow through aperture',
         ((0, 1.02, .38), (1.45, 1.02, .38)), 0, -32, -47, 74, '9F9279'),
        ('vessel', 'Bottomed vessel / real cavity floor',
         ((0, 1.02, 0), (.28, 1.02, .75), (2.9, 1.02, .75)), 1, 27, 38, 66, '718F89'),
        ('vessel', 'Bottomed vessel / broad mouth',
         ((0, 1.2, 0), (.4, 1.2, .9), (2.5, 1.2, .9)), 1, -36, 57, 68, '718F89'),
    )
    result = []
    for i, (family, title, rows, floor, az, el, scale, color) in enumerate(specs):
        variant = i % 2 + 1
        result.append({'name': f'{family}-{variant}', 'family': family,
            'variant': variant, 'title': title,
            'source': HollowProfile(rows, floor_index=floor,
                source_id=f'concept:continuous-{family}-{variant}'),
            'camera': Camera(azimuth=az, elevation=el, origin=(300, 400), scale=scale),
            'material': HollowMaterial(outer=color, inner='B7C7CA',
                light=(-.4, .8, 1.), ambient=.36),
            'background': 'FFFFFF' if variant == 1 else 'EDF2EF',
            'publication': i == 5,
            'scientific_scope': 'Authored conceptual opaque cylinders; dimensions and colors are illustrative, not experimental measurements.'})
    return tuple(result)


def _xml(path):
    from lxml import etree
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise AssertionError('ZIP CRC failure')
        if any(name.startswith('ppt/media/') for name in archive.namelist()):
            raise AssertionError('native benchmark contains embedded media')
        return etree.fromstring(archive.read('ppt/slides/slide1.xml'))


def _name(node):
    tag = 'p:nvGrpSpPr/p:cNvPr' if node.tag.endswith('}grpSp') else 'p:nvSpPr/p:cNvPr'
    props = node.find(tag, NS)
    return props.get('name', '') if props is not None else ''


def _group(tree, name):
    found = [node for node in tree.findall('.//p:grpSp', NS) if _name(node) == name]
    if len(found) != 1:
        raise AssertionError(('expected one named native group', name, len(found)))
    return found[0]


def _metadata(node):
    values = node.xpath('./*[local-name()="nvSpPr" or local-name()="nvGrpSpPr"]'
                        '/*[local-name()="cNvPr"]//*[local-name()="metadata"]')
    if len(values) != 1:
        raise AssertionError(('missing/duplicate semantic metadata', _name(node)))
    result = json.loads(values[0].text)
    if type(result) is not dict:
        raise AssertionError('native semantic metadata is not a mapping')
    return result


def _axis_transform(node, *, group=False):
    """Positive axis affine transforms; all other DrawingML transforms refuse."""
    if node is None:
        raise AssertionError('missing native transform')
    if int(node.get('rot', '0')) != 0 or any(node.get(key, '0') not in ('0', 'false') for key in ('flipH', 'flipV')):
        raise AssertionError('oracle supports positive axis transforms only')
    tags = ('off', 'ext', 'chOff', 'chExt') if group else ('off', 'ext')
    rows = [node.find('a:' + tag, NS) for tag in tags]
    if any(row is None for row in rows):
        raise AssertionError('incomplete native transform')
    off = tuple(int(rows[0].get(key)) / EMU_PER_PX for key in ('x', 'y'))
    ext = tuple(int(rows[1].get(key)) / EMU_PER_PX for key in ('cx', 'cy'))
    if min(ext) <= 0:
        raise AssertionError('native extent must be positive')
    if not group:
        return off, ext
    child_off = tuple(int(rows[2].get(key)) / EMU_PER_PX for key in ('x', 'y'))
    child_ext = tuple(int(rows[3].get(key)) / EMU_PER_PX for key in ('cx', 'cy'))
    if min(child_ext) <= 0:
        raise AssertionError('group child extent must be positive')
    scale = tuple(a / b for a, b in zip(ext, child_ext))
    offset = tuple(a - s * b for a, s, b in zip(off, scale, child_off))
    return scale, offset


def _ancestor_affine(shape):
    sx = sy = 1.; tx = ty = 0.
    for group in shape.iterancestors('{' + NS['p'] + '}grpSp'):
        scale, offset = _axis_transform(group.find('p:grpSpPr/a:xfrm', NS), group=True)
        sx *= scale[0]; sy *= scale[1]
        tx = tx * scale[0] + offset[0]; ty = ty * scale[1] + offset[1]
    return sx, sy, tx, ty


def decode_path(shape):
    """Decode M/L/Z integer geometry through every enclosing group transform."""
    paths = shape.findall('p:spPr/a:custGeom/a:pathLst/a:path', NS)
    if len(paths) != 1:
        raise AssertionError('surface requires exactly one native compound path')
    path = paths[0]
    transform = shape.find('p:spPr/a:xfrm', NS)
    _axis_transform(transform)
    off, ext = transform.find('a:off', NS), transform.find('a:ext', NS)
    width, height = (int(path.get(key)) for key in ('w', 'h'))
    if min(width, height) <= 0:
        raise AssertionError('native path grid must be positive')
    sx, sy, tx, ty = _ancestor_affine(shape)
    result = []
    open_ring = False
    for row in path:
        op = row.tag.rsplit('}', 1)[-1]
        if op == 'close':
            if not open_ring or len(row):
                raise AssertionError('malformed closed native path')
            result.append(('Z',)); open_ring = False
            continue
        if op not in ('moveTo', 'lnTo') or len(row) != 1:
            raise AssertionError('surface oracle accepts only M/L/Z area geometry')
        if op == 'moveTo':
            if open_ring:
                raise AssertionError('unclosed native subpath')
            open_ring = True
        elif not open_ring:
            raise AssertionError('line before native move')
        point = row[0]
        # Integer-rational combination before division is essential here:
        # adjacent paths may use different local origins/extents but encode
        # exactly the same global EMU lattice vertex.  Premature px division
        # can invent ~1e-12 px holes at otherwise identical shared points.
        x = (int(off.get('x')) * width + int(point.get('x')) * int(ext.get('cx'))) / (width * EMU_PER_PX)
        y = (int(off.get('y')) * height + int(point.get('y')) * int(ext.get('cy'))) / (height * EMU_PER_PX)
        result.append(('M' if op == 'moveTo' else 'L', sx * x + tx, sy * y + ty))
    if open_ring or not result:
        raise AssertionError('surface path is empty or unclosed')
    return tuple(result)


def _geometry(commands):
    """Resolve the saved nonzero winding rings, preserving holes and islands."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    rings = []; current = []
    for row in commands:
        if row[0] == 'Z':
            if len(current) < 3 or len(set(current)) != len(current):
                raise AssertionError('native ring has too few or repeated vertices')
            rings.append(tuple(current)); current = []
        else:
            current.append(tuple(row[1:]))
    signed = lambda ring: sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))
    shells = [ring for ring in rings if signed(ring) > 0]
    holes = [ring for ring in rings if signed(ring) < 0]
    if len(shells) + len(holes) != len(rings) or not shells:
        raise AssertionError('native ring has zero area or unsupported winding')
    polygons = []
    remaining = set(range(len(holes)))
    for shell in shells:
        outer = Polygon(shell)
        owned = [i for i, ring in enumerate(holes) if outer.contains(Polygon(ring).representative_point())]
        for index in owned:
            if index not in remaining:
                raise AssertionError('native hole belongs to multiple shells')
            remaining.remove(index)
        geometry = Polygon(shell, [holes[i] for i in owned])
        if not geometry.is_valid or geometry.area <= 0:
            raise AssertionError('invalid saved native polygon topology')
        polygons.append(geometry)
    if remaining:
        raise AssertionError('orphan native hole')
    geometry = unary_union(polygons)
    if not geometry.is_valid or abs(geometry.area - sum(p.area for p in polygons)) > 1e-7:
        raise AssertionError('saved native islands overlap')
    return geometry


def _rgb(node):
    if node.tag != '{' + NS['a'] + '}srgbClr' or len(node):
        raise AssertionError('oracle accepts unmodified opaque sRGB only')
    value = node.get('val', '')
    if len(value) != 6:
        raise AssertionError('invalid native RGB')
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def decode_fill(shape):
    """Read serialized linear stops, with the actual transformed fill frame."""
    props = shape.find('p:spPr', NS)
    if props.find('a:blipFill', NS) is not None:
        raise AssertionError('raster fill is outside native surface contract')
    line = props.find('a:ln', NS)
    if line is None or line.find('a:noFill', NS) is None:
        raise AssertionError('surface must have no masking stroke')
    solid, gradient = props.find('a:solidFill', NS), props.find('a:gradFill', NS)
    if (solid is None) == (gradient is None):
        raise AssertionError('surface requires one native solid or gradient fill')
    if solid is not None:
        if len(solid) != 1:
            raise AssertionError('invalid solid fill')
        return {'kind': 'solid', 'color': _rgb(solid[0]), 'stops': ()}
    lin = gradient.find('a:lin', NS)
    if lin is None or lin.get('scaled') not in ('0', 'false') or gradient.find('a:path', NS) is not None:
        raise AssertionError('surface requires an unscaled linear native gradient')
    if gradient.get('rotWithShape', '1') not in ('1', 'true'):
        raise AssertionError('surface gradient must rotate with shape')
    units = int(lin.get('ang', '0'))
    if not 0 <= units < 21600000:
        raise AssertionError('native gradient angle outside DrawingML range')
    stops = []
    for row in gradient.findall('a:gsLst/a:gs', NS):
        if len(row) != 1:
            raise AssertionError('invalid native gradient stop')
        stops.append((int(row.get('pos')), _rgb(row[0])))
    if len(stops) < 2 or stops[0][0] != 0 or stops[-1][0] != 100000 or any(a[0] >= b[0] for a, b in zip(stops, stops[1:])):
        raise AssertionError('native gradient stops must span an ordered 0..100000 interval')
    off, ext = _axis_transform(shape.find('p:spPr/a:xfrm', NS))
    sx, sy, tx, ty = _ancestor_affine(shape)
    frame = (sx * off[0] + tx, sy * off[1] + ty, sx * ext[0], sy * ext[1])
    angle = radians(units / 60000)
    direction = (cos(angle) / sx, sin(angle) / sy)
    return {'kind': 'linear', 'angle_units': units, 'stops': tuple(stops),
            'frame': frame, 'direction': direction}


def fill_color(fill, point):
    """Independent encoded-channel interpolation; no production evaluator."""
    if fill['kind'] == 'solid':
        return fill['color']
    x, y, w, h = fill['frame']; a, b = fill['direction']
    lo = a * x + b * y + min(0., a * w) + min(0., b * h)
    extent = abs(a * w) + abs(b * h)
    if extent <= 0:
        raise AssertionError('native gradient extent collapsed')
    t = max(0., min(1., (a * point[0] + b * point[1] - lo) / extent)) * 100000
    for (p, ca), (q, cb) in zip(fill['stops'], fill['stops'][1:]):
        if t <= q:
            fraction = (t - p) / (q - p)
            return tuple(a + fraction * (b - a) for a, b in zip(ca, cb))
    return fill['stops'][-1][1]


def decode(path, group_name):
    """Saved native role records; Shapely geometry is intentionally local-only."""
    group = _group(_xml(path), group_name)
    rows = []
    for shape in group.findall('.//p:sp', NS):
        metadata = _metadata(shape); role = metadata.get('role')
        if role not in ROLES or metadata.get('edit_cost_shapes') != 1:
            raise AssertionError(('invalid surface semantic role/cost', _name(shape)))
        if not _name(shape).startswith(group_name + ' / ' + role + ':'):
            raise AssertionError('native shape name and role disagree')
        commands = decode_path(shape)
        rows.append({'name': _name(shape), 'role': role, 'commands': commands,
            'geometry': _geometry(commands), 'metadata': metadata, 'fill': decode_fill(shape)})
    if not rows:
        raise AssertionError('surface native group has no area shapes')
    if len({_name(shape) for shape in group.findall('.//p:sp', NS)}) != len(rows):
        raise AssertionError('duplicate native shape names')
    return tuple(rows)


def native_costs(path, group_name):
    """Costs are counted from saved XML, including the named root group."""
    group = _group(_xml(path), group_name)
    return {'shapes': 1 + len(group.findall('.//p:sp', NS)) + len(group.findall('.//p:grpSp', NS)),
        'path_commands': len(group.findall('.//a:pathLst/a:path/*', NS)),
        'native_vertices': len(group.findall('.//a:pathLst/a:path/a:moveTo', NS)) +
                           len(group.findall('.//a:pathLst/a:path/a:lnTo', NS)),
        'gradient_stops': len(group.findall('.//a:gsLst/a:gs', NS)),
        'role_edit_shapes': dict(sorted(Counter(_metadata(s)['role'] for s in group.findall('.//p:sp', NS)).items()))}


def _constant_domain(source):
    outer = source.stations[0][1]; inner = source.stations[source.floor_index][2]
    if any(row[1] != outer for row in source.stations) or any(row[2] != inner for row in source.stations[source.floor_index:]):
        raise AssertionError('smooth oracle only covers constant outer/effective inner radius')
    return outer, inner


def analytic_normal(source, camera, role, point):
    """Independent world-ray/cylinder quadratic, with material-outward normals."""
    if role in ('top_rim', 'floor'):
        return (0., 1., 0.)
    if role in ('bottom_rim', 'bottom'):
        return (0., -1., 0.)
    outer, inner = _constant_domain(source)
    radius = outer if role == 'outer' else inner
    a, e = radians(camera.azimuth), radians(camera.elevation)
    u = (cos(a), 0., -sin(a))
    d = (sin(a) * sin(e), -cos(e), cos(a) * sin(e))
    v = (sin(a) * cos(e), sin(e), cos(a) * cos(e))
    screen = ((point[0] - camera.origin[0]) / camera.scale,
              (point[1] - camera.origin[1]) / camera.scale)
    base = tuple(u[k] * screen[0] + d[k] * screen[1] - source.center[k] for k in range(3))
    qa = v[0] * v[0] + v[2] * v[2]
    qb = 2 * (base[0] * v[0] + base[2] * v[2])
    qc = base[0] * base[0] + base[2] * base[2] - radius * radius
    discriminant = qb * qb - 4 * qa * qc
    if qa < 1e-8 or discriminant <= 0:
        raise AssertionError('color ray is outside the cylinder radial domain')
    root = sqrt(discriminant)
    depth = (-qb + root) / (2 * qa) if role == 'outer' else (-qb - root) / (2 * qa)
    sign = 1 if role == 'outer' else -1
    normal = (sign * (base[0] + depth * v[0]) / radius, 0.,
              sign * (base[2] + depth * v[2]) / radius)
    if abs(hypot(*normal) - 1) > 1e-8:
        raise AssertionError('independent ray normal is not unit length')
    return normal


def analytic_color(source, camera, material, role, point):
    normal = analytic_normal(source, camera, role, point)
    light_length = hypot(*material.light)
    brightness = material.ambient + (1 - material.ambient) * max(0.,
        sum(a * b / light_length for a, b in zip(normal, material.light)))
    color = getattr(material, 'rim' if role.endswith('_rim') else role)
    return tuple(int(color[i:i + 2], 16) * brightness for i in (0, 2, 4))


def _triangles(source, camera, segments):
    from shapely.geometry import LineString, Polygon
    triangles = []; edges = []; polygons = []; points = []
    for role, face in source_faces(source, segments):
        projected_face = tuple(projected(camera, p) for p in face)
        points.extend(projected_face)
        edges.extend(LineString((a[:2], b[:2])) for a, b in zip(projected_face, projected_face[1:] + projected_face[:1]))
        polygon = Polygon([p[:2] for p in projected_face])
        if polygon.area > 1e-10:
            polygons.append(polygon)
        for j in range(1, len(projected_face) - 1):
            a, b, c = projected_face[0], projected_face[j], projected_face[j + 1]
            den = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(den) > 1e-10:
                triangles.append((role, a, b, c, den))
    return triangles, edges, polygons, points


def _ray_role(point, triangles):
    x, y = point; hits = []
    for role, a, b, c, den in triangles:
        u = ((x - a[0]) * (c[1] - a[1]) - (y - a[1]) * (c[0] - a[0])) / den
        v = ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])) / den
        if min(u, v, 1 - u - v) >= -1e-10:
            hits.append((a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2]), role))
    return max(hits)[1] if hits else None


def _source_projection_union(source,camera,segments,polygons,points):
    """Independent convex prism projection and true through-ray aperture.

    The finite regular cylinder is the extrusion of a convex regular polygon.
    Its outer silhouette is the hull of both endpoint rings. A ray traverses
    an empty through channel iff it lies inside BOTH projected inner end
    polygons; convexity then keeps the entire intervening line in the channel.
    A bottomed source has no empty through ray. This analytic set identity
    avoids using a noisy many-face overlay as the silhouette oracle.
    """
    from math import pi
    from shapely.geometry import Polygon,MultiPoint
    from shapely.ops import unary_union
    raw = unary_union(polygons)
    def ring(y,r):
        cx,cy,cz=source.center
        return tuple(projected(camera,(cx+r*cos(2*pi*j/segments),cy+y,cz+r*sin(2*pi*j/segments)))[:2]
                     for j in range(segments))
    low,high=source.stations[0],source.stations[-1]
    outer=MultiPoint((*ring(low[0],low[1]),*ring(high[0],high[1]))).convex_hull
    hole=Polygon(ring(low[0],low[2])).intersection(Polygon(ring(high[0],high[2]))) if source.floor_index==0 else Polygon()
    expected=outer.difference(hole)
    if not raw.is_valid or not expected.is_valid:
        raise AssertionError('invalid independently projected source union')
    changed_area = raw.symmetric_difference(expected).area
    area_limit = 1e-8*sum(p.length for p in polygons)
    if not isfinite(changed_area) or changed_area > area_limit:
        raise AssertionError(('independent convex silhouette differs from raw source-face union', changed_area, area_limit))
    def holes(geometry):
        parts = tuple(geometry.geoms) if hasattr(geometry, 'geoms') else (geometry,)
        return [Polygon(ring).area for part in parts for ring in part.interiors]
    return expected, {'method':'convex outer endpoint hull minus intersection of inner end projections for through rays',
        'raw_hole_areas_px2': holes(raw), 'analytic_hole_areas_px2': holes(expected),
        'raw_area_px2': raw.area, 'analytic_area_px2': expected.area,
        'symmetric_difference_area_px2': changed_area,
        'area_change_limit_px2': area_limit,
        'scope':'Independent convex extrusion identity; raw trig triangles still drive depth/roles; no native repair or tolerance relaxation.'}


def oracle(path, source, camera, segments, group_name='B', *, material=HollowMaterial(),
           grid=31, color_tolerance=3., boundary_tolerance_px=.015,
           smooth=True, boundary_exclusion_px=.012,expected_source_sha256=None):
    """Independent source -> final OOXML coverage, roles, fill and edge probes.

    ``smooth=False`` checks the faceted A geometry/roles without claiming its
    per-face colors equal the analytic cylinder.  Strict defaults detect native
    path, role, fill, gradient-angle/stop and provenance tampering.  The scalar
    boundary tolerance is a numerical acceptance threshold, not an interval
    safety proof.  Caller camera must describe final page coordinates.
    """
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union
    if type(grid) is not int or not 9 <= grid <= 151 or not 5 <= abs(camera.elevation) <= 80:
        raise AssertionError('bounded oracle grid and 5..80 degree elevation required')
    if type(segments) is not int or segments < 12 or segments > 96 or segments % 4:
        raise AssertionError('bounded source segments required')
    _constant_domain(source)
    native = decode(path, group_name)
    group_meta = _metadata(_group(_xml(path), group_name))
    if group_meta.get('source_id') != source.source_id:
        raise AssertionError('group source ID mismatch')
    digest = group_meta.get('source_sha256')
    if type(digest) is not str or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise AssertionError('missing native source hash')
    if expected_source_sha256 is not None and digest!=expected_source_sha256:
        raise AssertionError('saved native source hash differs from frozen external source plan')
    triangles, edges, polygons, points = _triangles(source, camera, segments)
    source_union, source_overlay = _source_projection_union(source,camera,segments,polygons,points)
    native_union = unary_union([row['geometry'] for row in native])
    boundary_error = source_union.boundary.hausdorff_distance(native_union.boundary)
    # The faceted A control is permitted to reveal its previously qualified
    # subpixel inter-face cracks.  Their interior boundaries can be far from
    # the genuine source silhouette despite a tiny missing ink area.  Keep
    # that measured failure visible; do not reject A as though it used B's
    # shared-role/shared-grid continuity contract.
    if not isfinite(boundary_error) or smooth and boundary_error > boundary_tolerance_px:
        raise AssertionError(('source/native silhouette boundary error', boundary_error))
    overlap = sum(row['geometry'].area for row in native) - native_union.area
    if smooth and overlap > 1e-6:
        raise AssertionError(('native role overlap', overlap))
    all_source_roles = {role for role, _ in source_faces(source, segments)}
    role_counts = Counter(); min_edge = float('inf'); off_grid = 0
    for row in native:
        meta = row['metadata']; role = row['role']; role_counts[role] += 1
        if meta.get('source_id') != source.source_id or meta.get('source_sha256') != digest:
            raise AssertionError('inconsistent native source provenance')
        indices = meta.get('face_sources')
        if type(indices) not in (list, tuple) or not indices or any(type(i) is not int or not 0 <= i < len(source_faces(source, segments)) for i in indices):
            raise AssertionError('invalid native source-face attribution')
        if role not in all_source_roles or any(source_faces(source, segments)[i][0] != role for i in indices):
            raise AssertionError('native role/source-face attribution mismatch')
        if smooth and ((role in ('outer', 'inner')) != (row['fill']['kind'] == 'linear')):
            raise AssertionError('smooth side walls require gradient; planar roles require solid')
        if smooth and row['fill']['kind'] == 'linear' and row['fill']['angle_units'] != 0:
            raise AssertionError('continuous cylinder field must have a horizontal native angle')
        ring = []
        for command in row['commands']:
            if command[0] == 'Z':
                for a, b in zip(ring, ring[1:] + ring[:1]):
                    min_edge = min(min_edge, hypot(b[0] - a[0], b[1] - a[1]))
                ring = []
            else:
                p = command[1:]; ring.append(p)
                if any(abs(v * 1016 - round(v * 1016)) > 1e-6 for v in p):
                    off_grid += 1
    if smooth and off_grid:
        raise AssertionError('saved surface vertices are not on the page 10-EMU grid')
    if min_edge <= 0:
        raise AssertionError('saved native surface has a collapsed edge')
    left = min(p[0] for p in points) - 1; right = max(p[0] for p in points) + 1
    top = min(p[1] for p in points) - 1; bottom = max(p[1] for p in points) + 1
    checked = covered = 0; observed = set(); color_counts = Counter(); max_color = 0.
    native_boundaries = [row['geometry'].boundary for row in native]
    def color_check(row, point):
        nonlocal max_color
        if not smooth:
            return
        expected = analytic_color(source, camera, material, row['role'], point)
        actual = fill_color(row['fill'], point)
        error = max(abs(a - b) for a, b in zip(actual, expected))
        if not isfinite(error) or error > color_tolerance:
            raise AssertionError(('native/analytic encoded RGB error', row['name'], point, error, actual, expected))
        color_counts[row['role']] += 1; max_color = max(max_color, error)
    for i in range(grid):
        for j in range(grid):
            point = (left + (right - left) * (j + .317) / grid,
                     top + (bottom - top) * (i + .413) / grid)
            p = Point(point)
            if min(edge.distance(p) for edge in edges) < boundary_exclusion_px:
                continue
            if min((boundary.distance(p) for boundary in native_boundaries), default=100) < boundary_exclusion_px:
                continue
            expected = _ray_role(point, triangles)
            actual = [row for row in native if row['geometry'].contains(p)]
            if len(actual) != int(expected is not None) or expected is not None and actual[0]['role'] != expected:
                raise AssertionError(('source/native coverage or role mismatch', source.source_id, point,
                                      expected, [row['role'] for row in actual]))
            checked += 1
            if expected:
                covered += 1; observed.add(expected); color_check(actual[0], point)
    if checked < grid * grid * .80:
        raise AssertionError('insufficient independent source/native admitted probes')
    # A grid can miss a narrow wall.  Intersect dense *saved* vertical sections
    # and evaluate their interior midpoints against the independent radial ray.
    if smooth:
        for row in native:
            if row['role'] not in ('outer', 'inner'):
                color_check(row, row['geometry'].representative_point().coords[0])
                continue
            x0, y0, x1, y1 = row['geometry'].bounds
            for i in range(1, 128):
                x = x0 + (x1 - x0) * i / 128
                section = row['geometry'].intersection(LineString(((x, y0 - 1), (x, y1 + 1))))
                parts = tuple(section.geoms) if hasattr(section, 'geoms') else (section,)
                for part in parts:
                    if part.geom_type != 'LineString' or part.length < 2 * boundary_exclusion_px:
                        continue
                    p = part.interpolate(.5, normalized=True)
                    if row['geometry'].boundary.distance(p) >= boundary_exclusion_px:
                        color_check(row, p.coords[0])
    costs = native_costs(path, group_name)
    return {'oracle': 'Independent R11 trig/source sectors + polyhedral depth -> saved native polygons; independent world-ray/cylinder normals -> serialized RGB stops.',
        'scope': 'Finite numeric native-geometry and encoded-RGB probes; PowerPoint render/edit not run.',
        'admitted_probes': checked, 'covered_probes': covered, 'visible_roles': sorted(observed),
        'boundary_exclusion_px': boundary_exclusion_px,
        'native_area_px2': native_union.area,
        'native_source_symmetric_difference_area_px2': native_union.symmetric_difference(source_union).area,
        'native_source_boundary_hausdorff_px': boundary_error,
        'source_projection_numeric_overlay': source_overlay,
        'native_pair_overlap_area_px2': max(0., overlap),
        'native_min_edge_px': min_edge,
        'native_vertices_off_10emu_page_grid': off_grid,
        'native_holes': sum(len(p.interiors) for p in (tuple(native_union.geoms) if hasattr(native_union, 'geoms') else (native_union,))),
        'role_components': dict(sorted(role_counts.items())),
        'color_probes_by_role': dict(sorted(color_counts.items())),
        'max_encoded_channel_error': max_color if smooth else None,
        'color_tolerance': color_tolerance if smooth else None,
        'color_comparison': 'analytic smooth cylinder' if smooth else 'omitted for faceted A control',
        'native_costs': costs, 'source_sha256': digest, 'powerpoint': 'not run'}
