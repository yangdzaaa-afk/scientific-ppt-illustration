# SPDX-License-Identifier: MIT
"""Bind one explicit adjacent sibling paint-order edit in saved ordinary artwork."""
from hashlib import sha256
from pathlib import Path
import re

from named_native_grouping import Q, PAGE, PREFIX

HELP = "Specify one saved PPTX, slide, a quoted native shape (and its parent group if nested), and forward/backward one layer."
BOUNDARY = "One adjacent swap in the existing parent, saved as a new deck. No translation, redesign, inferred depth, change to object content, or source regeneration."
_ZH = re.compile(PREFIX + PAGE + r'(?:组\s*(' + Q + r')\s*(?:里|内|中)(?:的)?\s*)?'
                 + r'(?:原生)?(?:形状|图形)\s*(' + Q + r')\s*(?:向)?(前|后)移(?:动)?\s*(?:一|1)\s*层'
                 + r'(?:\s*[，,]\s*(?:其他对象和位置不变|位置和颜色不变|只改变该组内的层叠顺序|恢复原来的层次))?\s*[。.]?')
_EN = re.compile(r'(?:please\s+)?move\s+(?:the\s+)?shape\s+(' + Q + r')'
                 + r'(?:\s+inside\s+(?:the\s+)?group\s+(' + Q + r'))?\s+on\s+slide\s+([1-9]\d{0,3})'
                 + r'\s+(forward|backward)\s+(?:one|1)\s+layer'
                 + r'(?:(?:\.\s+|,\s*)(?:keep all other objects and positions unchanged|change only the order within that group|leaving its position and colou?r unchanged)|\s+to restore the original stacking)?\.?', re.I)

def requested(text):
    # Do not turn an instruction quoted as label text, a direction in mm, or a
    # generic request for an inferred foreground into a saved-object operation.
    if len(text)>8192:return None
    masked = re.sub(Q, '#', text)
    if not re.search(r'(?:[前后]移(?:动)?\s*(?:一|1)\s*层|(?:forward|backward)\s+(?:one|1)\s+layer\b)', masked, re.I):
        return None
    if not re.search(r'形状|图形|\bshape\b', masked, re.I):return None
    if '#' not in masked and not re.search(r'第\s*\d+\s*页|\bslide\s+\d+', masked, re.I):return None
    text=text.strip(); m=_ZH.fullmatch(text)
    if m:
        page,group,shape,direction=m.groups();order='forward' if direction=='前' else 'backward'
    else:
        m=_EN.fullmatch(text)
        if not m:return {'issue':HELP}
        shape,group,page,direction=m.groups();order=direction.lower()
    return {'slide':int(page),'shape':shape[1:-1],'z_order':order,
            **({'within_group':group[1:-1]} if group else {})}


def bind(source, edit):
    from edit_native import N, IDENTITY_PATHS, _SlideIndex, _identity, _metadata, _local, _patch_input
    if edit.get('issue'):raise ValueError(edit['issue'])
    if (set(edit)-{'slide','shape','within_group','z_order'} or type(edit.get('slide')) is not int
            or edit['slide']<1 or edit.get('z_order') not in ('forward','backward')
            or any(not isinstance(name,str) or not name.strip() or len(name)>128
                   for name in [edit.get('shape')]+([edit['within_group']] if 'within_group' in edit else []))):
        raise ValueError(HELP)
    data=Path(source).read_bytes()
    _,pages=_patch_input(data,[{'slide':edit['slide']}]);root=pages[0][2]
    tree=root.find('p:cSld/p:spTree',N)
    if (tree is None or root.get('show','1') not in ('1','true') or root.find('p:timing',N) is not None
            or tree.find('.//{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent') is not None):
        raise ValueError('Requires a visible static slide with an unambiguous native drawing tree')
    idx=_SlideIndex(root)
    ids=[int(n.get('id')) for n in tree.iter('{'+N['p']+'}cNvPr')]
    if len(ids)!=len(set(ids)):raise ValueError('Ambiguous native shape IDs')
    def named(key, scope=None):
        nodes=[n for n,_ in idx.names.get(key,()) if scope is None or n.getparent() is scope]
        if len(nodes)!=1:raise ValueError('No unique saved object with that name in the specified scope: '+key)
        return nodes[0]
    group=edit.get('within_group')
    parent=named(group) if group else tree
    if group and _local(parent)!='grpSp':raise ValueError('The named parent must be a saved native group')
    target=named(edit['shape'], parent if group else None)
    if target.getparent() is not parent:raise ValueError('For a nested shape name its direct parent group')
    siblings=[]
    for child in parent:
        if not isinstance(child.tag,str):continue
        kind=_local(child)
        if child.tag=='{'+N['p']+'}'+kind:
            if kind in ('nvGrpSpPr','grpSpPr','extLst'):continue
            if kind in IDENTITY_PATHS and _identity(child) is not None:
                siblings.append(child);continue
        raise ValueError('Unsupported sibling drawing; the next native layer cannot be certified')
    i=siblings.index(target);j=i+(1 if edit['z_order']=='forward' else -1)
    if not 0<=j<len(siblings):raise ValueError('Already at this parent’s stack boundary; no adjacent object')
    other=siblings[j]
    if any(_local(n)!='sp' for n in (target,other)):
        raise ValueError('Only an adjacent pair of ordinary native shapes; no implicit picture, chart, group or connector edit')
    # Inspect each affected owner, not unrelated members of an ancestor group.
    for n in (target,other,*target.iterancestors('{'+N['p']+'}grpSp')):
        ident=_identity(n);nv=ident.getparent()
        if (ident.get('hidden','0') not in ('0','false') or nv.find('.//p:ph',N) is not None
                or nv.xpath('.//*[@noSelect and not(@noSelect="0" or @noSelect="false")] | '
                            './/*[@noMove and not(@noMove="0" or @noMove="false")]')
                or _metadata(ident).keys()-{'id','role'}
                or ident.xpath('a:extLst/a:ext[@uri="urn:scientific-ppt-illustration:native-sphere-paint:v1"]',namespaces=N)):
            raise ValueError('Hidden, locked, placeholder or source-bound artwork: use its specific workflow')
    ident=_identity(target);peer=_identity(other);sid=int(ident.get('id'))
    return {'parameters':dict(edit),'source_sha256':sha256(data).hexdigest(),
            'shape_id':sid,'crossed_shape':{'shape_id':int(peer.get('id')),'name':peer.get('name')},
            'parent_group_id':int(_identity(parent).get('id')) if group else None,
            'from_back_to_front_position':i+1,'to_back_to_front_position':j+1,
            'operations':[{'slide':edit['slide'],'shape_id':sid,'z_order':edit['z_order']}]}
