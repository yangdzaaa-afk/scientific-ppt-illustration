# SPDX-License-Identifier: MIT
"""Positive, explicit group-name lists in a reference rebuild; no geometry or object inference."""
import re
from zipfile import ZipFile

_MARK = re.compile(r'(?:原生(?:组合|组)|独立(?:组合|组))[，,：:\s]*(?:请)?分别命名为|(?:separate\s+)?native\s+groups\s+(?:each\s+)?(?:named|called)\s*',re.I)
_NAME = re.compile(r'\s*(?:"([^"\n]{1,100})"|“([^”\n]{1,100})”|「([^」\n]{1,100})」)')
_JOIN = re.compile(r'\s*(?:、|和|与|及|\band\b|[,，](?:\s*and\b)?(?=\s*[“"「]))\s*',re.I)

def declared(request):
    from route_support import unquoted_text
    masked=unquoted_text(request);marks=list(_MARK.finditer(masked))
    if not marks:return None
    if len(marks)!=1:raise ValueError('Resolve multiple native group-name declarations before reconstruction')
    m=marks[0];prefix=re.split(r'[。；;！？!?]',masked[:m.start()])[-1]
    if re.search(r'(?:不必|不用|不要|无需|禁止|不需|不应)|\b(?:not|never|example|if)\b',prefix,re.I):
        raise ValueError('Unresolved or negated native-group declaration')
    names=[];pos=m.end()
    while len(names)<12:
        mat=_NAME.match(request,pos)
        if not mat:break
        name=next(t for t in mat.groups() if t is not None)
        if not name.strip() or name!=name.strip() or any(ord(c)<32 for c in name):
            raise ValueError('Expected literal nonempty group names')
        names.append(name);pos=mat.end()
        sep=_JOIN.match(request,pos)
        if not sep:break
        pos=sep.end()
        if not _NAME.match(request,pos):raise ValueError('Provide every group name as an exact quoted literal')
    if len(names)<2 or len(names)!=len(set(names)) or not re.match(r'\s*(?:$|[。；;！!.])',request[pos:]):
        raise ValueError('Require 2–12 distinct quoted native group names, with no ambiguous suffix')
    # A request for independently editable shaft, head and label excludes
    # a single arrow glyph (or a single built-in block arrow) plus a caption.
    split=bool(re.search(r'(?:组合|组)(?:内部|内|中)[^。；;]{0,12}箭杆[、和与, ]+箭头[、和与, ]+(?:文字|标签)[^。；;]{0,12}(?:独立|单独)编辑',masked))
    caption=re.search(r'(?:两处|各处|多处)\s*([\w][\w -]{0,65}?)\s*的箭头(?:和|与)(?:对应)?(?:文字|标签)',prefix,re.I)
    return {'names':names,'separate_arrow_parts':split,'label_text':caption[1].strip() if caption else None}

def has_list(request):
    from route_support import unquoted_text
    return bool(_MARK.search(unquoted_text(request)))

def names_raster_as_original(request,image_name):
    # This is the requested whole PNG/JPEG, not merely a style reference for a
    # saved deck or an example string. Do not join a multi-version/export brief.
    from route_support import unquoted_text
    s=unquoted_text(request)
    return (has_list(request) and not re.search(r'\.(?:png|jpe?g|pptx?|pdf)\b',s.replace(image_name,''),re.I) and not re.search(r'[?？]|如果|示例|取消|不要重|不必重|只插入|仅插入|第二版|另存|导出|然后|接着|随后',s) and
            re.match(r'^\s*(?:请\s*)?(?:把|将)\s*'+re.escape(image_name)+r'\s*(?:原样|完整|忠实)?(?:复刻|重绘|重建)(?:成|为)\s*(?:第\s*(?:1|一)\s*[页张]\s*)?(?:可编辑|原生)(?:的|\s)*(?:PPTX?|PowerPoint)\s*(?:$|[，,。；;])',s,re.I))

def bind_plan(spec,contract):
    if not contract:return
    scene=spec.get('scene_ir');objects=scene.get('objects') if isinstance(scene,dict) else None
    if spec.get('delivery_mode','Native')!='Native' or not isinstance(objects,list):
        raise ValueError('The named components require a reviewed Native Scene IR with editable groups')
    for name in contract['names']:
        hits=[n for n in objects if isinstance(n,dict) and n.get('id')==name]
        if len(hits)!=1 or hits[0].get('type')!='group' or not isinstance(hits[0].get('children'),list) or len(hits[0]['children'])<2:
            raise ValueError('Missing distinct top-level native group in reviewed scene: '+name)

def _local_points(node,path,pts,ns):
    # Direct children of the same native group share a coordinate space.
    # This narrow split-arrow check does not flatten rotated/flipped paths.
    xf=node.find('p:spPr/a:xfrm',ns)
    if xf is None or any(xf.get(k,'0') not in ('0','false') for k in ('rot','flipH','flipV')):return []
    off=xf.find('a:off',ns);ext=xf.find('a:ext',ns)
    w=int(path.get('w','0'));h=int(path.get('h','0'))
    if off is None or ext is None or min(w,h)<=0:return []
    return [(int(off.get('x'))+px*int(ext.get('cx'))/w,int(off.get('y'))+py*int(ext.get('cy'))/h) for px,py in pts]

def _touches(point,triangle):
    # Same-parent native coordinates, allowing only a small serialization edge
    # tolerance (1/10 logical pixel). No gap crossing or screenshot inference.
    from math import hypot
    x,y=point;edges=list(zip(triangle,triangle[1:]+triangle[:1]))
    cross=[(bx-ax)*(y-ay)-(by-ay)*(x-ax) for (ax,ay),(bx,by) in edges]
    tol=[1016*hypot(bx-ax,by-ay) for (ax,ay),(bx,by) in edges]
    return all(z>=-t for z,t in zip(cross,tol)) or all(z<=t for z,t in zip(cross,tol))

def verify_saved(figure,contract):
    from lxml import etree as E
    with ZipFile(figure) as z:
        return verify_named(E.fromstring(z.read('ppt/slides/slide1.xml')),contract)

def verify_named(root,contract):
    from lxml import etree as E
    from edit_native import N
    receipt=[]
    for name in contract['names']:
        hits=root.xpath('./p:cSld/p:spTree/p:grpSp[p:nvGrpSpPr/p:cNvPr[@name=$n]]',namespaces=N,n=name)
        if len(hits)!=1 or len(root.xpath('.//p:cNvPr[@name=$n]',namespaces=N,n=name))!=1:raise ValueError('The saved native group identity is missing or ambiguous: '+name)
        g=hits[0];kids=g.xpath('./p:sp|./p:cxnSp|./p:grpSp',namespaces=N)
        if len(kids)<2 or g.xpath('.//p:pic|.//p:graphicFrame',namespaces=N):
            raise ValueError('The named group must contain independent native children, not a preview: '+name)
        texts=[''.join(ch.xpath('./p:txBody/a:p/a:r/a:t/text()',namespaces=N)) for ch in kids]
        if contract['label_text'] and texts.count(contract['label_text'])!=1:raise ValueError('Missing uniquely editable requested group label: '+name)
        if contract['separate_arrow_parts']:
            shaft=[];head=[]
            for i,ch in enumerate(kids):
                paths=ch.xpath('./p:spPr/a:custGeom/a:pathLst/a:path',namespaces=N)
                if len(paths)!=1:continue
                cmds=[E.QName(x).localname for x in paths[0]]
                def visible(path):
                    c=ch.find(path+'/a:solidFill/a:srgbClr',N)
                    return c is not None and (len(c)==0 or (len(c)==1 and c[0].tag=='{'+N['a']+'}alpha' and int(c[0].get('val','0'))>0))
                pts=[(int(x.get('x')),int(x.get('y'))) for x in paths[0].xpath('.//a:pt',namespaces=N)]
                local=_local_points(ch,paths[0],pts,N)
                if not local:continue
                line=ch.find('p:spPr/a:ln',N)
                if (len(pts)>1 and pts[0]!=pts[-1] and cmds[0]=='moveTo' and 'close' not in cmds and
                        line is not None and int(line.get('w','0'))>0 and visible('p:spPr/a:ln')):shaft.append((i,(local[0],local[-1])))
                if cmds==['moveTo','lnTo','lnTo','close'] and visible('p:spPr'):
                    (ax,ay),(bx,by),(cx,cy)=pts
                    if (bx-ax)*(cy-ay)!=(by-ay)*(cx-ax):head.append((i,local))
            if not any(len({i,j,k})==3 and any(_touches(end,tri) for end in ends) for i,ends in shaft for j,tri in head for k,v in enumerate(texts) if v):
                raise ValueError('Expected an editable open shaft meeting a separate triangular head and independent native text in '+name)
        receipt.append({'group':name,'shape_id':int(g.find('p:nvGrpSpPr/p:cNvPr',N).get('id')),
                        'children':[ch.xpath('./*/p:cNvPr/@name',namespaces=N)[0] for ch in kids]})
    return receipt
