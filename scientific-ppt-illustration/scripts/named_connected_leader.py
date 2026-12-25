# SPDX-License-Identifier: MIT
"""Qualify a single existing straight leader before delegating to native move_connected."""
from copy import deepcopy


def preview(root,label,row,index,op):
    from edit_native import N,_identity,_shape_row
    from figure_geometry import move_connected
    from named_label_move import _guard_links,_guard_extensions
    sid=row['shape_id']
    refs=[]
    for r in root.xpath('.//a:stCxn|.//a:endCxn',namespaces=N):
        try:target=int(r.get('id',''))
        except ValueError:continue
        if target==sid:refs.append(r)
    if len(refs)!=1:raise ValueError('Require exactly one attached native straight leader, not zero, several, or a self-loop')
    line=next(refs[0].iterancestors('{'+N['p']+'}cxnSp'),None)
    if (line is None or line.getparent() is not label.getparent()
            or refs[0].getparent() is not line.find('p:nvCxnSpPr/p:cNvCxnSpPr',N)):
        raise ValueError('The attached leader must be a native connector in the same slide frame')
    line_row,_=_shape_row(line,[])
    _guard_extensions(line)
    stroke=line.find('p:spPr/a:ln',N)
    if (_identity(line).get('hidden','0') not in ('0','false')
            or line.find('p:spPr/a:prstGeom',N) is None
            or line.find('p:spPr/a:prstGeom',N).get('prst') not in ('line','straightConnector1')
            or line.find('p:spPr/a:custGeom',N) is not None or line.find('p:spPr/a:ln/a:noFill',N) is not None
            or (stroke is not None and (int(stroke.get('w','1'))<=0 or stroke.xpath('.//a:alpha[@val="0"]',namespaces=N)))
            or line.xpath('.//a:hlinkClick|.//a:hlinkMouseOver|.//p:custDataLst|.//*[@noSelect="true" or @noSelect="1"]',namespaces=N)):
        raise ValueError('Choose an ordinary straight leader, without explicit hidden state, hyperlink or locks')
    _guard_links(root,line,line_row,index)  # also guard inbound metadata, timing and attached lines on the leader
    xf=line.find('p:spPr/a:xfrm',N)
    if xf is None:raise ValueError('Missing native connector transform')
    old=deepcopy(xf)
    report=move_connected(root,op['slide'],op['move_connected'])
    if len(report['moves'])!=1 or len(report['connectors'])!=1:raise ValueError('Connected edit is not isolated')
    info=report['connectors'][0];delta=report['moves'][0]['delta_parent_emu']
    if info['shape_id']!=line_row['shape_id'] or not all(info['attachments']):
        raise ValueError('Both ends must already have native attachment sites; do not guess a free endpoint')
    # Low-level refresh recomputes both sites. Here an out-of-date far end, or
    # a previously hand-displaced near end, must not be silently corrected.
    for i,(before,after,attachment) in enumerate(zip(info['before_emu'],info['after_emu'],info['attachments'])):
        expected=tuple(a+(b if attachment['shape_id']==sid else 0) for a,b in zip(before,delta))
        if tuple(after)!=expected:raise ValueError('Stored leader endpoints differ from the actual sites; review the stale route')
        peer=index.ids.get(attachment['shape_id'],())
        if len(peer)!=1 or not _identity(peer[0][0]).get('name') or _identity(peer[0][0]).get('hidden','0') not in ('0','false'):
            raise ValueError('Leader endpoints must be identifiable non-hidden native shapes')
        attachment['name']=_identity(peer[0][0]).get('name')
        if attachment['shape_id']==sid:info['moving_end']=('start','end')[i]
    # Roll back only coordinates/flips in the in-memory preflight. The caller
    # restores the label offset and checks the entire slide XML, including
    # original endpoint references, geometry, other shapes and formatting.
    for key in ('flipH','flipV'):
        if key in old.attrib:xf.set(key,old.get(key))
        else:xf.attrib.pop(key,None)
    for tag,keys in [('a:off',('x','y')),('a:ext',('cx','cy'))]:
        for key in keys:xf.find(tag,N).set(key,old.find(tag,N).get(key))
    return info
