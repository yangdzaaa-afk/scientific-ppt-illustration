# SPDX-License-Identifier: MIT
"""Expose the existing finite opaque straight-frustum compiler to reviewed Scene IR. No PNG inversion."""
from dataclasses import dataclass
import re

def request_guide(request):
    query=str(request or '')
    if (re.search(r'实心.{0,12}(?:圆柱|圆台|锥台|截锥)|(?:封闭|封口).{0,10}(?:圆柱|圆台|锥台|截锥)|(?:solid|closed|capped).{0,20}(?:frustum|cylinder)',query,re.I)
            and not re.search(r'中空|空心|管腔|通孔|透明|半透明|(?:非|不是|不要).{0,4}(?:实心|封闭)|hollow|open.bore|transparen|translucen|not (?:a )?(?:solid|closed|capped)',query,re.I)):
        return {'entry':'scene_ir type=oblique_tube; references/oblique-tube-surfaces.md',
            'parameter_model_requested':bool(re.search(r'半径|尺寸|已审定|相机|参数模型|dimension|radii|radius|camera|parametric',query,re.I)),
            'needs':'Positive endpoint radii and length, orthographic camera with origin/scale and azimuth/elevation, reviewed opaque flat or shaded appearance.',
            'boundary':'A closed convex body, not a bore or intersecting solids. PNG alone does not determine hidden dimensions, lighting or camera; use only reviewed illustrative parameters.'}
    return None

@dataclass(frozen=True)
class ObliqueScenePayload:
    model: object
    flat_cap_rgb: str | None

def register_oblique_tube(registry,PreparedGeometry):
    from oblique_tube_surface import ObliqueTube,ObliqueTubeTolerance,ObliqueTubeBudget,SharedTubeOptions,prepare_oblique_tube,emit_oblique_tube
    from surface_shading import SurfaceStyle
    from spatial_geometry import Camera
    def keys(d,allowed,required,label):
        if type(d) is not dict or set(d)-set(allowed) or set(required)-set(d):raise ValueError('Unknown or missing reviewed '+label+' fields')
    def rgb(value):
        if not isinstance(value,str) or not re.fullmatch(r'[A-Fa-f0-9]{6}',value):raise ValueError('Oblique tube requires an explicit six-digit opaque RGB')
        return value.upper()
    def prepare(g,ctx):
        keys(g,('tube','camera','appearance','tolerance','color_field'),('tube','camera','appearance'),'oblique tube')
        def num(x):
            if isinstance(x,bool):raise ValueError('Oblique numeric value cannot be boolean')
            return ctx.numeric(x)
        def vec(v,n):
            if not isinstance(v,(tuple,list)) or len(v)!=n:raise ValueError('Invalid oblique vector length')
            return tuple(num(x) for x in v)
        t=g['tube'];keys(t,('length','radius_start','radius_end','center'),('length','radius_start','radius_end'),'closed frustum')
        tube=ObliqueTube(**{k:(vec(v,3) if k=='center' else num(v)) for k,v in t.items()})
        c=g['camera'];keys(c,('projection','azimuth','elevation','origin','scale'),('projection','azimuth','elevation','origin','scale'),'orthographic camera')
        if c['projection']!='orthographic':raise ValueError('Only a reviewed orthographic camera is supported')
        camera=Camera(azimuth=num(c['azimuth']),elevation=num(c['elevation']),scale=ctx.scale*num(c['scale']),origin=ctx.point(*vec(c['origin'],2)))
        a=g['appearance'];keys(a,('mode','base','near_cap_rgb','light','ambient','specular','shininess','edge_width'),('mode','base'),'appearance')
        flat=a['mode']=='flat';base=rgb(a['base']);cap=None
        field=g.get('color_field')
        if flat:
            if any(k in a for k in ('light','ambient','specular','shininess')) or 'color_field' in g:raise ValueError('Flat frustum cannot request lighting or a shaded field')
            cap=rgb(a.get('near_cap_rgb',base))
        elif a['mode']!='shaded' or not {'light','ambient'}<=set(a) or 'near_cap_rgb' in a:
            raise ValueError('Shaded frustum needs reviewed world light and ambient; near_cap_rgb belongs to flat mode')
        if 'color_field' in g and field not in ('shared-grid','shared-grid-cover'):raise ValueError('Unknown explicit shared-grid color field')
        style=SurfaceStyle(base=base,mode=a['mode'],light=vec(a.get('light',(0,0,1)),3),ambient=num(a.get('ambient',1)),
            specular=num(a.get('specular',0)),shininess=num(a.get('shininess',24)),edge_width=ctx.scale*num(a.get('edge_width',0)))
        tol=g.get('tolerance',{});keys(tol,('max_arc_degrees',),(),'arc tolerance');tolerance=ObliqueTubeTolerance(**{k:num(v) for k,v in tol.items()})
        budget=ObliqueTubeBudget();options={'color_mode':'shared','shared_options':SharedTubeOptions(geometry_mode=field)} if field else {}
        plan=prepare_oblique_tube(tube,camera,style=style,tolerance=tolerance,budget=budget,**options)
        layers=(plan.layers[0],plan.layers[-1]) if flat else plan.layers
        cmds=sum(len(l.commands) for l in layers);count=len(layers)+1
        if count>ctx.max_shapes or cmds>ctx.max_path_commands:raise ValueError('Oblique tube exceeds native scene shape or path budget')
        bounds=plan.bounds
        if flat:
            pts=[(cmd[i],cmd[i+1]) for l in layers for cmd in l.commands for i in range(1,len(cmd),2)]
            bounds=(min(x for x,y in pts),min(y for x,y in pts),max(x for x,y in pts),max(y for x,y in pts))
        record={'model':'closed_oblique_frustum_v1','near_end':plan.near_end,'mode':a['mode'],'color_field':field or ('none' if flat else 'angular_strips'),
                'shape_count_including_group':count,'native_path_commands':cmds,'world_length':tube.length,'world_endpoint_radii':[tube.radius_start,tube.radius_end],
                'camera_origin_px':camera.origin,'camera_scale_px_per_unit':camera.scale}
        return PreparedGeometry(ObliqueScenePayload(plan,cap),bounds,cmds,count,sidecar_records=(('oblique_tube',record),))
    def emit(canvas,identity,payload,style):
        from projected_illustration import _new_shapes_transaction
        from edit_native import set_semantic_metadata
        p=payload.model
        with _new_shapes_transaction(canvas):
            if payload.flat_cap_rgb is None:
                group=emit_oblique_tube(canvas,identity,p)
                # The canonical editable cap name is stable when angular tolerance changes.
                cap=group.shapes[-1];cap.name=identity+' / near-end-face'
                # The source shader is constant on a planar end disk. Expose that as one
                # solid color to the ordinary named-fill editor; preserve its native path/stroke.
                stops=p.layers[-1].fill.stops
                if len({(entry[1],entry[2]) for entry in stops})!=1 or stops[0][2]!=100:raise ValueError('Unexpected varying oblique cap paint')
                from pptx_primitives import fill_node
                original=cap._element.spPr.xpath('./a:gradFill')
                if len(original)!=1:raise ValueError('Unexpected oblique cap native fill')
                cap._element.spPr.replace(original[0],fill_node(stops[0][1]))
                return group
            # Exact same accepted lateral silhouette + visible cap; constant source paint
            # needs neither dozens of identical shaded strips nor any gradient.
            leaves=[]
            for layer,role,color in ((p.layers[0],'lateral-silhouette',p.style.base),(p.layers[-1],'near-end-face',payload.flat_cap_rgb)):
                shape=canvas.path(identity+' / '+role,list(layer.commands),color,
                    layer.stroke if layer.stroke_width else None,layer.stroke_width)
                set_semantic_metadata(shape,{'role':role,'surface_family':'ObliqueTube','near_end':p.near_end})
                leaves.append(shape)
            return canvas.group(identity,leaves)
    registry.register('oblique_tube',prepare,emit)
