# SPDX-License-Identifier: MIT
"""Strict SVG document subset converted into the existing executable Scene IR.

No files, URLs, CSS stylesheets, external references or raster objects are
loaded. Supported local use references expand into fresh Scene IR nodes. SVG
unitless/px dimensions are interpreted as Canvas logical pixels (90 per inch).
An explicit viewBox plus two absolute physical root lengths retain print size.
Unsupported document semantics are rejected rather than silently discarded.
"""
from __future__ import annotations

import hashlib
from math import atan2, degrees, hypot, isclose, isfinite
import re

from lxml import etree

from svg_paths import parse_svg_path,_Scanner
from svg_dash_pattern import lengths as dash_lengths, native as native_dash
from svg_transforms import multiply,parse_transform,viewport_transform,similarity_scale
from svg_paint import (GradientRegistry,GRADIENT_TAGS,COMMON as _GRADIENT_COMMON,
    STOP_ATTRS,parse_color,paint_reference,solid_paint,compile_gradient,validate_gradient_mode)
from svg_clip import (ClipOptions,ClipRegistry,ClipDefinition,ClipShape,LocalClip,
    ClipEngine,clip_reference,bounds)


SVG_NS='http://www.w3.org/2000/svg'
XLINK_HREF='{http://www.w3.org/1999/xlink}href'
_SOD='{http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd}'
_INK='{http://www.inkscape.org/namespaces/inkscape}'
# Inkscape writes these to an otherwise unchanged SVG on a plain Save. Do
# not retain local document paths in the slide; external resources stay unsupported.
_EDITOR_ROOT={_SOD+'version',_SOD+'docbase',_SOD+'docname',_INK+'version'}
_VIEW_UI={'id','pagecolor','bordercolor','borderopacity','showguides','showgrid'} | {
    _INK+k for k in ('pageopacity','pageshadow','showpageshadow','pagecheckerboard','deskcolor',
                     'cx','cy','zoom','document-units','current-layer','window-width','window-height',
                     'window-x','window-y','window-maximized','guide-bbox')}
MAX_BYTES=1000000
_PAINT_PROPERTIES=frozenset(('fill','stroke','fill-opacity','stroke-opacity','stroke-width',
    'stroke-linecap','stroke-linejoin','stroke-miterlimit','stroke-dasharray','fill-rule','color','opacity',
    'clip-path','clip-rule','font-size','font-family','font-weight','font-style','text-anchor'))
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
    'stroke-miterlimit':'4','stroke-dasharray':'none','fill-rule':'nonzero','color':'black','clip-rule':'nonzero','clip-path':'none',
    'font-size':'14','font-family':'Arial','font-weight':'normal','font-style':'normal','text-anchor':'start'}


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


def _viewport_page(root, viewbox, width, height):
    """Convert declared physical page units, never interior geometry or CSS px."""
    # Integral EMUs per unit avoid a spurious limit violation at e.g. 1422.4 mm.
    emus_per_unit = {'mm':36000, 'cm':360000, 'in':914400, 'pt':12700, 'pc':152400}
    fallback = viewbox[2:] if viewbox is not None else (300, 150)
    labels = ('width', 'height')
    raw = [root.get(k, default) for k, default in zip(labels, fallback)]
    overrides = (width, height)
    def physical(value):
        if not isinstance(value, str):
            return None
        return re.fullmatch(r'([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)(mm|cm|in|pt|pc)', value.strip())
    matches = [physical(v) for v in raw]
    has_physical = any(m is not None and v is None for m, v in zip(matches, overrides))
    if has_physical:
        if viewbox is None or not all(matches):
            raise ValueError('SVG physical page requires a viewBox and both physical root dimensions')
        raw = [_number(m[1], k) * emus_per_unit[m[2]] / 10160 for m, k in zip(matches, labels)]
    intrinsic=None
    if (viewbox is not None and all(root.get(k) is None for k in labels) and overrides==(None,None)
            and 0<min(fallback)<90):
        # A viewBox specifies document coordinates and intrinsic aspect ratio,
        # not a physical or pixel destination. Only this unsized case can pick
        # a minimal legal slide. Never resize a declared print page or override.
        short=min(fallback)
        raw=[90. if v==short else 90.*(v/short) for v in fallback]
        intrinsic={'viewBox':list(viewbox),'page':raw,'units':'Canvas logical pixels',
                   'basis':'Uniform fit to minimum native page; SVG declares no physical width or height.'}
    page = tuple(_dimension(o if o is not None else v, k) for k, v, o in zip(labels, raw, overrides))
    return page, has_physical, intrinsic


def _alpha(text,label):
    raw=text.strip()
    value=_number(raw[:-1],label)/100 if raw.endswith('%') else _number(raw,label)
    if not 0<=value<=1:raise ValueError('SVG '+label+' must be in [0,1]')
    return value


def _color(text):
    return parse_color(text)[0]


def _properties(node,inherited,*,text=False):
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
    opacity=supplied.pop('opacity','1').strip()
    result=dict(inherited)
    # Distinguish source declaration (including an inherited/inline value) from
    # the compatibility default used by the original geometry-only importer.
    if supplied.get('fill-rule','inherit').strip()!='inherit':
        result['_source_fill_rule']=True
    result['opacity']=(inherited.get('opacity',1) if opacity=='inherit'
                       else _alpha(opacity,'opacity'))
    if not text and result['opacity']!=1:
        tag=_tag(node)
        if (result['opacity']<=0 or tag not in ('g','path','rect','circle','ellipse','polygon','polyline')
                or any(_tag(p)=='clipPath' for p in node.iterancestors())):
            raise ValueError('SVG object/group opacity requires a visible authored fill outside clipping definitions')
        if tag=='g' and any(isinstance(c.tag,str) and _tag(c) not in ('title','desc','path','rect','circle','ellipse','polygon','polyline') for c in node):
            raise ValueError('SVG nonunit group opacity needs direct filled source shapes, not nested groups/text/use')
    # clip-path is not inherited. Explicit inherit is outside this subset.
    result['clip-path']='none'
    if supplied.get('clip-path','').strip()=='inherit':raise ValueError('SVG clip-path inherit is unsupported')
    for key,value in supplied.items():
        if value.strip()!='inherit':result[key]=value.strip()
    # Validate even properties that do not currently paint, so unsupported
    # inherited values cannot be hidden on an empty or invisible branch.
    if result['color'].lower()=='currentcolor':result['color']=inherited['color']
    parse_color(result['color'])
    for key in ('fill','stroke'):
        if result[key].lower() not in ('none','currentcolor') and paint_reference(result[key]) is None:
            parse_color(result[key],result['color'])
    for key in ('fill-opacity','stroke-opacity'):_alpha(result[key],key)
    if _number(result['stroke-width'],'stroke-width',unit=True)<0:raise ValueError('SVG stroke-width must be nonnegative')
    if dash_lengths(result['stroke-dasharray']) is not None:
        if text or _tag(node)=='clipPath' or any(_tag(a)=='clipPath' for a in node.iterancestors()):
            raise ValueError('SVG stroke-dasharray is not supported on text or clipping contours')
    if result['stroke-linecap'] not in ('butt','round','square'):raise ValueError('SVG unsupported stroke-linecap')
    if result['stroke-linejoin'] not in ('miter','round','bevel'):raise ValueError('SVG unsupported stroke-linejoin')
    if _number(result['stroke-miterlimit'],'stroke-miterlimit')<1:raise ValueError('SVG stroke-miterlimit must be at least one')
    for key in ('fill-rule','clip-rule'):
        if result[key] not in ('nonzero','evenodd'):raise ValueError('SVG unsupported '+key)
    if _number(result['font-size'],'font-size',unit=True)<=0:raise ValueError('SVG font-size must be positive')
    if result['font-weight'] not in ('normal','bold'):raise ValueError('SVG unsupported font-weight')
    if result['font-style'] not in ('normal','italic'):raise ValueError('SVG unsupported font-style')
    if result['text-anchor'] not in ('start','middle','end'):raise ValueError('SVG unsupported text-anchor')
    if not result['font-family'].strip() or any(ord(c)<32 for c in result['font-family']):
        raise ValueError('SVG font-family must be printable text')
    clip_reference(result['clip-path'])
    return result


def _text_runs(node, properties, *, bindings=None):
    from svg_text_baseline import font_binding
    fragments = [(node.text or '', properties)]
    for child in node:
        if isinstance(child.tag, str):
            fragments.append((child.text or '', _properties(child, properties, text=True)))
        fragments.append((child.tail or '', properties))
    if len(node) and properties['opacity'] != 1:
        raise ValueError('SVG opacity compositing on text with children is unsupported; use fill-opacity')
    runs = []
    pending_space = False
    for value, style in fragments:
        parts = re.findall(r'[^ \t\r\n]+|[ \t\r\n]+', value)
        words = []
        for part in parts:
            if part[0] in ' \t\r\n':
                pending_space = bool(runs or words)
            else:
                if pending_space:
                    words.append(' ')
                words.append(part)
                pending_space = False
        if not words:
            continue
        if (style['stroke'].lower() != 'none' and
                _number(style['stroke-width'],'stroke-width',unit=True) > 0 and
                _alpha(style['stroke-opacity'],'stroke-opacity') > 0):
            raise ValueError('SVG stroked text is unsupported')
        if paint_reference(style['fill']) is not None:
            raise ValueError('SVG text gradients are unsupported')
        paint = solid_paint(style['fill'], style['color'],
                           _alpha(style['fill-opacity'], 'fill-opacity') * style['opacity'])
        if paint is None:
            paint = ['000000', 0]
        color, alpha = (paint, 100) if isinstance(paint, str) else paint
        family,binding=font_binding(style['font-family'])
        if bindings is not None and binding not in bindings:bindings.append(binding)
        runs.append(dict(text=''.join(words), font_name=family, color=color, alpha=alpha,
                         size=_number(style['font-size'],'font-size',unit=True),
                         bold=style['font-weight']=='bold', italic=style['font-style']=='italic'))
    if not runs:
        raise ValueError('SVG empty text is unsupported')
    return runs


def _text_geometry(node, properties, matrix):
    bindings=[]
    runs = _text_runs(node, properties,bindings=bindings)
    text = ''.join(run['text'] for run in runs)
    font_size = max(run['size'] for run in runs)
    x = _number(node.get('x','0'),'text x',unit=True)
    y = _number(node.get('y','0'),'text y',unit=True)
    width = _number(node.get('width',str(sum(len(r['text'])*r['size'] for r in runs))),
                    'text width',unit=True)
    height = _number(node.get('height',str(font_size*1.25)),'text height',unit=True)
    a,b,c,d,e,f = matrix
    sx,sy = hypot(a,b),hypot(c,d)
    if a*d-b*c <= 0 or not isclose(a*c+b*d,0,abs_tol=sx*sy*1e-9):
        raise ValueError('SVG text requires translation, rotation or positive orthogonal scale')
    if not isclose(sx,sy,abs_tol=1e-12,rel_tol=1e-9):
        raise ValueError('SVG alphabetic text cannot preserve nonuniform glyph scale in an editable unscaled native font')
    anchor = {'start':0, 'middle':.5, 'end':1}[properties['text-anchor']]
    # Place the native box via its center. PowerPoint rotates around that point.
    # In a fixed, zero-inset, single-line native text box TOP-anchor places
    # the normal alphabetic baseline one largest run-em from the line top
    # (measured in reopened LibreOffice Impress → PDF; not cross-host proof).
    # Rotate the entire *local* frame about the true imported baseline,
    # using an explicit em, never a fixed source or screen pixel distance.
    center_x,center_y = x + (.5-anchor)*width, y-font_size+height/2
    left = a*center_x+c*center_y+e-width*sx/2
    top = b*center_x+d*center_y+f-height*sy/2
    for run in runs:
        run['size'] *= sy * 72/90
    return dict(type='text',
                geometry=dict(x=left,y=top,width=width*sx,height=height*sy,text=text,runs=runs,literal_text=True,alphabetic_top=True),
                style=dict(font_size=font_size*sy*72/90,text_color=runs[0]['color'],
                           text_rotation=degrees(atan2(b,a)),
                           text_alignment={'start':'left','middle':'center','end':'right'}[properties['text-anchor']]),
                _svg_baseline={'anchor':properties['text-anchor'],'font_bindings':bindings,'basis':'single-line top anchor / largest normal run em'})


def _scene_style(properties,matrix,*,gradient_registry=None,commands=None,viewport=None,gradient_mode='strict',
                 stroke_outline=False,affine_strokes="strict"):
    evidence={}
    def paint(key):
        value=properties[key].lower()
        if value=='none':return None
        opacity=_alpha(properties[key+'-opacity'],key+'-opacity')
        identity=paint_reference(properties[key])
        if identity is not None:
            if key!='fill':raise ValueError('SVG gradient strokes are unsupported')
            if gradient_registry is None:raise ValueError('SVG paint reference has no gradient registry')
            gradient,evidence_record=compile_gradient(gradient_registry,identity,commands,matrix,viewport,opacity,
                                                     gradient_mode=gradient_mode)
            evidence.update(evidence_record)
            return gradient
        return solid_paint(properties['color'] if value=='currentcolor' else properties[key],
                           properties['color'],opacity)
    fill=paint('fill');stroke=paint('stroke')
    if isinstance(stroke,dict):raise ValueError('SVG gradient strokes are unsupported')
    width=_number(properties['stroke-width'],'stroke-width',unit=True)
    embedded_alpha=(stroke[1]/100 if isinstance(stroke,list) else 1) if stroke is not None else 0
    visible_stroke=(stroke is not None and width>0 and embedded_alpha>0
                    and _alpha(properties['stroke-opacity'],'stroke-opacity')>0)
    needs_outline=False
    if visible_stroke:
        if not stroke_outline:
            scale=similarity_scale(matrix,allow_affine=True)
            if scale is None:
                if affine_strokes!='outline':
                    raise ValueError('SVG stroked transform is not a similarity; a single native pen width cannot match. '
                                     'To accept editable filled outlines instead, request: 按参考图重建可编辑PPT，非等比描边展开为独立可编辑轮廓')
                needs_outline=True
            else:width*=scale
    else:stroke=None;width=0
    return {'fill':fill,'stroke':stroke,'line_width':width,
        'line_cap':{'butt':'flat','round':'round','square':'square'}[properties['stroke-linecap']],
        'line_join':properties['stroke-linejoin'],
        'miter_limit':_number(properties['stroke-miterlimit'],'stroke-miterlimit')},evidence,needs_outline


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


def import_svg(source,*,width=None,height=None,max_elements=2000,max_depth=16,max_path_commands=20000,
               gradient_mode='strict',clip_options=None,affine_strokes='strict',static_classes=False):
    """Return a validated Scene IR from SVG XML content, without I/O.

    Missing viewport dimensions use the corresponding viewBox size, or 300x150
    without viewBox. Explicit width/height override source dimensions. Unitless
    and px are Canvas logical pixels. A viewBox plus two physical root lengths
    (mm/cm/in/pt/pc) maps the slide to the declared print size. Relative and
    interior physical lengths are unsupported.
    Depth includes the root SVG group. Text input accepts no encoding declaration
    or UTF-8 only; bytes retain their XML-declared encoding. Empty shapes/groups,
    external references and unqualified compositing fail. Bounded solid-fill group opacity preserves the substrate. Local use
    references expand g/path/basic-shape targets and explicit local symbol viewports into fresh nodes.
    Gradients reject by default; native-approximation explicitly opts into
    native output whose rendered interpolation is not calibrated to SVG.
    Local clipPath references use optional bounded sampled-region geometry;
    clipped solid strokes become local outline areas before affine mapping;
    fill and stroke remain independently painted in default SVG order.
    """
    validate_gradient_mode(gradient_mode)
    if affine_strokes not in ('strict','outline'):raise ValueError('affine_strokes requires strict or outline')
    if clip_options is None:clip_options=ClipOptions()
    if not isinstance(clip_options,ClipOptions):raise ValueError('clip_options must be ClipOptions')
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
    elements=0;seen=set();ids={};commands=0;metadata_text=[];gradients=GradientRegistry()
    def check(node,tag,allowed,*,text_tail=False):
        nonlocal elements
        elements+=1
        if elements>max_elements:raise ValueError('SVG element budget exceeded')
        for key in node.attrib:
            if key not in allowed:raise ValueError('SVG unsupported attribute '+key+' on '+tag)
        identity=node.get('id')
        if identity is not None:
            if not identity.strip() or len(identity)>128:raise ValueError('SVG id must be bounded nonempty text')
            if identity in seen:raise ValueError('SVG duplicate id: '+identity)
            seen.add(identity);ids[identity]=node
        if not text_tail and node.tail and node.tail.strip():raise ValueError('SVG nonwhitespace text is unsupported')
    check(root,'svg',allowed_root|_EDITOR_ROOT)
    # The private DOM only: source bytes/hash, display geometry and group IDs
    # are unchanged. A namedview may also hold pages or an opaque export
    # background; those are not harmless editor camera state.
    views=root.findall(_SOD+'namedview')
    if len(views)>1:raise ValueError('SVG supports at most one editor namedview')
    for view in views:
        if max_depth<2:raise ValueError('SVG nesting depth budget exceeded')
        check(view,'editor namedview',_VIEW_UI)
        if len(view) or (view.text or '').strip():
            raise ValueError('SVG editor namedview must be empty; pages and other content are unsupported')
        alpha=view.get(_INK+'pageopacity')
        if ((alpha is not None and not re.fullmatch(r'(?:0+(?:\.0*)?|\.0+)',alpha.strip())) or
            ('pagecolor' in view.attrib and (alpha is None or
             not re.fullmatch(r'#[0-9a-fA-F]{6}',view.get('pagecolor'))))):
            raise ValueError('SVG editor page background must be explicitly transparent')
        root.remove(view)
    if type(static_classes) is not bool:raise ValueError('SVG static_classes must be a boolean')
    class_members={};palette=None
    if static_classes:
        from svg_class_palette import prepare
        class_members,palette=prepare(root,_tag,check,max_elements)
    if any(_number(root.get(key,'0'),'root '+key,unit=True)!=0 for key in ('x','y')):
        raise ValueError('SVG nonzero root x/y are unsupported')
    if root.get('version','1.1') not in ('1.0','1.1','2.0'):raise ValueError('SVG unsupported version')
    viewbox=_numbers(root.get('viewBox'),'viewBox') if 'viewBox' in root.attrib else None
    if viewbox is not None and len(viewbox)!=4:raise ValueError('SVG viewBox requires four numbers')
    page, physical_page, intrinsic_page = _viewport_page(root, viewbox, width, height)
    if viewbox is None:viewbox=(0,0,*page)
    matrix=multiply(parse_transform(root.get('transform','')),
                    viewport_transform(viewbox,*page,root.get('preserveAspectRatio','xMidYMid meet')))
    # Prove one-to-one root units from original text, not a rounded viewport
    # transform. More general valid SVG continues to use the ordinary guard.
    root_w,root_h=(root.get(k,'').strip().removesuffix('px') for k in ('width','height'))
    literal_view=(width is None and height is None and root_w.isascii() and root_w.isdigit()
                  and root_h.isascii() and root_h.isdigit() and ('viewBox' not in root.attrib or
                  root.get('viewBox').replace(',',' ').split()==['0','0',root_w,root_h]))
    root_properties=_properties(root,_DEFAULT_STYLE)

    # Index and validate the entire source tree before expanding any reference.
    # Definitions stay inert until a local <use> instantiates them.
    references={};transforms={};source_paths={};source_commands=0;source_properties={root:root_properties}
    symbol_boxes={};symbol_uses={}
    clip_nodes=[];clip_uses=set()
    def index(node,parent_tag,depth,inherited):
        nonlocal source_commands
        if not isinstance(node.tag,str):
            if isinstance(node,etree._Comment):
                if node.tail and node.tail.strip():raise ValueError('SVG nonwhitespace text is unsupported')
                return None
            raise ValueError('SVG entities/processing instructions are unsupported')
        if depth>max_depth:raise ValueError('SVG nesting depth budget exceeded')
        tag=_tag(node)
        if tag=='svg':
            if node is not root:raise ValueError('SVG nested svg elements are unsupported')
            allowed=allowed_root
        elif tag=='defs':
            if parent_tag!='svg':raise ValueError('SVG defs are supported only as direct children of the root svg')
            allowed={'id'}
        elif tag=='clipPath':
            if parent_tag!='defs':raise ValueError('SVG clipPath is supported only inside root defs')
            allowed=_COMMON|{'clipPathUnits'}
            if not node.get('id'):raise ValueError('SVG clipPath requires id')
            if node.get('clipPathUnits','userSpaceOnUse') not in ('userSpaceOnUse','objectBoundingBox'):
                raise ValueError('SVG unsupported clipPathUnits')
            clip_nodes.append(node)
        elif tag in GRADIENT_TAGS:
            if parent_tag!='defs':raise ValueError('SVG gradients are supported only inside root defs')
            coordinates=('x1','y1','x2','y2') if tag=='linearGradient' else ('cx','cy','r','fx','fy','fr')
            allowed=_GRADIENT_COMMON|frozenset(coordinates)
        elif tag=='stop':
            if parent_tag not in GRADIENT_TAGS:raise ValueError('SVG stop is supported only inside a gradient')
            allowed=STOP_ATTRS
        elif tag=='g':allowed=_COMMON
        elif tag=='symbol':
            if parent_tag!='defs' or not node.get('id') or 'viewBox' not in node.attrib:
                raise ValueError('SVG symbol requires an id and explicit viewBox inside root defs')
            allowed=(_COMMON-{'transform','clip-path'})|{'viewBox','preserveAspectRatio','overflow'}
            box=_numbers(node.get('viewBox'),'symbol viewBox')
            if len(box)!=4:raise ValueError('SVG symbol viewBox requires four numbers')
            preserve=node.get('preserveAspectRatio','xMidYMid meet')
            viewport_transform(box,1,1,preserve)  # validate even unused definitions
            overflow=node.get('overflow','hidden')
            if overflow not in ('hidden','visible'):raise ValueError('SVG unsupported symbol overflow')
            symbol_boxes[node]=(box,preserve,overflow)
        elif tag in ('title','desc'):
            if parent_tag not in ('svg','g','symbol'):raise ValueError('SVG title/desc are unsupported in definitions')
            allowed={'id'}
        elif tag in _GEOMETRY:allowed=_COMMON|_GEOMETRY[tag]
        elif tag=='text':allowed=_COMMON|{'x','y','width','height'}
        elif tag=='use':allowed=_COMMON|{'href','x','y','width','height',XLINK_HREF}
        else:allowed=None
        if allowed is None:raise ValueError('SVG unsupported element: '+tag)
        if parent_tag=='clipPath' and tag not in _GEOMETRY and tag!='use':
            raise ValueError('SVG unsupported clipPath children; use basic geometry or direct use')
        check(node,tag,allowed)
        if tag in ('title','desc'):
            if len(node):raise ValueError('SVG title/desc must contain text only')
            return
        if tag in GRADIENT_TAGS:
            if node.text and node.text.strip():raise ValueError('SVG gradient text content is unsupported')
            for child in node:
                if not isinstance(child.tag,str):
                    if isinstance(child,etree._Comment):continue
                    raise ValueError('SVG gradient comments/processing instructions are unsupported')
                if _tag(child)!='stop':raise ValueError('SVG gradients may contain only stop children')
                check(child,'stop',STOP_ATTRS)
                if len(child) or (child.text and child.text.strip()):
                    raise ValueError('SVG stop must be empty')
            gradients.add(node,tag,inherited.get('color','black'))
            return
        if tag=='stop':raise ValueError('SVG stop is unsupported outside gradients')
        if tag!='text' and node.text and node.text.strip():raise ValueError('SVG nonwhitespace text is unsupported')
        if tag=='defs':properties=inherited
        elif tag in ('g','use','clipPath','text','symbol') or tag in _GEOMETRY:
            properties=_properties(node,inherited,text=tag=='text')
            transforms[node]=parse_transform(node.get('transform',''))
            if tag=='symbol' and properties['clip-path']!='none':
                raise ValueError('SVG explicit clip-path on symbol is unsupported')
        else:properties=inherited
        source_properties[node]=properties
        if tag=='use':
            if parent_tag=='clipPath':clip_uses.add(node)
            hrefs=[node.get(name) for name in ('href',XLINK_HREF) if node.get(name) is not None]
            if len(hrefs)!=1:raise ValueError('SVG use requires exactly one local href or xlink:href')
            href=hrefs[0]
            if not href.startswith('#') or len(href)==1:
                raise ValueError('SVG use supports local fragment references only')
            references[node]=href[1:]
            for axis in ('x','y'):_number(node.get(axis,'0'),'use '+axis,unit=True)
            if len(node):raise ValueError('SVG use elements cannot contain children')
        elif tag=='text':
            for child in node:
                if isinstance(child, etree._Comment):
                    continue
                if depth >= max_depth or not isinstance(child.tag,str) or _tag(child)!='tspan' or len(child):
                    raise ValueError('SVG text supports direct tspan children only')
                check(child,'tspan',(_COMMON-{'transform','clip-path','text-anchor'})|{'id'},text_tail=True)
                span_style = _properties(child,properties,text=True)
                if span_style['text-anchor'] != properties['text-anchor'] or span_style['clip-path'] != 'none':
                    raise ValueError('SVG tspan cannot override clipping or anchoring')
            _text_runs(node,properties)
        elif tag in _GEOMETRY:
            if len(node):raise ValueError('SVG geometry elements cannot contain children')
            data=_geometry(node,tag)
            parsed=parse_svg_path(data,max_commands=max_path_commands)
            if not parsed:raise ValueError('SVG empty path geometry is unsupported')
            source_commands+=len(parsed)
            if source_commands>max_path_commands:raise ValueError('SVG source path command budget exceeded')
            if properties['opacity']!=1 or (parent_tag=='g' and inherited.get('opacity',1)!=1):
                from svg_group_opacity import closed
                paint=properties['fill'];pen=properties['stroke']
                visible_pen=(pen.lower()!='none' and _number(properties['stroke-width'],'stroke-width',unit=True)>0
                             and _alpha(properties['stroke-opacity'],'stroke-opacity')>0
                             and (paint_reference(pen) is not None or parse_color(pen,properties['color'])[1]>0))
                if (not closed(parsed) or visible_pen or paint.lower()=='none' or paint_reference(paint) is not None
                        or _alpha(properties['fill-opacity'],'fill-opacity')*parse_color(paint,properties['color'])[1]<=0
                        or properties['clip-path']!='none'):
                    raise ValueError('SVG isolated opacity requires explicit visible closed solid fills; do not flatten a stroke, clip or paint server')
            source_paths[node]=(data,parsed)
        if tag in ('g','symbol') and not any(isinstance(child.tag,str) and _tag(child) not in ('title','desc')
                                for child in node):
            raise ValueError('SVG empty groups are unsupported')
        if tag in _GEOMETRY or tag in ('text','use','title','desc','stop'):return
        if tag=='defs':
            for child in node:index(child,'defs',depth+1,root_properties)
        else:
            for child in node:index(child,tag,depth+1,properties)

    if root.text and root.text.strip():raise ValueError('SVG nonwhitespace text is unsupported')
    for child in root:index(child,'svg',2,root_properties)
    gradients.validate()

    for use,target_id in references.items():
        target=ids.get(target_id)
        if target is None:raise ValueError('SVG dangling local reference: #'+target_id)
        target_tag=_tag(target)
        if target_tag not in ('g','symbol') and target_tag not in _GEOMETRY:
            raise ValueError('SVG use target must be g, a supported local symbol or basic geometry')
        if target_tag=='symbol':
            if any(k not in use.attrib for k in ('width','height')):
                raise ValueError('SVG symbol use requires explicit width and height')
            w,h=(_number(use.get(k),'symbol use '+k,unit=True) for k in ('width','height'))
            box,preserve,overflow=symbol_boxes[target]
            symbol_uses[use]=(w,h,viewport_transform(box,w,h,preserve),overflow)
        elif 'width' in use.attrib or 'height' in use.attrib:
            raise ValueError('SVG use width/height are supported only for symbol targets')
        if use in clip_uses and target_tag not in _GEOMETRY:
            raise ValueError('SVG clipPath use must directly reference basic geometry')

    clips=ClipRegistry()
    for clip_node in clip_nodes:
        clip_children=[]
        for child in clip_node:
            if not isinstance(child.tag,str):continue
            properties=source_properties[child];current=transforms[child];local_clips=[]
            target=child
            if _tag(child)=='use':
                target=ids[references[child]]
                translation=(1,0,0,1,_number(child.get('x','0'),'use x',unit=True),
                             _number(child.get('y','0'),'use y',unit=True))
                use_matrix=multiply(current,translation)
                current=multiply(use_matrix,transforms[target])
                ref=clip_reference(properties['clip-path'])
                if ref:local_clips.append(LocalClip(ref,use_matrix,
                    bounds(source_paths[target][1],transforms[target])))
                properties=_properties(target,properties)
            parsed=source_paths[target][1]
            ref=clip_reference(properties['clip-path'])
            if ref:local_clips.append(LocalClip(ref,current,bounds(parsed)))
            clip_children.append(ClipShape(tuple(tuple(row) for row in parsed),current,
                properties['clip-rule'],target.get('id'),tuple(local_clips)))
        clips.definitions[clip_node.get('id')]=ClipDefinition(
            clip_node.get('clipPathUnits','userSpaceOnUse'),transforms[clip_node],tuple(clip_children),
            clip_reference(source_properties[clip_node]['clip-path']))
    clip_refs=[ref for properties in source_properties.values()
               if (ref:=clip_reference(properties['clip-path'])) is not None]
    clips.validate(clip_refs,max_depth)

    # Find cycles in the reference graph, including definitions that are not
    # instantiated in the visible tree. Edges are bounded by the source budget.
    nested_uses={}
    def nested_references(node):
        if node not in nested_uses:
            found=[]
            if _tag(node) in ('g','symbol'):
                def collect(parent):
                    for child in parent:
                        if not isinstance(child.tag,str):continue
                        if _tag(child)=='use':found.append(child)
                        elif _tag(child)=='g':collect(child)
                collect(node)
            nested_uses[node]=tuple(found)
        return nested_uses[node]
    states={}
    for start in references:
        if states.get(start)==2:continue
        pending=[(start,0)]
        while pending:
            use,index_in_targets=pending[-1]
            if states.get(use,0)==0:states[use]=1
            nested=nested_references(ids[references[use]])
            if index_in_targets==len(nested):
                states[use]=2;pending.pop();continue
            child=nested[index_in_targets]
            pending[-1]=(use,index_in_targets+1)
            state=states.get(child,0)
            if state==1:raise ValueError('SVG circular local reference is unsupported')
            if state==0:pending.append((child,0))

    compound_work=0;resolved_fills=0;unbound_fills=0;affine_count=0
    opacity_groups=[];object_alpha_count=0;point_caps=0;dash_ids=[]
    ledger=ClipEngine(clips,clip_options,max_depth=max_depth,max_commands=max_path_commands)
    sequence=1;expanded_nodes=1
    contexts={'svg_root':{'matrix':matrix,'clip':clip_reference(root_properties['clip-path'])}}
    def next_id(*,scene_node=True):
        nonlocal sequence,expanded_nodes
        sequence+=1
        if scene_node:
            expanded_nodes+=1
            if expanded_nodes>max_elements:raise ValueError('SVG expanded node budget exceeded')
        return f'svg_{sequence}'

    def source_metadata(node,tag,instance_path=(),**extra):
        result={'source_tag':tag,'source_id':node.get('id')}
        if node in class_members:result['source_class']=class_members[node]
        result.update(extra)
        if instance_path:result['instance_path']=list(instance_path)
        return result

    def walk(node,parent_matrix,inherited,depth,instance_path=(),clipped=False,symbol_view=None,in_symbol=False):
        nonlocal commands,compound_work,resolved_fills,unbound_fills,affine_count,object_alpha_count,point_caps
        if not isinstance(node.tag,str):return None
        if depth>max_depth:raise ValueError('SVG expanded nesting depth budget exceeded')
        tag=_tag(node)
        if tag=='defs':return None
        if tag in ('title','desc'):
            next_id(scene_node=False)
            metadata_text.append({'tag':tag,'text':node.text or ''})
            return None
        properties=_properties(node,inherited,text=tag=='text')
        clipped=clipped or clip_reference(properties['clip-path']) is not None
        if tag=='use':
            identity=next_id();target_id=references[node]
            translation=(1,0,0,1,_number(node.get('x','0'),'use x',unit=True),
                         _number(node.get('y','0'),'use y',unit=True))
            current=multiply(parent_matrix,multiply(transforms[node],translation))
            result={'id':identity,'type':'group','metadata':source_metadata(node,tag,instance_path,
                reference_source_id=target_id,instance_id=identity)}
            contexts[identity]={'matrix':current,
                                'clip':clip_reference(properties['clip-path'])}
            child=walk(ids[target_id],current,properties,depth+1,instance_path+(identity,),clipped,
                       symbol_uses.get(node),in_symbol)
            if child is None:raise ValueError('SVG use reference produced no drawable geometry')
            result['children']=[child]
            return result
        current=multiply(parent_matrix,transforms[node]) if tag=='g' or tag in _GEOMETRY or tag=='text' else parent_matrix
        identity=next_id()
        result={'id':identity,'metadata':source_metadata(node,tag,instance_path)}
        contexts[identity]={'matrix':current,'clip':clip_reference(properties['clip-path'])}
        if tag=='symbol':
            if symbol_view is None:raise ValueError('SVG symbol must be instantiated by local use')
            width_px,height_px,fit,overflow=symbol_view
            in_symbol=True
            result['metadata']['symbol_viewport']={'size':[width_px,height_px],'viewBox':symbol_boxes[node][0],
                'preserveAspectRatio':symbol_boxes[node][1],'overflow':overflow}
            if overflow=='hidden':
                # The viewport is in the instance frame *before* the viewBox
                # mapping. Use the existing bounded paint/clip engine; never
                # pass cropped contours or glyphs through as complete shapes.
                clip_id='symbol-viewport-'+identity
                while clip_id in ids or clip_id in clips.definitions:clip_id+='_'
                rect=(('M',0,0),('L',width_px,0),('L',width_px,height_px),('L',0,height_px),('Z',))
                unit=(1,0,0,1,0,0)
                clips.definitions[clip_id]=ClipDefinition('userSpaceOnUse',unit,(ClipShape(rect,unit,'nonzero',None),))
                clip_refs.append(clip_id);contexts[identity]['clip']=clip_id;clipped=True
            current=multiply(current,fit)
        if tag in ('g','symbol'):
            children=[value for child in node if (value:=walk(child,current,properties,depth+1,instance_path,clipped,
                in_symbol=in_symbol)) is not None]
            if not children:raise ValueError('SVG empty groups are unsupported')
            result.update(type='group',children=children)
            if properties['opacity']!=1:
                from svg_group_opacity import group
                opacity_groups.append(group(result,properties['opacity'],contexts,ledger,active_clip=clipped))
        elif tag=='text':
            if clipped:
                raise ValueError('SVG clipped text is unsupported')
            converted=_text_geometry(node,properties,current)
            result['metadata']['svg_alphabetic_baseline']=converted.pop('_svg_baseline')
            result.update(converted)
        else:
            data,parsed=source_paths[node]
            if in_symbol and any(paint_reference(properties[k]) for k in ('fill','stroke')):
                raise ValueError('SVG symbol paint servers require separate nested-viewport validation')
            contexts[identity].update(commands=parsed,rule=properties['fill-rule'])
            commands+=len(parsed)
            if commands>max_path_commands:raise ValueError('SVG expanded path command budget exceeded')
            style,paint_evidence,affine=_scene_style(properties,current,gradient_registry=gradients,
                commands=parsed,viewport=viewbox,gradient_mode=gradient_mode,stroke_outline=clipped,
                affine_strokes=affine_strokes)
            if properties['stroke-dasharray']!='none':
                ratio=native_dash(properties,style,parsed,clipped=clipped,affine=affine,
                                  width=_number(properties['stroke-width'],'stroke-width',unit=True),tag=tag)
                style['line_dash']=ratio;dash_ids.append(node.get('id'))
                result['metadata']['svg_dash']={'source_pattern':properties['stroke-dasharray'],
                    'source_width':properties['stroke-width'],'native_width_percent_1000':ratio}
            # An explicit open zero-length line segment has no fill area, but a
            # round SVG cap paints a disc. Do not confuse a move-only path, tiny
            # real segment, curve, closed subpath or multiple subpaths with it.
            if (not clipped and not affine and properties['opacity']==1 and
                    len(parsed)==2 and parsed[0][0]=='M' and parsed[1][0]=='L' and
                    parsed[0][1:]==parsed[1][1:] and style['line_cap']=='round' and
                    style['stroke'] is not None and not paint_evidence):
                a,b,c,d,e,f=current
                x,y=parsed[0][1:]
                diameter=style['line_width']  # similarity scale already applied
                if diameter<.1:
                    raise ValueError('SVG point cap is smaller than the supported .1 px footprint')
                result.update(type='ellipse',geometry={
                    'x':a*x+c*y+e-diameter/2, 'y':b*x+d*y+f-diameter/2,
                    'width':diameter, 'height':diameter},
                    style={'fill':style['stroke'],'stroke':None,'line_width':0})
                result['metadata']['svg_point_cap']={'source_linecap':'round',
                    'projected_diameter':diameter,'native_representation':'editable_filled_ellipse'}
                point_caps+=1
                return result
            if affine:
                contexts[identity]['affine_stroke']=True
                affine_count+=1
            if clipped and isinstance(style['fill'],dict):
                raise ValueError('SVG clipped gradients are unsupported; original paint frame must be preserved')
            result.update(type='svg_path',geometry={'d':data,'matrix':list(current)},style=style)
            if (tag=='path' and literal_view and not (clipped or affine or instance_path or paint_evidence)
                and len(parsed)==2 and parsed[1][0]=='L' and current[:4]==(1,0,0,1)):
                from scene_svg_paths import literal_minimum_line
                if (any(literal_minimum_line(data,parsed,axis,parsed[0][1+axis]+current[4+axis],
                    parsed[1][1+axis]+current[4+axis],style) for axis in (0,1)) and
                    all(set(re.findall(r'([A-Za-z]+)\s*\(',e.get('transform',''))) <= {'translate'}
                        for e in (node,*node.iterancestors()))):
                    result['geometry']['literal_translation_line']=True
            if properties['opacity']!=1:
                from svg_group_opacity import single
                single(result,properties['opacity'],contexts[identity],clipped)
                object_alpha_count+=1
            if paint_evidence:result['metadata']['paint_gradient']=paint_evidence
            compound=sum(row[0]=='M' for row in parsed)>1
            if affine and style['fill'] is not None:
                if compound or isinstance(style['fill'],dict):
                    raise ValueError('SVG uncut affine stroke with compound or gradient fill needs a separate verified paint plan')
            elif not clipped and style['fill'] is not None:
                rule=properties['fill-rule']
                if compound and not properties.get('_source_fill_rule'):
                    unbound_fills+=1
                elif (compound or (rule=='evenodd' and tag in ('path','polygon','polyline'))):
                    from svg_compound_fill import resolve_fill, separated_on_axis
                    # Preserve independent original contours instead of refusing or
                    # flattening disjoint glyphs/marks just because they share a d.
                    if compound and rule=='nonzero' and separated_on_axis(parsed):
                        return result
                    if style['stroke'] is not None or isinstance(style['fill'],dict):
                        raise ValueError('SVG compound fill requires solid fill only; original stroke/gradient cannot be replaced by a union border')
                    # Bound arrangement work across expanded use instances, before GEOS.
                    compound_work+=len(parsed)**2
                    if compound_work>131072:raise ValueError('SVG compound fill document work budget exceeded')
                    if (compound and rule=='evenodd' and 'A' not in data.upper() and
                            any(row[0] in ('Q','C') for row in parsed)):
                        # Never infer topology of original A arcs from their cubic approximation.
                        from svg_nested_curves import resolve_nested_curves
                        rows,record=resolve_nested_curves(parsed,current,max_path_commands)
                    else:
                        rows,record=resolve_fill(parsed,current,rule,max_path_commands)
                    result.update(type='path',geometry={'commands':rows})
                    result['metadata']['svg_compound_fill']=record
                    resolved_fills+=1
        return result

    children=[value for child in root if (value:=walk(child,matrix,root_properties,2,
        clipped=clip_reference(root_properties['clip-path']) is not None)) is not None]
    if not children:raise ValueError('SVG document requires drawable geometry')
    scene={'schema_version':1,'page':{'width':page[0],'height':page[1]},
        'metadata':{'source_format':('SVG strict vector subset' if gradient_mode=='strict' else
                                    'SVG vector subset with explicit native gradient approximation'),
                    'source_sha256':hashlib.sha256(encoded).hexdigest(),
                    'unit_policy':'unitless/px are Canvas logical pixels at 90/in',
                    'viewport_policy':'outermost viewport maps to the slide; off-page geometry retained, export clips at slide edge; no inner clipping',
                    'source_root_id':root.get('id'),'source_text':metadata_text,
                    'gradient_policy':{'mode':gradient_mode,
                        'rendered_svg_equivalence':'not established for gradients',
                        'rendered_error_bound':None}},
        'objects':[{'id':'svg_root','type':'group','children':children,
                    'metadata':{'source_tag':'svg','source_id':root.get('id')}}]}
    if intrinsic_page:
        scene['metadata']['svg_intrinsic_viewport']=intrinsic_page
    if physical_page:
        scene['metadata']['physical_root_dimensions'] = {
            'width':root.get('width'), 'height':root.get('height'),
            'applied_axes':[k for k,override in (('width',width),('height',height)) if override is None],
            'logical_pixels_per_inch':90}
    if clip_refs or affine_count:
        scene=ledger.apply(scene,contexts)
    if clip_refs:
        scene['metadata']['viewport_policy']='outermost viewport maps to the slide; local clipPath becomes native contours; off-page geometry otherwise retained'
        if any(key.startswith('symbol-viewport-') and key not in ids for key in clip_refs):
            scene['metadata']['viewport_policy']='outermost viewport maps to the slide; explicit symbol viewport and local clipPath become static native contours; off-page geometry otherwise retained'
    if affine_count:
        scene['metadata']['affine_stroke_outlines']={'count':affine_count,'mode':'explicit-editable-fill-outline',
            'boundary':'Non-similarity strokes are editable filled contours, not live centerlines or native pen widths; change source stroke width to regenerate.'}
        if not clip_refs:
            # Do not claim a real clipPath existed just because both paths
            # share the same bounded region engine and cumulative ledger.
            scene['metadata']['outline_work']=scene['metadata'].pop('clipping')['cost']
    if opacity_groups or object_alpha_count:
        from svg_group_opacity import BOUNDARY, edit_examples
        scene['metadata']['svg_opacity']={'isolated_group_count':len(opacity_groups),'object_count':object_alpha_count,
            'source_members':sum(v['source_members'] for v in opacity_groups),'visible_members':sum(v['visible_members'] for v in opacity_groups),
            'clipped_members':sum(v['clipped_visible_members'] for v in opacity_groups),
            'hidden_members':sum(len(v['fully_hidden_members']) for v in opacity_groups),
            'editable_source_id_examples':edit_examples(scene),'boundary':BOUNDARY}
    if dash_ids:
        scene['metadata']['svg_dashed_strokes']={'count':len(dash_ids),
            'source_examples':[k for k in dash_ids if k][:4],
            'representation':'Live native custom-dash centerlines; dash/gap scale with stroke width. No inferred signal direction.'}
    if palette:scene['metadata']['svg_static_classes']=palette
    if point_caps:
        scene['metadata']['svg_point_caps']={'count':point_caps,
            'boundary':'Round zero-length strokes are editable ellipses: edit the fill and diameter, not a live SVG pen width.'}
    if resolved_fills or unbound_fills:
        scene['metadata']['compound_fills']={'source_rule_resolved':resolved_fills,
            'unbound_legacy_paths':unbound_fills,
            'boundary':'Only explicitly source-declared fills resolved. Undeclared compound paths retain legacy geometry; visually review overlap and holes.'}
    from scene_compiler import SceneCompiler
    SceneCompiler(max_nodes=max_elements,max_depth=max_depth,max_path_commands=max_path_commands).prepare(scene)
    return scene
