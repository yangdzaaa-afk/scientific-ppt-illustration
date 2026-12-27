# SPDX-License-Identifier: MIT
"""Explicit Scene IR registration, supplied frozen structure data only."""
from ball_stick_scene import (
    AtomDisplay,
    BallStickBudget,
    BallStickCamera,
    BallStickOptions,
)
from cylinder_bonds import (
    CylinderBondBudget,
    CylinderBondOptions,
    emit_cylinder_bonds,
    prepare_cylinder_bonds,
)
from structure_data import StructureData
from structure_styles import atom_displays
from structure_styles import style as resolve_style

_DEFAULT_SCENE_BUDGET = BallStickBudget()


def register_ball_stick_scene(registry, PreparedGeometry, *, budget=_DEFAULT_SCENE_BUDGET, kind='ball_stick'):
    if type(budget) is not BallStickBudget:raise ValueError('exact BallStickBudget required')
    # The established Scene IR vocabulary now uses the mature circular-rod
    # backend.  Keep BallStickOptions and its legacy ``bond_width`` field as
    # the input contract, interpreting width as the cylinder diameter.
    # ``ball_stick`` is part of the standard JSON scene vocabulary.  Keep this
    # helper idempotent so callers that explicitly register the adapter on an
    # older custom registry continue to work after the default registry gains
    # the built-in adapter.
    if kind in registry.kinds:
        if kind == 'ball_stick':
            return registry
        raise ValueError('duplicate generator registration')
    def prepare(geometry,context):
        allowed={'structure','camera','displays','options','style','chemistry'}
        if type(geometry) is not dict or set(geometry)-allowed or not {'structure','camera'}<=set(geometry):
            raise ValueError('unknown or missing ball-stick geometry fields')
        structure=StructureData.from_record(geometry['structure'])
        preset_name=geometry.get('style')
        preset=None
        if preset_name is not None:
            if not isinstance(preset_name,str):raise ValueError('ball-stick style must be a string')
            preset=resolve_style(preset_name)
            if preset.kind != 'ball_stick':
                raise ValueError('coordination_polyhedra needs an explicit polyhedron scene')
        if 'displays' not in geometry and preset is None:
            raise ValueError('ball-stick geometry requires displays or a named style')
        camera=geometry['camera']
        camera_fields=set(BallStickCamera.__dataclass_fields__)|{'automatic_view','face_triplet'}
        if type(camera) is not dict or set(camera)-camera_fields:raise ValueError('unknown camera fields')
        parsed=dict(camera)
        auto_view=parsed.pop('automatic_view',False)
        if type(auto_view) is not bool:raise ValueError('automatic_view must be boolean')
        if 'face_triplet' in parsed:
            if auto_view or any(k in parsed for k in ('azimuth','elevation','azimuth_frame')):
                raise ValueError('face_triplet replaces angular camera settings and automatic_view')
            from bond_layout import triplet_plane_view
            parsed['azimuth'],parsed['elevation']=triplet_plane_view(structure,parsed.pop('face_triplet'))
        if auto_view:
            from bond_layout import automatic_view
            parsed['azimuth'],parsed['elevation']=automatic_view(structure)
        for key in ('azimuth','elevation'):
            if key in parsed:parsed[key]=context.numeric(parsed[key])
        origin = camera.get('origin',(0,0))
        if not isinstance(origin,(list,tuple)) or len(origin)!=2:
            raise ValueError('camera.origin must contain two scene coordinates')
        parsed['origin']=context.point(*origin)
        parsed['scale']=context.numeric(camera.get('scale',80))*context.scale
        if 'displays' in geometry:
            if type(geometry['displays']) is not list or len(geometry['displays'])>budget.max_atoms:raise ValueError('display list budget')
            displays=[]
            for row in geometry['displays']:
                if type(row) is not dict or set(row)-set(AtomDisplay.__dataclass_fields__):raise ValueError('unknown display fields')
                d=dict(row)
                if 'radius' in d:d['radius']=context.numeric(d['radius'])
                displays.append(AtomDisplay(**d))
            displays=tuple(displays)
        else:
            # Named presets are resolved from the explicit StructureData.  No
            # topology or coordinates are inferred by this convenience path.
            displays=atom_displays(structure,preset_name)
        options=geometry.get('options',{})
        if type(options) is not dict or set(options)-set(BallStickOptions.__dataclass_fields__):raise ValueError('unknown options')
        values=dict(options)
        if preset is not None:
            values.setdefault('bond_width',preset.bond_width)
            values.setdefault('bond_color',preset.bond_color)
            values.setdefault('light',preset.light)
        for key in ('bond_width','multiple_spacing','chord_tolerance_px'):
            if key in values:values[key]=context.numeric(values[key])
        if 'light' in values:
            if not isinstance(values['light'],(list,tuple)) or len(values['light'])!=3:raise ValueError('world light dimension')
            values['light']=tuple(context.numeric(v) for v in values['light'])
        effective=CylinderBondBudget(max_atoms=budget.max_atoms,max_bonds=budget.max_bonds,
            max_strands=budget.max_strands,max_pairs=budget.max_pairs,
            max_curve_segments=budget.max_curve_segments,
            max_shapes=min(budget.max_shapes,context.max_shapes),
            max_commands=min(budget.max_commands,context.max_path_commands),
            max_stops=budget.max_stops)
        chemistry=geometry.get('chemistry','none')
        if chemistry not in ('none','organic','coordination','periodic'):
            raise ValueError("chemistry must be 'none', 'organic', 'coordination', or 'periodic'")
        legacy=BallStickOptions(**values)
        cylinder_options=CylinderBondOptions(radius=legacy.bond_width/2,
            multiple_spacing=legacy.multiple_spacing,color=legacy.bond_color,
            light=legacy.light,chord_tolerance_px=max(.005,min(.2,legacy.chord_tolerance_px)))
        plan=prepare_cylinder_bonds(structure,BallStickCamera(**parsed),tuple(displays),
                                    options=cylinder_options,budget=effective,chemistry=chemistry)
        return PreparedGeometry(plan,plan.bounds,plan.cost[1],plan.cost[0])
    def emit(canvas,identity,payload,style):return emit_cylinder_bonds(canvas,identity,payload)
    return registry.register(kind,prepare,emit)
