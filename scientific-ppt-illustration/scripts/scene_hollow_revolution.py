# SPDX-License-Identifier: MIT
"""Explicit strict Scene IR adapter for the bounded hollow PL source."""
from dataclasses import fields

from hollow_revolution import (HollowProfile,HollowMaterial,HollowOptions,HollowBudget,
                               prepare_hollow,emit_hollow)
from spatial_geometry import Camera


def _keys(raw,allowed,required,label):
    if type(raw) is not dict or set(raw)-set(allowed) or set(required)-set(raw):
        raise ValueError(label+' has unknown or missing fields')


def register_hollow_revolution(registry,prepared_geometry):
    """Opt-in registration; page transform applied once via camera origin/scale.

    JSON has no imports/files/callbacks. Model coordinates, world center/light,
    radial and bottom thickness are never multiplied by a page transform.
    Repreparing a changed source/camera rebuilds anchors and visibility.
    """
    def prepare(raw,context):
        _keys(raw,('profile','camera','material','options','budget'),('profile','camera'),'hollow geometry')
        def numeric(value):
            if isinstance(value,bool):raise ValueError('hollow numeric fields reject bool')
            return context.numeric(value)
        def array(value,count,label):
            if type(value) is not list or len(value)!=count:raise ValueError(label+' requires '+str(count)+' values')
            return tuple(numeric(v) for v in value)
        source=raw['profile'];_keys(source,('stations','floor_index','center','source_id','unit'),('stations',),'hollow profile')
        rows=source['stations']
        if type(rows) is not list or not 2<=len(rows)<=6:raise ValueError('hollow stations require 2..6 rows')
        floor=numeric(source.get('floor_index',0))
        if floor!=int(floor):raise ValueError('floor_index must be integer')
        profile=HollowProfile(tuple(array(row,3,'station') for row in rows),int(floor),
            array(source.get('center',[0,0,0]),3,'center'),source.get('source_id','concept:hollow'),source.get('unit','model-unit'))
        camera_raw=raw['camera'];_keys(camera_raw,('azimuth','elevation','origin','scale'),(), 'hollow camera')
        origin=array(camera_raw.get('origin',[0,0]),2,'origin')
        camera=Camera(azimuth=numeric(camera_raw.get('azimuth',30)),elevation=numeric(camera_raw.get('elevation',35)),
            origin=context.point(*origin),scale=numeric(camera_raw.get('scale',1))*context.scale)
        material_raw=raw.get('material',{});_keys(material_raw,{f.name for f in fields(HollowMaterial)},(),'hollow material')
        material=HollowMaterial(**{key:array(value,3,'light') if key=='light' else numeric(value) if key=='ambient' else value
                                  for key,value in material_raw.items()})
        options_raw=raw.get('options',{});_keys(options_raw,{f.name for f in fields(HollowOptions)},(),'hollow options')
        options=HollowOptions(**{key:numeric(value) for key,value in options_raw.items()})
        budgets=raw.get('budget',{});_keys(budgets,{f.name for f in fields(HollowBudget)},(),'hollow budget')
        values={}
        for key,value in budgets.items():
            value=numeric(value)
            if value!=int(value):raise ValueError('hollow budgets require integers')
            values[key]=int(value)
        values['max_shapes']=min(values.get('max_shapes',HollowBudget.max_shapes),context.max_shapes)
        values['max_path_commands']=min(values.get('max_path_commands',HollowBudget.max_path_commands),context.max_path_commands)
        plan=prepare_hollow(profile,camera,material=material,options=options,budget=HollowBudget(**values))
        cost=dict(plan.costs)
        return prepared_geometry(plan,plan.bounds,cost['path_commands'],cost['shapes'])
    def emit(canvas,name,payload,style):return emit_hollow(canvas,name,payload)
    return registry.register('hollow_revolution',prepare,emit)
