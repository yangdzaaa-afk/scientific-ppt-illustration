# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""通用 PPTX 原生几何基础。坐标为逻辑像素（90 px/in），alpha 为不透明度 0–100。"""
from math import sin, cos, radians
from datetime import datetime, timezone
from office_output import username
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from pptx.dml.color import RGBColor
from drawingml import finite_numbers
from native3d import (
    native3d as native3d,
    native_scene as native_scene,
    group_transform as group_transform,
)
from chemistry import add_formula_runs
from native_scripts import normalize_runs, has_scripts, count_scripts

U = 10160  # EMU / 逻辑像素
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'

def el(tag, **attrs):
    node = OxmlElement('a:'+tag)
    for k,v in attrs.items(): node.set(k,str(v))
    return node

def color(hex_color, alpha=100):
    h=hex_color.lstrip('#')
    if len(h)!=6 or not 0<=alpha<=100: raise ValueError('RGB 或 alpha 不合法')
    int(h,16)
    node=el('srgbClr',val=h.upper())
    if alpha!=100: node.append(el('alpha',val=round(alpha*1000)))
    return node

def gradient(stops,angle=0):
    """stops: (位置百分比, RGB, 不透明度百分比)。"""
    return {'stops':stops,'angle':angle}

def radial_gradient(stops,focus=(.35,.28)):
    """Native circular path gradient, with a normalized editable focus point."""
    finite_numbers(focus, '径向渐变中心')
    if len(focus)!=2 or any(not 0<=value<=1 for value in focus):
        raise ValueError('径向渐变中心需为 0–1 的二维坐标')
    return {'stops':stops,'path':'circle','focus':focus}

def fill_node(fill):
    if fill is None: return el('noFill')
    if isinstance(fill,dict):
        f=el('gradFill',rotWithShape='1'); gs=el('gsLst'); f.append(gs)
        stops=sorted(fill['stops'],key=lambda x:x[0])
        if len(stops)<2 or any(not 0<=s[0]<=100 for s in stops): raise ValueError('渐变需至少两站且位于0–100')
        for pos,h,alpha in stops:
            s=el('gs',pos=round(pos*1000)); s.append(color(h,alpha)); gs.append(s)
        if fill.get('path')=='circle':
            path=el('path',path='circle'); x,y=fill['focus']
            path.append(el('fillToRect',l=round(x*100000),t=round(y*100000),
                           r=round((1-x)*100000),b=round((1-y)*100000)))
            f.append(path)
        else:
            f.append(el('lin',ang=round(fill.get('angle',0)%360*60000),scaled='0'))
        return f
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
        text_rotation=0, text_alignment=None, runs=None,
    ):
        from pptx.enum.text import PP_ALIGN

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
        if any(has_scripts(entry['text']) or '_{' in entry['text'] or '^{' in entry['text']
               for entry in entries):
            normalize_runs(shape._element, braced=True)
        self._finish_text(shape, font_name or any(entry.get('font_name') for entry in runs or ()))
        if text_alignment is not None:
            from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
            frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
            frame.auto_size = MSO_AUTO_SIZE.NONE
            frame.word_wrap = False
            frame.vertical_anchor = MSO_ANCHOR.BOTTOM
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

    def save(self,path,overwrite=False):
        """Save to a new file unless replacing an output was explicitly requested."""
        self.presentation.core_properties.modified=datetime.now(timezone.utc)
        from office_output import save
        for part in self.presentation.part.package.iter_parts():
            if hasattr(part, '_element') and str(part.partname).startswith('/ppt/'):
                normalize_runs(part._element)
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
