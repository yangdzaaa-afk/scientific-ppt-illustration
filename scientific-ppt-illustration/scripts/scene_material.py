# SPDX-License-Identifier: MIT
"""Explicit material generator adapter; never modifies the default registry."""
from dataclasses import fields
from material_compiler import GeometryFrame, MaterialSpec, MaterialBudget, prepare_material, emit_material, _keys


def register_material_scene(registry, PreparedGeometry, *, kind='material', budget=MaterialBudget()):
    """Register on a caller-owned registry and return it.

    Geometry is {frame:{kind,center,size,rotation_deg}, material:{...}}.
    Numeric controls use PreparationContext's bounded parameter evaluator.
    center/size obey scene uniform scaling; light is a world/page direction,
    texture count and all appearance controls do not change with scene scale.
    Context style is deliberately not a second source of material paint.
    """
    if type(budget) is not MaterialBudget:
        raise ValueError('expected MaterialBudget')

    def prepare(geometry, context):
        _keys(geometry, ('frame', 'material'), ('frame', 'material'), 'material geometry')
        frame = geometry['frame']
        _keys(frame, ('kind', 'center', 'size', 'rotation_deg'), ('kind', 'center', 'size'), 'frame')
        for name in ('center', 'size'):
            if not isinstance(frame[name], (list, tuple)) or len(frame[name]) != 2:
                raise ValueError('frame ' + name + ' requires two numbers or expressions')
        center = context.point(*frame['center'])
        size = tuple(context.numeric(value)*context.scale for value in frame['size'])
        parsed_frame = GeometryFrame(frame['kind'], center, size, context.numeric(frame.get('rotation_deg', 0)))
        material = geometry['material']
        _keys(material, tuple(field.name for field in fields(MaterialSpec)), ('material', 'base_rgb'), 'material')
        values = dict(material)
        for name in ('opacity', 'specular_strength', 'highlight_width', 'edge_darkening', 'roughness', 'texture_strength', 'contact_strength'):
            if name in values and values[name] is not None:
                values[name] = context.numeric(values[name])
        if 'light_direction' in values:
            direction = values['light_direction']
            if not isinstance(direction, (list, tuple)) or len(direction) != 3:
                raise ValueError('light_direction requires three numeric fields')
            values['light_direction'] = tuple(context.numeric(v) for v in direction)
        # Seeds remain integer literals: no silently rounded scientific params.
        parsed_material = MaterialSpec.from_record(values)
        effective_budget = MaterialBudget(
            max_layers=budget.max_layers,
            max_shapes=min(budget.max_shapes, context.max_shapes),
            max_path_commands=min(budget.max_path_commands, context.max_path_commands),
            max_gradient_stops=budget.max_gradient_stops,
            max_texture_marks=budget.max_texture_marks)
        plan = prepare_material(parsed_frame, parsed_material, budget=effective_budget)
        return PreparedGeometry(plan, plan.bounds, plan.cost.path_commands, plan.cost.shapes)

    def emit(canvas, identity, payload, style):
        return emit_material(canvas, identity, payload)

    registry.register(kind, prepare, emit)
    return registry
