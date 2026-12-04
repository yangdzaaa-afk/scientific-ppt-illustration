# SPDX-License-Identifier: MIT
"""Caller opt-in Scene adapter; scientific structure records remain literal."""
from dataclasses import asdict
from structure_data import StructureData
from ball_stick_scene import AtomDisplay,BallStickCamera
from cylinder_bonds import CylinderBondBudget,CylinderBondOptions,prepare_cylinder_bonds,emit_cylinder_bonds


def register_cylinder_bonds(registry,PreparedGeometry,*,budget=CylinderBondBudget(),kind='cylinder_bonds'):
    if type(budget) is not CylinderBondBudget:raise ValueError('exact CylinderBondBudget required')
    budget=CylinderBondBudget(**asdict(budget))
    def prepare(geometry,context):
        if type(geometry) is not dict or set(geometry)-{'structure','camera','displays','options'} or not {'structure','camera','displays'}<=set(geometry):
            raise ValueError('unknown/missing cylinder-bond geometry fields')
        structure=StructureData.from_record(geometry['structure'])
        camera=geometry['camera']
        if type(camera) is not dict or set(camera)-set(BallStickCamera.__dataclass_fields__):raise ValueError('unknown camera fields')
        parsed=dict(camera)
        for key in ('azimuth','elevation'):
            if key in parsed:parsed[key]=context.numeric(parsed[key])
        parsed['origin']=context.point(*parsed.get('origin',(0,0)))
        parsed['scale']=context.numeric(parsed.get('scale',80))*context.scale
        if type(geometry['displays']) is not list or len(geometry['displays'])>budget.max_atoms:raise ValueError('display list budget')
        displays=[]
        for row in geometry['displays']:
            if type(row) is not dict or set(row)-set(AtomDisplay.__dataclass_fields__):raise ValueError('unknown display fields')
            values=dict(row)
            if 'radius' in values:values['radius']=context.numeric(values['radius'])
            displays.append(AtomDisplay(**values))
        values=geometry.get('options',{})
        if type(values) is not dict or set(values)-set(CylinderBondOptions.__dataclass_fields__):raise ValueError('unknown cylinder options')
        values=dict(values)
        for key in ('radius','multiple_spacing','roughness','chord_tolerance_px'):
            if key in values:values[key]=context.numeric(values[key])
        if 'light' in values:
            if not isinstance(values['light'],(list,tuple)) or len(values['light'])!=3:raise ValueError('light dimension')
            values['light']=tuple(context.numeric(v) for v in values['light'])
        effective=CylinderBondBudget(**{**asdict(budget),'max_shapes':min(context.max_shapes,budget.max_shapes),
            'max_commands':min(context.max_path_commands,budget.max_commands)})
        plan=prepare_cylinder_bonds(structure,BallStickCamera(**parsed),displays,options=CylinderBondOptions(**values),budget=effective)
        return PreparedGeometry(plan,plan.bounds,plan.cost[1],plan.cost[0])
    def emit(canvas,identity,payload,style):return emit_cylinder_bonds(canvas,identity,payload)
    return registry.register(kind,prepare,emit)
