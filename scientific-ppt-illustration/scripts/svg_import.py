# SPDX-License-Identifier: MIT
"""Strict SVG document subset converted into the existing executable Scene IR.

No files, URLs, CSS stylesheets, references or raster objects are loaded. SVG
unitless/px dimensions are interpreted as Canvas logical pixels (90 per inch).
Unsupported document semantics are rejected rather than silently discarded.
"""
from __future__ import annotations

import hashlib
from math import isfinite
import re

from lxml import etree

from svg_paths import parse_svg_path,_Scanner
from svg_transforms import multiply,parse_transform,viewport_transform,similarity_scale


SVG_NS='http://www.w3.org/2000/svg'
MAX_BYTES=1000000
_PAINT_PROPERTIES=frozenset(('fill','stroke','fill-opacity','stroke-opacity','stroke-width',
    'stroke-linecap','stroke-linejoin','stroke-miterlimit','fill-rule','color','opacity'))
_COMMON=frozenset(('id','transform','style'))|_PAINT_PROPERTIES
_GEOMETRY={
    'path':frozenset(('d',)),
    'rect':frozenset(('x','y','width','height','rx','ry')),
    'circle':frozenset(('cx','cy','r')),
    'ellipse':frozenset(('cx','cy','rx','ry')),
    'line':frozenset(('x1','y1','x2','y2')),
    'polyline':frozenset(('points',)),
    'polygon':frozenset(('points',)),
}
_COLORS={'black':'000000','silver':'C0C0C0','gray':'808080','white':'FFFFFF',
    'maroon':'800000','red':'FF0000','purple':'800080','fuchsia':'FF00FF',
    'green':'008000','lime':'00FF00','olive':'808000','yellow':'FFFF00',
    'navy':'000080','blue':'0000FF','teal':'008080','aqua':'00FFFF','orange':'FFA500'}
_DEFAULT_STYLE={'fill':'black','stroke':'none','fill-opacity':'1','stroke-opacity':'1',
    'stroke-width':'1','stroke-linecap':'butt','stroke-linejoin':'miter',
    'stroke-miterlimit':'4','fill-rule':'nonzero','color':'black'}


def _tag(node):
    name=etree.QName(node)
    if name.namespace not in (None,SVG_NS):raise ValueError('SVG foreign namespace is unsupported')
    return name.localname


def _number(text,label,*,unit=False):
    if not isinstance(text,str):raise ValueError('SVG '+label+' must be numeric text')
    value=text.strip()
    if unit and value.endswith('px'):value=value[:-2].rstrip()
    scanner=_Scanner(value)
    result=scanner.number(allow_comma=False);scanner.whitespace()
    if scanner.index!=len(value):raise ValueError('SVG '+label+' supports unitless or px numeric values only')
    return result


def _numbers(text,label):
    if not isinstance(text,str):raise ValueError('SVG '+label+' requires a numeric list')
    scanner=_Scanner(text);result=[]
    while True:
        separated=scanner.whitespace()
        if scanner.index==len(text):break
        if len(result)>=20000:raise ValueError('SVG '+label+' numeric list budget exceeded')
        if result and not separated and text[scanner.index]!=',':
            raise ValueError('SVG '+label+' numbers require comma/whitespace separation')
        result.append(scanner.number(allow_comma=bool(result)))
    return result


def _dimension(value,label):
    if isinstance(value,str):result=_number(value,label,unit=True)
    else:
        if isinstance(value,bool) or not isinstance(value,(int,float)):
            raise ValueError('SVG '+label+' must be finite numeric')
        try:result=float(value)
        except (OverflowError,ValueError) as error:raise ValueError('SVG '+label+' must be finite numeric') from error
    if not isfinite(result) or not 90<=result<=5040:raise ValueError('SVG page dimensions must be 90..5040 logical px')
    return result


def _alpha(text,label):
    raw=text.strip()
    value=_number(raw[:-1],label)/100 if raw.endswith('%') else _number(raw,label)
    if not 0<=value<=1:raise ValueError('SVG '+label+' must be in [0,1]')
    return value


def _color(text):
    value=text.strip().lower()
    if value in _COLORS:return _COLORS[value]
    if re.fullmatch(r'#[0-9a-f]{3}',value):return ''.join(character*2 for character in value[1:]).upper()
    if re.fullmatch(r'#[0-9a-f]{6}',value):return value[1:].upper()
    raise ValueError('SVG color requires #RGB/#RRGGBB or a supported basic color name')


def _properties(node,inherited):
    """Resolve inherited presentation attributes, with local inline style winning."""
    supplied={key:value for key,value in node.attrib.items() if key in _PAINT_PROPERTIES}
    inline=node.get('style','')
    if len(inline)>16000:raise ValueError('SVG inline style exceeds budget')
    for declaration in inline.split(';'):
        if not declaration.strip():continue
        if declaration.count(':')!=1:raise ValueError('SVG invalid inline style declaration')
        key,value=(part.strip() for part in declaration.split(':',1))
        if key not in _PAINT_PROPERTIES or not value:raise ValueError('SVG unsupported inline style property: '+key)
        supplied[key]=value
    if 'opacity' in supplied:
        opacity=supplied.pop('opacity').strip()
        if opacity!='inherit' and _alpha(opacity,'opacity')!=1:
            raise ValueError('SVG object/group opacity compositing is unsupported; use paint opacity')
    result=dict(inherited)
    for key,value in supplied.items():
        if value.strip()!='inherit':result[key]=value.strip()
    # Validate even properties that do not currently paint, so unsupported
    # inherited values cannot be hidden on an empty or invisible branch.
    if result['color'].lower()=='currentcolor':result['color']=inherited['color']
    _color(result['color'])
    for key in ('fill','stroke'):
        if result[key].lower() not in ('none','currentcolor'):_color(result[key])
    for key in ('fill-opacity','stroke-opacity'):_alpha(result[key],key)
    if _number(result['stroke-width'],'stroke-width',unit=True)<0:raise ValueError('SVG stroke-width must be nonnegative')
    if result['stroke-linecap'] not in ('butt','round','square'):raise ValueError('SVG unsupported stroke-linecap')
    if result['stroke-linejoin'] not in ('miter','round','bevel'):raise ValueError('SVG unsupported stroke-linejoin')
    if _number(result['stroke-miterlimit'],'stroke-miterlimit')<1:raise ValueError('SVG stroke-miterlimit must be at least one')
    if result['fill-rule']!='nonzero':raise ValueError('SVG only nonzero fill-rule is supported')
    return result


def _scene_style(properties,matrix):
    def paint(key):
        value=properties[key].lower()
        if value=='none':return None
        rgb=_color(properties['color'] if value=='currentcolor' else properties[key])
        opacity=_alpha(properties[key+'-opacity'],key+'-opacity')
        return rgb if opacity==1 else [rgb,opacity*100]
    fill,stroke=paint('fill'),paint('stroke')
    width=_number(properties['stroke-width'],'stroke-width',unit=True)
    visible_stroke=stroke is not None and width>0 and _alpha(properties['stroke-opacity'],'stroke-opacity')>0
    if visible_stroke:width*=similarity_scale(matrix)
    else:stroke=None;width=0
    return {'fill':fill,'stroke':stroke,'line_width':width,
        'line_cap':{'butt':'flat','round':'round','square':'square'}[properties['stroke-linecap']],
        'line_join':properties['stroke-linejoin'],
        'miter_limit':_number(properties['stroke-miterlimit'],'stroke-miterlimit')}


def _geometry(node,tag):
    def value(key,default='0'):return _number(node.get(key,default),tag+' '+key,unit=True)
    def point(x,y):return str(x)+' '+str(y)
    if tag=='path':
        if 'd' not in node.attrib:raise ValueError('SVG path requires d')
        return node.get('d')
    if tag=='rect':
        x,y,w,h=value('x'),value('y'),value('width'),value('height')
        if min(w,h)<=0:raise ValueError('SVG rect dimensions must be positive')
        rx=value('rx',node.get('ry','0'));ry=value('ry',node.get('rx','0'))
        if min(rx,ry)<0:raise ValueError('SVG rect radii must be nonnegative')
        rx,ry=min(rx,w/2),min(ry,h/2)
        if rx==0 or ry==0:return f'M{x} {y}h{w}v{h}h{-w}Z'
        return (f'M{x+rx} {y}H{x+w-rx}A{rx} {ry} 0 0 1 {x+w} {y+ry}'
                f'V{y+h-ry}A{rx} {ry} 0 0 1 {x+w-rx} {y+h}'
                f'H{x+rx}A{rx} {ry} 0 0 1 {x} {y+h-ry}'
                f'V{y+ry}A{rx} {ry} 0 0 1 {x+rx} {y}Z')
    if tag in ('circle','ellipse'):
        cx,cy=value('cx'),value('cy')
        rx,ry=(value('r'),value('r')) if tag=='circle' else (value('rx'),value('ry'))
        if min(rx,ry)<=0:raise ValueError('SVG ellipse/circle radii must be positive')
        return f'M{cx+rx} {cy}A{rx} {ry} 0 0 1 {cx-rx} {cy}A{rx} {ry} 0 0 1 {cx+rx} {cy}Z'
    if tag=='line':return 'M'+point(value('x1'),value('y1'))+'L'+point(value('x2'),value('y2'))
    values=_numbers(node.get('points',''),tag+' points')
    if len(values)%2 or len(values)<(6 if tag=='polygon' else 4):raise ValueError('SVG '+tag+' requires enough 2D points')
    points=[point(*values[index:index+2]) for index in range(0,len(values),2)]
    return 'M'+points[0]+'L'+' '.join(points[1:])+('Z' if tag=='polygon' else '')


def import_svg(source,*,width=None,height=None,max_elements=2000,max_depth=16,max_path_commands=20000):
    """Return a validated Scene IR from SVG XML content, without I/O.

    Missing viewport dimensions use the corresponding viewBox size, or 300x150
    without viewBox. Explicit width/height override source dimensions. Unitless
    and px are Canvas logical pixels; physical/relative lengths are unsupported.
    Depth includes the root SVG group. Text input accepts no encoding declaration
    or UTF-8 only; bytes retain their XML-declared encoding. Empty shapes/groups,
    clipping, references and nonunit object opacity fail.
    """
    for value,limit,label in ((max_elements,2000,'elements'),(max_depth,16,'depth'),(max_path_commands,20000,'path commands')):
        if isinstance(value,bool) or not isinstance(value,int) or not 1<=value<=limit:
            raise ValueError('SVG max_'+label+' is outside supported budget')
    if not isinstance(source,(str,bytes)):raise ValueError('SVG source must be XML text or bytes')
    if isinstance(source,str):
        declaration=re.match(r'^\ufeff?<\?xml\s+[^?]*?\bencoding\s*=\s*([\'"])(.*?)\1',source,re.IGNORECASE)
        if declaration is not None and declaration.group(2).lower() not in ('utf-8','utf8'):
            raise ValueError('SVG Unicode text requires UTF-8 or no XML encoding declaration; pass encoded bytes otherwise')
    try:encoded=source.encode('utf-8') if isinstance(source,str) else source
    except UnicodeError as error:raise ValueError('SVG source must contain valid Unicode') from error
    if len(encoded)>MAX_BYTES:raise ValueError('SVG document exceeds 1 MB input budget')
    parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,recover=False,
                           remove_comments=False,remove_pis=False,huge_tree=False)
    try:root=etree.fromstring(encoded,parser)
    except (etree.XMLSyntaxError,ValueError) as error:raise ValueError('SVG XML parsing failed') from error
    if root.getroottree().docinfo.doctype:raise ValueError('SVG DOCTYPE/entities are unsupported')
    if any(not isinstance(node.tag,str) for node in root.getroottree().xpath('/processing-instruction()')):
        raise ValueError('SVG processing instructions are unsupported')
    if _tag(root)!='svg':raise ValueError('SVG root must be svg')
    allowed_root=_COMMON|{'width','height','viewBox','preserveAspectRatio','version','x','y'}
    elements=0;seen=set();commands=0;metadata_text=[]
    def check(node,tag,allowed):
        nonlocal elements
        elements+=1
        if elements>max_elements:raise ValueError('SVG element budget exceeded')
        for key in node.attrib:
            if key not in allowed:raise ValueError('SVG unsupported attribute '+key+' on '+tag)
        identity=node.get('id')
        if identity is not None:
            if not identity.strip() or len(identity)>128:raise ValueError('SVG id must be bounded nonempty text')
            if identity in seen:raise ValueError('SVG duplicate id: '+identity)
            seen.add(identity)
        if node.tail and node.tail.strip():raise ValueError('SVG nonwhitespace text is unsupported')
    check(root,'svg',allowed_root)
    if any(_number(root.get(key,'0'),'root '+key,unit=True)!=0 for key in ('x','y')):
        raise ValueError('SVG nonzero root x/y are unsupported')
    if root.get('version','1.1') not in ('1.0','1.1','2.0'):raise ValueError('SVG unsupported version')
    viewbox=_numbers(root.get('viewBox'),'viewBox') if 'viewBox' in root.attrib else None
    if viewbox is not None and len(viewbox)!=4:raise ValueError('SVG viewBox requires four numbers')
    fallback=(viewbox[2],viewbox[3]) if viewbox else (300,150)
    page=(_dimension(width if width is not None else root.get('width',fallback[0]),'width'),
          _dimension(height if height is not None else root.get('height',fallback[1]),'height'))
    if viewbox is None:viewbox=(0,0,*page)
    matrix=multiply(parse_transform(root.get('transform','')),
                    viewport_transform(viewbox,*page,root.get('preserveAspectRatio','xMidYMid meet')))
    root_properties=_properties(root,_DEFAULT_STYLE)

    def walk(node,parent_matrix,inherited,depth):
        nonlocal commands
        if not isinstance(node.tag,str):
            if isinstance(node,etree._Comment):
                if node.tail and node.tail.strip():raise ValueError('SVG nonwhitespace text is unsupported')
                return None
            raise ValueError('SVG entities/processing instructions are unsupported')
        if depth>max_depth:raise ValueError('SVG nesting depth budget exceeded')
        tag=_tag(node)
        allowed=_COMMON if tag=='g' else {'id'} if tag in ('title','desc') else _COMMON|_GEOMETRY[tag] if tag in _GEOMETRY else None
        if allowed is None:raise ValueError('SVG unsupported element: '+tag)
        check(node,tag,allowed)
        if tag in ('title','desc'):
            if len(node):raise ValueError('SVG title/desc must contain text only')
            metadata_text.append({'tag':tag,'text':node.text or ''});return None
        if node.text and node.text.strip():raise ValueError('SVG nonwhitespace text is unsupported')
        properties=_properties(node,inherited)
        current=multiply(parent_matrix,parse_transform(node.get('transform','')))
        result={'id':f'svg_{elements}','metadata':{'source_tag':tag,'source_id':node.get('id')}}
        if tag=='g':
            children=[value for child in node if (value:=walk(child,current,properties,depth+1)) is not None]
            if not children:raise ValueError('SVG empty groups are unsupported')
            result.update(type='group',children=children)
        else:
            if len(node):raise ValueError('SVG geometry elements cannot contain children')
            data=_geometry(node,tag)
            parsed=parse_svg_path(data,max_commands=max_path_commands)
            commands+=len(parsed)
            if commands>max_path_commands:raise ValueError('SVG total path command budget exceeded')
            result.update(type='svg_path',geometry={'d':data,'matrix':list(current)},style=_scene_style(properties,current))
        return result

    if root.text and root.text.strip():raise ValueError('SVG nonwhitespace text is unsupported')
    children=[value for child in root if (value:=walk(child,matrix,root_properties,2)) is not None]
    if not children:raise ValueError('SVG document requires drawable geometry')
    scene={'schema_version':1,'page':{'width':page[0],'height':page[1]},
        'metadata':{'source_format':'SVG strict vector subset','source_sha256':hashlib.sha256(encoded).hexdigest(),
                    'unit_policy':'unitless/px are Canvas logical pixels at 90/in',
                    'viewport_policy':'outermost viewport maps to the slide; off-page geometry retained, export clips at slide edge; no inner clipping',
                    'source_root_id':root.get('id'),'source_text':metadata_text},
        'objects':[{'id':'svg_root','type':'group','children':children,
                    'metadata':{'source_tag':'svg','source_id':root.get('id')}}]}
    from scene_compiler import SceneCompiler
    SceneCompiler(max_nodes=max_elements,max_depth=max_depth,max_path_commands=max_path_commands).prepare(scene)
    return scene
