# SPDX-License-Identifier: MIT
"""Resolve one saved native fill through a named parent, not by visual similarity."""
import re

from named_native_grouping import Q,PAGE,PREFIX

HELP='只指定一个已保存 PPTX 的页码、带引号的唯一父组、组内一个带引号的实色形状及一个 #RRGGBB；不按位置、颜色或多个实例猜选。'
ONE_FILE='请只提供一份已有原生 PPTX，再按组和形状原名选定一处填充。'
_GROUP=r'(?:原生)?(?:组|组合)'
_INSIDE=r'\s*(?:里|内|中)(?:的)?\s*(?:形状|图形)\s*'
_COLOR=r'\s*(?:的)?(?:填充颜色|填充色|填色)\s*(?:改为|改成|设为|换成)\s*#([0-9A-Fa-f]{6})'
_KEEP=r'(?:\s*[，,]\s*(?:保留原透明度|保持透明度不变|(?:其他|其余)对象(?:保持)?不变))?\s*[。.]?\s*'

def requested(text):
    if isinstance(text,str) and '根' in text and '第' in text:
        from ruled_ordinal_fill import requested as ordinal
        if note:=ordinal(text):return note
    if not isinstance(text,str) or '组' not in text or not ('形状' in text or '图形' in text):
        return None
    # A quoted instruction inside a label is content, not an edit selector.
    masked=re.sub(Q,'~',text)
    signatures=(r'(?:'+_GROUP+r'\s*~|~\s*'+_GROUP+r')',
                r'第\s*\d+\s*页(?:的)?\s*(?:'+_GROUP+r'\s*[^，,。;；\n]{0,128}|[A-Za-z_][\w.:-]{0,127}\s*'+_GROUP+r')')
    if (not any(re.search(sig+_INSIDE,masked) for sig in signatures)
            or not re.search(r'填充色|填充颜色|填色',masked)):
        return None
    if len(text)<=4096:
        for group in (_GROUP+r'\s*('+Q+')',r'('+Q+r')\s*'+_GROUP):
            m=re.fullmatch(PREFIX+PAGE+group+_INSIDE+r'('+Q+')'+_COLOR+_KEEP,text,re.I)
            if m:
                return {'slide':int(m[1]),'within_group':m[2][1:-1],
                        'shape':m[3][1:-1],'fill_rgb':m[4].upper()}
    return {'within_group':None,'issue':HELP}


def _names(node):
    from edit_native import _identity,_metadata,_semantic_ids
    ident=_identity(node); meta=_metadata(ident)
    names={ident.get('name'),*_semantic_ids(meta)}
    source=meta.get('metadata')
    # Accept the author's bare ID only when it is actually stored as SVG
    # provenance, not by stripping the prefix from arbitrary semantic text.
    if meta.get('scene_id') and isinstance(source,dict) and source.get('source_tag'):
        raw=source.get('source_id')
        if isinstance(raw,str) and raw.strip():names.add(raw)
    return names


def resolve(index,root,group,leaf):
    from edit_native import N,_identity,_local,_shape_row,_metadata
    if any(not isinstance(n,str) or not n.strip() or len(n)>128 for n in (group,leaf)):
        raise ValueError(HELP)
    tree=root.find('p:cSld/p:spTree',N)
    if tree is None or tree.xpath('.//mc:AlternateContent',namespaces={'mc':'http://schemas.openxmlformats.org/markup-compatibility/2006'}):
        raise ValueError('Alternate or missing saved shape tree; cannot certify parent/member uniqueness')
    scopes=[node for node,_ in index.entries if group in _names(node)]
    if len(scopes)!=1 or _local(scopes[0])!='grpSp':
        raise ValueError('No unique saved native parent group matches: '+group)
    parent=scopes[0]; ident=_identity(parent); gid=int(ident.get('id'))
    if len(index.ids.get(gid,()))!=1:
        raise ValueError('Ambiguous saved numeric parent group ID')
    # Test the actual XML ancestry, not the name of the nearest group, the
    # shared definition's ID, or a loosely matching textual path.
    tag='{'+N['p']+'}grpSp'
    entries=[(n,anc) for n,anc in index.entries
             if parent in n.iterancestors(tag) and leaf in _names(n)]
    if len(entries)!=1:
        raise ValueError(f'No unique native descendant {leaf!r} inside group {group!r}')
    node,anc=entries[0]
    try:row,_=_shape_row(node,anc)
    except (ValueError,TypeError) as exc:raise ValueError('Malformed descendant native geometry or paint') from exc
    # Existing authored material owners manage their own paint recipes.
    for n in (node,*node.iterancestors(tag)):
        if (str(_metadata(_identity(n)).get('kind','')).startswith('sphere_material') or n.xpath(
                './*/p:cNvPr/a:extLst/a:ext[@uri="urn:scientific-ppt-illustration:native-sphere-paint:v1"]',namespaces=N)):
            raise ValueError('Use the material owner edit for this shape rather than changing one paint')
    scope={'requested_group':group,'group_shape_id':gid,'group_name':ident.get('name'),
           'requested_shape':leaf,'descendant_depth':list(node.iterancestors(tag)).index(parent)+1}
    return row,node,scope


def execution_request(text,source):
    """A legitimate edit + print has the complete two-clause text in the manifest."""
    request=requested(text)
    if request and request.get('issue') and re.search(r'导出|输出|另存|export|print',text,re.I):
        from scientific_ppt import _chain_parts
        from saved_figure_print import followup_binding
        parts=_chain_parts(text)
        if len(parts)==2:
            first=requested(parts[0])
            if first and not first.get('issue') and 'options' in followup_binding(parts[1],source):
                return first
    return request
