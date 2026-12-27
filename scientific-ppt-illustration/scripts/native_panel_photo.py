# SPDX-License-Identifier: MIT
"""One explicitly retained embedded photograph, not a waiver for flattened figure panels."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import re

P='{http://schemas.openxmlformats.org/presentationml/2006/main}'
A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'

def request(text):
    # A literal source title, a reference-only mention, or an opt-out does not authorize Hybrid.
    from route_support import unquoted_text
    t=unquoted_text(text)
    preserve=r'(?:保留(?:源稿中|供体中)?(?:原始|原有)?(?:照片|显微照片)(?:的)?(?:原始)?像素|preserve (?:the )?original photo(?:graph)? pixels)'
    yes=any(re.fullmatch(r'\s*(?:请)?'+preserve+r'(?:与裁剪|和裁剪)?\s*',s,re.I)
            for s in re.split(r'[,，;；。.!?]',t))
    if yes and re.search(r'全(?:部)?原生|纯原生|全矢量|(?:禁止|不要|不允许|不使用|不保留)\s*(?:任何|原始|原图)?(?:照片|图片|位图|像素)|native.only|all.native',t,re.I):
        return 'conflict'
    return 'preserve' if yes else None

def requested_charts(text):
    from route_support import unquoted_text
    hits=re.findall(r'(?<![0-9一二两三四五六七八九十百零])([0-9]+|[一二两三四五六七八九十百零]+)\s*(?:张|幅|个)\s*(?:原生)?数据图(?:表)?',unquoted_text(text))
    digits={'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
    def count(n):
        if n in digits:return digits[n]
        if n.isdigit() and len(n)<=2 and int(n)>0:return int(n)
        if n.count('十')==1:
            a,b=n.split('十')
            if (not a or a in digits) and (not b or b in digits):return 10*digits.get(a,1)+digits.get(b,0)
        raise ValueError('State one positive native-chart count in the bounded figure')
    values={count(n) for n in hits}
    if len(values)>1:raise ValueError('Conflicting requested counts of native charts')
    return next(iter(values),None)


def box(xf):
    if xf is None or set(xf.attrib)-{'rot','flipV','flipH'} or any(v not in ('0','false','off') for v in xf.attrib.values()):
        raise ValueError('Photo placement requires an upright, unflipped source rectangle')
    off,ext=xf.find(A+'off'),xf.find(A+'ext')
    if off is None or ext is None or [n.tag for n in xf]!=[A+'off',A+'ext']:raise ValueError('Missing or ambiguous source picture bounds')
    return tuple(int(n.get(k)) for n,k in ((off,'x'),(off,'y'),(ext,'cx'),(ext,'cy')))

def _inspect(slide,pic):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from PIL import Image
    from lxml import etree as E
    ident=pic.find(P+'nvPicPr/'+P+'cNvPr')
    if pic.getparent() is not slide.shapes._spTree or ident is None or ident.get('hidden','0') not in ('0','false') or not ident.get('name'):
        raise ValueError('Preserve one identifiable visible top-level source photo; nested/hidden pictures require review')
    sp=pic.find(P+'spPr');bf=pic.find(P+'blipFill')
    if (sp is None or bf is None or set(n.tag for n in pic)-{P+'nvPicPr',P+'blipFill',P+'spPr'}
            or set(n.tag for n in sp)-{A+'xfrm',A+'prstGeom',A+'effectLst'}
            or any(len(n) or n.attrib for n in sp.findall(A+'effectLst'))
            or set(n.tag for n in bf)-{A+'blip',A+'srcRect',A+'stretch'}
            or any(n.tag in {A+'hlinkClick',A+'hlinkHover'} for n in pic.iter())):
        raise ValueError('Unsupported source photo styling, fill or linked action')
    blips=list(pic.iter(A+'blip'));allowed=[]
    if len(blips)!=1:raise ValueError('Expected one ordinary, embedded photo')
    blip=blips[0];rid=blip.get(R+'embed')
    for n in pic.iter():
        allowed += [(n,k) for k in n.attrib if k.startswith(R)]
    geom=pic.find(P+'spPr/'+A+'prstGeom')
    if (not rid or allowed!=[(blip,R+'embed')] or len(blip) or
        geom is None or geom.get('prst')!='rect' or pic.find(P+'blipFill/'+A+'tile') is not None or
        pic.find(P+'blipFill/'+A+'stretch/'+A+'fillRect') is None):
        raise ValueError('Only an embedded, unfiltered rectangular PNG/JPEG photograph is supported')
    fillrect=pic.find(P+'blipFill/'+A+'stretch/'+A+'fillRect')
    if any(v!='0' for v in fillrect.attrib.values()):raise ValueError('Unverified additional photo stretch/crop')
    rel=slide.part.rels[rid]
    if rel.is_external or rel.reltype!=RT.IMAGE or len(rel.target_part.rels):raise ValueError('Photo is not an independent internal image')
    data=rel.target_part.blob
    if len(data)>32*1024**2:raise ValueError('Source image exceeds the portable photo limit')
    with Image.open(BytesIO(data)) as im:
        if (im.format,rel.target_part.content_type) not in {('PNG','image/png'),('JPEG','image/jpeg')} or getattr(im,'n_frames',1)!=1 or im.width*im.height>32_000_000:
            raise ValueError('Only one bounded still PNG/JPEG photo is supported')
        if im.getexif().get(274,1)!=1:raise ValueError('Orient photo pixels before combining panels')
        im.load()  # confirm bounded payload is really decodable, not just a plausible header
        dims=im.size
    crop=pic.find(P+'blipFill/'+A+'srcRect');edges={k:int(crop.get(k,'0')) if crop is not None else 0 for k in 'ltrb'}
    if min(edges.values())<0 or edges['l']+edges['r']>=100000 or edges['t']+edges['b']>=100000:
        raise ValueError('Cannot verify the visible source image crop')
    if crop is not None and set(crop.attrib)-set(edges):raise ValueError('Unexpected photo crop attribute')
    xf=pic.find(P+'spPr/'+A+'xfrm');bounds=box(xf)
    ratio=dims[0]*(100000-edges['l']-edges['r'])/(dims[1]*(100000-edges['t']-edges['b']))
    if min(bounds[2:])<=0 or abs(bounds[2]/bounds[3]/ratio-1)>.002:raise ValueError('The picture frame stretches the cropped source pixels')
    # Ignore only the container-dependent shape/name, relationship ID and destination box.
    probe=deepcopy(pic);n=probe.find(P+'nvPicPr/'+P+'cNvPr');n.set('id','1');n.set('name','photo')
    probe.find('.//'+A+'blip').set(R+'embed','source')
    x=probe.find(P+'spPr/'+A+'xfrm')
    for n in x:
        for k in n.attrib:n.set(k,'0')
    return dict(name=ident.get('name'),image_sha256=sha256(data).hexdigest(),image_px=list(dims),crop_100000=edges,
                box_emu=list(bounds),appearance_sha256=sha256(E.tostring(probe,method='c14n',exclusive=True)).hexdigest())

def bind(donors,seq,pages,sizes,chart_requirement=None):
    records=[];chart_count=0
    for i,(source,page,size) in enumerate(zip(seq,pages,sizes,strict=True)):
        slide=donors[source].slides[page-1];tree=slide.shapes._spTree;els=list(tree)
        pics=list(tree.iter(P+'pic'))
        if len(list(tree.iter(A+'blip')))!=len(pics) or len(list(tree.iter(A+'blipFill')))!=0:
            raise ValueError('A shape/background blip fill is not a qualified source photograph')
        for frame in tree.iter(P+'graphicFrame'):
            from native_panel_charts import is_chart_frame
            if not is_chart_frame(frame):raise ValueError('Hybrid grid only supports qualified native charts in graphic frames')
            chart_count+=1
        for pic in pics:
            rec=_inspect(slide,pic);x,y,w,h=rec['box_emu'];sw,sh=size
            # Hoisting a photo splits its two neighbouring shape blocks. Do not
            # leave a bound native connector pointing outside its new group.
            pivot=els.index(pic);side={}
            for k,el in enumerate(els):
                for n in el.iter(P+'cNvPr'):
                    sid=n.get('id')
                    if sid in side:raise ValueError('Ambiguous photo-panel object ID')
                    side[sid]=0 if k==pivot else -1 if k<pivot else 1
            for k,el in enumerate(els):
                for endpoint in el.iter(A+'stCxn',A+'endCxn'):
                    if side.get(endpoint.get('id'))!=(-1 if k<pivot else 1):
                        raise ValueError('A bound connector would cross the separate photograph layer')
            if min(x,y)<0 or x+w>sw+2 or y+h>sh+2 or w*h>=.95*sw*sh:raise ValueError('Refusing a full/near-full donor screenshot or an off-page photograph')
            # Require a real editable visible overlay above the image. A donor containing
            # only a screenshot or a title outside the pixels is not a split-editable panel.
            overlays=[]
            for sp in els[els.index(pic)+1:]:
                if sp.tag!=P+'sp':continue
                n=sp.find(P+'nvSpPr/'+P+'cNvPr');xf=sp.find(P+'spPr/'+A+'xfrm')
                if n is None or n.get('hidden','0') not in ('0','false') or xf is None:continue
                if not (any((t.text or '').strip() for t in sp.iter(A+'t')) or sp.find(P+'spPr/'+A+'solidFill') is not None):continue
                try:bx,by,bw,bh=box(xf)
                except (TypeError,ValueError):continue  # not evidence of a qualifying overlay
                if bw>0 and bh>0 and x<=bx and y<=by and bx+bw<=x+w+2 and by+bh<=y+h+2:overlays.append(n.get('name'))
            if not overlays:raise ValueError('Photograph needs independent native annotations on its source pixels')
            records.append((i,dict(rec,source_file=source.name,source_overlays=overlays)))
    if chart_requirement is not None and chart_count!=chart_requirement:raise ValueError('The requested number of native data charts does not match the supplied figures')
    if len(records)!=1 or not chart_count:raise ValueError('Preserved-photo grid needs one identifiable photo and actual independent native chart data')
    return records[0]

def verify(slide,item,record):
    pictures=list(slide._element.iter(P+'pic'));names=[x for x in slide.shapes if x._element.tag==P+'pic']
    if len(pictures)!=1 or len(names)!=1:raise ValueError('Saved photo is not a single top-level editable object')
    got=_inspect(slide,names[0]._element);expected=item['id']+'.'+record['name']
    if got['name']!=expected or any(got[k]!=record[k] for k in ('image_sha256','image_px','crop_100000','appearance_sha256')):
        raise ValueError('The saved photo resource, crop or visible source attributes changed')
    x,y,w,h=[v*36000 for v in item['page_box_mm']];scale=w/item['size'][0];sx,sy,sw,sh=record['box_emu']
    if any(abs(a-b)>2 for a,b in zip(got['box_emu'],(x+sx*scale,y+sy*scale,sw*scale,sh*scale))):raise ValueError('Unexpected saved photo transform')
    return dict(panel=item['panel_key'],source_file=record['source_file'],source_picture=record['name'],output_picture=expected,
                image_sha256=got['image_sha256'],pixel_dimensions=got['image_px'],crop_100000=got['crop_100000'],
                source_box_emu=record['box_emu'],output_box_emu=got['box_emu'],source_native_overlays=record['source_overlays'],
                boundary='Original embedded image bytes and crop, not reconstructed pixels. Dataset authorship and instrument origin are not verified.')
