# SPDX-License-Identifier: MIT
"""Explicit caller-owned Scene IR adapter for planar shadows."""
from dataclasses import asdict

from planar_geometry import PolygonRegion
from planar_shadows import (ReceiverPlane, ShadowOccluder, ShadowLight, ShadowStyle,
    ShadowBudget, prepare_planar_shadows, emit_planar_shadows)
from spatial_geometry import Camera, Mesh


def _keys(value, allowed, required=()):
    if not isinstance(value, dict) or set(value)-set(allowed) or set(required)-set(value):
        raise ValueError('unknown or missing planar shadow fields')


def register_planar_shadow_scene(registry, PreparedGeometry, *, kind='planar_shadows', budget=ShadowBudget()):
    """Register explicitly. Array ordering must be receiver, shadows, blockers.

    Model units stay in world space. Scene translation/scale affect only camera
    origin/scale, preserving one common camera for all components. The adapter
    emits only shadows; it does not guess receiver/blocker paint or z order.
    """
    if type(budget) is not ShadowBudget: raise ValueError('expected ShadowBudget')

    def prepare(geometry, context):
        _keys(geometry, ('receiver','domain','occluders','camera','light','style','min_feature','min_light_cosine','min_view_cosine'),
              ('receiver','domain','occluders','camera','light'))
        number=context.numeric
        def vector(value, size=3):
            if not isinstance(value,(tuple,list)) or len(value)!=size: raise ValueError('invalid shadow vector')
            return tuple(number(x) for x in value)
        receiver=geometry['receiver']; _keys(receiver,('origin','u','v'),('origin','u','v'))
        plane=ReceiverPlane(**{k:vector(v) for k,v in receiver.items()})
        domain=geometry['domain']
        if not isinstance(domain,(tuple,list)) or not 1<=len(domain)<=128: raise ValueError('invalid receiver domain')
        parts=[];domain_vertices=0
        for part in domain:
            _keys(part,('outer','holes'),('outer',))
            if not isinstance(part['outer'],(tuple,list)) or not isinstance(part.get('holes',()),(tuple,list)):
                raise ValueError('invalid receiver rings')
            rings=(part['outer'],*part.get('holes',()))
            if len(rings)>129 or any(not isinstance(r,(tuple,list)) for r in rings):raise ValueError('invalid receiver holes')
            domain_vertices+=sum(map(len,rings))
            if domain_vertices>budget.max_region_vertices:raise ValueError('receiver vertex budget exceeded')
            outer=tuple(vector(p,2) for p in part['outer'])
            holes=tuple(tuple(vector(p,2) for p in ring) for ring in part.get('holes',()))
            parts.append((outer,holes))
        region=PolygonRegion.from_polygons(parts,max_vertices=budget.max_region_vertices)
        raw_occluders=geometry['occluders']
        if not isinstance(raw_occluders,(tuple,list)) or not 1<=len(raw_occluders)<=budget.max_occluders: raise ValueError('invalid occluders')
        occluders=[];total_vertices=0;total_faces=0;face_vertices=0
        for o in raw_occluders:
            _keys(o,('id','source','vertices','faces'),('id','source','vertices','faces'))
            if not isinstance(o['vertices'],(tuple,list)) or len(o['vertices'])>budget.max_vertices: raise ValueError('vertex budget exceeded')
            if not isinstance(o['faces'],(tuple,list)) or len(o['faces'])>budget.max_faces: raise ValueError('face budget exceeded')
            if any(not isinstance(f,(tuple,list)) for f in o['faces']):raise ValueError('invalid source faces')
            total_vertices+=len(o['vertices']);total_faces+=len(o['faces']);face_vertices+=sum(map(len,o['faces']))
            if total_vertices>budget.max_vertices or total_faces>budget.max_faces or face_vertices>budget.max_projected_vertices:
                raise ValueError('aggregate source geometry budget exceeded')
            mesh=Mesh(tuple(vector(p) for p in o['vertices']),o['faces'])
            occluders.append(ShadowOccluder(o['id'],mesh,o['source']))
        camera=geometry['camera']; _keys(camera,('projection','azimuth','elevation','origin','scale','near','focal_distance'))
        values={k:(v if k=='projection' else vector(v,2) if k=='origin' else number(v)) for k,v in camera.items()}
        values['origin']=context.point(*camera.get('origin',(0,0)))
        values['scale']=number(camera.get('scale',1))*context.scale
        parsed_camera=Camera(**values)
        light=geometry['light']; _keys(light,('directions',),('directions',))
        if not isinstance(light['directions'],(tuple,list)) or not 1<=len(light['directions'])<=budget.max_samples:
            raise ValueError('light sample budget exceeded')
        parsed_light=ShadowLight(tuple(vector(d) for d in light['directions']))
        style=geometry.get('style',{}); _keys(style,('rgb','opacity'))
        parsed_style=ShadowStyle(style.get('rgb','223344'),number(style.get('opacity',.32)))
        caps=asdict(budget); caps['max_shapes']=min(caps['max_shapes'],context.max_shapes)
        caps['max_commands']=min(caps['max_commands'],context.max_path_commands)
        options={k:number(geometry[k]) for k in ('min_feature','min_light_cosine','min_view_cosine') if k in geometry}
        plan=prepare_planar_shadows(plane,region,occluders,parsed_camera,light=parsed_light,style=parsed_style,budget=ShadowBudget(**caps),**options)
        return PreparedGeometry(plan,plan.bounds,plan.cost.commands,plan.cost.shapes)

    def emit(canvas,identity,payload,style):
        return emit_planar_shadows(canvas,identity,payload)

    registry.register(kind,prepare,emit)
    return registry
