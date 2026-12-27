# SPDX-License-Identifier: MIT
"""Local saved line weight only for an existing explicitly named visible mesh edge."""
from hashlib import sha256
from pathlib import Path
import math
import re
from named_native_grouping import Q,PAGE,PREFIX

BOUNDARY='One existing native source-edge stroke width only. Preserve the already clipped open path and other components, not a mesh/camera/visibility or hidden-geometry reconstruction. Finite wider ink can extend either side of the same segments.'
HELP='Specify one saved PPTX, slide, quoted visible mesh edge name, and distinct current and replacement point widths.'
VAL=r'([0-9]{1,2}(?:\.[0-9]{1,3})?)\s*(?:pt|磅)'
ZH=PREFIX+PAGE+r'(?:原生)?可见棱线\s*('+Q+r')\s*(?:的)?线宽\s*(?:从|由)\s*'+VAL+r'\s*(?:改为|改成|改回)\s*'+VAL+r'(?:[，,]\s*(?:其他对象保持不变|只改这条现有原生边界线[，,]\s*保留源物理棱、可见段和其余对象))?'
EN=r'(?:please\s+)?on slide ([1-9][0-9]{0,3})\s*,?\s*(?:change|restore) (?:only )?the line width of (?:the )?visible mesh edge\s+('+Q+r')\s+from\s+'+VAL+r'\s+(?:back )?to\s+'+VAL+r'(?:\.?\s*(?:keep the same source edge, visible intervals, geometry and other objects|without changing anything else))?'
def requested(text):
    if not isinstance(text,str) or len(text)>4096:return None
    if not ('可见棱线' in text or 'visible mesh edge' in text.lower()):return None
    mask=re.sub(r'“[^“”\r\n]*”|"[^"\r\n]*"','#',text)
    if not re.search(r'(?:可见棱线|visible mesh edge)\s*#',mask,re.I):return None
    t=text.strip().rstrip('。.')
    m=re.fullmatch(ZH,t,re.I) or re.fullmatch(EN,t,re.I)
    if not m:return {'issue':HELP}
    page,name,old,new=m.groups();old,new=float(old),float(new)
    if old==new or not (.1<=old<=36 and .1<=new<=36):return {'issue':HELP}
    return {'slide':int(page),'edge':name[1:-1],'old_width_pt':old,'line_pt':new}

def _intervals(node,meta):
    from edit_native import N
    seg=meta.get('visible_intervals')
    paths=node.findall('p:spPr/a:custGeom/a:pathLst/a:path',N)
    if not isinstance(seg,list) or not 1<=len(seg)<=256 or len(paths)!=1 or len(paths[0])!=2*len(seg):
        raise ValueError('Expected one open native path with its declared visible intervals')
    xy=[];ts=[];prev=-1
    for i,pair in enumerate(seg):
        if not isinstance(pair,list) or len(pair)!=2 or not all(type(t) in (float,int) and math.isfinite(t) for t in pair) or not (0<=pair[0]<pair[1]<=1 and prev<pair[0]):
            raise ValueError('Invalid saved source-edge visibility intervals')
        prev=pair[1]
        for j,kind in enumerate(('moveTo','lnTo')):
            op=paths[0][2*i+j];pts=op.findall('a:pt',N)
            if op.tag!='{'+N['a']+'}'+kind or len(op)!=1 or len(pts)!=1:raise ValueError('Not the declared straight visible segments')
            xy.append(tuple(int(pts[0].get(c,'')) for c in ('x','y')));ts.append(pair[j])
    # Quantization to 1/1000 logical px: accept rounding but not a stale/edited
    # path across an occlusion gap. Do not infer endpoints outside this path.
    dt=ts[-1]-ts[0]
    if xy[0]==xy[-1] or any(abs(p[c]-(xy[0][c]+(xy[-1][c]-xy[0][c])*(t-ts[0])/dt))>2 for p,t in zip(xy,ts) for c in (0,1)):
        raise ValueError('Saved subpaths no longer match their visible-edge intervals')
    return seg

def bind(source,edit):
    from edit_native import N,_patch_input,_SlideIndex,_identity,_metadata
    from named_label_move import _guard_extensions
    raw=Path(source).read_bytes();page,name=edit['slide'],edit['edge']
    _,pages=_patch_input(raw,[{'slide':page}]);root=pages[0][2];idx=_SlideIndex(root)
    hits=list(idx.candidates({'name':name}))
    if len(hits)!=1:raise ValueError('Need one exact visible source-edge name on the specified slide')
    row,node=hits[0];parent=node.getparent();groups=list(node.iterancestors('{'+N['p']+'}grpSp'))
    if row['type']!='sp' or row['text'] or len(idx.ids[row['shape_id']])!=1 or not groups or parent is not groups[0]:
        raise ValueError('Select an existing native source edge within its mesh group')
    owner=_metadata(_identity(parent));meta=_metadata(_identity(node));addr=meta.get('opaque_visibility_source')
    if (owner.get('scene_type')!='mesh_scene' or not re.fullmatch('[a-f0-9]{64}',str(owner.get('source_sha256',''))) or
            meta.get('role')!='visible_source_edge' or not isinstance(addr,list) or len(addr)!=3 or
            not isinstance(addr[0],str) or any(type(v) is not int for v in addr[1:]) or not 0<=addr[1]<addr[2] or
            name!=f"{owner.get('scene_id')} / {addr[0]} / edge {addr[1]}-{addr[2]}"):
        raise ValueError('No matching saved source mesh edge; do not guess from its name or appearance')
    if sum(_metadata(_identity(n)).get('opaque_visibility_source')==addr for n in parent.findall('p:sp',N))!=1:
        raise ValueError('Duplicate source edge address')
    if (root.get('show','1') not in ('1','true') or root.find('p:timing',N) is not None or
            root.find('.//{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent') is not None or
            node.find('p:nvSpPr/p:nvPr/p:ph',N) is not None or node.xpath('.//a:hlinkClick|.//a:hlinkMouseOver',namespaces=N) or
            any(_identity(n).get('hidden','0') not in ('0','false') or _identity(n).getparent().xpath('.//*[@noSelect="1" or @noSelect="true" or @noChangeShapeType="1" or @noChangeShapeType="true"]') for n in [node,*groups])):
        raise ValueError('Unqualified source edge: hidden, alternate, placeholder, linked, animated or locked')
    for g in groups:
        x=g.find('p:grpSpPr/a:xfrm',N)
        if x is None or x.find('a:ext',N) is None or x.find('a:chExt',N) is None or dict(x.find('a:ext',N).attrib)!=dict(x.find('a:chExt',N).attrib):
            raise ValueError('Scaled or unresolved group; native width may not match its displayed units')
    _guard_extensions(node)
    lines=node.findall('p:spPr/a:ln',N)
    if len(lines)!=1 or node.find('p:spPr/a:noFill',N) is None:raise ValueError('Expected one unfilled open source edge')
    ln=lines[0];color=ln.find('a:solidFill/a:srgbClr',N)
    if (len(ln)!=1 or color is None or len(color) or len(ln[0])!=1 or not re.fullmatch('[a-fA-F0-9]{6}',color.get('val','')) or
            not ln.get('w','').isdigit() or int(ln.get('w'))!=round(edit['old_width_pt']*12700)):
        raise ValueError('Expected the stated original width on one existing simple opaque stroke')
    intervals=_intervals(node,meta)
    target={'name':name,'shape_id':row['shape_id'],'source_edge':addr,'visible_intervals':intervals,'source_scene_sha256':owner['source_sha256'],
            'old_width_pt':int(ln.get('w'))/12700,'new_width_pt':edit['line_pt']}
    op={'slide':page,'shape_id':row['shape_id'],'line_pt':edit['line_pt']}
    return {'source_sha256':sha256(raw).hexdigest(),'parameters':dict(edit),'target_count':1,'targets':[target],'operations':[op]}
