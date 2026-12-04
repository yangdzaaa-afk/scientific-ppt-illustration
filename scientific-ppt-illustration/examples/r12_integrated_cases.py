# SPDX-License-Identifier: MIT
"""Two authored R12 compositions reusing one R11 world/source declaration.

The HOH reference keeps its own angstrom camera. No adsorption pose, measured
grain field, apparatus dimension or physical transfer relation is inferred.
"""
from dataclasses import asdict

from r11_integrated_cases import cases as r11_cases, prepare_world as r11_world
from build_r11_integrated_benchmark import prepare_structure as r11_structure, annotations as r11_annotations
from hollow_surface import prepare_hollow_surface
from curved_color_field import CurvedFieldOptions, prepare_curved_color_field
from cylinder_bonds import CylinderBondOptions, prepare_cylinder_bonds, annotation_geometry
from planar_geometry import PolygonRegion


def cases():
    base = r11_cases()[0]
    scope = ('Authored geometric schematic. Relative dimensions, grains, surface references and direction '
             'are illustrative; the independent HOH inset does not specify adsorption or a reaction.')
    return (
        {**base, 'id':'r12-integrated-white', 'background':'FFFFFF',
         'title':'Continuous surfaces around a true open cavity',
         'subtitle':'One world camera and light | grained receiver | complete native transfer band',
         'stations':((0,1.28,0),(.25,1.28,1.02),(2.5,1.28,1.02)),
         'scope':scope, 'arrow_widths':(2.2,4.4,7.2,4.1)},
        {**base, 'id':'r12-integrated-color', 'background':'EAF1F2',
         'title':'Wall thickness in the same continuous assembly',
         'subtitle':'Same authored relationships | one world camera and light | independent molecular view',
         'stations':((0,1.28,0),(.32,1.28,.91),(2.5,1.28,.91)),
         'scope':scope, 'arrow_widths':(2.7,5.5,7.8,4.6)},
    )


def prepare_world(case):
    """Keep the exact baseline source mesh for shadow; replace visual adapters."""
    world = r11_world(case)
    hollow = prepare_hollow_surface(world['hollow'].source, world['camera'], material=world['hollow'].material)
    if hollow.geometry != world['hollow'].geometry:
        raise AssertionError('continuous hollow changed the world mesh supplied to shadow')
    sweep = prepare_curved_color_field(world['sweep'].sweep, world['camera'],
        appearance=world['sweep'].appearance, options=CurvedFieldOptions(mode='interior-cover'))
    if sweep.baseline != world['sweep']:
        raise AssertionError('interior cover changed source curve, geometry, view, light or original field')
    world['hollow'], world['sweep'] = hollow, sweep
    actual = PolygonRegion.from_polygons(hollow.outline_polygons).to_geometry()
    world['obstacles'] = tuple((identity,source,PolygonRegion.from_geometry(actual.buffer(.1,join_style=2)))
        if identity == 'cavity' else (identity,source,region) for identity,source,region in world['obstacles'])
    world['source']['planning_obstacle_contracts']['cavity'] = 'Actual continuous role union with .1px native guard; no convex-hole replacement.'
    world['source']['constant_radius_hollow_adaptation'] = 'Explicit new constant-radius profile; same exact closed mesh passed to planar shadow.'
    world['source']['curved_field_mode'] = 'interior-cover; same baseline source and discrete source mesh shadow'
    # Explicit optional art control from main's approved core increment. No
    # source, light, radius or threshold is altered to force its admission.
    from shadow_feather import ShadowFeatherOptions,prepare_shadow_feather
    options = ShadowFeatherOptions(radius_page_px=1.2)
    try:
        feather = prepare_shadow_feather(world['shadow'],options=options)
    except ValueError as error:
        if 'component core' not in str(error): raise
        world['feather'] = None
        world['feather_decision'] = {'requested_radius_page_px':1.2,'selected':'hard',
            'reason':str(error),'source_or_light_altered':False}
    else:
        world['feather'] = feather
        world['feather_decision'] = {'requested_radius_page_px':1.2,'selected':'native-softEdge-art',
            'components':[asdict(c) for c in feather.components],'source_or_light_altered':False}
    world['source']['shadow_feather_decision'] = world['feather_decision']
    return world


def prepare_structure(case):
    """Reuse retained RCSB data/transcription oracle and independent local view."""
    from shapely.geometry import MultiPoint
    structure = r11_structure(case)
    old = structure['plan']
    plan = prepare_cylinder_bonds(old.structure, old.camera, old.displays,
        options=CylinderBondOptions(radius=.0275, light=case['light']))
    geometry = annotation_geometry(plan)
    points = [p for row in (*geometry['atoms'],*geometry['bonds'])
              for outer,holes in row['contour'] for ring in (outer,*holes) for p in ring]
    if not structure['obstacle'][2].to_geometry().covers(MultiPoint(points)):
        raise AssertionError('independent HOH planning envelope misses actual cylinder/atom contours')
    structure['plan'] = plan
    structure['record'].update({'rendering':'finite circular cylinder bonds with local depth; sourced atoms unchanged',
        'cylinder_options':asdict(plan.options),'plan_sha256':plan.sha256,
        'source_aware_geometry':geometry})
    return structure


def annotations(case, world, structure):
    """Reuse one label/real-region source; explicitly choose variable-arrow type."""
    from copy import deepcopy
    from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
    from scene_variable_arrows import register_variable_arrow_scene
    scene, _, _, face = r11_annotations(case, world, structure=structure)
    scene = deepcopy(scene)
    obj = scene['objects'][0]; obj['type'] = 'variable_arrow_scene'
    geometry = obj['geometry']
    for row in geometry['routes']:
        row.pop('width')
        row.update({'width_controls':list(case['arrow_widths']), 'head_length':15., 'head_width':14.,
            'band_tolerance':.18, 'arc_tolerance':.005, 'fit_spans':3, 'handle_fraction':.4,
            'color_knots':[[0.,'386C83'],[.4,'6FA7A5'],[1.,'C49450']],
            'max_nodes':900,'max_visibility_edges':400000,
            'strategies':[{'routing_margin':0},{'routing_margin':9}]})
    for row in geometry['labels']:
        if row['id'] == 'direction-label': row['text'] = 'Conceptual direction'
        if row['id'] == 'water-title': row['text'] = 'HOH | independent molecular view'
        if row['id'] == 'scope': row['text'] = 'Schematic: grains, reference marks and arrow width are authored visual controls; no adsorption or kinetics are asserted.'
    registry = register_variable_arrow_scene(default_registry(), PreparedGeometry, font_faces={'sans':face})
    node = SceneCompiler(registry).prepare(scene)[3][0]
    if any(edge.band is None for edge in node.geometry.payload.edges):
        raise AssertionError('required complete variable arrow unplaced')
    return scene,node,registry,face
