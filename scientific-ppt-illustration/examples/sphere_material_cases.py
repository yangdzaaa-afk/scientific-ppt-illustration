# SPDX-License-Identifier: MIT
"""Original same-source sphere material comparisons and scientific compositions.

Coordinates, phase arrangements and arrows are conceptual, not experimental
measurements.  Publication cases scale the entire page, coordinates and font
sizes together; no density change or hidden sphere enlargement is applied.
"""
from copy import deepcopy


PAGE_SIZE = (1200, 675)
MATERIALS = (
    {'material': 'metal', 'base_rgb': '8F9EAF', 'specular_strength': .90, 'edge_darkening': .22},
    {'material': 'matte-polymer', 'base_rgb': '4D9A98', 'specular_strength': .18, 'edge_darkening': .12},
    {'material': 'ceramic', 'base_rgb': 'CEC8AF', 'specular_strength': .45, 'edge_darkening': .16},
)
CONFIGURATIONS = (
    {'id': 'left-gloss', 'light_direction': (-.65, -.55, 1), 'roughness': .15},
    {'id': 'right-broad', 'light_direction': (.9, -.2, .55), 'roughness': .70},
)
BACKGROUNDS = (('white', 'FFFFFF'), ('blue', 'DFEAF0'))


def material_record(recipe, configuration):
    return {**deepcopy(recipe), 'opacity': 100,
            'roughness': configuration['roughness'],
            'light_direction': list(configuration['light_direction'])}


def atlas_cases():
    """Four full-size and two uniformly scaled, three-material A/B pages."""
    cases = []
    for configuration in CONFIGURATIONS:
        for background_name, background in BACKGROUNDS:
            cases.append(_atlas(configuration, background_name, background, 1.0))
    for configuration, (background_name, background) in zip(CONFIGURATIONS, BACKGROUNDS):
        cases.append(_atlas(configuration, background_name, background, .5))
    return tuple(cases)


def _atlas(configuration, background_name, background, scale):
    size = 'full' if scale == 1 else 'publication'
    identity = f'{size}-{configuration["id"]}-{background_name}'
    spheres = []
    for row, recipe in enumerate(MATERIALS):
        material = material_record(recipe, configuration)
        # A/B differs only by horizontal translation and implementation.
        for method, x in (('A', 490), ('B', 875)):
            spheres.append({'name': f'{identity}-{recipe["material"]}-{method}',
                'pair_id': identity+'-'+recipe['material'], 'method': method,
                'frame': {'center': [x*scale, (197+166*row)*scale], 'radius': 62*scale,
                          'view_direction': [0, 0, 1], 'screen_right': [1, 0, 0]},
                'material': deepcopy(material)})
    return {'id': identity, 'kind': 'atlas', 'page': [v*scale for v in PAGE_SIZE],
        'scale': scale, 'background': background, 'configuration': deepcopy(configuration),
        'title': 'SPHERE MATERIAL  /  SAME-SOURCE A–B',
        'subtitle': f'{size} · {background_name} · identical sphere, view, world light and shared material controls',
        'spheres': spheres,
        'alignment': {'A_center_x': 490*scale, 'B_center_x': 875*scale,
                      'A_to_B_translation': [385*scale, 0], 'radius': 62*scale,
                      'font_coordinate_page_scale': scale},
        'scope': 'Native vector appearance proxies. PowerPoint gradient interpolation and visual quality require actual rendering.'}


def _text(name, text, position, *, size=13, color='294653'):
    return {'name': name, 'text': text, 'position': list(position), 'size': size, 'color': color}


def _sphere(name, center, radius, recipe, configuration):
    return {'name': name, 'method': 'B',
            'frame': {'center': list(center), 'radius': radius,
                      'view_direction': [0, 0, 1], 'screen_right': [1, 0, 0]},
            'material': material_record(recipe, configuration)}


def research_cases():
    """Two complete figures with shared-source sphere roles and protected text.

    The caller measures all text, validates fixed positions with label_layout,
    and protects complete leader ink when preparing the existing curve module.
    """
    common = CONFIGURATIONS[0]
    supported = {
        'id': 'supported-particles', 'kind': 'research', 'page': list(PAGE_SIZE),
        'background': 'F7FAFA', 'scale': 1,
        'title': 'SUPPORTED PARTICLES  /  SHARED SURFACE LIGHT',
        'subtitle': 'Three material phases on one support; chosen schematic contacts and one lateral relation',
        'spheres': [_sphere('supported-metal', (350, 390), 55, MATERIALS[0], common),
                    _sphere('supported-polymer', (575, 375), 70, MATERIALS[1], common),
                    _sphere('supported-ceramic', (800, 390), 55, MATERIALS[2], common)],
        'planes': [{'name': 'support-body', 'center': [580, 472.5], 'size': [700, 55],
                    'material': material_record(MATERIALS[0], common)}],
        'labels': [_text('metal-label', 'Metal inclusion', (60, 185)),
                   _text('polymer-label', 'Polymer particle', (455, 130)),
                   _text('ceramic-label', 'Ceramic inclusion', (930, 185)),
                   _text('support-label', 'Conducting support', (955, 455), size=11),
                   _text('transfer-label', 'Chosen lateral transfer direction', (410, 560), size=12),
                   _text('parameters', 'T = 298 K   p = 1 bar   |   schematic state', (60, 610), size=11)],
        'leaders': [{'name': 'metal-leader', 'target': 'supported-metal', 'width': 1.2,
                     'points': [[312, 352], [215, 270], [190, 234]]},
                    {'name': 'polymer-leader', 'target': 'supported-polymer', 'width': 1.2,
                     'points': [[575, 305], [575, 220], [575, 177]]},
                    {'name': 'ceramic-leader', 'target': 'supported-ceramic', 'width': 1.2,
                     'points': [[838, 352], [960, 270], [1000, 234]]},
                    {'name': 'support-leader', 'target': 'support-body', 'width': 1.2,
                     'points': [[920, 470], [940, 470]]}],
        'arrows': [{'name': 'lateral-transfer', 'source_id': 'left-port', 'target_id': 'right-port',
                    'points': [[300, 540], [850, 540]], 'width': 2.2, 'ink': 'AA7550'}],
        'relationships': [{'kind': 'sphere_plane_contact', 'sphere': name, 'plane': 'support-body', 'y': 445}
                          for name in ('supported-metal', 'supported-polymer', 'supported-ceramic')],
        'scope': 'Original conceptual arrangement; labels identify material recipes, not measured phase composition or reaction rates.'}
    interface = {
        'id': 'multiphase-interface', 'kind': 'research', 'page': list(PAGE_SIZE),
        'background': 'E8F0F3', 'scale': 1,
        'title': 'MULTIPHASE INTERFACE  /  SHARED NORMAL DOMAIN',
        'subtitle': 'Particles contact a thin phase above a matrix; opposing arrows state chosen interphase relations',
        'spheres': [_sphere('interface-metal', (380, 270), 55, MATERIALS[0], CONFIGURATIONS[1]),
                    _sphere('interface-polymer', (580, 270), 55, MATERIALS[1], CONFIGURATIONS[1]),
                    _sphere('interface-ceramic', (780, 270), 55, MATERIALS[2], CONFIGURATIONS[1])],
        'planes': [{'name': 'interface-matrix', 'center': [580, 430], 'size': [700, 130],
                    'material': material_record(MATERIALS[2], CONFIGURATIONS[1])},
                   {'name': 'interface-film', 'center': [580, 345], 'size': [700, 40],
                    'material': material_record(MATERIALS[1], CONFIGURATIONS[1])}],
        'labels': [_text('metal-label', 'Metal phase', (50, 175)),
                   _text('polymer-label', 'Polymer phase', (470, 130)),
                   _text('ceramic-label', 'Ceramic phase', (940, 175)),
                   _text('film-label', 'Thin polymer phase', (950, 340), size=11),
                   _text('matrix-label', 'Ceramic matrix', (950, 440), size=11),
                   _text('forward-label', 'Forward relation', (345, 530), size=12),
                   _text('return-label', 'Return relation', (650, 530), size=12),
                   _text('parameters', 'T = 298 K   p = 1 bar   |   no measured transport implied', (60, 610), size=11)],
        'leaders': [{'name': 'metal-leader', 'target': 'interface-metal', 'width': 1.2,
                     'points': [[340, 240], [240, 220], [190, 220]]},
                    {'name': 'polymer-leader', 'target': 'interface-polymer', 'width': 1.2,
                     'points': [[580, 215], [580, 185]]},
                    {'name': 'ceramic-leader', 'target': 'interface-ceramic', 'width': 1.2,
                     'points': [[820, 240], [960, 220], [1010, 220]]},
                    {'name': 'film-leader', 'target': 'interface-film', 'width': 1.2,
                     'points': [[920, 350], [935, 350]]},
                    {'name': 'matrix-leader', 'target': 'interface-matrix', 'width': 1.2,
                     'points': [[920, 430], [935, 445]]}],
        'arrows': [{'name': 'forward-exchange', 'source_id': 'upper-phase-left', 'target_id': 'lower-phase-left',
                    'points': [[480, 380], [480, 470]], 'width': 2.4, 'ink': '9B6948'},
                   {'name': 'return-exchange', 'source_id': 'lower-phase-right', 'target_id': 'upper-phase-right',
                    'points': [[680, 470], [680, 380]], 'width': 2.4, 'ink': '487A8F'}],
        'relationships': [{'kind': 'sphere_plane_contact', 'sphere': name, 'plane': 'interface-film', 'y': 325}
                          for name in ('interface-metal', 'interface-polymer', 'interface-ceramic')]
                         + [{'kind': 'plane_contact', 'upper': 'interface-film', 'lower': 'interface-matrix', 'y': 365}],
        'scope': 'Original conceptual phase architecture; contact/arrow direction is explicit and no kinetic or optical data is inferred.'}
    return supported, interface
