# SPDX-License-Identifier: MIT
"""Caller-registered sphere material adapter; no default registry changes."""
from dataclasses import asdict
from sphere_material import SphereFrame, SphereMaterial, SphereBudget, prepare_sphere, emit_sphere, _keys


def register_sphere_material_scene(registry, PreparedGeometry, *, kind='sphere_material', budget=SphereBudget()):
    if type(budget) is not SphereBudget:
        raise ValueError('exact SphereBudget required')

    def prepare(geometry, context):
        _keys(geometry, ('frame', 'material', 'appearance'), ('frame', 'material'), 'sphere geometry')
        frame = geometry['frame']
        _keys(frame, SphereFrame.__dataclass_fields__, ('center', 'radius'), 'sphere frame')
        if not isinstance(frame['center'], (tuple, list)) or len(frame['center']) != 2:
            raise ValueError('sphere center requires two expressions')
        parsed = dict(frame)
        parsed['center'] = context.point(*frame['center'])
        parsed['radius'] = context.numeric(frame['radius'])*context.scale
        for key in ('view_direction', 'screen_right'):
            if key in parsed:
                if not isinstance(parsed[key], (list, tuple)) or len(parsed[key]) != 3:
                    raise ValueError('sphere direction requires three expressions')
                parsed[key] = tuple(context.numeric(v) for v in parsed[key])
        material = geometry['material']
        _keys(material, SphereMaterial.__dataclass_fields__, ('material', 'base_rgb'), 'sphere material')
        values = dict(material)
        for key in ('roughness', 'specular_strength', 'edge_darkening', 'opacity',
                    'specular_alpha_support_scale'):
            if key in values and values[key] is not None:
                values[key] = context.numeric(values[key])
        if 'light_direction' in values:
            light = values['light_direction']
            if not isinstance(light, (list, tuple)) or len(light) != 3:
                raise ValueError('sphere light requires three expressions')
            values['light_direction'] = tuple(context.numeric(v) for v in light)
        effective = SphereBudget(**{**asdict(budget), 'max_shapes': min(budget.max_shapes, context.max_shapes),
                                   'max_commands': min(budget.max_commands, context.max_path_commands)})
        appearance = geometry.get('appearance')
        if appearance is not None:
            # PowerPoint-native 3D bead: zero-extrusion bevel + material rig with
            # a separate editable contact shadow (projected_illustration).
            _keys(appearance, ('kind', 'material', 'shadow', 'shadow_opacity',
                               'bevel_fraction', 'camera', 'light', 'direction',
                               'rotation', 'light_rotation'), ('kind',), 'sphere appearance')
            if appearance['kind'] != 'native_metal':
                raise ValueError('sphere appearance kind must be native_metal')
            unsupported=set(values)-{'material','base_rgb','opacity'}
            if unsupported or set(parsed)-{'center','radius'}:
                raise ValueError('native_metal uses its own camera and light rig; unsupported sphere fields: '
                                 + ', '.join(sorted(unsupported | (set(parsed)-{'center','radius'}))))
            if values['material'] != 'metal':
                raise ValueError('native_metal requires material=metal; select a native preset under appearance.material')
            center = parsed['center']
            radius = parsed['radius']
            return PreparedGeometry(
                {'kind': 'native_metal_sphere', 'x': center[0], 'y': center[1], 'r': radius,
                 'base': values['base_rgb'], 'opacity': values.get('opacity',100), 'material': appearance.get('material', 'metal'),
                 'shadow': appearance.get('shadow', True),
                 'shadow_opacity': appearance.get('shadow_opacity', 28),
                 'bevel_fraction': appearance.get('bevel_fraction', .42),
                 'camera': appearance.get('camera', 'orthographicFront'),
                 'rotation': tuple(appearance.get('rotation', (15, 330, 0))),
                 'light': appearance.get('light', 'threePt'),
                 'direction': appearance.get('direction', 'tl'),
                 'light_rotation': tuple(appearance.get('light_rotation', (0, 0, 25)))},
                (center[0] - 2 * radius, center[1] - 2 * radius,
                 center[0] + 2 * radius, center[1] + 2 * radius), 0, 3 if appearance.get('shadow',True) else 2)
        plan = prepare_sphere(SphereFrame.from_record(parsed), SphereMaterial.from_record(values), budget=effective)
        return PreparedGeometry(plan, plan.bounds, plan.cost.commands, plan.cost.shapes)

    def emit(canvas, identity, payload, style):
        if isinstance(payload, dict) and payload.get('kind') == 'native_metal_sphere':
            from projected_illustration import native_metal_sphere
            return native_metal_sphere(
                canvas, identity, payload['x'], payload['y'], payload['r'], payload['base'],
                material=payload['material'], bevel_fraction=payload['bevel_fraction'],
                camera=payload['camera'], rotation=payload['rotation'],
                light=payload['light'], direction=payload['direction'],
                light_rotation=payload['light_rotation'], shadow=payload['shadow'],
                shadow_opacity=payload['shadow_opacity'],opacity=payload['opacity'])
        return emit_sphere(canvas, identity, payload)

    registry.register(kind, prepare, emit)
    return registry
