# SPDX-License-Identifier: MIT
"""Bind one existing native shape's explicit solid RGB, never convert its paint."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re


def requested_fill(text):
    match=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:第([1-9]\d{0,3})页(?:的)?)?\s*形状\s*'
                       r'(?:(?:名为|名称为|语义ID为)?\s*[“"]([^”"\r\n]{1,128})[”"])?\s*(?:的)?'
                       r'(?:填充颜色|填充色|填色)\s*(?:改为|改成|设为|换成)\s*#([0-9a-fA-F]{6})'
                       r'(?:\s*[，,]\s*(?:保留原透明度|保持透明度不变))?\s*[。.]?\s*',text,re.I)
    return ({'slide':int(match[1]) if match[1] else None,'shape':match[2],'fill_rgb':match[3].upper()}
            if match else None)


def bind_saved_fill(source,edit):
    from lxml import etree as E
    from edit_native import N,_SlideIndex,_patch_input,_identity,_local,_edit
    page,name=edit['slide'],edit['shape']
    if not page or not name:raise ValueError('Specify one slide and one quoted native shape name or semantic ID')
    data=Path(source).read_bytes();_,pages=_patch_input(data,[{'slide':page}]);root=pages[0][2]
    idx=_SlideIndex(root);hits={node:row for key in ('name','semantic_id') for row,node in idx.candidates({key:name})}
    if len(hits)!=1:raise ValueError('No unique shape name/semantic ID on the selected slide')
    node,row=next(iter(hits.items()))
    if row['type']!='sp' or row['text'] or len(idx.ids.get(row['shape_id'],()))!=1:
        raise ValueError('Select one native drawing shape, not a group, text label, connector, chart or picture')
    nv=node.find('p:nvSpPr/p:cNvSpPr',N)
    if (nv is None or nv.get('txBox','0') not in ('0','false') or node.find('p:nvSpPr/p:nvPr/p:ph',N) is not None
            or root.get('show','1') not in ('1','true') or any(
                _identity(n).get('hidden','0') not in ('0','false') for n in (node,*node.iterancestors())
                if _local(n) in ('sp','grpSp') and _identity(n) is not None)):
        raise ValueError('Hidden, text-box or placeholder targets are not a visible native shape fill')
    sp=node.find('p:spPr',N);preset=sp.find('a:prstGeom',N) if sp is not None else None
    paths=sp.findall('a:custGeom/a:pathLst/a:path',N) if sp is not None else []
    def closed(p):
        opened=False;count=0
        for part in p:
            kind=_local(part)
            if kind=='moveTo' and not opened:opened=True
            elif kind=='close' and opened:opened=False;count+=1
            elif not opened or kind not in ('lnTo','arcTo','quadBezTo','cubicBezTo'):return False
        return bool(count) and not opened and p.get('fill')!='none'
    simple_presets={'rect','roundRect','ellipse','triangle','rtTriangle','diamond','hexagon','trapezoid','parallelogram'}
    if (not row['bounds_emu'] or min(row['bounds_emu'][2:])<=0 or (preset is not None)==bool(paths)
            or (preset is not None and preset.get('prst') not in simple_presets) or not all(closed(p) for p in paths)
            or sp.find('a:sp3d',N) is not None or sp.find('a:scene3d',N) is not None):
        raise ValueError('An existing filled preset or explicitly closed native shape path is required')
    summary=row['fill']
    if not summary['locally_editable_rgb']:
        raise ValueError('Use a shape with explicit solid RGB; do not flatten theme, gradient, inherited or picture paint')
    paint=sp.find('a:solidFill/a:srgbClr',N);alpha=100000
    if paint is None:raise ValueError('No explicit RGB colour found')
    if len(paint):
        if (len(paint)!=1 or paint[0].tag!='{'+N['a']+'}alpha' or len(paint[0]) or set(paint[0].attrib)!={'val'}
                or not re.fullmatch(r'[0-9]{1,6}',paint[0].get('val',''))):
            raise ValueError('Complex fill transforms are not a simple RGB-only request')
        alpha=int(paint[0].get('val'))
        if not 0<alpha<=100000:raise ValueError('Invisible or invalid source opacity; no visible fill was bound')
    op={'slide':page,'shape_id':row['shape_id'],'fill_rgb':edit['fill_rgb']}
    check=deepcopy(node);_edit(check,row,op)
    colour=check.find('p:spPr/a:solidFill/a:srgbClr',N)
    if colour is None or colour.get('val')!=edit['fill_rgb']:raise ValueError('Bound fill RGB was not retained in native preflight')
    colour.set('val',summary['rgb'])
    if E.tostring(check,method='c14n')!=E.tostring(deepcopy(node),method='c14n'):
        raise ValueError('The native editor would change more than the existing RGB value')
    return {'operations':[op],'source_sha256':sha256(data).hexdigest(),'parameters':dict(edit),'target_count':1,
            'targets':[{'shape_id':row['shape_id'],'name':row['name'],'semantic_id':row.get('semantic_id'),
                        'previous_rgb':summary['rgb'],'opacity_percent':alpha/1000,'type':row['type'],
                        'matched_selectors':(['name'] if row['name']==name else [])+(['semantic_id'] if name in row.get('semantic_ids',[]) else [])}]}

def equivalent_explicit(operations,binding):
    """Allow a caller supplying the same one bound selector and pigment, not another edit."""
    from edit_native import _rgb
    if not (isinstance(operations,list) and len(operations)==1 and isinstance(operations[0],dict) and binding):
        return False
    op=operations[0];edit=binding['parameters'];t=binding['targets'][0]
    if type(op.get('slide')) is not int or op['slide']!=edit['slide']:return False
    try:colour=_rgb(op.get('fill_rgb'),'fill_rgb')
    except ValueError:return False
    if colour!=edit['fill_rgb']:return False
    return any(set(op)=={'slide','fill_rgb',key} and op[key]==edit['shape'] for key in t['matched_selectors'])
