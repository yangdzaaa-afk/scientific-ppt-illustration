# SPDX-License-Identifier: MIT
"""Caller-registered sphere material adapter; no default registry changes."""
from dataclasses import asdict
from sphere_material import SphereFrame, SphereMaterial, SphereBudget, prepare_sphere, emit_sphere, _keys


def register_sphere_material_scene(registry, PreparedGeometry, *, kind='sphere_material', budget=SphereBudget()):
    if type(budget) is not SphereBudget:
        raise ValueError('exact SphereBudget required')

    def prepare(geometry, context):
        _keys(geometry, ('frame', 'material'), ('frame', 'material'), 'sphere geometry')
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
        plan = prepare_sphere(SphereFrame.from_record(parsed), SphereMaterial.from_record(values), budget=effective)
        return PreparedGeometry(plan, plan.bounds, plan.cost.commands, plan.cost.shapes)

    def emit(canvas, identity, payload, style):
        return emit_sphere(canvas, identity, payload)

    registry.register(kind, prepare, emit)
    return registry
