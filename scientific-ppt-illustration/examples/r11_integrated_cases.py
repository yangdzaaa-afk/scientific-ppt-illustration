# SPDX-License-Identifier: MIT
"""Authored R11 world inputs; these are schematic, not device measurements."""
from dataclasses import asdict
from math import cos, pi

from curved_sweep import CurvedSweep, SweepAppearance, prepare_curved_sweep, surface_point
from curved_sweep_cases import source_mesh
from grain_texture import GrainSpec
from hollow_revolution import HollowProfile, HollowMaterial, prepare_hollow
from material_compiler import MaterialSpec
from planar_geometry import PolygonRegion
from planar_shadows import (ReceiverPlane, ShadowOccluder, ShadowLight,
                            ShadowStyle, prepare_planar_shadows)
from spatial_geometry import Camera
from visual_region import (VisualTexture, SurfaceFinish, prepare_visual_region)


SCOPE = ('Authored spatial concept; model units are illustrative. No named apparatus, '
         'measured microstructure, adsorption pose, reaction or transport result is asserted.')


def cases():
    """Two complete compositions, one shared camera/light per world."""
    base = {
        'page': {'width': 1400, 'height': 850},
        'camera': {'projection': 'orthographic', 'azimuth': 20, 'elevation': 25,
                   'origin': (660, 614), 'scale': 86},
        'light': (-.3, .8, .6),
        'receiver': {'origin': (0, 0, 0), 'u': (1, 0, 0), 'v': (0, 0, -1)},
        'outer_uv': ((-4.8, -2), (4.8, -2), (4.8, 2), (-4.8, 2)),
        'holes_uv': (((2.8, -1.3), (3.7, -1.3), (3.7, -.45), (2.8, -.45)),),
        'cavity_center': (.7, 0, 0),
        'scope': SCOPE,
        'intent_id': 'R11-common-world-cavity-and-bent-feed',
        'intent_adaptations': (
            'Original azimuth 20/elevation 25 retained; page origin/scale adjusted from (700,600)/90 to (660,614)/86 for composition.',
            'Receiver x half-extent widened 4.6 to 4.8; rectangular aperture edge 3.6/-0.6 becomes 3.7/-0.45 for clear native opening.',
            'Feed control points shifted 0.3 model units left to preserve an explicit positive gap outside the cavity.',
            'One directional hard shadow replaces proposed multiple samples; no continuous soft-shadow claim.',
            'Independent sourced water reference uses its own declared local view and angstrom scale, not an assembly adsorption pose.',
            'Three public-API surface query marks are illustrative geometric references only.'),
        'source_mesh_sampling': {'longitudinal': 16, 'radial': 8},
    }
    return (
        {**base, 'id': 'cavity-feed-1', 'background': 'F8FAFB',
         'title': 'A curved feed above an open cavity',
         'subtitle': 'Common world geometry · perforated metallic receiver · directional contact shadow',
         'stations': ((0, 1.12, 0), (.25, 1.12, .86), (2.5, 1.28, 1.02)),
         'cubics': (((-3.7, 3.7), (-2.9, 3.7), (-2.1, 3.0), (-1.3, 3.0)),),
         'radius': .15, 'grain_seed': 2811,
         'receiver_rgb': 'B7C8CF', 'cavity_outer': '689B9E', 'feed_rgb': 'C1A171'},
        {**base, 'id': 'cavity-feed-2', 'background': 'EDF3F2',
         'title': 'Wall thickness and feed clearance',
         'subtitle': 'A second schematic profile; the camera and world light remain shared',
         'stations': ((0, 1.2, 0), (.35, 1.2, .82), (2.8, 1.05, .67)),
         'cubics': (((-3.7, 4.0), (-2.9, 4.0), (-2.1, 3.3), (-1.3, 3.3)),),
         'radius': .18, 'grain_seed': 2811,
         'receiver_rgb': 'B7C8CF', 'cavity_outer': '689B9E', 'feed_rgb': 'C1A171'},
    )


def prepare_world(case):
    """Reuse generic plans; every receiver pass consumes exactly one region."""
    from shapely.geometry import MultiPoint
    camera = Camera(**case['camera'])
    receiver = ReceiverPlane(**case['receiver'])
    domain = PolygonRegion(case['outer_uv'], case['holes_uv'])
    projected = PolygonRegion(
        tuple(camera.project(receiver.world(p))[:2] for p in case['outer_uv']),
        tuple(tuple(camera.project(receiver.world(p))[:2] for p in hole)
              for hole in case['holes_uv']))
    finish = prepare_visual_region(
        projected,
        MaterialSpec(material='metal', base_rgb=case['receiver_rgb'],
                     light_direction=case['light'], roughness=.48,
                     specular_strength=.18, highlight_width=.46,
                     edge_darkening=.14, contact_strength=0, texture_strength=0),
        (VisualTexture('concept-grains', GrainSpec('7E979F', case['grain_seed'], 92, .65, 11)),),
        stroke='708D98', line_width=.65,
        finish=SurfaceFinish(coordinated=True, edge_width=1., edge_strength=.25,
                             min_texture_width=.5, min_texture_pitch=8,
                             max_texture_coverage=.16))
    source = HollowProfile(case['stations'], floor_index=1,
                           center=case['cavity_center'], source_id='concept:'+case['id'])
    hollow = prepare_hollow(source, camera,
        material=HollowMaterial(outer=case['cavity_outer'], inner='AFC9C9',
                               rim='C5DCDC', floor='799F9F', bottom='527A80',
                               light=case['light'], ambient=.45))
    sweep_source = CurvedSweep(case['cubics'], case['radius'])
    sweep = prepare_curved_sweep(sweep_source, camera,
        appearance=SweepAppearance(case['feed_rgb'], case['light'], .4))
    reference_sites=[]
    for identity,t,phi in (('A',.2,-.15),('B',.5,.1),('C',.8,-.1)):
        world,normal,page=surface_point(sweep_source,camera,0,t,phi)
        reference_sites.append({'id':identity,'segment':0,'t':t,'phi_radians':phi,
                                'world':world,'normal':normal,'page':page,
                                'scope':'Illustrative geometric surface reference, not an atom or adsorption site.'})
    feed_mesh = source_mesh(sweep_source, **case['source_mesh_sampling'])
    occluders = (ShadowOccluder('Cavity', hollow.geometry.mesh, source.source_id),
                 ShadowOccluder('Bent feed', feed_mesh, 'same cubic/plane/radius discrete source'))
    # Exactly one world direction: true contact and finite mesh projection,
    # without presenting a three-level penumbra as a continuous soft shadow.
    shadow = prepare_planar_shadows(receiver, domain, occluders, camera,
        light=ShadowLight((case['light'],)), style=ShadowStyle('294451', .27))
    hollow_region = PolygonRegion.from_polygons(hollow.outline_polygons)
    # A declared Bezier control hull conservatively contains the actual native
    # envelope and both terminal disks. It is an obstacle, not replacement ink.
    points = tuple((row[j], row[j+1]) for layer in sweep.layers
                   for row in layer.commands for j in range(1, len(row), 2))
    native_control_hull = MultiPoint(points).convex_hull
    controls = [camera.project((x,y,0))[:2] for c in sweep_source.cubics for x,y in c]
    # The projected centerline is in its source cubic hull; every surface point
    # is within scale*radius of it. The circumscribed octagon supplies a small,
    # conservative routing hull instead of spending nodes on shading patches.
    coarse = MultiPoint(controls).convex_hull.buffer(
        camera.scale*case['radius']/cos(pi/8), quad_segs=2)
    if not coarse.covers(native_control_hull):
        raise AssertionError('declared conservative sweep obstacle misses native controls')
    sweep_region = PolygonRegion.from_geometry(coarse)
    obstacles = (
        ('receiver', 'world:receiver', PolygonRegion.from_geometry(
            finish.obstacle_region.as_polygon_region().to_geometry().buffer(.4, join_style=2))),
        ('cavity', source.source_id, PolygonRegion.from_geometry(
            hollow_region.to_geometry().convex_hull.buffer(.1, join_style=2))),
        ('feed', 'world:bent-feed', PolygonRegion.from_geometry(
            sweep_region.to_geometry().buffer(.1, join_style=2))),
    )
    return {'camera': camera, 'receiver': receiver, 'domain': domain,
            'projected_receiver': projected, 'finish': finish, 'hollow': hollow,
            'sweep': sweep, 'feed_mesh': feed_mesh, 'shadow': shadow,
            'obstacles': obstacles,'reference_sites':tuple(reference_sites),
            'source': {**case, 'hollow_source': asdict(source),
                       'sweep_source': asdict(sweep_source),
                       'feed_shadow_mesh': asdict(feed_mesh),
                       'hollow_shadow_mesh': asdict(hollow.geometry.mesh),
                       'hollow_segments': hollow.geometry.segments,
                       'planning_obstacle_contracts':{
                           'receiver':'Actual native region plus .4px full-stroke guard; retains its aperture.',
                           'cavity':'Conservative convex hull of actual visible native polygons plus .1px guard; no replacement of rendered ink.',
                           'feed':'Source cubic projected control hull expanded by projected tube radius; checked to cover native path control hull.'},
                       'reference_sites':reference_sites}}
