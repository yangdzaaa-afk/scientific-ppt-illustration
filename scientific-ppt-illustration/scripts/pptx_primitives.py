# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""通用 PPTX 原生几何基础。坐标为逻辑像素（90 px/in），alpha 为不透明度 0–100。"""
from math import sin, cos, radians, isfinite
import re
from datetime import datetime, timezone
from office_output import username
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from pptx.dml.color import RGBColor
from drawingml import EMU_PER_LOGICAL_PX, finite_numbers
from native3d import (
    native3d as native3d,
    native_scene as native_scene,
    group_transform as group_transform,
)
from chemistry import add_formula_runs
from native_scripts import normalize_runs, has_scripts, count_scripts

U = EMU_PER_LOGICAL_PX  # EMU / 逻辑像素
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'

def el(tag, **attrs):
    node = OxmlElement('a:'+tag)
    for k,v in attrs.items(): node.set(k,str(v))
    return node

THEME_SLOTS = frozenset(('dk1', 'lt1', 'dk2', 'lt2', 'accent1', 'accent2', 'accent3',
                          'accent4', 'accent5', 'accent6', 'hlink', 'folHlink'))
_THEME_ALIASES = frozenset(('tx1', 'bg1', 'tx2', 'bg2'))
_THEME_NAMES = THEME_SLOTS | _THEME_ALIASES

def color(hex_color, alpha=100):
    h=hex_color.lstrip('#')
    if len(h)!=6 or not 0<=alpha<=100: raise ValueError('RGB 或 alpha 不合法')
    int(h,16)
    node=el('srgbClr',val=h.upper())
    if alpha!=100: node.append(el('alpha',val=round(alpha*1000)))
    return node

def theme_color(slot, alpha=100, *, lum_mod=None, lum_off=None):
    """Theme-relative color reference (``accent1``, ``tx1`` ...).

    The color stays bound to the presentation theme, so changing the theme
    scheme later recolors every shape that uses the slot.  Optional
    ``lum_mod``/``lum_off`` (0-100 percent) are native DrawingML transforms.
    """
    if not isinstance(slot, str) or not 0<=alpha<=100:
        raise ValueError('主题色槽或 alpha 不合法')
    alias = {'tx1': 'dk1', 'bg1': 'lt1', 'tx2': 'dk2', 'bg2': 'lt2'}.get(slot, slot)
    if alias not in THEME_SLOTS and slot not in THEME_SLOTS:
        raise ValueError(f'未知主题色槽: {slot!r}')
    node = el('schemeClr', val=slot if slot in ('tx1', 'bg1', 'tx2', 'bg2') else alias)
    if lum_mod is not None:
        finite_numbers((lum_mod,), 'lum_mod')
        if not 0 <= lum_mod <= 100:
            raise ValueError('lum_mod 需在 0–100 百分比内')
        node.append(el('lumMod', val=round(lum_mod*1000)))
    if lum_off is not None:
        finite_numbers((lum_off,), 'lum_off')
        if not 0 <= lum_off <= 100:
            raise ValueError('lum_off 需在 0–100 百分比内')
        node.append(el('lumOff', val=round(lum_off*1000)))
    if alpha != 100:
        node.append(el('alpha', val=round(alpha*1000)))
    return node

def gradient(stops, angle=0):
    """stops: (位置百分比, RGB, 不透明度百分比)。"""
    return {'stops': stops, 'angle': angle}

def radial_gradient(stops, focus=(.35, .28)):
    """Native circular path gradient, with a normalized editable focus point."""
    finite_numbers(focus, '径向渐变中心')
    if len(focus)!=2 or any(not 0<=value<=1 for value in focus):
        raise ValueError('径向渐变中心需为 0–1 的二维坐标')
    return {'stops': stops, 'path': 'circle', 'focus': focus}

def _radial_transform(world):
    """Normalized shape-local radial reach, measured in native gradient space."""
    if not isinstance(world,dict) or 'center' not in world or set(world)-{'center','radius','scale','rotation'}:
        raise ValueError('world gradient needs center and optional radius/scale/rotation')
    center, scale = world['center'], world.get('scale',(1,1))
    if not isinstance(center,(tuple,list)) or not isinstance(scale,(tuple,list)) or len(center)!=2 or len(scale)!=2:
        raise ValueError('world gradient center and scale require two coordinates')
    radius,rotation=world.get('radius',1),world.get('rotation',0)
    finite_numbers((*center,radius,*scale,rotation),'world gradient')
    if any(not 0<=x<=1 for x in center) or min(scale)<=0 or radius<=0:
        raise ValueError('Invalid world gradient center, radius or scale')
    if scale[0]!=scale[1] or rotation%360!=0:
        raise ValueError('Native radial fill cannot encode anisotropic scale or rotation; use a supported shape-local radial gradient')
    reach=radius*scale[0]
    if not 0<reach<=1:
        raise ValueError('Normalized native gradient radius times uniform scale must be in (0,1]')
    return center,reach


def world_gradient(stops, *, center=(.5,.5), radius=1.0, scale=(1.0,1.0), rotation=0.0):
    """Compatibility name for a shape-local focus and isotropic radial reach.

    It is not a shared page-space field. Unsupported transforms are refused.
    """
    world={'center':center,'radius':radius,'scale':scale,'rotation':rotation}
    focus,_=_radial_transform(world)
    return {'stops':stops,'path':'circle','focus':focus,'world':world}


def page_linear_field(stops, *, start, end):
    """Validate a bounded axis-aligned page-coordinate field."""
    if (not isinstance(start,(tuple,list)) or not isinstance(end,(tuple,list))
            or len(start)!=2 or len(end)!=2):
        raise ValueError('page linear gradient needs two page points')
    finite_numbers((*start,*end),'page linear gradient coordinates')
    dx,dy=end[0]-start[0],end[1]-start[1]
    if (dx==0)==(dy==0) or not all(isfinite(v) for v in (dx,dy)):
        raise ValueError('page linear gradient currently supports a nonzero horizontal or vertical field')
    if not isinstance(stops,(list,tuple)) or not 2<=len(stops)<=32:
        raise ValueError('page linear gradient requires 2..32 explicit stops')
    records=[]
    for stop in stops:
        if not isinstance(stop,(list,tuple)) or len(stop)!=3:
            raise ValueError('invalid page linear gradient stop')
        pos,rgb,alpha=stop
        finite_numbers((pos,alpha),'page linear gradient stop')
        if not 0<=pos<=100 or not 0<=alpha<=100:
            raise ValueError('page linear gradient stop position and opacity must be in [0,100]')
        if not isinstance(rgb,str) or not re.fullmatch(r'#?[0-9a-fA-F]{6}',rgb):
            raise ValueError('page linear gradient needs explicit RGB, not theme slots')
        rgb=rgb.lstrip('#'); records.append((float(pos),tuple(int(rgb[i:i+2],16) for i in (0,2,4)),float(alpha)))
    if any(a[0]>=b[0] for a,b in zip(records,records[1:])):
        raise ValueError('page linear gradient stops must be strictly increasing')
    return (0 if dx else 1), records


def page_linear_gradient(stops, *, start, end, bounds):
    """Restrict one page-coordinate linear field to an editable 2-D shape.

    The shared field is axis-aligned in Canvas logical px, with constant
    continuation outside the two endpoints. Each local gradient preserves
    the field's interior stops and interpolates at its clipped endpoints.
    Theme slots and duplicate-stop discontinuities are deliberately excluded.
    """
    axis,records=page_linear_field(stops,start=start,end=end)
    if not isinstance(bounds,(list,tuple)) or len(bounds)!=4:
        raise ValueError('page linear gradient needs a four-coordinate box')
    finite_numbers(bounds,'page linear gradient box')
    if bounds[2]<=bounds[0] or bounds[3]<=bounds[1]:
        raise ValueError('page linear gradient requires a positive shape box')
    def sample(t):
        if t<=records[0][0]:return records[0][1],records[0][2]
        if t>=records[-1][0]:return records[-1][1],records[-1][2]
        for a,b in zip(records,records[1:]):
            if a[0]<=t<=b[0]:
                f=(t-a[0])/(b[0]-a[0]); return tuple(round(x+(y-x)*f) for x,y in zip(a[1],b[1])),a[2]+(b[2]-a[2])*f
        raise AssertionError('bounded gradient sampling')
    span=end[axis]-start[axis]
    low=(bounds[axis]-start[axis])/span*100
    high=(bounds[axis+2]-start[axis])/span*100
    if high==low or not all(isfinite(v) for v in (low,high)):
        raise ValueError('page linear gradient projection is degenerate')
    left,right=sorted((low,high))
    coords=[low]+sorted((t for t,_,_ in records if left<t<right),reverse=high<low)+[high]
    result=[]
    for t in coords:
        rgb,alpha=sample(t)
        result.append(((t-low)/(high-low)*100,''.join(f'{n:02X}' for n in rgb),alpha))
    quantized=[round(row[0]*1000) for row in result]
    if any(a>=b for a,b in zip(quantized,quantized[1:])):
        raise ValueError('page linear gradient stops collapse at DrawingML precision')
    # Native local fill runs from left to right/top to bottom. Reversed shared
    # fields were already sampled in the local physical direction above.
    return gradient(result,angle=0 if axis==0 else 90)


def fill_node(fill):
    if fill is None: return el('noFill')
    if isinstance(fill, dict):
        f=el('gradFill',rotWithShape='1'); gs=el('gsLst'); f.append(gs)
        stops=sorted(fill['stops'],key=lambda x:x[0])
        if len(stops)<2 or any(not 0<=s[0]<=100 for s in stops): raise ValueError('渐变需至少两站且位于0–100')
        reach=1.0
        if 'world' in fill:
            focus,reach=_radial_transform(fill['world'])
            fill={**fill,'path':'circle','focus':focus}
        for stop in stops:
            pos, h, alpha = stop[0], stop[1], stop[2]
            s=el('gs',pos=round(pos*reach*1000))
            s.append(theme_color(h, alpha) if isinstance(h, str) and h in _THEME_NAMES else color(h, alpha))
            gs.append(s)
        if fill.get('path')=='circle':
            path=el('path',path='circle'); x,y=fill['focus']
            path.append(el('fillToRect',l=round(x*100000),t=round(y*100000),
                           r=round((1-x)*100000),b=round((1-y)*100000)))
            f.append(path)
        else:
            f.append(el('lin',ang=round(fill.get('angle',0)%360*60000),scaled='0'))
        return f
    if isinstance(fill, str) and fill in _THEME_NAMES:
        f = el('solidFill'); f.append(theme_color(fill)); return f
    f=el('solidFill'); f.append(color(*(fill if isinstance(fill,tuple) else (fill,100)))); return f

def paint(shape,fill,stroke=None,width=1):
    finite_numbers((width,), '线宽')
    if width < 0: raise ValueError('线宽不得为负')
    f=fill_node(fill); line=el('ln',w=round(width*U)); line.append(fill_node(stroke))
    pr=shape._element.spPr
    for tag in ('noFill','solidFill','gradFill','blipFill','pattFill','grpFill','ln'):
        for node in pr.findall('{'+A+'}'+tag): pr.remove(node)
    # OOXML 顺序：几何、填充、线条、效果、scene3d、sp3d。
    indices=[i for i,node in enumerate(pr) if node.tag.split('}')[-1] in ('effectLst','effectDag','scene3d','sp3d','extLst')]
    index=min(indices,default=len(pr)); pr.insert(index,f); pr.insert(index+1,line)
    return shape

MATERIALS={
    'steel':gradient([(0,'77818A',100),(18,'DDE2E5',100),(35,'F6F7F8',100),(55,'A0A8AD',100),(80,'D5D9DB',100),(100,'747D85',100)]),
    'glass':gradient([(0,'8DA9B7',55),(8,'F5FCFF',65),(22,'D6E9EF',10),(78,'E3F0F3',8),(93,'FFFFFF',60),(100,'819DAB',48)]),
    'ptfe':gradient([(0,'B9C2C5',100),(24,'F8FAFA',100),(60,'F1F2EE',100),(100,'BAC3C6',100)]),
    'liquid':gradient([(0,'7EACBE',40),(45,'D5E9EE',70),(100,'78A9BA',45)]),
    'carbon':gradient([(0,'272C30',100),(45,'646A6D',100),(100,'23272A',100)]),
    'copper':gradient([(0,'90553B',100),(30,'E6B195',100),(45,'F6D0B1',100),(100,'A7694C',100)]),
}

class Canvas:
    def __init__(self,width=1200,height=675,*,devices=(),portable=False):
        self._literal_text_shapes=set()
        self.devices=tuple(devices)
        self.portable=portable or bool(self.devices)
        finite_numbers((width,height), '画布尺寸')
        if width<=0 or height<=0: raise ValueError('画布尺寸必须为正')
        self.presentation=Presentation(); self.presentation.slide_width=round(width*U); self.presentation.slide_height=round(height*U)
        properties=self.presentation.core_properties
        properties.author=username(); properties.last_modified_by=properties.author
        properties.comments=''; properties.created=datetime.now(timezone.utc)
        properties.modified=properties.created
        self.slide=self.presentation.slides.add_slide(self.presentation.slide_layouts[6])
    def _shape(self,preset,name,x,y,w,h):
        finite_numbers((x,y,w,h), '形状坐标及尺寸')
        if w<=0 or h<=0: raise ValueError('尺寸必须为正')
        s=self.slide.shapes.add_shape(preset,*[round(v*U) for v in (x,y,w,h)]); s.name=name
        # Override the default template's theme effect so guides, thin plates
        # and glass layers do not acquire unsolicited shadows.
        s._element.spPr.append(el('effectLst'))
        for effect in s._element.xpath('p:style/a:effectRef'):
            effect.set('idx','0')
        return s
    def rect(self,name,x,y,w,h,fill,stroke=None,rounded=False):
        return paint(self._shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,name,x,y,w,h),fill,stroke)
    def ellipse(self,name,x,y,w,h,fill,stroke=None,width=1):
        return paint(self._shape(MSO_SHAPE.OVAL,name,x,y,w,h),fill,stroke,width)
    def path(self,name,commands,fill,stroke=None,width=1):
        """M/L/C/Q/Z；允许多个闭合轮廓。孔洞使用相反绕向；须实际验证。"""
        sizes={'M':2,'L':2,'C':6,'Q':4,'Z':0}
        for op,*v in commands:
            if op not in sizes or len(v)!=sizes[op]: raise ValueError('路径命令无效')
            finite_numbers(v, '路径坐标')
        pts=[(v[i],v[i+1]) for op,*v in commands for i in range(0,len(v),2)]
        if not pts or commands[0][0]!='M': raise ValueError('路径必须以 M 开始')
        x0=min(x for x,y in pts); y0=min(y for x,y in pts); w=max(max(x for x,y in pts)-x0,.1); h=max(max(y for x,y in pts)-y0,.1)
        s=self._shape(MSO_SHAPE.RECTANGLE,name,x0,y0,w,h); pr=s._element.spPr; pr.remove(pr.find('{'+A+'}prstGeom'))
        g=el('custGeom')
        for tag in ('avLst','gdLst','ahLst','cxnLst'):g.append(el(tag))
        g.append(el('rect',l='l',t='t',r='r',b='b')); pl=el('pathLst'); g.append(pl); p=el('path',w=round(w*1000),h=round(h*1000)); pl.append(p)
        for op,*v in commands:
            q=el({'M':'moveTo','L':'lnTo','C':'cubicBezTo','Q':'quadBezTo','Z':'close'}[op]); p.append(q)
            for i in range(0,len(v),2):q.append(el('pt',x=round((v[i]-x0)*1000),y=round((v[i+1]-y0)*1000)))
        pr.insert(1,g); return paint(s,fill,stroke,width)
    def cylinder(self,name,x,y,w,h,ellipse_height,side,top=None,stroke=None):
        """固定正立面投影圆柱；x/y 为顶面中心线左端。返回组成形状列表。"""
        finite_numbers((x,y,w,h,ellipse_height), '圆柱坐标及尺寸')
        if min(w,h,ellipse_height)<=0: raise ValueError('圆柱尺寸必须为正')
        k=.5522847498; cx=x+w/2; r=w/2; ry=ellipse_height/2
        p=[('M',x,y),('C',x,y+ry*k,cx-r*k,y+ry,cx,y+ry),('C',cx+r*k,y+ry,x+w,y+ry*k,x+w,y),('L',x+w,y+h),('C',x+w,y+h+ry*k,cx+r*k,y+h+ry,cx,y+h+ry),('C',cx-r*k,y+h+ry,x,y+h+ry*k,x,y+h),('Z',)]
        parts=[self.path(name+' / side',p,side,stroke,.7)]
        if top is not None: parts.append(self.ellipse(name+' / cap',x,y-ry,w,ellipse_height,top,stroke,.7))
        return parts
    def text(
        self, name, text, x, y, w, h, size=14, hex_color='333333', *,
        font_name=None, bold=None, italic=None, text_alpha=100,
        text_rotation=0, text_alignment=None, runs=None, literal_text=False, alphabetic_top=False,
    ):
        from pptx.enum.text import PP_ALIGN

        if type(alphabetic_top) is not bool or (alphabetic_top and (
                not literal_text or not runs or text_alignment is None or
                any(c in text or any(c in row['text'] for row in runs) for c in '\r\n'))):
            raise ValueError('alphabetic_top requires a literal aligned single-line native text-run box')
        if type(literal_text) is not bool:
            raise ValueError('literal_text must be a boolean')
        finite_numbers((x, y, w, h, size, text_alpha, text_rotation), '文字参数')
        if min(w, h, size) <= 0 or not 0 <= text_alpha <= 100:
            raise ValueError('文本框尺寸、字号或透明度无效')
        defaults = dict(font_name=font_name or 'Arial', size=size, color=hex_color,
                        bold=bold, italic=italic, alpha=text_alpha)
        entries = [defaults | entry for entry in (runs or [{'text': text}])]
        colors = [RGBColor.from_string(entry['color'].lstrip('#')) for entry in entries]
        for entry in entries:
            finite_numbers((entry['size'], entry['alpha']), '文字字号与透明度')
            if entry['size'] <= 0 or not 0 <= entry['alpha'] <= 100:
                raise ValueError('文字字号或透明度无效')
        aligns = {'left': PP_ALIGN.LEFT, 'center': PP_ALIGN.CENTER, 'right': PP_ALIGN.RIGHT}
        if text_alignment is not None and text_alignment not in aligns:
            raise ValueError('无效的文字对齐方式')
        shape = self.slide.shapes.add_textbox(*[round(v*U) for v in (x,y,w,h)])
        shape.name = name
        if text_rotation:
            shape.rotation = text_rotation
        frame = shape.text_frame
        frame.clear()
        paragraph = frame.paragraphs[0]
        for entry, rgb in zip(entries, colors, strict=True):
            run = paragraph.add_run()
            run.text = entry['text']
            run.font.name = entry['font_name']
            run.font.size = Pt(entry['size'])
            run.font.color.rgb = rgb
            run.font.bold = entry['bold']
            run.font.italic = entry['italic']
            if entry['alpha'] < 100:
                color = run._r.get_or_add_rPr().find(f'{{{A}}}solidFill/{{{A}}}srgbClr')
                color.append(el('alpha', val=round(entry['alpha']*1000)))
        if literal_text:
            self._literal_text_shapes.add(shape._element)
        if any(has_scripts(entry['text']) or '_{' in entry['text'] or '^{' in entry['text']
               for entry in entries):
            normalize_runs(shape._element, braced=True, literal_shapes=self._literal_text_shapes)
        self._finish_text(shape, font_name or any(entry.get('font_name') for entry in runs or ()))
        if text_alignment is not None:
            from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
            frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
            frame.auto_size = MSO_AUTO_SIZE.NONE
            frame.word_wrap = False
            frame.vertical_anchor = MSO_ANCHOR.TOP if alphabetic_top else MSO_ANCHOR.BOTTOM
            paragraph.alignment = aligns[text_alignment]
        return shape
    def formula_text(self,name,formula,x,y,w,h,size=14,hex_color='333333',font_name=None,bold=False,auto_subscripts=True):
        finite_numbers((x,y,w,h,size), '化学式坐标、尺寸及字号')
        if min(w,h,size)<=0: raise ValueError('文本框尺寸及字号必须为正')
        sh=self.slide.shapes.add_textbox(*[round(v*U) for v in (x,y,w,h)]); sh.name=name
        add_formula_runs(sh.text_frame, formula, size_pt=size, font_name=font_name or 'Arial',
                         color=RGBColor.from_string(hex_color.lstrip('#')), bold=bold,
                         auto_subscripts=auto_subscripts)
        return self._finish_text(sh,font_name)
    def _finish_text(self,sh,font_name):
        from device_fonts import set_script_fonts
        set_script_fonts(sh._element, self.devices, explicit=bool(font_name))
        if self.portable:
            from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
            sh.text_frame.vertical_anchor=MSO_ANCHOR.TOP
            sh.text_frame.auto_size=None
            for paragraph in sh.text_frame.paragraphs:
                paragraph.alignment=PP_ALIGN.LEFT
        return sh
    def group(self,name,shapes):
        """Group contiguous top-level shapes without changing their stacking order.

        Complete a component before drawing intervening objects; grouping across
        an intervening object would change occlusion and is therefore rejected.
        """
        shapes=list(shapes)
        if not shapes: raise ValueError('分组至少需要一个形状')
        elements=[shape._element for shape in shapes]
        if len({id(element) for element in elements})!=len(elements):
            raise ValueError('不能重复分组同一形状')
        tree=self.slide.shapes._spTree
        if any(element.getparent() is not tree for element in elements):
            raise ValueError('分组成员必须为当前幻灯片的顶层形状')
        ordered=sorted(shapes,key=lambda shape:tree.index(shape._element))
        positions=[tree.index(shape._element) for shape in ordered]
        if positions!=list(range(positions[0],positions[0]+len(positions))):
            raise ValueError('请仅分组层级连续的部件，以保持遮挡顺序')
        group=self.slide.shapes.add_group_shape(ordered); group.name=name
        tree.insert(positions[0],group._element)
        return group

    def apply_theme(self, scheme, *, name='scientific-theme'):
        """Bind the presentation's theme color scheme to named RGB slots.

        ``scheme`` maps any of THEME_SLOTS (plus the tx1/bg1/tx2/bg2 aliases)
        to a six-digit RGB string.  Shapes drawn afterwards with
        ``theme_color('accent1')`` or a slot name as fill stay theme-relative
        and recolor together when the scheme changes.
        """
        if not isinstance(scheme, dict) or not scheme:
            raise ValueError('主题方案需为槽位到 RGB 的对象')
        if not isinstance(name, str) or not name.strip():
            raise ValueError('主题名称需为非空文本')
        from lxml import etree as _E
        from pptx.opc.constants import RELATIONSHIP_TYPE as _RT
        theme_part = self.slide.slide_layout.slide_master.part.part_related_by(_RT.THEME)
        tree = _E.fromstring(theme_part.blob)
        ns = {'a': A}
        scheme_node = tree.find('a:themeElements/a:clrScheme', ns)
        if scheme_node is None:
            raise ValueError('演示文稿缺少主题 clrScheme')
        scheme_node.set('name', name)
        alias = {'tx1': 'dk1', 'bg1': 'lt1', 'tx2': 'dk2', 'bg2': 'lt2'}
        for slot, value in scheme.items():
            if slot not in THEME_SLOTS and slot not in alias:
                raise ValueError(f'未知主题色槽: {slot!r}')
            target = alias.get(slot, slot)
            h = str(value).lstrip('#')
            if len(h) != 6:
                raise ValueError(f'{slot} 需为六位 RGB')
            int(h, 16)
            node = scheme_node.find(f"a:{target}", ns)
            if node is None:
                node = _E.SubElement(scheme_node, f"{{{A}}}{target}")
            for child in list(node):
                node.remove(child)
            srgb = _E.SubElement(node, f"{{{A}}}srgbClr")
            srgb.set('val', h.upper())
        theme_part.blob = _E.tostring(tree, xml_declaration=True, encoding='UTF-8', standalone=True)
        self._theme_name = name
        return {'name': name, 'slots': sorted(alias.get(s, s) for s in scheme)}

    def save(self,path,overwrite=False):
        """Save to a new file unless replacing an output was explicitly requested."""
        self.presentation.core_properties.modified=datetime.now(timezone.utc)
        from office_output import save
        for part in self.presentation.part.package.iter_parts():
            if hasattr(part, '_element') and str(part.partname).startswith('/ppt/'):
                normalize_runs(part._element, literal_shapes=self._literal_text_shapes)
                if count_scripts(part._element):
                    raise ValueError(f'{part.partname}: use native editor for remaining scripts')
        save(self.presentation,path,overwrite)

def project(point,azimuth=30,elevation=20,origin=(0,0),scale=1):
    """正交投影，Y 轴向上，Z 为深度；返回画面 x,y 及相机深度（需自行排序）。"""
    if len(point)!=3 or len(origin)!=2: raise ValueError('point需三维坐标，origin需二维坐标')
    finite_numbers((*point,azimuth,elevation,*origin,scale), '投影参数')
    if scale<=0: raise ValueError('投影比例必须为正')
    x,y,z=point;a=radians(azimuth);e=radians(elevation)
    u=x*cos(a)-z*sin(a);v=x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e); d=x*sin(a)*cos(e)+z*cos(a)*cos(e)+y*sin(e)
    return (origin[0]+scale*u,origin[1]+scale*v,d)


def transform_path(commands, *, origin=(0,0), scale=(1,1), rotation=0):
    """Return a transformed copy of M/L/Q/C/Z commands, including control points.

    Scale about local (0, 0), rotate about that origin, then translate to origin.
    Coordinates use downward-positive Y, so positive rotation is clockwise.
    scale may be one number or (sx, sy); negative values mirror every contour
    together, preserving relative hole winding. The caller must check whether
    a reflection changes scientific meaning, polarity or interface direction.
    """
    from numbers import Real

    try:
        offset=tuple(origin)
        factors=(scale,scale) if isinstance(scale,Real) else tuple(scale)
    except TypeError as error:
        raise ValueError('origin 和 scale 需为二维坐标或合法比例') from error
    if len(offset)!=2 or len(factors)!=2:
        raise ValueError('origin 和 scale 均需两个分量；scale 也可为单个数值')
    finite_numbers((*offset,*factors,rotation), '路径变换参数')
    if 0 in factors: raise ValueError('路径变换比例不得为零')
    angle=radians(rotation); cosine=cos(angle); sine=sin(angle)
    sizes={'M':2,'L':2,'Q':4,'C':6,'Z':0}
    result=[]
    for command in commands:
        try:
            op,*values=command
        except (TypeError,ValueError) as error:
            raise ValueError('路径命令无效') from error
        if op not in sizes or len(values)!=sizes[op]:
            raise ValueError('路径命令无效')
        finite_numbers(values, '路径坐标')
        transformed=[]
        for index in range(0,len(values),2):
            x=values[index]*factors[0]; y=values[index+1]*factors[1]
            transformed.extend((offset[0]+x*cosine-y*sine,
                                offset[1]+x*sine+y*cosine))
        finite_numbers(transformed, '变换后的路径坐标')
        result.append((op,*transformed))
    if not result or result[0][0]!='M':
        raise ValueError('路径必须以 M 开始')
    return result
