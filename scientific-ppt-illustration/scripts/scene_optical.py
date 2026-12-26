# SPDX-License-Identifier: MIT
"""Existing explicit-path adapter and opt-in typed Scene adapter, sharing one frozen optical kernel."""
from copy import deepcopy
import re

from optical_layers import verify_plan,layer_metadata,vessel_metadata


def plan_node(plan,identity):
    """Return one semantic group of standard native path nodes.

    Caller can compose anchors/opaque inserts before preparing the plan. Values
    are already in final page coordinates; this adapter adds no second frame.
    """
    verify_plan(plan)
    if not isinstance(identity,str) or re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}',identity) is None:
        raise ValueError('optical scene identity must be a bounded identifier')
    children=[]
    for layer in plan.layers:
        if len(identity+'_'+layer.role)>128:raise ValueError('optical generated scene identity exceeds 128 characters')
        fill=layer.paint.native() if layer.paint else None
        if isinstance(fill,tuple):fill=list(fill)
        children.append({'id':identity+'_'+layer.role,'type':'path',
            'geometry':{'commands':[list(row) for row in layer.commands]},
            'style':{'fill':deepcopy(fill),'stroke':list(layer.stroke) if layer.stroke else None,'line_width':layer.width},
            'metadata':layer_metadata(plan,layer.role)})
    return {'id':identity,'type':'group','children':children,
        'metadata':vessel_metadata(plan)}


def register_optical_vessel(registry,PreparedGeometry):
    """Section/inserts share local units; compose the declared view with Scene once.

    The resulting native group is a unit for selection and layout, never a
    flattened picture, an inferred 3-D solid, or a measured optical model.
    """
    from optical_layers import Section,Glass,Liquid,Light,View,Insert,Budget,prepare_optical,emit_optical

    def keys(raw,allowed,required,label):
        if type(raw) is not dict or set(raw)-set(allowed) or set(required)-set(raw):
            raise ValueError('Unknown or missing '+label+' fields')

    def prepare(g,ctx):
        keys(g,('section','glass','liquid','light','inserts','view','budget','flat_window'),('section','liquid'),'optical vessel')
        def number(x):
            if isinstance(x,bool):raise ValueError('Optical numeric value cannot be boolean')
            return ctx.numeric(x)
        def vec(x,n):
            if type(x) not in (list,tuple) or len(x)!=n:raise ValueError('Invalid optical vector length')
            return tuple(number(a) for a in x)
        def props(key,cls,required,colours):
            raw=g.get(key,{})
            keys(raw,cls.__dataclass_fields__,required,key)
            return cls(**{k:(v if k in colours else number(v)) for k,v in raw.items()})
        b=g.get('budget',{});keys(b,Budget.__dataclass_fields__,(),'optical budget')
        default=Budget()
        if any(type(v) is not int or not 1<=v<=getattr(default,k) for k,v in b.items()):
            raise ValueError('Optical source budget must be a positive integer within the default budget')
        limits=Budget(max_layers=min(ctx.max_shapes-1,b.get('max_layers',default.max_layers)),
                      max_commands=min(ctx.max_path_commands,b.get('max_commands',default.max_commands)),
                      max_inserts=b.get('max_inserts',default.max_inserts))
        raw=g['section'];keys(raw,('kind','outer','inner','depth_ratio'),('kind','outer','inner'),'section')
        if raw['kind']=='cylinder' and 'depth_ratio' not in raw:raise ValueError('Declare cylinder projected cap depth_ratio')
        sec=Section(raw['kind'],vec(raw['outer'],4),vec(raw['inner'],4),number(raw.get('depth_ratio',0)))
        flat=None
        if 'flat_window' in g:
            from optical_flat_window import declaration
            if 'glass' in g or 'light' in g:raise ValueError('Do not mix the flat display window with optical lighting')
            flat=declaration(g['flat_window'],g['liquid'],sec,ctx)
        glass=props('glass',Glass,(),('tint','edge'))
        liquid=props('liquid',Liquid,('level','color'),('color',))
        light=g.get('light',{});keys(light,('direction',),(),'light')
        lt=Light(vec(light.get('direction',Light().direction),2))
        view=g.get('view',{});keys(view,('origin','scale'),(),'view')
        v=View(ctx.point(*vec(view.get('origin',(0,0)),2)),ctx.scale*number(view.get('scale',1)))
        inserts=g.get('inserts',[])
        if type(inserts) is not list or len(inserts)>limits.max_inserts:raise ValueError('Optical insert list/budget exceeded')
        items=[];cost=0
        arity={'M':2,'L':2,'Q':4,'C':6,'Z':0}
        for entry in inserts:
            keys(entry,Insert.__dataclass_fields__,('name','commands','slot'),'optical insert')
            cmd=entry['commands']
            if type(cmd) is not list or not cmd or len(cmd)>min(2000,limits.max_commands-cost):
                raise ValueError('Optical insert input command budget exceeded')
            cost+=len(cmd)
            if entry.get('fill') is not None and len(cmd)>65:
                raise ValueError('Optical convex insert exceeds the 64-vertex source budget')
            rows=[]
            for row in cmd:
                if type(row) is not list or not row or type(row[0]) is not str or arity.get(row[0])!=len(row)-1:
                    raise ValueError('Invalid optical insert M/L/Q/C/Z command or arity')
                rows.append((row[0],*(number(x) for x in row[1:])))
            items.append(Insert(entry['name'],tuple(rows),entry.get('fill'),entry.get('stroke'),number(entry.get('width',1)),
                                entry['slot'],entry.get('above_mouth',False)))
        plan=prepare_optical(sec,glass=glass,liquid=liquid,light=lt,view=v,inserts=tuple(items),budget=limits,flat_window=flat)
        # Match Canvas.path's unrounded control viewport, not the tight curve
        # extrema (and account for the .1px minimum on zero-width strokes).
        boxes=[]
        for layer in plan.layers:
            pts=[(row[i],row[i+1]) for row in layer.commands for i in range(1,len(row),2)]
            x=min(p[0] for p in pts);y=min(p[1] for p in pts)
            boxes.append((x,y,max(x+.1,max(p[0] for p in pts)),max(y+.1,max(p[1] for p in pts))))
        bounds=(min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))
        work=dict(plan.cost)
        return PreparedGeometry(plan,bounds,work['commands'],work['shapes_including_group'])

    def emit(canvas,identity,plan,style):
        return emit_optical(canvas,identity,plan).shape
    registry.register('optical_vessel',prepare,emit)
    return registry
