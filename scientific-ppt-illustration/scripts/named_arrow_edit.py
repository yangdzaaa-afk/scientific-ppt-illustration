# SPDX-License-Identifier: MIT
"""Strictly scoped saved-PPTX arrow stroke edits, never arrow inference or rerouting."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re


def requested_edit(text):
    # Consume the whole instruction; quotes in captions, read-only requests,
    # additional actions and hex codes elsewhere are not declarations of scope.
    prefix=(r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:第([1-9]\d{0,3})页(?:的)?)?\s*箭头\s*'
            r'(?:(?:名称为|名为|语义ID为)?\s*[“"]([^”"\n]{1,128})[”"])?\s*(?:的)?')
    verb=r'\s*(?:改成|改为|设为|调整为|换成)\s*'
    for field,prop,val in [('line_rgb',r'(?:线色|线条颜色|描边颜色)',r'#([0-9a-fA-F]{6})'),
                           ('line_pt',r'(?:线宽|线条宽度)',r'(-?\d{1,5}(?:\.\d{1,5})?)\s*(?:pt|磅)')]:
        m=re.fullmatch(prefix+prop+verb+val+r'\s*[。.]?\s*',text,re.I)
        if m:return {'slide':int(m[1]) if m[1] else None,'arrow':m[2],
                     field:m[3].upper() if field=='line_rgb' else float(m[3])}
    return None


def bind_saved_arrow(source,edit):
    """Inspect the actual selected slide; preflight the real edit on a detached copy."""
    from edit_native import N, _edit_line, _identity, _local, _patch_input, _SlideIndex
    if not edit['slide'] or not edit['arrow']:
        raise ValueError('Specify an explicit slide and one quoted native arrow name or semantic ID')
    page=edit['slide'];name=edit['arrow']
    data=Path(source).read_bytes()
    _,pages=_patch_input(data,[{'slide':page}]);_,_,root=pages[0];idx=_SlideIndex(root)
    hits={}
    for key in ('name','semantic_id'):
        for row,node in idx.candidates({key:name}):hits[node]=row
    if len(hits)!=1:raise ValueError('No unique saved arrow matches that name or semantic ID on the specified slide')
    node,row=next(iter(hits.items()))
    if len(idx.ids[row['shape_id']])!=1:raise ValueError('Ambiguous native shape ID; do not edit')
    if root.get('show','1') not in ('1','true') or any(
            _identity(part).get('hidden','0') not in ('0','false') for part in (node,*node.iterancestors())
            if _local(part) in ('sp','cxnSp','grpSp') and _identity(part) is not None):
        raise ValueError('Hidden slide, group or arrow; no visible arrow was bound')
    if row['type'] not in ('sp','cxnSp') or row['text']:
        raise ValueError('Select a native arrow stroke, not a label, group, image or filled arrow icon')
    lines=node.findall('p:spPr/a:ln',N)
    if len(lines)!=1:raise ValueError('A native arrow requires one existing explicit stroke')
    ln=lines[0];markers={};end_tags={'arrow','stealth','triangle'}
    for which in ('headEnd','tailEnd'):
        xs=ln.findall('a:'+which,N)
        if len(xs)>1:raise ValueError('Ambiguous native arrowhead encoding')
        if xs:markers[which]=dict(xs[0].attrib)
    if not any(v.get('type') in end_tags for v in markers.values()):
        raise ValueError('No native directional head/tail marker; do not guess an arrow from appearance or name')
    # An ordinary shape must have an open stroked path (or preset line).
    # A filled arrow icon / outline is a different editable object.
    if row['type']=='sp':
        paths=node.findall('p:spPr/a:custGeom/a:pathLst/a:path',N)
        if (node.find('p:spPr/a:noFill',N) is None or
                (row.get('geometry')!='line' and (len(paths)!=1 or paths[0].find('a:close',N) is not None))):
            raise ValueError('Only an unfilled native open arrow path or connector is supported')
    options=[c for c in ln if c.tag in {'{'+N['a']+'}'+k for k in ('noFill','solidFill','gradFill','pattFill','blipFill','grpFill')}]
    if (len(options)!=1 or options[0].tag!='{'+N['a']+'}solidFill' or len(options[0])!=1 or
            options[0][0].tag!='{'+N['a']+'}srgbClr' or not re.fullmatch('[a-fA-F0-9]{6}',options[0][0].get('val',''))):
        raise ValueError('Arrow stroke must already use explicit solid RGB; theme, gradient and inherited paints are not flattened')
    color=options[0][0]
    if len(color) and (len(color)!=1 or color[0].tag!='{'+N['a']+'}alpha' or len(color[0])
                       or set(color[0].attrib)!={'val'} or not re.fullmatch(r'[0-9]{1,6}',color[0].get('val',''))
                       or not 0<int(color[0].get('val'))<=100000):
        raise ValueError('Transparent or unresolved stroke opacity; no visible arrow was bound')
    if not ln.get('w','').isdigit() or not 0<int(ln.get('w'))<=20116800:
        raise ValueError('Arrow needs an explicit positive original stroke width')
    if 'line_pt' in edit and not .1<=edit['line_pt']<=36:
        raise ValueError('Named scientific arrow width must be between 0.1 and 36 pt')
    refs=[]
    for loc in ('stCxn','endCxn'):
        links=node.findall('p:nvCxnSpPr/p:cNvCxnSpPr/a:'+loc,N)
        if len(links)>1:raise ValueError('Ambiguous attached connector endpoint')
        if links:
            raw=links[0].get('id','')
            if not raw.isdigit() or not links[0].get('idx','').isdigit() or len(idx.ids.get(int(raw),()))!=1:
                raise ValueError('Attached connector has an unresolved endpoint; no change made')
            refs.append({'end':loc,'shape_id':int(raw),'site':links[0].get('idx')})
    field='line_rgb' if 'line_rgb' in edit else 'line_pt';op={'slide':page,'shape_id':row['shape_id'],field:edit[field]}
    _edit_line(deepcopy(node),{field},op)  # same units, range and stroke preconditions as writing the new copy
    target={'shape_id':row['shape_id'],'name':row['name'],'semantic_id':row.get('semantic_id'),'type':row['type'],
            'arrowheads':markers,'connection_sites':refs,'original_line':row['line'],
            'original_opacity_percent':int(color[0].get('val'))/1000 if len(color) else 100}
    return {'operations':[op],'source_sha256':sha256(data).hexdigest(),'parameters':dict(edit),
            'targets':[target],'target_count':1}
