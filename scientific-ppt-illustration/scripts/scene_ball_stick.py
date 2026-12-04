# SPDX-License-Identifier: MIT
"""Explicit Scene IR registration, supplied frozen structure data only."""
from dataclasses import asdict
from structure_data import StructureData
from ball_stick_scene import (AtomDisplay, BallStickCamera, BallStickOptions,
    BallStickBudget, prepare_ball_stick, emit_ball_stick)


def register_ball_stick_scene(registry, PreparedGeometry, *, budget=BallStickBudget(), kind='ball_stick'):
    if type(budget) is not BallStickBudget:raise ValueError('exact BallStickBudget required')
    def prepare(geometry,context):
        if type(geometry) is not dict or set(geometry)-{'structure','camera','displays','options'} or not {'structure','camera','displays'}<=set(geometry):
            raise ValueError('unknown or missing ball-stick geometry fields')
        structure=StructureData.from_record(geometry['structure'])
        camera=geometry['camera']
        if type(camera) is not dict or set(camera)-set(BallStickCamera.__dataclass_fields__):raise ValueError('unknown camera fields')
        parsed=dict(camera)
        for key in ('azimuth','elevation'):
            if key in parsed:parsed[key]=context.numeric(parsed[key])
        parsed['origin']=context.point(*camera.get('origin',(0,0)))
        parsed['scale']=context.numeric(camera.get('scale',80))*context.scale
        if type(geometry['displays']) is not list or len(geometry['displays'])>budget.max_atoms:raise ValueError('display list budget')
        displays=[]
        for row in geometry['displays']:
            if type(row) is not dict or set(row)-set(AtomDisplay.__dataclass_fields__):raise ValueError('unknown display fields')
            d=dict(row)
            if 'radius' in d:d['radius']=context.numeric(d['radius'])
            displays.append(AtomDisplay(**d))
        options=geometry.get('options',{})
        if type(options) is not dict or set(options)-set(BallStickOptions.__dataclass_fields__):raise ValueError('unknown options')
        values=dict(options)
        for key in ('bond_width','multiple_spacing','chord_tolerance_px'):
            if key in values:values[key]=context.numeric(values[key])
        if 'light' in values:
            if not isinstance(values['light'],(list,tuple)) or len(values['light'])!=3:raise ValueError('world light dimension')
            values['light']=tuple(context.numeric(v) for v in values['light'])
        effective=BallStickBudget(**{**asdict(budget),'max_shapes':min(budget.max_shapes,context.max_shapes),
            'max_commands':min(budget.max_commands,context.max_path_commands)})
        plan=prepare_ball_stick(structure,BallStickCamera(**parsed),tuple(displays),options=BallStickOptions(**values),budget=effective)
        return PreparedGeometry(plan,plan.bounds,plan.cost[1],plan.cost[0])
    def emit(canvas,identity,payload,style):return emit_ball_stick(canvas,identity,payload)
    return registry.register(kind,prepare,emit)
