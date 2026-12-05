# SPDX-License-Identifier: MIT
"""Caller opt-in Scene IR adapter for the existing spatial sweep kernel."""
from dataclasses import asdict
from math import isfinite

from spatial_geometry import Camera
from spatial_sweep_surface import (SpatialSweep,SpatialSweepTolerance,SpatialSweepBudget,
    SweepAppearance,prepare_spatial_sweep,emit_spatial_sweep)


def _keys(value,allowed,required,label):
    if type(value) is not dict or set(value)-set(allowed) or set(required)-set(value):
        raise ValueError(label+' has unknown/missing fields')


def _array(value,count,label):
    if type(value) not in (list,tuple) or len(value)!=count:
        raise ValueError(label+' requires exactly '+str(count)+' entries')
    return value


def register_spatial_sweep_scene(registry,PreparedGeometry,*,kind='spatial_sweep',budget=SpatialSweepBudget()):
    """Register explicitly; page uniform scale/translation changes Camera only.

    The prepared payload is the kernel's frozen SpatialSweepPlan, retaining
    page start/end anchors and actual native bounds/cost. Scene layout's bbox
    anchors remain the existing compiler protocol. No source world rotation,
    shear, reflection, nonuniform scale or custom endpoint binding is inferred.
    """
    if type(budget) is not SpatialSweepBudget:raise ValueError('exact SpatialSweepBudget required')
    if not callable(PreparedGeometry):raise ValueError('PreparedGeometry constructor required')
    budget=SpatialSweepBudget(**asdict(budget))

    def prepare(geometry,context):
        _keys(geometry,('sweep','camera','appearance','tolerance'),('sweep','camera'),'spatial sweep geometry')
        scale=context.scale
        if type(scale) not in (int,float) or not isfinite(scale) or scale<=0:
            raise ValueError('page context requires positive finite uniform scale')
        def numeric(value):
            if type(value) is bool:raise ValueError('numeric fields reject bool')
            return context.numeric(value)
        def vector(value,count,label):return tuple(numeric(v) for v in _array(value,count,label))
        source=geometry['sweep'];_keys(source,SpatialSweep.__dataclass_fields__,('cubics','radii'),'spatial source')
        cubics=source['cubics'];radii=source['radii']
        if (type(cubics) not in (list,tuple) or not 1<=len(cubics)<=6
                or type(radii) not in (list,tuple) or len(radii)!=len(cubics)):
            raise ValueError('one to six matching cubic/radius arrays required')
        parsed={
            'cubics':tuple(tuple(vector(point,3,'world control') for point in _array(cubic,4,'cubic')) for cubic in cubics),
            'radii':tuple(vector(radius,4,'radius Bernstein controls') for radius in radii),
        }
        if 'initial_normal' in source:parsed['initial_normal']=vector(source['initial_normal'],3,'world initial normal')
        camera=geometry['camera'];_keys(camera,Camera.__dataclass_fields__,(),'camera')
        cr=dict(camera)
        for key in ('azimuth','elevation','scale','focal_distance','near'):
            if key in cr:cr[key]=numeric(cr[key])
        origin=vector(cr.get('origin',(0,0)),2,'camera page origin')
        cr['origin']=context.point(*origin)
        cr['scale']=cr.get('scale',1)*scale
        appearance=geometry.get('appearance',{})
        _keys(appearance,SweepAppearance.__dataclass_fields__,(),'appearance')
        ar=dict(appearance)
        if 'light' in ar:ar['light']=vector(ar['light'],3,'world light')
        if 'ambient' in ar:ar['ambient']=numeric(ar['ambient'])
        tolerance=geometry.get('tolerance',{})
        _keys(tolerance,SpatialSweepTolerance.__dataclass_fields__,(),'tolerance')
        tr={key:numeric(value) for key,value in tolerance.items()}
        effective=SpatialSweepBudget(**{**asdict(budget),
            'max_shapes':min(budget.max_shapes,context.max_shapes),
            'max_commands':min(budget.max_commands,context.max_path_commands)})
        plan=prepare_spatial_sweep(SpatialSweep(**parsed),Camera(**cr),appearance=SweepAppearance(**ar),
            tolerance=SpatialSweepTolerance(**tr),budget=effective)
        return PreparedGeometry(plan,plan.bounds,plan.cost.commands,plan.cost.shapes)

    def emit(canvas,identity,payload,style):
        # Kernel replay and original-node transaction remain authoritative.
        # Geometry owns its world-light appearance; Scene fill does not repaint
        # a prepared material field and no extra layers are emitted here.
        return emit_spatial_sweep(canvas,identity,payload)

    return registry.register(kind,prepare,emit)
