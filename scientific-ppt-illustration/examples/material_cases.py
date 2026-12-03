# SPDX-License-Identifier: MIT
"""Original declarative cases for the analytic native material benchmark.

All dimensions are diagram coordinates.  Packing, layers and arrows express
conceptual relationships, never measured microstructure or device performance.
This module contains no instrument-specific geometry generator.
"""
from math import sqrt


PAGE_SIZE = (1200, 675)
MATERIALS = ('metal', 'matte-polymer', 'ceramic')
GEOMETRIES = ('plane', 'cylinder_side', 'sphere')
LIGHT_VARIANTS = (
    {'id': 'warm-left', 'light': (-.60, -.65, 1),
     'colors': ('B77B50', '3F9296', 'D6D4CA'), 'opacity': (100, 88, 97)},
    {'id': 'cool-right', 'light': (.72, -.32, 1),
     'colors': ('8F9EAF', '81659D', 'D5C69B'), 'opacity': (82, 100, 93)},
)
BACKGROUNDS = (('white', 'FFFFFF'), ('blue', 'E4EEF3'))


def component(name, kind, center, size, material, rgb, *, light=(-.60, -.65, 1),
              opacity=100, contact=0, rotation=0, texture=.04, seed=0):
    """A frame/material declaration consumed by the public compiler API."""
    return {'name': name, 'frame': {'kind': kind, 'center': list(center),
            'size': list(size), 'rotation_deg': rotation},
            'material': {'material': material, 'base_rgb': rgb, 'opacity': opacity,
                'light_direction': list(light), 'texture_strength': texture,
                'seed': seed, 'contact_strength': contact}}


def sample_cases():
    """Two light/color recipes on two backgrounds, nine samples per page."""
    pages = []
    for variant in LIGHT_VARIANTS:
        for bg_name, bg_rgb in BACKGROUNDS:
            rows = []
            for row, material in enumerate(MATERIALS):
                for col, kind in enumerate(GEOMETRIES):
                    size = ((190, 74), (154, 108), (108, 108))[col]
                    rows.append(component(
                        f'{variant["id"]}-{bg_name}-{material}-{kind}', kind,
                        (300 + 325*col, 194 + 159*row), size,
                        material, variant['colors'][row], light=variant['light'],
                        opacity=variant['opacity'][row], contact=0,
                        texture=(.07, .10, .04)[row], seed=1900+row*10+col))
            pages.append({'id': variant['id']+'-'+bg_name, 'type': 'samples',
                'title': 'NATIVE MATERIALS  /  ANALYTIC FRAME STUDY',
                'subtitle': f'{variant["id"]}  ·  {bg_name} background  ·  same recipes across declared geometry',
                'background': bg_rgb, 'components': rows,
                'light': list(variant['light']),
                'scope': 'Visual art controls and continuous vector gradients; no measured optical properties.'})
    return pages


def layered_contact_case():
    """A contacted laminate plus particulate layer, all using the same API."""
    light = (-.60, -.65, 1)
    rows = [
        component('laminate-collector', 'plane', (500, 500), (700, 54),
                  'metal', 'A77B54', light=light, texture=.05),
        component('laminate-functional-film', 'plane', (500, 440), (700, 66),
                  'matte-polymer', '478F96', light=light, texture=.07),
        component('laminate-separator', 'plane', (500, 385), (700, 44),
                  'ceramic', 'D9D2BD', light=light, texture=.025),
        component('laminate-particle-matrix', 'plane', (500, 330), (700, 66),
                  'matte-polymer', '576D7A', light=light, texture=.06),
        component('laminate-contact-left', 'cylinder_side', (220, 260), (32, 74),
                  'metal', 'ADB9C3', light=light, texture=0),
        component('laminate-contact-right', 'cylinder_side', (780, 260), (32, 74),
                  'metal', 'ADB9C3', light=light, texture=0),
    ]
    for i, (x, diameter) in enumerate(((300, 58), (398, 48), (494, 62), (590, 50), (687, 60))):
        rows.append(component(f'laminate-inclusion-{i+1}', 'sphere',
            (x, 354-diameter/2), (diameter, diameter), 'ceramic', 'BFCDBA',
            light=light, contact=.12, texture=.025, seed=2200+i))
    return {'id': 'layered-contact', 'type': 'concept',
        'title': 'CONTACTED LAMINATE  /  RELATIONSHIPS BEFORE APPEARANCE',
        'subtitle': 'Contacted layers, two terminals, a shared light direction and explicit particulate inclusions',
        'background': 'F7F9F9', 'components': rows, 'light': list(light),
        'labels': [
            {'name': 'terminals', 'text': 'Metal terminals', 'at': (900, 236),
             'target': 'laminate-contact-right', 'phase': 'metal',
             'leader': ((796, 252), (871, 252), (889, 250))},
            {'name': 'inclusions', 'text': 'Ceramic inclusions', 'at': (900, 300),
             'target': 'laminate-inclusion-5', 'phase': 'ceramic',
             'leader': ((717, 324), (872, 324), (889, 315))},
            {'name': 'separator', 'text': 'Ceramic interlayer', 'at': (900, 370),
             'target': 'laminate-separator', 'phase': 'ceramic',
             'leader': ((850, 385), (889, 385))},
            {'name': 'functional', 'text': 'Polymer functional film', 'at': (900, 430),
             'target': 'laminate-functional-film', 'phase': 'matte-polymer',
             'leader': ((850, 440), (889, 445))},
            {'name': 'collector', 'text': 'Metal support / collector', 'at': (900, 493),
             'target': 'laminate-collector', 'phase': 'metal',
             'leader': ((850, 500), (889, 507))},
        ],
        'arrows': [
            {'name': 'external-relation', 'points': ((220, 223), (220, 160), (780, 160), (780, 216)),
             'color': '947554', 'width': 2},
            {'name': 'transfer-a', 'points': ((410, 368), (410, 442)), 'color': 'F0D9A0', 'width': 2.2},
            {'name': 'transfer-b', 'points': ((550, 368), (550, 442)), 'color': 'F0D9A0', 'width': 2.2},
        ],
        'notes': [('external-note', 'External connection', (420, 128), 13),
                  ('transfer-note', 'Interlayer transfer direction', (340, 555), 13)],
        'relationships': [
            {'kind': 'touching', 'a': 'laminate-collector', 'b': 'laminate-functional-film', 'interface_y': 473},
            {'kind': 'touching', 'a': 'laminate-functional-film', 'b': 'laminate-separator', 'interface_y': 407},
            {'kind': 'touching', 'a': 'laminate-separator', 'b': 'laminate-particle-matrix', 'interface_y': 363},
            {'kind': 'touching', 'a': 'laminate-contact-left', 'b': 'laminate-particle-matrix', 'interface_y': 297},
            {'kind': 'touching', 'a': 'laminate-contact-right', 'b': 'laminate-particle-matrix', 'interface_y': 297},
        ],
        'scope': 'Conceptual architecture. Arrows indicate the chosen diagram relation, not a measured flux, reaction or scale.'}


def packed_layer_case():
    """Tangent circle packing, a binder pad and collector, with open-access arrows."""
    light = (.72, -.32, 1)
    rows = [
        component('packing-collector', 'plane', (545, 504), (760, 34),
                  'metal', '9FAFBE', light=light, texture=.04),
        component('packing-binder', 'plane', (545, 471), (760, 32),
                  'matte-polymer', '529695', light=light, texture=.07),
    ]
    contacts = []
    centers = []
    for level, xs in ((1, (340, 450, 560, 670, 780)), (0, (395, 505, 615, 725))):
        y = 400 if level else 400-55*sqrt(3)
        for i, x in enumerate(xs):
            is_metal = (i + level) % 3 == 1
            name = f'packing-row-{level}-particle-{i+1}'
            rows.append(component(name, 'sphere', (x, y), (110, 110),
                'metal' if is_metal else 'ceramic', 'AF805B' if is_metal else 'BACDB3',
                light=light, texture=.025, seed=2400+10*level+i,
                contact=.10 if level else 0))
            centers.append((name, x, y))
            if level:
                contacts.append({'kind': 'touching', 'a': name, 'b': 'packing-binder', 'interface_y': 455})
    for index, (name, x, y) in enumerate(centers):
        for other, ox, oy in centers[index+1:]:
            if abs((x-ox)**2+(y-oy)**2-110**2) < 1e-6:
                contacts.append({'kind': 'sphere_tangency', 'a': name, 'b': other,
                                 'distance': 110, 'radii': [55, 55]})
    contacts.append({'kind': 'touching', 'a': 'packing-binder', 'b': 'packing-collector', 'interface_y': 487})
    return {'id': 'packed-layer', 'type': 'concept',
        'title': 'MULTIPHASE PACKED LAYER  /  CONTACT AND ACCESS',
        'subtitle': 'Analytic tangent particles, a polymer contact pad and a metal support; illustrative phase identities',
        'background': 'EFF3F6', 'components': rows, 'light': list(light),
        'labels': [
            {'name': 'ceramic-phase', 'text': 'Ceramic particle phase', 'at': (910, 250),
             'target': 'packing-row-0-particle-4', 'phase': 'ceramic',
             'leader': ((752, 271), (885, 271), (900, 264))},
            {'name': 'metal-phase', 'text': 'Metal particle phase', 'at': (44, 343),
             'target': 'packing-row-1-particle-1', 'phase': 'metal',
             'leader': ((295, 370), (260, 364), (230, 358))},
            {'name': 'binder-phase', 'text': 'Polymer contact pad', 'at': (910, 452),
             'target': 'packing-binder', 'phase': 'matte-polymer',
             'leader': ((925, 471), (899, 466))},
            {'name': 'collector-phase', 'text': 'Metal support', 'at': (910, 503),
             'target': 'packing-collector', 'phase': 'metal',
             'leader': ((925, 504), (899, 516))},
        ],
        'arrows': [
            {'name': 'access-left', 'points': ((450, 167), (450, 236)), 'color': '54869F', 'width': 2.5},
            {'name': 'access-center', 'points': ((560, 167), (560, 236)), 'color': '54869F', 'width': 2.5},
            {'name': 'access-right', 'points': ((670, 167), (670, 236)), 'color': '54869F', 'width': 2.5},
        ],
        'notes': [('access-note', 'Access through interparticle spaces', (365, 126), 14),
                  ('tangent-note', 'Idealized equal-radius contacts separate particle packing from phase identity.', (238, 556), 13)],
        'relationships': contacts,
        'scope': 'Conceptual packing with equal diagram radii. Phase fractions, transport properties and microstructure are not measurements.'}


def research_cases():
    return (layered_contact_case(), packed_layer_case())


def scene_ir_case():
    """One explicit adapter scene, two size variants and independent light signs."""
    scene = {'schema_version': 1, 'page': {'width': 1200, 'height': 675},
        'parameters': {'base_w': 330, 'diameter': 116, 'post_h': 82,
                       'light_x': -.60, 'gap': 18},
        'metadata': {'scientific_scope': 'Conceptual support / particle / hovering probe relations; no inferred three-dimensional model.'},
        'objects': [
            {'id': 'scene-background', 'type': 'rect',
             'geometry': {'x': 0, 'y': 0, 'width': 1200, 'height': 675}, 'style': {'fill': 'F8F8F4'}},
            {'id': 'scene-title', 'type': 'text',
             'geometry': {'x': 44, 'y': 22, 'width': 1120, 'height': 36,
                          'text': 'EXPLICIT SCENE IR  /  PARAMETERS + ANCHOR DEPENDENCIES'},
             'style': {'font_size': 22, 'text_color': '203C4E'}},
            {'id': 'scene-subtitle', 'type': 'text',
             'geometry': {'x': 46, 'y': 67, 'width': 1110, 'height': 36,
                          'text': 'Caller-owned registry; support → particle → probe anchors. Right diameter and width change by expressions.'},
             'style': {'font_size': 13, 'text_color': '526879'}},
        ]}
    for index, (prefix, x, scale) in enumerate((('scene-a', 310, 1), ('scene-b', 870, 1.25))):
        support = component(prefix+'-support', 'plane', (x, 476), ('base_w', 54),
            'matte-polymer', '529695', texture=.04)
        support['frame']['size'][0] = 'base_w' if scale == 1 else 'base_w * 1.15'
        sphere = component(prefix+'-particle', 'sphere', (0, 0),
            ('diameter' if scale == 1 else 'diameter * 1.25',)*2,
            'ceramic', 'D0C5A9', texture=.025)
        probe = component(prefix+'-probe', 'cylinder_side', (0, 0), (40, 'post_h'),
            'metal', 'A0B2C2', texture=0)
        for row in (support, sphere, probe):
            row['material']['light_direction'] = ['light_x' if index == 0 else '-light_x', -.5, 1]
            obj = {'id': row['name'], 'type': 'material',
                   'geometry': {'frame': row['frame'], 'material': row['material']}}
            if row is sphere:
                obj['layout'] = {'target': prefix+'-support', 'self_anchor': 'bottom',
                                 'target_anchor': 'top', 'offset': [0, 0]}
            elif row is probe:
                obj['layout'] = {'target': prefix+'-particle', 'self_anchor': 'bottom',
                                 'target_anchor': 'top', 'offset': [0, '-gap']}
            scene['objects'].append(obj)
        scene['objects'].append({'id': prefix+'-label', 'type': 'text',
            'geometry': {'x': x-180, 'y': 530, 'width': 400, 'height': 55,
                         'text': ('A · diameter = 116, width = 330' if index == 0 else 'B · diameter × 1.25, width × 1.15')},
            'style': {'font_size': 15, 'text_color': '375363'}})
    scene['objects'].append({'id': 'scene-scope', 'type': 'text',
        'geometry': {'x': 46, 'y': 614, 'width': 1110, 'height': 40,
                     'text': 'Adapter explicitly registered. Anchors use declared bounds. Probe gap is schematic; no PowerPoint live constraint or parameter reverse solving.'},
        'style': {'font_size': 10, 'text_color': '657984'}})
    return scene
