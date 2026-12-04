# SPDX-License-Identifier: MIT
"""Explicit caller registration for the planar cubic sweep; no shared schema."""
from dataclasses import asdict
from curved_sweep import (CurvedSweep, SweepAppearance, SweepTolerance, SweepBudget,
                          prepare_curved_sweep, emit_curved_sweep)
from spatial_geometry import Camera


def register_curved_sweep_scene(registry, PreparedGeometry, *, kind='curved_sweep', budget=SweepBudget()):
    if type(budget) is not SweepBudget: raise ValueError('exact SweepBudget required')

    def prepare(geometry, context):
        allowed={'sweep','camera','appearance','tolerance','color_field'}
        if not isinstance(geometry,dict) or set(geometry)-allowed or not {'sweep','camera'}<=set(geometry):
            raise ValueError('expected explicit sweep/camera geometry')
        spec=dict(geometry['sweep']);camera=dict(geometry['camera'])
        if set(spec)-set(CurvedSweep.__dataclass_fields__) or set(camera)-set(Camera.__dataclass_fields__):
            raise ValueError('unknown sweep or camera fields')
        if 'cubics' in spec:
            if not isinstance(spec['cubics'],(list,tuple)) or len(spec['cubics'])>8:raise ValueError('bounded cubic list required')
            if any(not isinstance(cubic,(list,tuple)) or len(cubic)!=4 or any(not isinstance(p,(list,tuple)) or len(p)!=2 for p in cubic) for cubic in spec['cubics']):
                raise ValueError('cubic requires four two-dimensional controls')
            spec['cubics']=tuple(tuple(tuple(context.numeric(x) for x in point) for point in cubic) for cubic in spec['cubics'])
        if 'radius' in spec:spec['radius']=context.numeric(spec['radius'])
        for key in ('plane_origin','plane_u','plane_v'):
            if key in spec:spec[key]=tuple(context.numeric(x) for x in spec[key])
        for key in ('azimuth','elevation','scale','focal_distance','near'):
            if key in camera:camera[key]=context.numeric(camera[key])
        # Group scaling affects the camera's page mapping, preserving world size,
        # radius, normals and light. Reflection is an explicit plane-axis choice.
        camera['origin']=context.point(*camera.get('origin',(0,0)))
        camera['scale']=camera.get('scale',1)*context.scale
        appearance=dict(geometry.get('appearance',{}))
        if set(appearance)-set(SweepAppearance.__dataclass_fields__):raise ValueError('unknown appearance fields')
        if 'ambient' in appearance:appearance['ambient']=context.numeric(appearance['ambient'])
        if 'light' in appearance:appearance['light']=tuple(context.numeric(x) for x in appearance['light'])
        tolerance=dict(geometry.get('tolerance',{}))
        if set(tolerance)-set(SweepTolerance.__dataclass_fields__):raise ValueError('unknown tolerance fields')
        tolerance={key:context.numeric(value) for key,value in tolerance.items()}
        effective=SweepBudget(**{**asdict(budget),'max_shapes':min(budget.max_shapes,context.max_shapes),
                                'max_commands':min(budget.max_commands,context.max_path_commands)})
        if 'color_field' in geometry:
            from curved_color_field import CurvedFieldOptions,prepare_curved_color_field
            field=geometry['color_field']
            if not isinstance(field,dict) or set(field)-set(CurvedFieldOptions.__dataclass_fields__):
                raise ValueError('unknown explicit curved color field options')
            values=dict(field)
            # Caps are registry/caller inputs, never numeric scene expressions.
            if any(key.startswith('max_') for key in values):
                raise ValueError('color field scene options cannot override cost caps')
            for key in ('width_px','guard_px','flatten_px'):
                if key in values:values[key]=context.numeric(values[key])
            plan=prepare_curved_color_field(CurvedSweep.from_record(spec),Camera(**camera),
                appearance=SweepAppearance(**appearance),tolerance=SweepTolerance(**tolerance),
                budget=effective,options=CurvedFieldOptions(**values))
            if plan.cost.shapes>context.max_shapes or plan.cost.commands>context.max_path_commands:
                raise ValueError('curved field exceeds scene native cost budget')
        else:
            plan=prepare_curved_sweep(CurvedSweep.from_record(spec),Camera(**camera),
                appearance=SweepAppearance(**appearance),tolerance=SweepTolerance(**tolerance),budget=effective)
        return PreparedGeometry(plan,plan.bounds,plan.cost.commands,plan.cost.shapes)

    def emit(canvas,identity,payload,style):
        from curved_color_field import CurvedFieldPlan,emit_curved_color_field
        if type(payload) is CurvedFieldPlan:return emit_curved_color_field(canvas,identity,payload)
        return emit_curved_sweep(canvas,identity,payload)

    registry.register(kind,prepare,emit)
    return registry
