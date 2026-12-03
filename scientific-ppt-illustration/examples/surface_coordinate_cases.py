# SPDX-License-Identifier: MIT
"""Caller-declared conceptual sites, not experimental atom/receptor coordinates."""
from math import cos, pi, radians, sin, sqrt

from material_compiler import GeometryFrame
from oblique_tube_surface import ObliqueTube
from smooth_surface import BentRibbon, RadiusTube
from spatial_geometry import Camera
from surface_coordinates import SurfaceMap


def cases():
    result = []
    for variant in (0, 1):
        roll = -12 if variant == 0 else 18
        sphere = SurfaceMap(GeometryFrame('sphere', (340, 325), (278, 278), rotation_deg=roll))
        collector = SurfaceMap(GeometryFrame('cylinder_side', (900, 355), (140, 250), rotation_deg=-roll/2))
        support = SurfaceMap(GeometryFrame('plane', (340, 476), (425, 48), rotation_deg=0))
        sites = [('Catalyst surface', .36, .36, 'O* adsorption motif', (55, 150)),
                 ('Catalyst surface', .61, .34, 'Surface reaction site', (430, 150)),
                 ('Catalyst surface', .39, .67, 'Ligand anchoring site', (55, 540)),
                 ('Catalyst surface', .62, .64, 'Product release site', (430, 540)),
                 ('Collector side', .62, .31, 'Collector probe', (785, 155)),
                 ('Carrier panel', .68, .55, 'Support contact marker', (760, 540))]
        result.append(dict(id=f'catalysis-{variant+1}', kind='catalysis', title='Catalytic sites on a supported particle',
                           subtitle=f'Variant {variant+1}: material frame roll {roll:+} degrees; all sites are schematic UV declarations.',
                           components=(('Carrier panel', support, 'A6B3BF'), ('Catalyst surface', sphere, 'C39A58'),
                                       ('Collector side', collector, '6F91A1')), sites=sites,
                           footer='Surface points are exact analytic sphere/plane/cylinder maps; material shading is a fixed-view visual recipe.'))
        if variant == 0:
            surface = RadiusTube(8.1, (.72, 1.12, .51, .86), center=(0, 0, 0))
            camera = Camera(azimuth=0, elevation=0, origin=(600, 325), scale=70)
            vs = (.76, .24, .76, .24, .76, .24)
        else:
            surface = ObliqueTube(8.1, .66, 1.05)
            camera = Camera(azimuth=31, elevation=24, origin=(600, 325), scale=70)
            # theta close to the front-most meridian, with alternating offsets.
            vs = (.13, .27, .13, .27, .13, .27)
        labels = ('Affinity motif A', 'Ligand tether', 'Receptor-like marker', 'Binding motif B', 'Recognition site', 'Functional tag')
        sites = [('Scaffold surface', u, v, label, (x, y)) for u, v, label, x, y in zip(
            (.12, .25, .42, .57, .74, .88), vs, labels, (155, 220, 475, 540, 785, 860), (160, 480, 160, 480, 160, 480))]
        result.append(dict(id=f'biointerface-{variant+1}', kind='biointerface', title='Functional motifs on a tubular biointerface',
                           subtitle=f'Variant {variant+1}: '+('variable-radius side view' if variant == 0 else 'oblique tapered tube with a visible end cap')+'.',
                           components=(('Scaffold surface', SurfaceMap(surface, camera), '72AFA2'),), sites=sites,
                           footer='The body is a solid scaffold; these surface tethers are conceptual functional sites, not protein structures or an internal lumen.'))
        controls = (((-4,0,0),(-1.5,0,1.2),(1.5,0,-.8),(4,0,.2)) if variant == 0
                    else ((-4,0,.1),(-1.7,0,-.9),(1.8,0,1.35),(4,0,.4)))
        ribbon = BentRibbon(controls, 2.05 if variant == 0 else 2.45)
        camera = Camera(azimuth=-12 if variant == 0 else 16, elevation=24 if variant == 0 else 19,
                        origin=(600, 325), scale=67)
        labels = ('Contact pad A', 'Sensing node', 'Carrier injection', 'Functional coating', 'Readout node', 'Contact pad B')
        sites = [('Flexible substrate', u, v, label, (x, y)) for u, v, label, x, y in zip(
            (.08,.23,.41,.58,.76,.92), (.75,.25,.75,.25,.75,.25), labels,
            (155,225,470,545,795,865), (155,485,155,485,155,485))]
        result.append(dict(id=f'flexible-device-{variant+1}', kind='flexible-device', title='Functional nodes on a bent electronic substrate',
                           subtitle=f'Variant {variant+1}: curved zero-thickness ribbon, explicit transverse coordinates and fixed orthographic camera.',
                           components=(('Flexible substrate', SurfaceMap(ribbon, camera), '6B8FA8'),), sites=sites,
                           footer='Functional markers follow the declared parametric surface; moving a PowerPoint path does not recompute its attached labels.'))
    return tuple(result)


def _power(c, t):
    return c[0]+3*(c[1]-c[0])*t+3*(c[2]-2*c[1]+c[0])*t*t+(c[3]-3*c[2]+3*c[1]-c[0])*t*t*t


def oracle_point(g, u, v):
    """Independent power-basis/trigonometric source, not source.point or map."""
    if type(g) is GeometryFrame:
        w, h = g.size
        if g.kind == 'plane':
            x, y, z = w*(u-.5), h*(v-.5), 0.
        elif g.kind == 'cylinder_side':
            theta = pi*(u-.5)
            x, y, z = w/2*sin(theta), h*(v-.5), w/2*cos(theta)
        else:
            theta, phi = 2*pi*(u-.5), pi*(v-.5)
            x, y, z = w/2*sin(theta)*cos(phi), w/2*sin(phi), w/2*cos(theta)*cos(phi)
        a = radians(g.rotation_deg)
        return g.center[0]+x*cos(a)-y*sin(a), g.center[1]+x*sin(a)+y*cos(a), z
    if type(g) is BentRibbon:
        return tuple(_power(tuple(p[k] for p in g.controls), u)+(g.width*(v-.5) if k == 1 else 0.) for k in range(3))
    if type(g) is RadiusTube:
        radius, theta = _power(g.radii, u), pi*(v-.5)
        return g.center[0]+g.length*(u-.5), g.center[1]+radius*sin(theta), g.center[2]+radius*cos(theta)
    radius, theta = g.radius_start+(g.radius_end-g.radius_start)*u, 2*pi*v
    return g.center[0]+g.length*(u-.5), g.center[1]+radius*cos(theta), g.center[2]+radius*sin(theta)


def oracle_normal(g, u, v):
    h = 1e-6
    left, right = oracle_point(g, u-h, v), oracle_point(g, u+h, v)
    bottom, top = oracle_point(g, u, v-h), oracle_point(g, u, v+h)
    a, b = tuple(y-x for x,y in zip(left,right)), tuple(y-x for x,y in zip(bottom,top))
    n = (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
    length = sqrt(sum(x*x for x in n))
    sign = -1 if type(g) is ObliqueTube else 1
    return tuple(sign*x/length for x in n)


def oracle_project(mapping, point):
    # Cases use identity pose. General pose is independently tested against
    # transform_points; do not silently reuse production pose for this oracle.
    assert mapping.pose.translation == (0.,0.,0.) and mapping.pose.rotation == (0.,0.,0.) and mapping.pose.scale == 1.
    if mapping.camera is None:
        return point[:2]
    camera = mapping.camera
    a, e = radians(camera.azimuth), radians(camera.elevation)
    x, y, z = point
    return (camera.origin[0]+camera.scale*(x*cos(a)-z*sin(a)),
            camera.origin[1]+camera.scale*(x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e)))
