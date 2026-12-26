# SPDX-License-Identifier: MIT
"""Materialize the qualified effective slide background at *panel* scope, not as a page fill.
Donor masters/layouts are not copied. The grid has already checked the shared theme and map.
"""
from copy import deepcopy
from hashlib import sha256
import json,re
from lxml import etree as E
from origin_package import A,P
from edit_native import _identity,_metadata,set_semantic_metadata
from native_panel_charts import _theme_info,same_theme

def key(n):
    return [n.tag,sorted(n.attrib.items()),[key(c) for c in n if isinstance(c.tag,str)]]

def digest(n):
    return sha256(json.dumps(key(n),separators=(',',':')).encode()).hexdigest()

def bad(reason):
    raise ValueError('Panel background: '+reason+'; use a reviewed native background shape instead')

def effective(slide):
    for owner,obj in (('slide',slide),('layout',slide.slide_layout),('master',slide.slide_layout.slide_master)):
        elements=obj._element.findall(P+'cSld/'+P+'bg')
        if len(elements)>1:bad('ambiguous '+owner+' backgrounds')
        if elements:return owner,elements[0]
    return None,None

def opaque(color):
    val=color.get('val')
    if set(color.attrib)!={'val'}:bad('unexpected color attributes')
    if color.tag==A+'srgbClr':
        if not re.fullmatch('[0-9a-fA-F]{6}',val or ''):bad('invalid sRGB color')
    elif color.tag==A+'schemeClr':
        if val not in {'bg1','bg2','tx1','tx2','dk1','dk2','lt1','lt2','hlink','folHlink',*(f'accent{i}' for i in range(1,7))}:bad('unknown theme color')
    else:bad('unqualified color type')
    for m in color:
        t=m.tag
        if (t not in {A+s for s in ('tint','shade','lumMod','lumOff','satMod','satOff','alpha')} or
            set(m.attrib)!={'val'} or len(m) or not re.fullmatch(r'-?\d{1,7}',m.get('val',''))):bad('unqualified color modifier')
        n=int(m.get('val'))
        if t==A+'alpha' and n!=100000:bad('translucent backdrop has no qualified page compositing ground')
        if not (-100000 if t in (A+'lumOff',A+'satOff') else 0)<=n<=100000:bad('out-of-range color modifier')

def qualify(f):
    if f.tag==A+'solidFill':
        if f.attrib or len(f)!=1:bad('invalid solid fill')
        opaque(f[0]);return 'solid'
    if f.tag!=A+'gradFill':bad('only opaque solid and linear-gradient backgrounds are qualified')
    if (set(f.attrib)-{'rotWithShape','flip'} or f.get('rotWithShape','1') not in ('1','0','true','false') or f.get('flip','none')!='none'
        or [e.tag for e in f] not in ([A+'gsLst',A+'lin'],[A+'gsLst',A+'lin',A+'tileRect'])):bad('unqualified gradient geometry')
    stops,lin=f[:2]
    if stops.attrib or not 2<=len(stops)<=32 or set(lin.attrib)-{'ang','scaled'} or len(lin) or lin.get('scaled','1') not in ('1','0','true','false') or not re.fullmatch(r'\d{1,8}',lin.get('ang','0')) or int(lin.get('ang','0'))>=21600000:bad('invalid linear gradient')
    if len(f)==3 and (len(f[2]) or set(f[2].attrib)-{'l','r','t','b'} or any(v!='0' for v in f[2].attrib.values())):bad('tiled gradient region is not the panel viewport')
    positions=[]
    for s in stops:
        if s.tag!=A+'gs' or set(s.attrib)!={'pos'} or not re.fullmatch(r'\d{1,6}',s.get('pos','')) or len(s)!=1:bad('invalid gradient stop')
        positions.append(int(s.get('pos')));opaque(s[0])
    if positions[0]!=0 or positions[-1]!=100000 or any(a>=b for a,b in zip(positions,positions[1:])):bad('need ordered finite gradient stops including both endpoints')
    return 'linear_gradient'

def fill_for(original,bg):
    if (set(bg.attrib)-{'bwMode'} or bg.get('bwMode','white') not in ('white','auto') or len(bg)!=1):
        bad('unqualified background mode or contents')
    n=bg[0]
    if n.tag==P+'bgPr':
        if set(n.attrib)-{'shadeToTitle'} or n.get('shadeToTitle','0') not in ('0','false'):bad('title-dependent background')
        if len(n) not in (1,2) or (len(n)==2 and (n[1].tag!=A+'effectLst' or len(n[1]) or n[1].attrib)):bad('unqualified background effects')
        f=deepcopy(n[0])
    elif n.tag==P+'bgRef':
        if set(n.attrib)!={'idx'} or not re.fullmatch(r'[0-9]{1,6}',n.get('idx','')) or len(n)!=1:bad('invalid theme fill reference')
        idx=int(n.get('idx'));opaque(n[0])
        if idx in (0,1000):bad('no referenced fill')
        part,_=_theme_info(original)
        root=E.fromstring(part.blob,E.XMLParser(resolve_entities=False,load_dtd=False,no_network=True));tbl=root.find(A+'themeElements/'+A+'fmtScheme/'+A+('bgFillStyleLst' if idx>=1001 else 'fillStyleLst'))
        slot=idx-(1001 if idx>=1001 else 1)
        if tbl is None or not 0<=slot<len(tbl):bad('theme style index is outside the actual style matrix')
        f=deepcopy(tbl[slot])
        for placeholder in list(f.iter(A+'schemeClr')):
            if placeholder.get('val')!='phClr':continue
            replacement=deepcopy(n[0]);replacement.extend(deepcopy(c) for c in placeholder);placeholder.getparent().replace(placeholder,replacement)
    else:bad('not an explicit fill or style-matrix reference')
    return f,qualify(f)

def inherited_art(original):
    # Do not pull a donor master/logo into the output. Its graphic, unlike p:bg,
    # is NOT accounted for by the native fill. Reject ambiguous inheritance.
    if original._element.get('showMasterSp','1') in ('0','false'):return
    for owner,src in (('layout',original.slide_layout),('master',original.slide_layout.slide_master)):
        if owner=='master' and original.slide_layout._element.get('showMasterSp','1') in ('0','false'):continue
        tree=src._element.find(P+'cSld/'+P+'spTree')
        if tree is None:continue
        for n in tree:
            if n.tag in (P+'nvGrpSpPr',P+'grpSpPr',P+'extLst'):continue
            if n.find('./*/'+P+'nvPr/'+P+'ph') is not None:continue
            ident=n.find('./*/'+P+'cNvPr')
            if ident is not None and ident.get('hidden') in ('1','true'):continue
            bad('unqualified non-placeholder '+owner+' artwork; it is not the slide background fill')

def prepare(original,slide,item,ids):
    owner,src=effective(original);_,dest=effective(slide)
    inherited_art(original)
    if src is None:return None  # no authored backdrop; preserve the existing paper workflow
    if not same_theme(original,slide):bad('require the same verified theme and color map')
    # The normal blank/source master is literally the same style reference under
    # the route's already verified shared theme. Avoid a new default rectangle.
    if owner!='slide' and dest is not None and key(src)==key(dest):return None
    fill,kind=fill_for(original,src)
    sw,sh=item['size'];k=item['panel_key'];ident='figure-panel:'+k+':background';name=item['id']+'.background'
    n=E.Element(P+'sp');nv=E.SubElement(n,P+'nvSpPr');E.SubElement(nv,P+'cNvPr',id=str(next(ids)),name=name);E.SubElement(nv,P+'cNvSpPr');E.SubElement(nv,P+'nvPr')
    sp=E.SubElement(n,P+'spPr');xf=E.SubElement(sp,A+'xfrm');E.SubElement(xf,A+'off',x='0',y='0');E.SubElement(xf,A+'ext',cx=str(sw),cy=str(sh))
    geom=E.SubElement(sp,A+'prstGeom',prst='rect');E.SubElement(geom,A+'avLst');sp.append(fill);E.SubElement(E.SubElement(sp,A+'ln'),A+'noFill');E.SubElement(sp,A+'effectLst')
    receipt={'id':ident,'role':'native_panel_background','source_level':owner,'fill_kind':kind,'source_fill_sha256':digest(fill)}
    set_semantic_metadata(n,receipt);return n,receipt

def plate(slide,k):
    tree=slide.shapes._spTree
    blocks=[g for g in tree.findall(P+'grpSp') if _metadata(_identity(g)).get('id')=='figure-panel:'+k+':block-1']
    if len(blocks)!=1:return None
    g=blocks[0];matches=[n for n in g.findall(P+'sp') if _metadata(_identity(n)).get('id')=='figure-panel:'+k+':background']
    if len(matches)!=1:return None
    n=matches[0];m=_metadata(_identity(n))
    if (g.tag!=P+'grpSp' or g.getparent() is not tree or _metadata(_identity(g)).get('id')!='figure-panel:'+k+':block-1'
            or m.get('role')!='native_panel_background' or m.get('source_level') not in ('slide','layout','master')
            or _identity(n).get('hidden','0') not in ('0','false') or _identity(g).get('hidden','0') not in ('0','false')
            or not isinstance(m.get('source_fill_sha256'),str) or not re.fullmatch('[0-9a-f]{64}',m['source_fill_sha256'])):return None
    art=[a for a in g if a.tag not in (P+'nvGrpSpPr',P+'grpSpPr',P+'extLst')]
    if (not art or art[0] is not n or n.find(P+'nvSpPr/'+P+'nvPr/'+P+'ph') is not None
            or any(e.get('noSelect','0') in ('1','true') for e in (*n.iter(A+'spLocks'),*g.findall(P+'nvGrpSpPr/'+P+'cNvGrpSpPr/'+A+'grpSpLocks')))):return None
    sp=n.find(P+'spPr');xf=sp.find(A+'xfrm') if sp is not None else None;gx=g.find(P+'grpSpPr/'+A+'xfrm');geom=sp.find(A+'prstGeom') if sp is not None else None
    if (xf is None or xf.attrib or gx is None or geom is None or geom.get('prst')!='rect' or sp.find(A+'ln/'+A+'noFill') is None
            or any(xf.find(A+a) is None or gx.find(A+b) is None or xf.find(A+a).attrib!=gx.find(A+b).attrib for a,b in [('off','chOff'),('ext','chExt')])):return None
    return n
