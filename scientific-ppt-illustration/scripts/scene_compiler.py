# SPDX-License-Identifier: MIT
"""Bounded JSON scene IR and adapters for editable native PowerPoint objects.

This compiler creates a new Canvas. It does not reconcile manual edits, infer
scientific relationships, execute JSON code, or solve general CAD constraints.
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import hashlib
import json
from math import isfinite
from pathlib import Path
import re
from types import MappingProxyType,SimpleNamespace

from lxml import etree
from pptx.oxml.xmlchemy import OxmlElement
from pptx_primitives import Canvas,U,paint,native3d,page_linear_field,page_linear_gradient
from advanced_drawingml import _checked_fill, _custom_dash_values, _custom_dash_fill
from edit_native import set_semantic_metadata
from native_connections import connect_shapes,preset_connection_sites
from advanced_drawingml import ENDS, END_SIZES
from scene_layout import resolve_layout


def _keys(value,allowed,label,required=()):
    if not isinstance(value,dict) or set(value)-set(allowed) or set(required)-set(value):
        raise ValueError(label+' has unknown or missing fields')


def _number(value,label):
    if isinstance(value,bool) or not isinstance(value,(int,float)):
        raise ValueError(label+' must be a finite number')
    try:result=float(value)
    except (ValueError,OverflowError) as error:raise ValueError(label+' must be finite') from error
    if not isfinite(result):raise ValueError(label+' must be finite')
    return result


def _text(value,label,limit=4096):
    if not isinstance(value,str) or len(value)>limit:
        raise ValueError(label+' must be bounded text')
    if any(not (c in '\t\n\r' or 0x20<=ord(c)<=0xD7FF or
                0xE000<=ord(c)<=0xFFFD or 0x10000<=ord(c)<=0x10FFFF) for c in value):
        raise ValueError(label+' contains characters invalid in XML')
    return value


def _rgb(value):
    if not isinstance(value,str) or not re.fullmatch(r'#?[0-9a-fA-F]{6}',value):
        raise ValueError('color must be six-digit RGB')
    return value.lstrip('#').upper()


class Parameters:
    """Finite arithmetic over an explicit dependency graph; never Python eval."""
    def __init__(self,definitions):
        if not isinstance(definitions,dict) or len(definitions)>256:
            raise ValueError('parameters must be an object with at most 256 names')
        if any(not isinstance(key,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}',key)
               for key in definitions):raise ValueError('invalid parameter name')
        self.definitions=definitions;self.values={};self.active=set();self.depths={};self.dependencies={}
        for key in definitions:self.resolve(key)

    def resolve(self,key):
        if key in self.values:return self.values[key]
        if key not in self.definitions:raise ValueError('unknown parameter: '+key)
        if key in self.active:raise ValueError('cyclic parameter reference: '+key)
        if len(self.active)>=32:raise ValueError('parameter dependency depth exceeds 32')
        self.active.add(key)
        try:
            self.values[key]=self.numeric(self.definitions[key])
            self.depths[key]=1+max((self.depths[child] for child in self.dependencies.get(key,())),default=0)
            if self.depths[key]>32:raise ValueError('parameter dependency depth exceeds 32')
        finally:self.active.remove(key)
        return self.values[key]

    def numeric(self,value):
        if not isinstance(value,str):return _number(value,'numeric parameter')
        expression=value[1:] if value.startswith('=') else value
        if not expression or len(expression)>256:raise ValueError('expression length exceeds budget')
        try:tree=ast.parse(expression,mode='eval')
        except (SyntaxError,RecursionError) as error:raise ValueError('invalid arithmetic expression') from error
        if sum(1 for _ in ast.walk(tree))>64:raise ValueError('expression exceeds AST budget')
        def visit(node,depth=0):
            if depth>16:raise ValueError('expression exceeds depth budget')
            if isinstance(node,ast.Expression):return visit(node.body,depth+1)
            if isinstance(node,ast.Constant):return _number(node.value,'expression constant')
            if isinstance(node,ast.Name):
                for parent in self.active:self.dependencies.setdefault(parent,set()).add(node.id)
                return self.resolve(node.id)
            if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
                result=visit(node.operand,depth+1)
                return result if isinstance(node.op,ast.UAdd) else -result
            if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult,ast.Div)):
                left,right=visit(node.left,depth+1),visit(node.right,depth+1)
                if isinstance(node.op,ast.Add):result=left+right
                elif isinstance(node.op,ast.Sub):result=left-right
                elif isinstance(node.op,ast.Mult):result=left*right
                else:
                    if right==0:raise ValueError('division by zero in scene parameter')
                    result=left/right
                return _number(result,'expression result')
            raise ValueError('only names, numbers and + - * / arithmetic are supported')
        return visit(tree)


def _box(x,y,w,h):
    for value in (x,y,w,h,x+w,y+h):
        if not isfinite(value) or not isfinite(value*U) or abs(value*U)>27273042316900:
            raise ValueError('scene geometry exceeds DrawingML coordinate range')
    if w<=0 or h<=0 or min(round(w*U),round(h*U))<1:
        raise ValueError('scene geometry size is nonpositive or collapses in EMU')
    return (x,y,x+w,y+h)


@dataclass(frozen=True)
class PreparationContext:
    parameters: Parameters
    translation: tuple
    scale: float
    style: object = None
    max_shapes: int = 5000
    max_path_commands: int = 20000

    def numeric(self,value):return self.parameters.numeric(value)
    def point(self,x,y):
        return (self.translation[0]+self.scale*self.numeric(x),
                self.translation[1]+self.scale*self.numeric(y))


@dataclass(frozen=True)
class PreparedGeometry:
    payload: object
    bounds: tuple  # left, top, right, bottom, in Canvas logical pixels
    path_commands: int = 0
    shape_count: int = 1  # Includes an adapter's own groups and descendants.
    sidecar_records: tuple = ()  # ((kind, full_record), ...) omitted from 16 KiB metadata
    end_marker: tuple | None = None  # (type, width class, length class) at the last path point


@dataclass(frozen=True)
class GeneratorAdapter:
    prepare: object
    emit: object


class GeneratorRegistry:
    """Explicit trusted Python adapters. JSON cannot load code or modules."""
    def __init__(self):self._adapters={}
    def register(self,kind,prepare,emit):
        if (not isinstance(kind,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,63}',kind)
                or kind=='group' or kind in self._adapters or not callable(prepare) or not callable(emit)):
            raise ValueError('invalid, reserved or duplicate generator registration')
        self._adapters[kind]=GeneratorAdapter(prepare,emit)
        return self
    def get(self,kind):
        if not isinstance(kind,str) or kind not in self._adapters:
            raise ValueError('unregistered generator: '+str(kind))
        return self._adapters[kind]
    @property
    def kinds(self):return tuple(sorted(self._adapters))


def _prepare_rect(geometry,context):
    _keys(geometry,('x','y','width','height'),'rect/ellipse geometry',('x','y','width','height'))
    x,y=context.point(geometry['x'],geometry['y'])
    w,h=(context.numeric(geometry[key])*context.scale for key in ('width','height'))
    return PreparedGeometry((x,y,w,h),_box(x,y,w,h))


def _prepare_path(geometry,context):
    _keys(geometry,('commands','ribbon','smooth','end_marker'),'path geometry',('commands',))
    commands=geometry['commands']
    if not isinstance(commands,list) or not commands or len(commands)>20000:
        raise ValueError('path commands must be a bounded nonempty array')
    ribbon=geometry.get('ribbon')
    smooth=geometry.get('smooth')
    if ribbon is not None or smooth is not None:
        # An open M/L centerline can be resampled/simplified or expanded into
        # a closed variable-width band by path_algorithms (polyline helpers).
        if not isinstance(commands,list) or not commands or any(
                isinstance(row,list) is False or not row or row[0] not in 'MLCQZ' for row in commands):
            raise ValueError('path centerline must be M/L/C/Q/Z commands')
        if any(row[0] not in ('M','L') for row in commands):
            raise ValueError('path ribbon/smooth centerline accepts M/L commands only')
        if commands[0][0] != 'M' or any(row[0] != 'L' for row in commands[1:]):
            raise ValueError('path centerline must be one open polyline beginning with M')
        if any(len(row) != 3 for row in commands):
            raise ValueError('path centerline commands require two coordinates')
        # Widths and tolerances live in local coordinates. The common emission
        # path below applies the entire group/shape transformation exactly once.
        points=[tuple(context.numeric(v) for v in row[1:]) for row in commands]
        if len(points)<2:raise ValueError('path centerline requires at least two points')
        from path_algorithms import simplify_polyline, variable_width_outline
        if smooth is not None:
            if not isinstance(smooth,dict) or set(smooth)-{'tolerance','count'}:
                raise ValueError('path smooth accepts tolerance and count')
            tolerance=context.numeric(smooth.get('tolerance',0.5))
            if tolerance<0:raise ValueError('path smooth tolerance must be nonnegative')
            count=smooth.get('count')
            if count is not None:
                if isinstance(count,bool) or not isinstance(count,int) or not 2<=count<=1000:
                    raise ValueError('path smooth count must be an integer in [2, 1000]')
                from path_algorithms import resample_polyline
                points=list(resample_polyline(points,count=count))
            points=list(simplify_polyline(points,tolerance=tolerance))
        if ribbon is not None:
            if not isinstance(ribbon,dict) or set(ribbon)-{'width','tip_width','samples'}:
                raise ValueError('path ribbon accepts width, tip_width and samples')
            width=context.numeric(ribbon.get('width',12))
            tip=context.numeric(ribbon.get('tip_width',0))
            samples=ribbon.get('samples')
            if samples is not None and (isinstance(samples,bool) or not isinstance(samples,int) or not 2<=samples<=1000):
                raise ValueError('path ribbon samples must be an integer in [2, 1000]')
            if width<=0 or tip<0:raise ValueError('path ribbon widths must be positive')
            commands=[[row[0],*row[1:]] for row in variable_width_outline(points,(lambda t: width+(tip-width)*t),samples=samples)]
        else:
            commands=[['M',*points[0]],*[['L',*p] for p in points[1:]]]
        geometry={**geometry,'commands':commands}
        commands=geometry['commands']
    result=[];points=[];sizes={'M':2,'L':2,'C':6,'Q':4,'Z':0}
    for command in commands:
        if (not isinstance(command,list) or not command or not isinstance(command[0],str)
                or command[0] not in sizes or len(command)!=sizes[command[0]]+1):
            raise ValueError('path supports only Canvas M/L/C/Q/Z commands')
        row=[command[0]]
        for index in range(1,len(command),2):
            point=context.point(*command[index:index+2]);row.extend(point);points.append(point)
        result.append(tuple(row))
    if result[0][0]!='M' or not points:raise ValueError('path must begin with M')
    x,y=min(p[0] for p in points),min(p[1] for p in points)
    w,h=max(p[0] for p in points)-x,max(p[1] for p in points)-y
    bounds=_box(x,y,max(w,.1),max(h,.1))
    if len({(round((a-x)*1000),round((b-y)*1000)) for a,b in points})<2:
        raise ValueError('path collapses at local path precision')
    marker=None
    if 'end_marker' in geometry:
        declared=geometry['end_marker']
        if isinstance(declared,dict):
            _keys(declared,('type','width','length'),'path end_marker',('type',))
            typ,wide,long=declared['type'],declared.get('width','med'),declared.get('length','med')
        else:typ,wide,long=declared,'med','med'
        if not all(isinstance(k,str) and k in END_SIZES for k in (wide,long)):
            raise ValueError('path end_marker size classes must be sm, med or lg')
        marker=(typ,wide,long)
        style=context.style or {};stroke=style.get('stroke')
        color,alpha=stroke if isinstance(stroke,tuple) and len(stroke)==2 else (stroke,100)
        if (typ not in ('triangle','stealth','arrow') or ribbon is not None or smooth is not None
                or style.get('fill') is not None or not isinstance(color,str)
                or not re.fullmatch(r'[0-9A-Fa-f]{6}',color) or alpha<=0
                or round(style.get('line_width',0)*U)<=0):
            raise ValueError('path end_marker requires a named directional marker and a plain unfilled visible RGB stroke')
        if len(result)<2 or any(row[0] not in ('L','Q','C') for row in result[1:]):
            raise ValueError('path end_marker requires a single open subpath')
        last=result[-1]
        tangent_start=result[-2][-2:] if last[0]=='L' else last[-4:-2]
        def local(point):return (round((point[0]-x)*1000),round((point[1]-y)*1000))
        if local(tangent_start)==local(last[-2:]):
            raise ValueError('path end_marker has no final direction at native path precision')
    return PreparedGeometry(tuple(result),bounds,len(result),end_marker=marker)


def _prepare_text(geometry,context):
    _keys(geometry,('x','y','width','height','text','runs','literal_text','alphabetic_top'),'text geometry',('x','y','width','height'))
    box=_prepare_rect({key:geometry[key] for key in ('x','y','width','height')},context)
    literal=geometry.get('literal_text',False)
    if type(literal) is not bool:
        raise ValueError('literal_text must be a boolean')
    runs = geometry.get('runs')
    if runs is None:
        text = _text(geometry.get('text'), 'text', 16000)
    else:
        if not isinstance(runs,list) or not runs:
            raise ValueError('text runs must be a nonempty array')
        prepared = []
        for row in runs:
            _keys(row, ('text','font_name','size','color','bold','italic','alpha'),
                  'text run', ('text',))
            entry = dict(row, text=_text(row['text'],'text run',16000))
            if 'font_name' in row and not _text(row['font_name'],'font name',255).strip():
                raise ValueError('text run font name must be nonempty')
            if any(type(row[key]) is not bool for key in row.keys() & {'bold','italic'}):
                raise ValueError('text run bold and italic must be booleans')
            if 'size' in row:
                entry['size'] = context.numeric(row['size'])*context.scale
                if not 1 <= entry['size'] <= 400:
                    raise ValueError('text run size must be in [1,400]')
            if 'alpha' in row:
                entry['alpha'] = context.numeric(row['alpha'])
                if not 0 <= entry['alpha'] <= 100:
                    raise ValueError('text run alpha must be in [0,100]')
            if 'color' in row:
                entry['color'] = _rgb(row['color'])
            prepared.append(entry)
        runs = prepared
        text = _text(''.join(row['text'] for row in runs),'text',16000)
        if 'text' in geometry and geometry['text'] != text:
            raise ValueError('text must match the concatenated runs')
    alphabetic_top=geometry.get('alphabetic_top',False)
    if type(alphabetic_top) is not bool or (alphabetic_top and (
            not literal or not runs or '\n' in text or '\r' in text or
            (context.style or {}).get('text_alignment') not in ('left','center','right'))):
        raise ValueError('Alphabetic text requires an explicit aligned single-line literal run frame')
    bounds = box.bounds
    rotation = context.style.get('text_rotation',0) if context.style else 0
    if rotation:
        from math import cos, radians, sin
        left,top,width,height = box.payload
        angle = radians(rotation)
        half_width = (abs(cos(angle))*width + abs(sin(angle))*height)/2
        half_height = (abs(sin(angle))*width + abs(cos(angle))*height)/2
        cx,cy = left+width/2,top+height/2
        bounds = (cx-half_width,cy-half_height,cx+half_width,cy+half_height)
    payload=(*box.payload,text,runs,literal)
    # Leave legacy scene-diff snapshots byte-for-byte unchanged.
    return PreparedGeometry(payload+(True,) if alphabetic_top else payload,bounds)


def default_registry():
    registry=GeneratorRegistry()
    for kind in ('rect','ellipse'):
        def emit(canvas,name,payload,style,kind=kind):
            shape=getattr(canvas,kind)(name,*payload,style['fill'])
            return paint(shape,style['fill'],style['stroke'],style['line_width'])
        registry.register(kind,_prepare_rect,emit)
    registry.register('path',_prepare_path,
        lambda canvas,name,payload,style:canvas.path(name,list(payload),style['fill'],style['stroke'],style['line_width']))
    registry.register('text',_prepare_text,
        lambda canvas,name,payload,style:canvas.text(name,payload[4],*payload[:4],
                            size=style['font_size'],hex_color=style['text_color'],
                            font_name=style['font_name'],bold=style['font_bold'],
                            italic=style['font_italic'],text_alpha=style['text_alpha'],
                            text_rotation=style['text_rotation'],
                            text_alignment=style['text_alignment'],runs=payload[5],literal_text=payload[6],alphabetic_top=payload[7] if len(payload)>7 else False))
    # Registration is dependency-free; Shapely is loaded only by region prepare.
    from scene_regions import register_region
    register_region(registry,PreparedGeometry)
    from scene_svg_paths import register_svg_path
    register_svg_path(registry,_prepare_path)
    from scene_mesh import register_mesh_scene
    register_mesh_scene(registry,PreparedGeometry)
    # Ball-and-stick structures use the same explicit JSON scene protocol as
    # the other built-in generators.  The adapter still requires declared
    # topology and can apply the named VESTA/CPK/Jmol style presets.
    from scene_ball_stick import register_ball_stick_scene
    register_ball_stick_scene(registry,PreparedGeometry)
    from scene_rendered_structure import register_rendered_structure_scene
    register_rendered_structure_scene(registry,PreparedGeometry)
    from scene_rendered_structures import register_rendered_scientific_scenes
    register_rendered_scientific_scenes(registry,PreparedGeometry)
    return registry


_THEME_FILL_NAMES=frozenset(('dk1','lt1','dk2','lt2','accent1','accent2','accent3','accent4',
                             'accent5','accent6','hlink','folHlink','tx1','bg1','tx2','bg2'))

def _fill(value,parameters):
    if value is None:return None
    if isinstance(value,str):
        return value if value in _THEME_FILL_NAMES else _rgb(value)
    if isinstance(value,list) and len(value)==2:
        result=(_rgb(value[0]),parameters.numeric(value[1]))
        _checked_fill(result);return result
    if not isinstance(value,dict):raise ValueError('invalid scene fill')
    _keys(value,('stops','angle','path','focus','world','page_linear','page_affine_rgb','page_affine_alpha'),'gradient',('stops',))
    if not isinstance(value['stops'],list) or not 2<=len(value['stops'])<=32:
        raise ValueError('gradient requires 2..32 stops')
    result={'stops':[]}
    for stop in value['stops']:
        if not isinstance(stop,list) or len(stop)!=3:raise ValueError('invalid gradient stop')
        color=stop[1] if isinstance(stop[1],str) and stop[1] in _THEME_FILL_NAMES else _rgb(stop[1])
        result['stops'].append((parameters.numeric(stop[0]),color,parameters.numeric(stop[2])))
    affine_key=next((k for k in ('page_affine_rgb','page_affine_alpha') if k in value),None)
    if affine_key:
        if set(value)!={'stops',affine_key}:
            raise ValueError(affine_key+' cannot mix with other gradient options')
        field=value[affine_key]
        _keys(field,('start','end'),affine_key,('start','end'))
        if any(not isinstance(field[k],list) or len(field[k])!=2 for k in ('start','end')):
            raise ValueError(affine_key+' needs two page points')
        result[affine_key]={k:tuple(parameters.numeric(v) for v in field[k]) for k in ('start','end')}
        from native_color_field import page_affine_alpha_fill,page_affine_path_fill
        fn=page_affine_alpha_fill if affine_key=='page_affine_alpha' else page_affine_path_fill
        fn(result['stops'],**result[affine_key])
        return result
    if 'page_linear' in value:
        if set(value)-{'stops','page_linear'}:
            raise ValueError('page_linear cannot be combined with shape-local gradient options')
        field=value['page_linear']
        _keys(field,('start','end'),'page_linear',('start','end'))
        if any(not isinstance(field[key],list) or len(field[key])!=2 for key in ('start','end')):
            raise ValueError('page_linear start and end require two page coordinates')
        result['page_linear']={key:tuple(parameters.numeric(x) for x in field[key]) for key in ('start','end')}
        # Check the stop and field contract before any shape is prepared.
        page_linear_field(result['stops'],**result['page_linear'])
        return result
    if 'angle' in value:result['angle']=parameters.numeric(value['angle'])
    if 'path' in value:result['path']=value['path']
    if 'focus' in value:
        if not isinstance(value['focus'],list) or len(value['focus'])!=2:raise ValueError('invalid gradient focus')
        result['focus']=tuple(parameters.numeric(x) for x in value['focus'])
    if 'world' in value:
        world=value['world']
        if not isinstance(world,dict) or set(world)-{'center','radius','scale','rotation'} or 'center' not in world:
            raise ValueError('world gradient needs center and optional radius/scale/rotation')
        center=world['center']
        if not isinstance(center,list) or len(center)!=2:raise ValueError('invalid world gradient center')
        result['world']={'center':tuple(parameters.numeric(x) for x in center),
                         'radius':parameters.numeric(world.get('radius',1.0)),
                         'scale':tuple(parameters.numeric(x) for x in world.get('scale',(1.0,1.0))),
                         'rotation':parameters.numeric(world.get('rotation',0.0))}
        result['path']='circle'; result['focus']=result['world']['center']
    if isinstance(result.get('stroke'),str) and result['stroke'] in _THEME_FILL_NAMES:
        pass
    _checked_fill(result);return result


@dataclass(frozen=True)
class PreparedNode:
    identity: str
    kind: str
    geometry: object
    style: dict
    native: dict
    metadata: dict
    children: tuple


@dataclass(frozen=True)
class CompiledScene:
    canvas: Canvas
    objects: object
    parameters: object
    source_sha256: str
    source: dict
    layout: object = None
    connections: tuple = ()
    sidecar_records: tuple = ()   # ((kind, object_id, full_record), ...) needing a sidecar

    def sidecar_payload(self):
        """Full records that were shortened inside 16 KiB native metadata."""
        return [{'kind': kind, 'object': identity, 'record': record}
                for kind, identity, record in self.sidecar_records]

    def record(self):
        return {'schema_version':1,'source_sha256':self.source_sha256,
                'parameters':dict(self.parameters),
                'objects':{key:{'shape_id':shape.shape_id,'name':shape.name}
                           for key,shape in self.objects.items()},
                'source_scene':self.source,
                'layout':None if self.layout is None else {
                    'translations':dict(self.layout.translations),
                    'dependencies':dict(self.layout.dependencies),
                    'bounds':dict(self.layout.bounds),
                    'anchors':{key:dict(value) for key,value in self.layout.anchors.items()}},
                'connections':list(self.connections)}


def scene_connection_site(kind, payload, site):
    """Native preset sites for resolved compiler boxes, including fixed text frames."""
    # Round x/y/width/height separately, exactly as the native writer does.
    x,y,w,h=(round(v*U) for v in payload[:4])
    sites=preset_connection_sites('rect' if kind=='text' else kind,w,h)
    if isinstance(site,bool) or not isinstance(site,int) or not 0<=site<len(sites):
        raise ValueError('connector site is outside the native preset site range')
    px,py=sites[site]
    return round(x+px),round(y+py)


def root_paint_order(root_ids, connections):
    """Order of issued root shapes, including explicitly positioned native connectors."""
    before = {k: [] for k in root_ids}
    overlay = []
    for edge in connections:
        (before[edge['paint_before']] if 'paint_before' in edge else overlay).append(edge['id'])
    return [k for target in before for k in (*before[target],target)] + overlay


class SceneCompiler:
    def __init__(self,registry=None,*,max_nodes=2000,max_depth=16,max_shapes=5000,max_path_commands=20000):
        self.registry=default_registry() if registry is None else registry
        if not isinstance(self.registry,GeneratorRegistry):raise ValueError('registry must be GeneratorRegistry')
        for name,value in (('max_nodes',max_nodes),('max_depth',max_depth),('max_shapes',max_shapes),('max_path_commands',max_path_commands)):
            if isinstance(value,bool) or not isinstance(value,int) or value<1:raise ValueError(name+' must be positive integer')
        self.max_nodes=max_nodes;self.max_depth=max_depth;self.max_shapes=max_shapes;self.max_path_commands=max_path_commands

    def prepare(self,scene):
        """Keep the original five-item prepared-scene API and final digest."""
        return self._prepare(scene)[:5]

    def _prepare(self,scene):
        try:encoded=json.dumps(scene,allow_nan=False,ensure_ascii=False,sort_keys=True)
        except (ValueError,TypeError,RecursionError) as error:raise ValueError('scene must be finite JSON data') from error
        if len(encoded.encode())>2000000:raise ValueError('scene exceeds 2 MB input budget')
        scene=json.loads(encoded)
        _keys(scene,('schema_version','page','parameters','objects','style','metadata','connections','theme'),'scene',('schema_version','page','objects'))
        if type(scene['schema_version']) is not int or scene['schema_version']!=1:raise ValueError('unsupported scene schema')
        if not isinstance(scene.get('metadata',{}),dict):raise ValueError('scene metadata must be a JSON object')
        parameters=Parameters(scene.get('parameters',{}))
        _keys(scene['page'],('width','height'),'page',('width','height'))
        page=tuple(parameters.numeric(scene['page'][key]) for key in ('width','height'))
        if any(not 90<=value<=5040 for value in page):raise ValueError('page dimensions must be 90..5040 logical px')
        ids=set();path_count=0;shape_count=0
        base={'fill':'A8BBC6','stroke':None,'line_width':1,'font_size':14,'text_color':'333333',
              'font_name':None,'font_bold':None,'font_italic':None,'text_alpha':100,
              'text_rotation':0,'text_alignment':None,
              'line_cap':None,'line_join':None,'miter_limit':None,'line_dash':None}
        def style_for(raw,inherited):
            _keys(raw,base,'style')
            result={**inherited,**raw}
            for key in ('fill','stroke'):result[key]=_fill(result[key],parameters)
            # A gradient outline is outside this initial adapter protocol.
            if isinstance(result['stroke'],dict):raise ValueError('scene gradient strokes are not supported')
            result['text_color']=_rgb(result['text_color'])
            family = result['font_name']
            if family is not None and not _text(family,'font name',255).strip():
                raise ValueError('font_name must be printable text')
            if any(result[key] is not None and type(result[key]) is not bool
                   for key in ('font_bold','font_italic')):
                raise ValueError('font_bold and font_italic must be booleans')
            if result['text_alignment'] not in (None,'left','center','right'):
                raise ValueError('unsupported text alignment')
            result['text_alpha']=parameters.numeric(result['text_alpha'])
            if not 0<=result['text_alpha']<=100:raise ValueError('text_alpha must be in [0,100]')
            result['text_rotation']=parameters.numeric(result['text_rotation'])
            if not -360<=result['text_rotation']<=360:raise ValueError('text_rotation must be in [-360,360]')
            for key in ('line_width','font_size'):result[key]=parameters.numeric(result[key])
            if not 0<=result['line_width']<=100 or not 1<=result['font_size']<=400:
                raise ValueError('scene line width or font size out of range')
            if result['line_cap'] is not None and result['line_cap'] not in ('flat','round','square'):
                raise ValueError('scene line_cap must be flat, round or square')
            if result['line_join'] is not None and result['line_join'] not in ('miter','round','bevel'):
                raise ValueError('scene line_join must be miter, round or bevel')
            if result['line_dash'] is not None:
                result['line_dash']=_custom_dash_values(result['line_dash'])
            if result['miter_limit'] is not None:
                result['miter_limit']=parameters.numeric(result['miter_limit'])
                if not 1<=result['miter_limit']<=1000:raise ValueError('scene miter_limit must be in [1,1000]')
            return result
        # Keep inherited styles in JSON syntax; materialize after inheritance.
        _keys(scene.get('style',{}),base,'scene style')
        root_style={**base,**scene.get('style',{})}
        if root_style['line_dash'] is not None:
            _custom_dash_values(root_style['line_dash'])
        def walk(raw,parent_transform,inherited,depth):
            nonlocal path_count,shape_count
            if depth>self.max_depth:raise ValueError('scene nesting depth exceeds budget')
            _keys(raw,('id','type','geometry','transform','style','native3d','metadata','children','layout'),'object',('id','type'))
            if 'layout' in raw and depth!=1:raise ValueError('layout binding is supported on root objects only')
            identity=_text(raw['id'],'object id',128)
            if not identity.strip() or identity in ids:raise ValueError('empty or duplicate object id')
            ids.add(identity)
            if len(ids)>min(self.max_nodes,self.max_shapes):raise ValueError('scene node budget exceeded')
            kind=raw['type']
            transform=raw.get('transform',{})
            _keys(transform,('translate','scale'),'transform')
            translate=transform.get('translate',[0,0])
            if not isinstance(translate,list) or len(translate)!=2:raise ValueError('translate must contain two numbers')
            px,py,ps=parent_transform;s=parameters.numeric(transform.get('scale',1))
            if s<=0:raise ValueError('scale must be positive')
            tx,ty=(parameters.numeric(x) for x in translate)
            current=(px+ps*tx,py+ps*ty,ps*s)
            if not all(isfinite(x) for x in current):raise ValueError('transform overflows')
            _keys(raw.get('style',{}),base,'object style')
            inherited={**inherited,**raw.get('style',{})}
            style=style_for(inherited,base)
            style['font_size']*=current[2];style['line_width']*=current[2]
            if (kind=='text' and not 1<=style['font_size']<=400) or not 0<=style['line_width']<=100:
                raise ValueError('scaled text or stroke size out of range')
            metadata=raw.get('metadata',{})
            if not isinstance(metadata,dict) or len(json.dumps(metadata,ensure_ascii=False).encode())>15000:
                raise ValueError('object metadata must be a small JSON object')
            if kind=='oblique_tube' and (raw.get('style') or raw.get('native3d') or any(
                    inherited[key]!=base[key] for key in ('fill','stroke','line_width','line_cap','line_join','miter_limit','line_dash'))):
                raise ValueError('Oblique tube requires appearance in its reviewed geometry, not style/native3d overrides')
            if kind=='optical_vessel' and (raw.get('style') or raw.get('native3d') or
                    set(metadata)&{'optical_source_sha256','optical_plan_sha256','anchors','cost','evidence','source_liquid_level'}):
                raise ValueError('Optical vessel appearance and provenance belong to the declared optical recipe, not style/native3d/metadata overrides')
            if kind=='group':
                shape_count+=1
                if shape_count>self.max_shapes:raise ValueError('scene declared shape budget exceeded')
                if set(raw)&{'geometry','native3d'}:raise ValueError('group cannot carry geometry or native3d')
                children=raw.get('children')
                if not isinstance(children,list) or not children:raise ValueError('group requires children')
                child_nodes=tuple(walk(x,current,inherited,depth+1) for x in children)
                boxes=[x.geometry.bounds for x in child_nodes]
                box=(min(x[0] for x in boxes),min(x[1] for x in boxes),max(x[2] for x in boxes),max(x[3] for x in boxes))
                _box(box[0],box[1],box[2]-box[0],box[3]-box[1])
                return PreparedNode(identity,kind,PreparedGeometry(None,box),style,{},metadata,child_nodes)
            if 'children' in raw:raise ValueError('only group may contain children')
            affine = next((k for k in ('page_affine_rgb','page_affine_alpha') if isinstance(style['fill'],dict) and k in style['fill']),None)
            if affine and (kind not in ('path','svg_path') or raw.get('native3d')):
                raise ValueError(affine+' requires an explicitly closed native 2D path or svg_path')
            adapter=self.registry.get(kind)
            if (any(style[key] is not None for key in ('line_cap','line_join','miter_limit'))
                    and kind not in ('rect','ellipse','path','region','svg_path')):
                raise ValueError('explicit native line styles require a built-in geometric shape')
            if style['line_dash'] is not None:
                if kind not in ('path','svg_path') or raw.get('native3d'):
                    raise ValueError('scene line_dash requires a native 2D path or svg_path')
                if kind=='path' and isinstance(raw.get('geometry'),dict) and raw['geometry'].get('ribbon') is not None:
                    raise ValueError('scene line_dash cannot style expanded ribbon geometry')
                _custom_dash_fill(style['stroke'],round(style['line_width']*U))
            geometry=adapter.prepare(raw.get('geometry',{}),PreparationContext(
                parameters,current[:2],current[2],MappingProxyType(dict(style)),
                self.max_shapes,self.max_path_commands))
            if not isinstance(geometry,PreparedGeometry):raise ValueError('adapter must return PreparedGeometry')
            if style['line_dash'] is not None:
                # Distinct moveTo positions alone are not a stroked segment.
                # Check actual quantized native paths, not just viewport extent.
                points=[row[i:i+2] for row in geometry.payload for i in range(1,len(row),2)]
                x0,y0=min(p[0] for p in points),min(p[1] for p in points)
                def local(point):return (round((point[0]-x0)*1000),round((point[1]-y0)*1000))
                current=start=None;drawable=False
                for op,*coords in geometry.payload:
                    if op=='M':
                        current=start=local(coords)
                    elif op=='Z':
                        drawable=drawable or current!=start
                        current=start
                    else:
                        vertices=[local(coords[i:i+2]) for i in range(0,len(coords),2)]
                        drawable=drawable or any(vertex!=current for vertex in vertices)
                        current=vertices[-1]
                if not drawable:raise ValueError('scene line_dash requires a drawable path segment at native path precision')
            if geometry.end_marker is not None and (kind!='path' or raw.get('native3d')):
                raise ValueError('native arrow end requires an ordinary 2D open path')
            if not isinstance(geometry.bounds,(tuple,list)) or len(geometry.bounds)!=4:raise ValueError('adapter bounds invalid')
            box=tuple(_number(x,'adapter bounds') for x in geometry.bounds)
            _box(box[0],box[1],box[2]-box[0],box[3]-box[1])
            if affine:
                from native_color_field import page_affine_path_fill,page_affine_alpha_fill
                fn=page_affine_alpha_fill if affine=='page_affine_alpha' else page_affine_path_fill
                style['fill']=fn(style['fill']['stops'],**style['fill'][affine],commands=geometry.payload)
                _checked_fill(style['fill'])
            if isinstance(style['fill'],dict) and 'page_linear' in style['fill']:
                if kind not in ('rect','ellipse') or raw.get('native3d'):
                    raise ValueError('page_linear requires a simple native 2D rect or ellipse')
                style['fill']=page_linear_gradient(style['fill']['stops'],**style['fill']['page_linear'],bounds=box)
                _checked_fill(style['fill'])
            if (isinstance(geometry.path_commands,bool) or not isinstance(geometry.path_commands,int)
                    or geometry.path_commands<0):
                raise ValueError('adapter path_commands must be a nonnegative integer')
            path_count+=geometry.path_commands
            if path_count>self.max_path_commands:raise ValueError('scene path command budget exceeded')
            if (isinstance(geometry.shape_count,bool) or not isinstance(geometry.shape_count,int)
                    or geometry.shape_count<1):
                raise ValueError('adapter shape_count must be a positive integer')
            shape_count+=geometry.shape_count
            if shape_count>self.max_shapes:raise ValueError('scene declared shape budget exceeded')
            settings=raw.get('native3d',{})
            if not isinstance(settings,dict):raise ValueError('native3d must be an object')
            if settings:
                if kind not in ('rect','ellipse'):raise ValueError('native3d is only supported on rect/ellipse')
                _keys(settings,('depth','bevel_top','bevel_bottom','material','camera','rotation','light','direction','light_rotation'),'native3d')
                settings={'depth':10,'bevel_top':[1,1],'bevel_bottom':[1,1],**settings}
                for key in ('depth',):
                    if key in settings:settings[key]=parameters.numeric(settings[key])*current[2]
                for key in ('bevel_top','bevel_bottom','rotation','light_rotation'):
                    if key in settings:
                        if not isinstance(settings[key],list) or len(settings[key])!=(2 if key.startswith('bevel') else 3):raise ValueError('invalid native3d tuple')
                        settings[key]=tuple(parameters.numeric(x)*(current[2] if key.startswith('bevel') else 1) for x in settings[key])
                lengths=[settings['depth'],*settings['bevel_top'],*settings['bevel_bottom']]
                if any(not isfinite(x) or x<0 or x>27273042316900/12700 for x in lengths):
                    raise ValueError('native3d lengths exceed DrawingML range')
                probe=OxmlElement('p:sp');probe.append(OxmlElement('p:spPr'))
                native3d(SimpleNamespace(_element=probe),**settings)
            return PreparedNode(identity,kind,geometry,style,settings,metadata,())
        if not isinstance(scene['objects'],list) or not scene['objects']:raise ValueError('scene requires objects')
        nodes=tuple(walk(row,(0,0,1),root_style,1) for row in scene['objects'])
        bounds={};owners={};prepared={}
        def index(node,root):
            bounds[node.identity]=node.geometry.bounds;owners[node.identity]=root;prepared[node.identity]=node
            for child in node.children:index(child,root)
        for node in nodes:index(node,node.identity)
        bindings={row['id']:row['layout'] for row in scene['objects'] if 'layout' in row}
        layout=resolve_layout(bounds,owners,bindings,parameters.numeric)
        if bindings:
            # Adapter payloads are opaque. Reprepare at the translated root
            # origin rather than guessing which payload coordinates to mutate.
            ids.clear();path_count=0;shape_count=0
            nodes=tuple(walk(row,(*layout.translations[row['id']],1),root_style,1) for row in scene['objects'])
            expected=layout.bounds;bounds={};owners={};prepared={}
            for node in nodes:index(node,node.identity)
            for identity,box in bounds.items():
                if any(abs(a-b)>max(1e-8,abs(b)*1e-12) for a,b in zip(box,expected[identity])):
                    raise ValueError('generator does not preserve translation of declared layout bounds: '+identity)
        connections=scene.get('connections',[])
        if not isinstance(connections,list) or len(connections)>self.max_nodes:
            raise ValueError('connections must be a bounded array')
        if len(ids)+len(connections)>min(self.max_nodes,self.max_shapes):
            raise ValueError('scene nodes/connections exceed budget')
        if shape_count+len(connections)>self.max_shapes:
            raise ValueError('scene declared shapes/connections exceed budget')
        result=[];root_ids={node.identity for node in nodes}
        members={n.identity:{c.identity for c in n.children} for n in prepared.values() if n.kind=='group'}
        def endpoint(identity,site,siblings,scope):
            if not isinstance(identity,str) or identity not in siblings:
                raise ValueError('connector target must be a known root object' if scope is None else
                                 'both connector endpoints must be direct children of within_group')
            node=prepared[identity]
            if node.kind not in ('rect','ellipse','text') or node.native:
                frame='root' if scope is None else 'group-local'
                raise ValueError(f'connector target must be an ordinary {frame} 2D rectangle, ellipse or fixed text box')
            if node.kind=='text':
                # Canvas.text sets noAutofit, no-wrap, zero margins and an explicit
                # rectangle for these frames. With default autofit, Office may
                # change the bounds and invalidate our saved endpoint coordinates.
                text,runs=node.geometry.payload[4:6]
                runs=runs or [{'text':text}]
                if (node.style['text_alignment'] is None or node.style['text_rotation']!=0
                        or not any(any(ch.isprintable() and not ch.isspace() for ch in run['text'])
                                   and round(run.get('alpha',node.style['text_alpha'])*1000)>0 for run in runs)):
                    raise ValueError('Text anchor needs visible content in an unrotated fixed frame with explicit text_alignment')
            return scene_connection_site(node.kind,node.geometry.payload,site)
        for raw in connections:
            _keys(raw,('id','source','target','source_site','target_site','kind','color','width_pt','head','tail','metadata','paint_before','within_group'),
                  'connection',('id','source','target'))
            identity=_text(raw['id'],'connection id',128)
            if not identity.strip() or identity in ids:raise ValueError('empty or duplicate object/connection id')
            ids.add(identity)
            scope=raw.get('within_group')
            if 'within_group' in raw and (not isinstance(scope,str) or scope not in members):
                raise ValueError('within_group must identify a declared native group')
            siblings=root_ids if scope is None else members[scope]
            if 'paint_before' in raw and (not isinstance(raw['paint_before'],str) or raw['paint_before'] not in siblings):
                raise ValueError('paint_before must name an existing object or group in the same immediate drawing container')
            source_site=raw.get('source_site',3);target_site=raw.get('target_site',1)
            begin=endpoint(raw['source'],source_site,siblings,scope);end=endpoint(raw['target'],target_site,siblings,scope)
            if begin==end:raise ValueError('connection endpoints coincide at EMU precision')
            if (raw.get('kind','straight') not in ('straight','elbow') or
                    not all(isinstance(m,str) and m in ENDS for m in (raw.get('head','none'),raw.get('tail','triangle')))):
                raise ValueError('unsupported connector kind or end marker')
            width=parameters.numeric(raw.get('width_pt',1.2))
            if not 0<width<=100:raise ValueError('connector width_pt must be in (0,100]')
            metadata=raw.get('metadata',{})
            if not isinstance(metadata,dict) or len(json.dumps(metadata,ensure_ascii=False).encode())>15000:
                raise ValueError('connection metadata must be a small JSON object')
            result.append({'id':identity,'source':raw['source'],'target':raw['target'],
                           'source_site':source_site,'target_site':target_site,
                           'kind':raw.get('kind','straight'),'color':_rgb(raw.get('color','526976')),
                           'width_pt':width,'tail':raw.get('tail','triangle'),'metadata':metadata,
                           **({'head':raw['head']} if 'head' in raw else {}),
                           **({'paint_before':raw['paint_before']} if 'paint_before' in raw else {}),
                           **({'within_group':scope} if scope is not None else {})})
        theme=scene.get('theme')
        if theme is not None:
            from pptx_primitives import THEME_SLOTS
            if not isinstance(theme,dict) or not theme:
                raise ValueError('scene theme must be a nonempty slot map')
            if set(theme)-(THEME_SLOTS|{'tx1','bg1','tx2','bg2'}):
                raise ValueError('scene theme contains an unknown color slot')
            for slot,value in theme.items():
                if value is not None:
                    _rgb(value)
        return scene,parameters,page,nodes,hashlib.sha256(encoded.encode()).hexdigest(),layout,tuple(result)

    def compile(self,scene):
        scene,parameters,page,nodes,digest,layout,connections=self._prepare(scene)
        canvas=Canvas(*page);objects={};sidecar=[]
        if scene.get('theme'):
            theme_slots={slot:value for slot,value in scene['theme'].items() if value is not None}
            if theme_slots:
                canvas.apply_theme(theme_slots)
        def collect(node):
            for kind,record in getattr(node.geometry,'sidecar_records',()):
                sidecar.append((kind,node.identity,record))
            for child in node.children:collect(child)
        for node in nodes:collect(node)
        def cleanup(node):
            payload = getattr(node.geometry, 'payload', None)
            if hasattr(payload, 'cleanup'):
                payload.cleanup()
            for child in node.children: cleanup(child)
        def count_shapes():return len(canvas.slide._element.xpath('.//p:sp | .//p:grpSp | .//p:pic | .//p:cxnSp'))
        def emit(node):
            if node.kind=='group':
                children=[emit(child) for child in node.children]
                # Attach while both endpoints are still native siblings on the canvas;
                # then the existing contiguous grouping preserves their IDs and layering.
                children.extend(emit_edges(node.children,node.identity))
                shape=canvas.group(node.identity,children)
            else:
                prior=set(canvas.slide.shapes._spTree)
                prior_order=tuple(canvas.slide.shapes._spTree)
                prior_xml={element:etree.tostring(element) for element in prior}
                slide_ids=tuple(canvas.presentation.slides._sldIdLst)
                shape=self.registry.get(node.kind).emit(canvas,node.identity,node.geometry.payload,dict(node.style))
                tree=canvas.slide.shapes._spTree
                if (not hasattr(shape,'_element') or shape._element.getparent() is not tree or shape._element in prior or
                    any(element.getparent() is not tree for element in prior)):
                    raise ValueError('adapter must return a new top-level shape and preserve prior objects')
                if (set(tree)-prior!={shape._element} or tuple(tree)!=prior_order+(shape._element,) or
                        tuple(canvas.presentation.slides._sldIdLst)!=slide_ids or
                        any(etree.tostring(element)!=prior_xml[element] for element in prior)):
                    raise ValueError('adapter must preserve existing objects and emit one organized object')
                rendered_kinds = {'rendered_structure', 'rendered_periodic_structure',
                                  'rendered_coordination_polyhedra', 'rendered_adsorption',
                                  'rendered_scientific_3d'}
                allowed_tags = ('sp','grpSp','cxnSp','pic') if node.kind in rendered_kinds else ('sp','grpSp','cxnSp')
                forbidden_media = shape._element.xpath('.//a:blip | .//a:blipFill | .//p:graphicFrame | .//p:oleObj')
                if (shape._element.tag.rsplit('}',1)[-1] not in allowed_tags or
                    (node.kind not in rendered_kinds and forbidden_media) or
                    (node.kind not in rendered_kinds and shape._element.xpath('.//p:pic'))):
                    raise ValueError('scene adapters must emit native shapes, paths, text or groups')
                if node.native:native3d(shape,**node.native)
                if node.geometry.end_marker is not None or any(node.style[key] is not None for key in ('line_cap','line_join','miter_limit','line_dash')):
                    from advanced_drawingml import set_stroke
                    end,wide,long=node.geometry.end_marker or ('none','med','med')
                    set_stroke(shape,node.style['stroke'],width=node.style['line_width']*U/12700,
                        cap=node.style['line_cap'] or 'flat',join=node.style['line_join'] or 'miter',
                        dash=node.style['line_dash'] or 'solid',tail=end,tail_width=wide,tail_length=long)
                    if node.style['miter_limit'] is not None:
                        for item in shape._element.xpath('.//a:ln/a:miter'):
                            item.set('lim',str(round(node.style['miter_limit']*100000)))
            if count_shapes()>self.max_shapes:raise ValueError('actual emitted shape budget exceeded')
            # The scene identity wrapper normally owns the whole object metadata.
            # A periodic crystal adapter stores the complete scientific record
            # there (role=periodic_structure + record); that record must survive,
            # so this one kind merges the wrapper with the adapter payload.
            frame={'scene_id':node.identity,'scene_type':node.kind,
                   'source_sha256':digest,'metadata':node.metadata}
            if node.kind=='optical_vessel':
                from optical_layers import vessel_metadata
                frame['metadata']={**node.metadata,**vessel_metadata(node.geometry.payload)}
            if node.kind=='periodic_structure':
                from edit_native import _metadata, _identity
                try:
                    element=getattr(shape,'_element',None)
                    existing=_metadata(_identity(element)) if element is not None else {}
                except (KeyError, TypeError, ValueError):
                    existing={}
                if isinstance(existing,dict) and existing.get('role')=='periodic_structure':
                    frame={**existing,**frame}
            set_semantic_metadata(shape,frame)
            objects[node.identity]=shape
            return shape
        scoped={}
        for edge in connections:scoped.setdefault(edge.get('within_group'),[]).append(edge)
        def emit_edges(siblings,scope):
            edges=scoped.get(scope)
            if not edges:return []
            # Registered generators must actually emit the geometry/identity used in
            # preflight; never attach a supposedly bare text label to a supplied proxy.
            targets={c[k] for c in edges for k in ('source','target')}
            text_nodes={n.identity:n for n in siblings if n.kind=='text'}
            if scope is not None:
                for n in siblings:
                    if n.identity not in targets:continue
                    obj=objects[n.identity];e=obj._element
                    if (not e.xpath('self::p:sp') or e.xpath('p:spPr/a:prstGeom/@prst')!=['rect' if n.kind=='text' else n.kind] or
                            e.xpath('p:spPr/a:custGeom|p:spPr/a:scene3d|p:spPr/a:sp3d|p:spPr/a:xfrm[@flipH="1" or @flipH="true" or @flipV="1" or @flipV="true"]') or obj.rotation or
                            (obj.left,obj.top,obj.width,obj.height)!=tuple(round(v*U) for v in n.geometry.payload[:4])):
                        raise ValueError('Emitted group endpoint differs from the declared ordinary 2D geometry')
            for ident in targets & text_nodes.keys():
                obj=objects[ident];e=obj._element
                if (not e.xpath('self::p:sp[p:nvSpPr/p:cNvSpPr[@txBox="1" or @txBox="true"]]') or
                        not e.xpath('p:spPr/a:prstGeom[@prst="rect"]') or not e.xpath('p:spPr/a:noFill') or
                        not any(ch.isprintable() and not ch.isspace() for ch in obj.text) or
                        not e.xpath('p:txBody/a:bodyPr[@wrap="none"]/a:noAutofit') or
                        obj.rotation or (obj.left,obj.top,obj.width,obj.height)!=tuple(round(v*U) for v in text_nodes[ident].geometry.payload[:4])):
                    raise ValueError('Emitted text anchor is not the declared fixed native text box')
            for connection in edges:
                shape=connect_shapes(canvas,connection['id'],objects[connection['source']],objects[connection['target']],
                    source_site=connection['source_site'],target_site=connection['target_site'],kind=connection['kind'],
                    color=connection['color'],width=connection['width_pt'],head=connection.get('head','none'),tail=connection['tail'])
                if count_shapes()>self.max_shapes:raise ValueError('actual emitted shape budget exceeded')
                set_semantic_metadata(shape,{'scene_id':connection['id'],'scene_type':'connector',
                    'source_sha256':digest,'metadata':connection['metadata']})
                objects[connection['id']]=shape
                if 'paint_before' in connection:
                    # A z-order change only. Preserve the one native connector, its actual
                    # endpoint refs/site indices, full shaft & styling underneath the foreground.
                    objects[connection['paint_before']]._element.addprevious(shape._element)
            return [objects[e['id']] for e in edges]
        try:
            for node in nodes:emit(node)
            emit_edges(nodes,None)
        finally:
            for node in nodes: cleanup(node)
        return CompiledScene(canvas,MappingProxyType(objects),MappingProxyType(dict(parameters.values)),
                             digest,scene,layout,connections,tuple(sidecar))


def _unique_pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('duplicate JSON key: '+key)
        result[key]=value
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene',type=Path);parser.add_argument('--output',type=Path)
    parser.add_argument('--validate-only',action='store_true')
    parser.add_argument('--registry',choices=('extended','core'),default='extended',
                        help='extended scientific adapters (default), or dependency-light core')
    parser.add_argument('--list-kinds',action='store_true',help='show actual available native/optional scene kinds')
    args=parser.parse_args(argv)
    if args.registry=='extended':
        from scene_registry import extended_registry, default_sans_faces, scene_font_faces, font_registry_receipt
        faces=default_sans_faces() or {}
        registry=extended_registry(fonts=faces or None)
    else:
        registry=default_registry();faces={}
    if args.list_kinds:
        if args.scene or args.output or args.validate_only:parser.error('--list-kinds is discovery only')
        print(json.dumps({'registry':args.registry,'kinds':sorted(registry.kinds),
                          'availability_note':'Registered kinds only; optional scientific/rendering dependencies are checked at preparation time.',
                          'font_faces':font_registry_receipt(faces) if args.registry=='extended' else {}},ensure_ascii=False))
        return
    if args.scene is None:parser.error('--scene is required unless --list-kinds')
    if args.scene.stat().st_size>2000000:raise ValueError('scene exceeds file size budget')
    scene=json.loads(args.scene.read_text(),object_pairs_hook=_unique_pairs)
    meta=scene.get('metadata') or {}
    if any(meta.get(k) is not None for k in ('registry_sans_family','registry_han_family')):
        if args.registry!='extended':raise ValueError('registry_sans_family/registry_han_family require extended registry')
        registry=extended_registry(fonts=scene_font_faces(scene) or {})
    compiler=SceneCompiler(registry=registry)
    if args.validate_only:
        prepared=compiler.prepare(scene);print('Scene valid; source SHA-256 '+prepared[-1]);return
    if args.output is None:parser.error('--output is required unless --validate-only')
    if args.output.suffix.lower()!='.pptx':raise ValueError('output must use .pptx extension')
    # The extended registry's large structured records may need a second
    # sidecar. Stage and publish it before the deck, never overwrite a user file.
    from tempfile import TemporaryDirectory
    import os
    target=args.output.expanduser().absolute()
    record=target.with_suffix('.scene.json')
    if any(p.exists() or p.is_symlink() for p in (target,record)):raise FileExistsError('PPTX or scene record exists')
    compiled=compiler.compile(scene)
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage=Path(tmp)
        payloads=[(stage/'record.json',record,compiled.record())]
        if compiled.sidecar_records:
            sidecar=target.with_suffix('.sidecar.json')
            if sidecar.exists() or sidecar.is_symlink():raise FileExistsError(sidecar)
            payloads.append((stage/'sidecar.json',sidecar,{'schema':'spi-scene-sidecar-1',
                'source_sha256':compiled.source_sha256,'records':compiled.sidecar_payload()}))
        for candidate,_,payload in payloads:
            candidate.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        deck=stage/'scene.pptx';compiled.canvas.save(deck)
        created=[]
        try:
            for source,destination in [(a,b) for a,b,_ in payloads]+[(deck,target)]:
                os.link(source,destination);created.append((source,destination))
        except BaseException:
            for source,destination in reversed(created):
                if destination.exists() and source.samefile(destination):destination.unlink()
            raise
    print(f'{len(compiled.objects)} scene objects -> {args.output}')


if __name__=='__main__':
    # Adapters import the canonical module to share GeneratorRegistry and
    # PreparedGeometry class identity with the compiler. The entry script
    # otherwise has a second, incompatible __main__ set of classes.
    from scene_compiler import main as _module_main
    _module_main()
