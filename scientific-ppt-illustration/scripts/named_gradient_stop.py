# SPDX-License-Identifier: MIT
"""Bind exactly one existing native fill stop, not a material reconstruction or whole fill."""
from copy import deepcopy
from decimal import Decimal
import re

def requested(text):
    if len(text)>1100 or not re.search(r'色标|色站',text):return None
    number=r'[0-9]{1,3}(?:\.[0-9]{1,3})?'
    prop=r'(?P<field>不透明度|透明度|颜色|色值)'
    # Both PowerPoint word orders: “第2个渐变色标” and “渐变填充的第二个色标”.
    select=(r'(?:渐变(?:填充)?(?:中|的|中的)?\s*)?(?:第\s*(?P<index>[0-9]{1,3}|[一二三四五六七八九十]{1,3})\s*(?:个|枚)?|'
            r'(?:在|位于|位置为)?\s*(?P<pos>'+number+r')\s*[%％]\s*(?:位置|处)?(?:的)?)\s*(?:渐变)?(?:色标|色站)')
    pattern=(r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:第\s*(?P<slide>[1-9][0-9]{0,3})\s*页(?:的)?)?\s*(?:形状|图形|对象)\s*(?:名为|名称为|语义ID为)?\s*'
             r'(?:“(?P<name>[^“”"\r\n]{1,128})”|"(?P<name2>[^“”"\r\n]{1,128})")\s*(?:的)?\s*'+select+r'\s*(?:的)?\s*'+prop+
             r'\s*(?:改为|改成|设为|调整为|换成)\s*(?P<val>#[0-9a-fA-F]{6}|'+number+r'\s*[%％])\s*[。.]?\s*')
    m=re.fullmatch(pattern,text)
    if not m:return None
    field={'不透明度':'opacity','透明度':'transparency','颜色':'rgb','色值':'rgb'}[m['field']]
    val=m['val'];rgb=val.startswith('#')
    if rgb!=(field=='rgb'):return None
    # Keep entered decimal percentages and encode them exactly at native 1/1000 percent precision.
    if m['index']:
        n=m['index']
        if n.isascii():index=int(n)
        else:
            digits='一二三四五六七八九'
            if n in list(digits):index=1+digits.index(n)
            elif re.fullmatch('['+digits+']?十['+digits+']?',n):
                a,b=n.split('十');index=10*(1+digits.index(a) if a else 1)+(1+digits.index(b) if b else 0)
            else:return None
        pick={'index':index}
    else:pick={'position_percent':m['pos']}
    return {'slide':int(m['slide']) if m['slide'] else None,'shape':m['name'] or m['name2'],
            'gradient_stop':dict(pick,**{field:val[1:].upper() if rgb else val[:-1].strip()})}

def bind(node,row,edit):
    from lxml import etree as E
    from edit_native import N,_identity,_metadata,_simple_stop_opacity,_edit
    # A local raw replacement cannot keep a different owner's replay contract valid.
    for shape in (node,*node.iterancestors()):
        if shape.tag not in ('{'+N['p']+'}sp','{'+N['p']+'}grpSp'):continue
        ident=_identity(shape);meta=_metadata(ident) if ident is not None else {}
        if (str(meta.get('kind','')).startswith('sphere_material') or shape.xpath(
                './*/p:cNvPr/a:extLst/a:ext[@uri="urn:scientific-ppt-illustration:native-sphere-paint:v1"]',namespaces=N)):
            raise ValueError('A sphere material owner binds these stops; use its own edit path rather than breaking the material recipe')
    if row['fill']['type']!='gradFill':raise ValueError('Select a shape with an explicit native gradient fill, not a flat or inherited paint')
    grad=node.find('p:spPr/a:gradFill',N);lst=grad.findall('a:gsLst',N);geometry=[g for g in grad if g.tag in ('{'+N['a']+'}lin','{'+N['a']+'}path')]
    if len(lst)!=1 or len(geometry)!=1 or not 2<=len(lst[0])<=256:raise ValueError('Need one explicit bounded native gradient and stop list')
    positions=[]
    for stop in lst[0]:
        pos=stop.get('pos','')
        if stop.tag!='{'+N['a']+'}gs' or not re.fullmatch(r'[0-9]{1,6}',pos) or int(pos)>100000 or (positions and int(pos)<=positions[-1]):
            raise ValueError('Native gradient stops must have unique strictly ordered positions, not coincident or reversed stops')
        positions.append(int(pos))
    spec=edit['gradient_stop']
    def units(key):
        x=Decimal(spec[key])*1000
        if not 0<=x<=100000 or x!=int(x):raise ValueError('Percentage must be between 0 and 100 at native precision')
        return int(x)
    if 'index' in spec:i=spec['index']-1
    else:
        pos=units('position_percent')
        if pos not in positions:raise ValueError('No stop exists at that exact position; do not choose the nearest stop or insert one')
        i=positions.index(pos)
    if not 0<=i<len(positions):raise ValueError('Selected one-based native gradient stop index does not exist')
    stop=lst[0][i];orig=_simple_stop_opacity(stop)
    if orig is None or set(stop[0].attrib)!={'val'}:raise ValueError('Selected stop requires explicit RGB and at most one literal alpha; do not flatten a transformed or theme color')
    before=stop[0].get('val');alpha=round(orig*1000)
    if 'rgb' in spec:
        wanted=spec['rgb']
        if alpha==0:raise ValueError('Selected stop is fully transparent; recoloring it alone would not demonstrate a visible pigment change')
        if before.upper()==wanted:raise ValueError('Selected gradient stop already has this RGB')
        entry={'index':i+1,'rgb':wanted}
    else:
        nxt=units('opacity') if 'opacity' in spec else 100000-units('transparency')
        if nxt==alpha:raise ValueError('Selected gradient stop already has this opacity')
        entry={'index':i+1,'opacity':nxt/1000}
    op={'slide':edit['slide'],'shape_id':row['shape_id'],'gradient_stops':[entry]}
    # Compare the editor's real preflight against an independent exact single-field replacement.
    control=deepcopy(node);actual=deepcopy(node);c=control.find('p:spPr/a:gradFill/a:gsLst',N)[i][0]
    if 'rgb' in entry:c.set('val',entry['rgb'])
    elif len(c):c[0].set('val',str(nxt))
    else:E.SubElement(c,'{'+N['a']+'}alpha',val=str(nxt))
    _edit(actual,row,op)
    if E.tostring(actual,method='c14n')!=E.tostring(control,method='c14n'):raise ValueError('Native preflight differs beyond the requested stop field')
    target={'shape_id':row['shape_id'],'name':row['name'],'semantic_id':row.get('semantic_id'),'stop_index':i+1,
            'position_percent':positions[i]/1000,'stop_count':len(positions),'previous_rgb':before.upper(),'old_opacity_percent':alpha/1000,
            'new_rgb':entry.get('rgb',before.upper()),'new_opacity_percent':entry.get('opacity',alpha/1000)}
    return op,target
