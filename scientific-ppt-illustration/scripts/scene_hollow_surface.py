# SPDX-License-Identifier: MIT
"""Opt-in strict Scene adapter; default registry/compiler remain untouched."""
from dataclasses import fields

from hollow_revolution import HollowProfile,HollowMaterial,HollowOptions,HollowBudget
from hollow_surface import SurfaceOptions,SurfaceBudget,prepare_hollow_surface,emit_hollow_surface
from spatial_geometry import Camera


def _keys(raw,allowed,required,label):
    if type(raw) is not dict or set(raw)-set(allowed) or set(required)-set(raw):
        raise ValueError(label+' has unknown/missing fields')


def register_hollow_surface(registry,prepared_geometry):
    """Page context affects camera only; source/world light keep model units.

    Reprepare after source/camera/page-transform changes. The opaque mesh and
    cavity anchors remain available on payload.geometry.mesh/payload.anchors;
    actual visible native obstacle regions on payload.outline_polygons.
    """
    def prepare(raw,context):
        _keys(raw,('profile','camera','material','geometry_options','options','budget','mesh_budget'),
              ('profile','camera'),'hollow surface')
        def numeric(v):
            if isinstance(v,bool):raise ValueError('numeric fields reject bool')
            return context.numeric(v)
        def array(value,count,label):
            if type(value) is not list or len(value)!=count:raise ValueError(label+' wrong dimensions')
            return tuple(numeric(v) for v in value)
        profile=raw['profile'];_keys(profile,('stations','floor_index','center','source_id','unit'),('stations',),'profile')
        rows=profile['stations']
        if type(rows) is not list or not 2<=len(rows)<=6:raise ValueError('stations require2..6 rows')
        floor=numeric(profile.get('floor_index',0))
        if floor!=int(floor):raise ValueError('floor_index must be integer')
        source=HollowProfile(tuple(array(row,3,'station') for row in rows),int(floor),
            array(profile.get('center',[0,0,0]),3,'center'),profile.get('source_id','concept:hollow'),profile.get('unit','model-unit'))
        cr=raw['camera'];_keys(cr,('azimuth','elevation','origin','scale'),(),'camera')
        origin=array(cr.get('origin',[0,0]),2,'camera origin')
        camera=Camera(azimuth=numeric(cr.get('azimuth',30)),elevation=numeric(cr.get('elevation',35)),
            origin=context.point(*origin),scale=numeric(cr.get('scale',1))*context.scale)
        mr=raw.get('material',{});_keys(mr,{f.name for f in fields(HollowMaterial)},(),'material')
        material=HollowMaterial(**{k:array(v,3,'world light') if k=='light' else numeric(v) if k=='ambient' else v for k,v in mr.items()})
        def record(key,cls,integer=False):
            data=raw.get(key,{});_keys(data,{f.name for f in fields(cls)},(),key);values={}
            for k,v in data.items():
                n=numeric(v)
                if integer and n!=int(n):raise ValueError(key+' requires integers')
                values[k]=int(n) if integer else n
            if cls is SurfaceBudget:
                values['max_shapes']=min(values.get('max_shapes',cls.max_shapes),context.max_shapes)
                values['max_path_commands']=min(values.get('max_path_commands',cls.max_path_commands),context.max_path_commands)
            return cls(**values)
        plan=prepare_hollow_surface(source,camera,material=material,geometry_options=record('geometry_options',HollowOptions),
            options=record('options',SurfaceOptions),budget=record('budget',SurfaceBudget,True),mesh_budget=record('mesh_budget',HollowBudget,True))
        cost=dict(plan.costs)
        return prepared_geometry(plan,plan.bounds,cost['path_commands'],cost['shapes'])
    def emit(canvas,name,payload,style):return emit_hollow_surface(canvas,name,payload)
    return registry.register('hollow_surface',prepare,emit)
