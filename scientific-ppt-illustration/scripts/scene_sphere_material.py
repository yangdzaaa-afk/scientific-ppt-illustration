# SPDX-License-Identifier: MIT
"""Caller-registered sphere material adapter; no default registry changes."""
from dataclasses import asdict
from math import hypot
from sphere_material import SphereFrame, SphereMaterial, SphereBudget, prepare_sphere, emit_sphere, _keys


def _projected_plan(appearance, parsed, values, context, budget, PreparedGeometry):
    """Editable screen-space approximation with a shared silhouette/focus/glint.

    Aspect is an observed 2D height/width ratio, never a fitted 3D sphere.
    Material properties come from the existing recipe defaults. The light is
    a direction *to* the light in page (+x right, +y down) coordinates.
    """
    from projected_illustration import SphereAppearance

    _keys(appearance, ('kind', 'aspect_y', 'light_from', 'gloss', 'shadow', 'rim_fraction', 'rim_light_from', 'rim_light_opacity'),
          ('kind',), 'projected_gloss appearance')
    unsupported = set(values)-{'material','base_rgb','opacity','roughness','specular_strength','edge_darkening'}
    unsupported |= set(parsed)-{'center','radius'}
    if unsupported:
        raise ValueError('projected_gloss uses screen-space light_from; unmapped fields: '+', '.join(sorted(unsupported)))
    frame = SphereFrame.from_record(parsed)
    material = SphereMaterial.from_record(values)
    aspect = context.numeric(appearance.get('aspect_y',1))
    rim = context.numeric(appearance.get('rim_fraction',0))
    if not .1 <= aspect <= 4 or not 0 <= rim <= .15:
        raise ValueError('projected_gloss aspect_y must be 0.1..4 and rim_fraction 0..0.15')
    light = appearance.get('light_from',[-.65,-.76])
    if not isinstance(light,(list,tuple)) or len(light)!=2:
        raise ValueError('projected_gloss light_from requires two page components')
    light = tuple(context.numeric(v) for v in light)
    if not hypot(*light):
        raise ValueError('projected_gloss light_from must be nonzero')
    gloss, shadow = appearance.get('gloss',True), appearance.get('shadow',False)
    if type(gloss) is not bool or type(shadow) is not bool:
        raise ValueError('projected_gloss gloss and shadow must be booleans')
    # A rougher surface gets a broader, less intense highlight. This is an
    # editable illustration recipe, not a calibrated rendering equation.
    rough = material.roughness
    profile = SphereAppearance(material.specular_strength*(1-.3*rough),
                               .66+.14*rough,material.edge_darkening,.17,.18)
    rim_from = appearance.get('rim_light_from')
    if rim_from is None and 'rim_light_opacity' in appearance:
        raise ValueError('rim_light_opacity requires an explicit rim_light_from')
    if rim_from is not None:
        if not isinstance(rim_from,(list,tuple)) or len(rim_from)!=2:
            raise ValueError('rim_light_from requires two page components')
        rim_from = tuple(context.numeric(v) for v in rim_from)
        if not hypot(*rim_from):
            raise ValueError('rim_light_from must be nonzero')
    rim_alpha = context.numeric(appearance.get('rim_light_opacity',.48))
    if not 0<=rim_alpha<=1:
        raise ValueError('rim_light_opacity must be in [0,1]')
    rimmed = int(rim_from is not None)
    count = 2+int(gloss)+rimmed  # group, oval, optional glint/curved reflection
    commands = 4*rimmed
    if (count>budget.max_shapes or 6+3*int(gloss)+3*rimmed>budget.max_stops
            or commands>budget.max_commands or count+commands>budget.max_work):
        raise ValueError('projected_gloss exceeds material geometry budget')
    x,y=frame.center; rx=frame.radius; ry=rx*aspect
    # Bounds follow native geometry, as in other Scene IR objects; outline
    # and shadow effects do not alter the editable ellipse position/size.
    return PreparedGeometry({'kind':'projected_gloss','x':x,'y':y,'radius':rx,
                             'base':material.base_rgb,'opacity':material.opacity,'aspect_y':aspect,
                             'rim_fraction':rim,'light_from':light,'gloss':gloss,'shadow':shadow,
                             'profile':asdict(profile),'rim_light_from':rim_from,'rim_light_opacity':rim_alpha},
                            (x-rx,y-ry,x+rx,y+ry),commands,count)


def _emit_projected(canvas, identity, payload):
    from projected_illustration import sphere, SphereAppearance, _ellipse_light_unit, _new_shapes_transaction
    from pptx_primitives import radial_gradient
    from edit_native import set_semantic_metadata

    with _new_shapes_transaction(canvas):
        start=len(canvas.slide.shapes)
        sphere(canvas,identity,payload['x'],payload['y'],payload['radius'],payload['base'],
               opacity=payload['opacity'],appearance=SphereAppearance(**payload['profile']),
               light_from=payload['light_from'],shadow=payload['shadow'],gloss=payload['gloss'],
               aspect_y=payload['aspect_y'],rim_fraction=payload['rim_fraction'],tinted_body=True)
        roles=['body']+(['reflection'] if payload['gloss'] else [])
        direction=payload['rim_light_from']
        if direction is not None:
            # A curved reflected light strip, entirely inside the projected
            # silhouette. All control points lie within its convex ellipse.
            x,y,rx=payload['x'],payload['y'],payload['radius']
            ry=rx*payload['aspect_y']
            # Controls live on a unit disk before its unequal page radii apply.
            ux,uy=_ellipse_light_unit(direction,payload['aspect_y'])
            def pt(radial,tangent):
                return (x+rx*(radial*ux-tangent*uy),y+ry*(radial*uy+tangent*ux))
            a=pt(.63,-.54);b=pt(.67,.50)
            alpha=payload['opacity']*payload['rim_light_opacity']
            canvas.path(identity+' / rim reflection',[
                    ('M',*a),('C',*pt(.94,-.34),*pt(.95,.30),*b),
                    ('C',*pt(.80,.15),*pt(.78,-.15),*a),('Z',)],
                    radial_gradient([(0,'FFFFFF',alpha),(45,'FFFFFF',alpha*.84),(100,'FFFFFF',0)],(.5,.5)))
            roles.append('rim_reflection')
        children=[canvas.slide.shapes[i] for i in range(start,len(canvas.slide.shapes))]
        for shape,role in zip(children,roles,strict=True):
            set_semantic_metadata(shape,{'kind':'projected_gloss_layer','role':role})
        return canvas.group(identity,children)


def register_sphere_material_scene(registry, PreparedGeometry, *, kind='sphere_material', budget=SphereBudget()):
    if type(budget) is not SphereBudget:
        raise ValueError('exact SphereBudget required')

    def prepare(geometry, context):
        _keys(geometry, ('frame', 'material', 'appearance'), ('frame', 'material'), 'sphere geometry')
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
        appearance = geometry.get('appearance')
        if isinstance(appearance,dict) and appearance.get('kind')=='projected_gloss':
            return _projected_plan(appearance,parsed,values,context,effective,PreparedGeometry)
        if appearance is not None:
            # PowerPoint-native 3D bead: zero-extrusion bevel + material rig with
            # a separate editable contact shadow (projected_illustration).
            _keys(appearance, ('kind', 'material', 'shadow', 'shadow_opacity',
                               'bevel_fraction', 'camera', 'light', 'direction',
                               'rotation', 'light_rotation'), ('kind',), 'sphere appearance')
            if appearance['kind'] != 'native_metal':
                raise ValueError('sphere appearance kind must be native_metal or projected_gloss')
            unsupported=set(values)-{'material','base_rgb','opacity'}
            if unsupported or set(parsed)-{'center','radius'}:
                raise ValueError('native_metal uses its own camera and light rig; unsupported sphere fields: '
                                 + ', '.join(sorted(unsupported | (set(parsed)-{'center','radius'}))))
            if values['material'] != 'metal':
                raise ValueError('native_metal requires material=metal; select a native preset under appearance.material')
            from projected_illustration import native_metal_layout_bounds
            center = parsed['center']
            radius = parsed['radius']
            return PreparedGeometry(
                {'kind': 'native_metal_sphere', 'x': center[0], 'y': center[1], 'r': radius,
                 'base': values['base_rgb'], 'opacity': values.get('opacity',100), 'material': appearance.get('material', 'metal'),
                 'shadow': appearance.get('shadow', True),
                 'shadow_opacity': appearance.get('shadow_opacity', 28),
                 'bevel_fraction': appearance.get('bevel_fraction', .42),
                 'camera': appearance.get('camera', 'orthographicFront'),
                 'rotation': tuple(appearance.get('rotation', (15, 330, 0))),
                 'light': appearance.get('light', 'threePt'),
                 'direction': appearance.get('direction', 'tl'),
                 'light_rotation': tuple(appearance.get('light_rotation', (0, 0, 25)))},
                native_metal_layout_bounds(*center,radius,shadow=appearance.get('shadow',True)),
                0, 3 if appearance.get('shadow',True) else 2)
        plan = prepare_sphere(SphereFrame.from_record(parsed), SphereMaterial.from_record(values), budget=effective)
        return PreparedGeometry(plan, plan.bounds, plan.cost.commands, plan.cost.shapes)

    def emit(canvas, identity, payload, style):
        if isinstance(payload,dict) and payload.get('kind')=='projected_gloss':
            return _emit_projected(canvas,identity,payload)
        if isinstance(payload, dict) and payload.get('kind') == 'native_metal_sphere':
            from projected_illustration import native_metal_sphere
            return native_metal_sphere(
                canvas, identity, payload['x'], payload['y'], payload['r'], payload['base'],
                material=payload['material'], bevel_fraction=payload['bevel_fraction'],
                camera=payload['camera'], rotation=payload['rotation'],
                light=payload['light'], direction=payload['direction'],
                light_rotation=payload['light_rotation'], shadow=payload['shadow'],
                shadow_opacity=payload['shadow_opacity'],opacity=payload['opacity'])
        return emit_sphere(canvas, identity, payload)

    registry.register(kind, prepare, emit)
    return registry
