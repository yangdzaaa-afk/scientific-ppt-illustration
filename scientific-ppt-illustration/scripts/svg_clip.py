# SPDX-License-Identifier: MIT
"""Bounded SVG clipping adapter; no SVG or raster is embedded in the PPTX.

All region operations run in final page pixels. Curve flattening is an explicit
approximation, not a topology certificate. Native quantization is checked by
path_regions. Importing this module does not load the optional GEOS backend.
"""
from dataclasses import asdict, dataclass, field
from math import isfinite
import re

from path_geometry import path_bounds
from path_regions import RegionBudget, PathRegion, fill_path, region_boolean, prepare_native
from svg_transforms import IDENTITY, multiply


def clip_reference(value):
    if value == 'none':return None
    match=re.fullmatch(r'url\(\s*#([^\s()\'\"]+)\s*\)',value)
    if match is None:raise ValueError('SVG clip-path requires none or a local url(#id)')
    return match[1]


def transform_commands(commands,matrix):
    a,b,c,d,e,f=matrix
    result=[]
    for row in commands:
        values=[]
        for i in range(1,len(row),2):
            x,y=row[i:i+2];values.extend((a*x+c*y+e,b*x+d*y+f))
        result.append((row[0],*values))
    return tuple(result)


def inverse(matrix):
    a,b,c,d,e,f=matrix;det=a*d-b*c
    return (d/det,-b/det,-c/det,a/det,(c*f-d*e)/det,(b*e-a*f)/det)


def bounds(commands,matrix=IDENTITY):
    return path_bounds(transform_commands(commands,matrix))


@dataclass(frozen=True)
class ClipOptions:
    tolerance: float = .05
    min_feature: float = .001
    max_instances: int = 2000
    max_points: int = 100000
    max_subdivisions: int = 100000
    max_boolean_operations: int = 2000
    max_work_vertices: int = 1000000
    max_output_commands: int = 20000

    def __post_init__(self):
        for name in ('tolerance','min_feature'):
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value) or value<=0:
                raise ValueError('SVG clip '+name+' must be finite and positive')
        for name,cap in (('max_instances',2000),('max_points',200000),
                         ('max_subdivisions',200000),('max_boolean_operations',2000),
                         ('max_work_vertices',1000000),('max_output_commands',20000)):
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,int) or not 1<=value<=cap:
                raise ValueError('SVG clip '+name+' exceeds supported budget')


@dataclass(frozen=True)
class LocalClip:
    reference: str
    matrix: tuple
    bounds: tuple


@dataclass(frozen=True)
class ClipShape:
    commands: tuple
    matrix: tuple
    rule: str
    source_id: str | None
    clips: tuple = ()


@dataclass(frozen=True)
class ClipDefinition:
    units: str
    matrix: tuple
    children: tuple
    reference: str | None = None


@dataclass
class ClipRegistry:
    definitions: dict = field(default_factory=dict)

    def validate(self,references,max_depth):
        for identity in references:
            if identity not in self.definitions:raise ValueError('SVG missing clipPath: #'+identity)
        states={};heights={}
        def visit(identity,depth):
            if depth>max_depth:raise ValueError('SVG clip reference depth budget exceeded')
            if states.get(identity)==1:raise ValueError('SVG circular clipPath reference')
            if states.get(identity)==2:return heights[identity]
            states[identity]=1;definition=self.definitions[identity]
            edges=([definition.reference] if definition.reference else [])
            edges += [clip.reference for child in definition.children for clip in child.clips]
            height=1
            for edge in edges:
                if edge not in self.definitions:raise ValueError('SVG missing clipPath: #'+edge)
                height=max(height,1+visit(edge,depth+1))
            if height>max_depth:raise ValueError('SVG clip reference depth budget exceeded')
            states[identity]=2;heights[identity]=height
            return height
        for identity in self.definitions:visit(identity,1)


class ClipEngine:
    def __init__(self,registry,options,*,max_depth=16,max_commands=20000):
        if not isinstance(options,ClipOptions):raise ValueError('clip_options must be ClipOptions')
        self.registry=registry;self.options=options;self.max_depth=max_depth
        self.max_commands=max_commands
        self.cost=dict(instances=0,input_commands=0,sampled_points=0,subdivisions=0,
                       boolean_operations=0,work_vertices=0,output_commands=0)
        self.omissions=[]

    def charge(self,key,value,limit):
        self.cost[key]+=value
        if self.cost[key]>limit:raise ValueError('SVG clip '+key+' budget exceeded')

    def budget(self):
        o=self.options
        return RegionBudget(max_commands=self.max_commands,
            max_points=max(1,o.max_points-self.cost['sampled_points']),
            max_subdivisions=max(0,o.max_subdivisions-self.cost['subdivisions']),
            max_work_vertices=max(3,o.max_work_vertices-self.cost['work_vertices']))

    def fill(self,commands,matrix,rule):
        self.charge('instances',1,self.options.max_instances)
        self.charge('input_commands',len(commands),self.max_commands)
        region=fill_path(transform_commands(commands,matrix),tolerance=self.options.tolerance,
                         fill_rule=rule,budget=self.budget())
        record=region.records[-1]
        self.charge('sampled_points',record.sampled_points,self.options.max_points)
        self.charge('subdivisions',record.subdivisions,self.options.max_subdivisions)
        self.charge('work_vertices',3*record.sampled_points+region.vertex_count,self.options.max_work_vertices)
        return region

    def boolean(self,operation,a,b):
        self.charge('boolean_operations',1,self.options.max_boolean_operations)
        self.charge('work_vertices',a.vertex_count+b.vertex_count,self.options.max_work_vertices)
        region=region_boolean(operation,a,b,budget=self.budget())
        self.charge('work_vertices',region.vertex_count,self.options.max_work_vertices)
        return region

    def resolve(self,identity,target_matrix,target_bounds,depth=1):
        if depth>self.max_depth:raise ValueError('SVG expanded clip reference depth budget exceeded')
        self.charge('instances',1,self.options.max_instances)
        definition=self.registry.definitions[identity]
        frame=target_matrix
        if definition.units=='objectBoundingBox':
            x,y,right,bottom=target_bounds;w,h=right-x,bottom-y
            if min(w,h)<=0:raise ValueError('SVG objectBoundingBox clip requires a nondegenerate geometric bbox')
            frame=multiply(frame,(w,0,0,h,x,y))
        frame=multiply(frame,definition.matrix)
        union=None
        local_boxes=[]
        for child in definition.children:
            local_boxes.append(bounds(child.commands,child.matrix))
            region=self.fill(child.commands,multiply(frame,child.matrix),child.rule)
            for clip in child.clips:
                nested=self.resolve(clip.reference,multiply(frame,clip.matrix),clip.bounds,depth+1)
                region=self.boolean('intersection',region,nested)
            union=region if union is None else self.boolean('union',union,region)
        if union is None:union=PathRegion((),(),10000)
        if definition.reference:
            if local_boxes:
                box=(min(b[0] for b in local_boxes),min(b[1] for b in local_boxes),
                     max(b[2] for b in local_boxes),max(b[3] for b in local_boxes))
                nested=self.resolve(definition.reference,frame,box,depth+1)
                union=self.boolean('intersection',union,nested)
        return union

    def apply(self,scene,contexts):
        # Bboxes always use the original expanded geometry, before any clipping.
        def node_bounds(node,frame):
            if node['type']=='group':
                boxes=[node_bounds(child,frame) for child in node['children']]
                return (min(b[0] for b in boxes),min(b[1] for b in boxes),
                        max(b[2] for b in boxes),max(b[3] for b in boxes))
            context=contexts[node['id']]
            return bounds(context['commands'],multiply(inverse(frame),context['matrix']))

        def visit(node,active=(),chain=()):
            context=contexts[node['id']]
            reference=context['clip']
            if reference:
                box=node_bounds(node,context['matrix'])
                active=(*active,self.resolve(reference,context['matrix'],box))
                chain=(*chain,reference)
            if node['type']=='group':
                children=[value for child in node['children'] if (value:=visit(child,active,chain)) is not None]
                if not children:return None
                node['children']=children
                return node
            if not active:
                if context['rule']!='nonzero':raise ValueError('SVG only nonzero fill-rule is supported without clipping')
                return node
            style=node['style']
            if style['stroke'] is not None and style['line_width']>0:
                raise ValueError('SVG clipped visible strokes are unsupported; stroke outlines are required')
            if isinstance(style['fill'],dict):
                raise ValueError('SVG clipped gradients are unsupported; original paint frame must be preserved')
            if style['fill'] is None:
                self.omissions.append(dict(id=node['id'],source=node['metadata'],reason='clipped shape has no painted fill'))
                return None
            region=self.fill(context['commands'],context['matrix'],context['rule'])
            for clip in active:region=self.boolean('intersection',region,clip)
            native=prepare_native(region,min_feature=self.options.min_feature,
                max_path_commands=self.options.max_output_commands,budget=self.budget())
            if not native.commands:
                self.omissions.append(dict(id=node['id'],source=node['metadata'],reason='empty clip intersection',clip_chain=list(chain)))
                return None
            self.charge('output_commands',len(native.commands),self.options.max_output_commands)
            node.update(type='path',geometry={'commands':[list(row) for row in native.commands]})
            node['metadata']['svg_clip']={'references':list(chain),'fill_rule':context['rule'],
                'original_geometric_bounds':list(bounds(context['commands'],context['matrix'])),
                'area_before_quantization':native.area_before,'area_after_quantization':native.area_after,
                'islands':region.island_count,'holes':region.hole_count,'vertices':native.vertex_count,
                'maximum_native_vertex_displacement':native.max_vertex_displacement,
                'minimum_clearance':native.minimum_clearance,'curve_tolerance':self.options.tolerance,
                'region_provenance':[asdict(record) for record in native.provenance],
                'topology_scope':'validated sampled polygons and native quantization; source curve topology not certified'}
            return node

        root=visit(scene['objects'][0])
        if root is None:raise ValueError('SVG clipping leaves no drawable objects; wholly empty scenes are unsupported')
        scene['objects']=[root]
        scene['metadata']['clipping']={'mode':'native-contour','tolerance':self.options.tolerance,
            'min_feature':self.options.min_feature,'cost':dict(self.cost),'omissions':self.omissions,
            'budgets':asdict(self.options),
            'definitions':{identity:{'units':definition.units,'matrix':list(definition.matrix),
                'reference':definition.reference,'children':[{'source_id':child.source_id,
                    'clip_rule':child.rule,'matrix':list(child.matrix),
                    'clips':[asdict(clip) for clip in child.clips]} for child in definition.children]}
                for identity,definition in self.registry.definitions.items()},
            'curve_error_scope':'source curves to sampled pre-Boolean contours only; no Boolean or source topology bound',
            'svg_arc_policy':'existing SVG arc-to-cubic conversion at <=45 degrees per segment; not included in the adaptive cubic-to-polyline tolerance',
            'bbox_policy':'unclipped imported geometry, analytic extrema of parsed cubic/quadratic paths in IEEE double precision; not an outward-rounded enclosure',
            'work_ledger':'3*sampled fill points + fill output vertices; Boolean input and output vertices; per-operation backend budgets also enforced',
            'native_topology':'checked after Canvas grid and EMU quantization'}
        return scene
