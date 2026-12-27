# SPDX-License-Identifier: MIT
"""Use only named native *geometry* and explicitly selected small panel labels from a reference page.

The actual artwork and chart datasets always come from bound one-slide donors.
No template images, notes, master graphics, guide rectangles or freeform content are imported.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
from lxml import etree as E
P='{http://schemas.openxmlformats.org/presentationml/2006/main}'
A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
HELP='例：按“版式.pptx”的命名矩形框拼成一页原生 Figure；panel-a=“流程.pptx”；panel-b=“谱线.pptx”；保留参考标签（或不加标签）。框名 panel-a 等必须唯一，供图逐一绑定；不按附件顺序猜。'

def request(text,paths):
    if not re.search(r'布局模板|版式参考|(?:以|按|照|参照).{0,180}\.pptx.{0,100}(?:原页面比例|实际位置|命名矩形|原名.{0,80}矩形)',text,re.I):return None
    if not paths or not re.search(r'矩形框?|布局模板|版式参考',text) or not re.search(r'组图|面板|Figure',text,re.I):return None
    if not re.search(r'拼成|组合成|组装成|排成|按.{0,120}布局',text,re.I):return None
    if re.search(r'只读|只(?:看|检查|核对|预览)|(?:禁止|不要|不用|无需)(?:拼|生成|输出|组装|另存)',text):
        return {'missing':'Read-only or negated reference layout; no new PPTX written'}
    if re.search(r'@[0-9]+@',text):return {'missing':HELP}
    by={Path(p).name:Path(p) for p in paths}
    if len(by)!=len(paths) or not 3<=len(paths)<=27 or any(p.suffix.lower()!='.pptx' for p in by.values()):
        return {'missing':'A reference layout needs 1 distinct single-page template and 2..26 uniquely named PPTX donors'}
    names=sorted(by,key=len,reverse=True);replaced=text
    for i,name in enumerate(names):
        pattern=r'(?<![A-Za-z0-9_.\\/-])'+re.escape(name)+r'(?![A-Za-z0-9_.\\/-])'
        replaced=re.sub(pattern,'@'+str(i)+'@',replaced)
    s=replaced.replace('“','').replace('”','').replace('"','').replace('《','').replace('》','')
    token=r'@(\d+)@';refpat=r'(?:参照|按照|以|按)\s*'+token
    refs=list(re.finditer(refpat,s));mpat=r'(?<![A-Za-z-])(?:panel[- ])?([a-z])\s*(?:放入?|用|对应|[=:：])\s*'+token
    pairs=list(re.finditer(mpat,s,re.I))
    if len(refs)!=1 or len(pairs)!=len(paths)-1 or len(re.findall(token,s))!=len(paths) or '.pptx' in s.lower():
        return {'missing':HELP}
    src=names[int(refs[0][1])];d={m[1].lower():names[int(m[2])] for m in pairs}
    keys=sorted(d)
    if keys!=[chr(97+i) for i in range(len(pairs))] or {src,*d.values()}!=set(by):
        return {'missing':'Use all supplied donors exactly once for the contiguous panel keys a..z; never copy the reference as a donor'}
    # Only explicitly named template labels (or explicit omission) authorize text copying.
    labels=bool(re.search(r'保留(?:参考(?:稿|模板)?(?:中的?)?标签|\s*label-)',s))
    no=bool(re.search(r'不加(?:面板)?标签|不要(?:面板)?标签',s))
    if labels==no:return {'missing':'State whether to retain named reference labels or omit labels'}
    for role in ('panel','label'):
        patterns=re.findall(r'(?<![a-z])'+role+r'-([a-z])(?![a-z])',re.sub(mpat,' ',s,flags=re.I),flags=re.I)
        if patterns and (len(patterns)!=len(keys) or sorted(x.lower() for x in patterns)!=keys):
            return {'missing':'Named template frame/label list must match exactly the bound donor panels'}
    # Consume full supported instructions; never swallow extra scientific edits,
    # a new dimension/width, a second ordering or cropped/stretched rendering.
    rest=re.sub(mpat,' ',re.sub(refpat,' ',s),flags=re.I)
    rest=re.sub(r'(?<![a-z])(?:panel|label)-[a-z](?![a-z])',' ',rest,flags=re.I)
    rest=re.sub(r'(?:[0-9]{1,2}|[二两三四五六七八九十]{1,3})\s*(?:份|个)',' ',rest)
    safe=('不复制参考背景','不复制模板背景','不复制参考框','不复制模板框','不拉伸或裁切','不拉伸','不裁切','不加面板标签','不加标签','不要面板标签','不要标签',
          '保留参考标签','保留参考模板标签','仅从参考稿保留','保留原生','原页面比例','原页尺寸','原页面尺寸','实际位置和尺寸','原名','其中','矩形框','矩形','命名','为准',
          '单页源稿','单页源文件','各源整页','等比放入对应框','等比放入','原生','可编辑','论文','多面板','面板','PowerPoint','PPTX','PPT','Figure','组图','一页','拼成','组合成','组装成','排成',
          '图形','文字框','文字','曲线箭头','箭头','分组','可编辑数据的图表','可编辑数据','图表','仅取','其位置','边框','导线','说明','参考稿','版式参考','布局模板','请','将','把','为','和','及','或','的')
    for word in sorted(safe,key=len,reverse=True):rest=re.sub(re.escape(word),' ',rest,flags=re.I)
    if re.sub(r'[\s、，,；;。.:：]+','',rest):return {'missing':HELP+' 有未支持的几何、额外编辑或限定。'}
    return {'reference_layout':{'template':src,'donors':[[k,d[k]] for k in keys]},'labels':labels}


def bounds(shape,page):
    el=shape._element
    if el.tag!=P+'sp' or el.find(P+'nvSpPr/'+P+'nvPr/'+P+'ph') is not None or el.find(P+'nvSpPr/'+P+'cNvPr').get('hidden','0') not in ('0','false'):
        raise ValueError('Use visible top-level explicit reference shapes, not groups or master placeholders')
    xf=el.find(P+'spPr/'+A+'xfrm')
    if xf is None or xf.get('rot','0')!='0' or any(xf.get(k,'0') not in ('0','false') for k in ('flipH','flipV')):
        raise ValueError('Rotated or flipped layout reference is not an axis-aligned paper frame')
    off,ext=xf.find(A+'off'),xf.find(A+'ext')
    if len(xf.findall(A+'off'))!=1 or len(xf.findall(A+'ext'))!=1:raise ValueError('Reference geometry must have explicit position and size')
    try:x,y,w,h=[int(el.get(k)) for el,k in ((off,'x'),(off,'y'),(ext,'cx'),(ext,'cy'))]
    except (ValueError,TypeError) as err:raise ValueError('Invalid reference geometry coordinates') from err
    if min(x,y)<0 or min(w,h)<=0 or x+w>page[0] or y+h>page[1]:raise ValueError('Reference frame or label extends past page bounds')
    return [x,y,w,h]


def _layout_page(path):
    """Open only the OPC directory chain and the reference page, never its related artwork/data."""
    from zipfile import ZipFile
    from pptx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
    from pptx.opc.packuri import CONTENT_TYPES_URI, PACKAGE_URI, PackURI
    from pptx.oxml import parse_xml
    from pptx.slide import Slide
    with ZipFile(path) as z:
        if len(z.namelist())!=len(set(z.namelist())):raise ValueError('Ambiguous reference PPTX members')
        def read(uri):
            try:return parse_xml(z.read(uri.membername))
            except (KeyError,E.XMLSyntaxError) as e:raise ValueError('Missing or malformed reference XML: '+str(uri)) from e
        types=read(CONTENT_TYPES_URI);ct='{http://schemas.openxmlformats.org/package/2006/content-types}'
        def content(uri):
            overrides=[n.get('ContentType') for n in types.findall(ct+'Override') if n.get('PartName','').lower()==uri.lower()]
            return overrides or [n.get('ContentType') for n in types.findall(ct+'Default') if n.get('Extension','').lower()==uri.ext.lower()]
        rel='{http://schemas.openxmlformats.org/package/2006/relationships}'
        def target(owner,kind,rid=None):
            table=read(owner.rels_uri);rels=table.findall(rel+'Relationship')
            if table.tag!=rel+'Relationships' or len({n.get('Id') for n in rels})!=len(rels):
                raise ValueError('Invalid or ambiguous reference relationships')
            match=[n for n in rels if n.get('Type')==kind and (rid is None or n.get('Id')==rid)]
            if len(match)!=1 or not match[0].get('Id') or not match[0].get('Target') or match[0].get('TargetMode','Internal')!='Internal':
                raise ValueError('Expected one local reference presentation/page relationship')
            return PackURI.from_rel_ref(owner.baseURI,match[0].get('Target'))
        main=target(PACKAGE_URI,RT.OFFICE_DOCUMENT)
        if types.tag!=ct+'Types' or content(main) not in ([CT.PML_PRESENTATION_MAIN],[CT.PML_PRES_MACRO_MAIN]):
            raise ValueError('Invalid reference PowerPoint content type')
        pres=read(main);pages=pres.findall(P+'sldIdLst/'+P+'sldId')
        rid=pages[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id') if len(pages)==1 else None
        if pres.tag!=P+'presentation' or not rid or len(pres.findall(P+'sldSz'))!=1:
            raise ValueError('Reference must contain exactly one explicit, visible layout page with dimensions')
        part=target(main,RT.SLIDE,rid)
        if content(part)!=[CT.PML_SLIDE]:raise ValueError('Expected a native reference slide content type')
        slide=read(part)
        if slide.tag!=P+'sld' or len(slide.findall(P+'cSld/'+P+'spTree'))!=1:raise ValueError('Invalid native reference page')
        try:page=[int(pres.sldSz.get(k,'')) for k in ('cx','cy')]
        except ValueError as e:raise ValueError('Invalid reference page dimensions') from e
    # Use the same python-pptx shape factory and whitespace normalization as
    # the full loader. Bounds and label markup need no SlidePart/relationships.
    return Slide(slide,None),page


def extract(path,spec,with_labels):
    slide,page=_layout_page(path)
    if min(page)<25*36000 or max(page)>560*36000 or slide._element.get('show','1') not in ('true','1'):
        raise ValueError('Invalid or hidden reference layout page')
    slots={};bodies={};ids={};textboxes={};keys=[k for k,n in spec['donors']]
    for wanted in ['panel-'+k for k in keys]+(['label-'+k for k in keys] if with_labels else []):
        matches=[s for s in slide.shapes if s.name==wanted]
        if len(matches)!=1 or len([n for n in slide._element.iter(P+'cNvPr') if n.get('name')==wanted])!=1:
            raise ValueError('Missing or ambiguous top-level template shape: '+wanted)
        s=matches[0];el=s._element;box=bounds(s,page);key=wanted[-1]
        if sum(n.get('id')==str(s.shape_id) for n in slide._element.iter(P+'cNvPr'))!=1:
            raise ValueError('Ambiguous native template shape ID: '+wanted)
        ids[wanted]=s.shape_id
        if wanted.startswith('panel-'):
            g=el.find(P+'spPr/'+A+'prstGeom')
            if g is None or g.get('prst')!='rect' or min(box[2:])<8*36000:raise ValueError('Reference slots must be explicit named rectangles >= 8 mm')
            slots[key]=box
        else:
            body=el.find(P+'txBody');nv=el.find(P+'nvSpPr/'+P+'cNvSpPr')
            if body is None or nv is None or nv.get('txBox') not in ('1','true') or len(body.findall(A+'p'))!=1:
                raise ValueError('Reference label must be one explicit native text box')
            text=''.join(n.text or '' for n in body.iter(A+'t'))
            if text not in (key,key.upper(),'('+key+')','('+key.upper()+')'):raise ValueError('Template label text does not match panel key: '+wanted)
            allow={'bodyPr','spAutoFit','noAutofit','normAutofit','lstStyle','p','pPr','defRPr','endParaRPr','spcBef','spcAft','lnSpc','spcPts','spcPct','r','rPr','t','solidFill','srgbClr','latin','ea','cs','buNone'}
            if (len(E.tostring(body))>12_000 or any(n.tag not in {A+v for v in allow} or any(str(a).startswith('{') for a in n.attrib) for n in list(body.iter())[1:]) or
                any(not r.get('sz') or r.find(A+'latin') is None or r.find(A+'solidFill/'+A+'srgbClr') is None for r in body.findall('.//'+A+'r/'+A+'rPr')) or
                any(r.find(A+'rPr') is None for r in body.iter(A+'r'))):
                raise ValueError('Use self-contained label runs with literal font, size and RGB; no links, effects or field content')
            sp=el.find(P+'spPr');allowed={A+'xfrm',A+'prstGeom',A+'noFill'}
            if (el.find(P+'style') is not None or sp is None or any(ch.tag not in allowed for ch in sp)
                    or not all(r.get('sz') and r.find(A+'latin').get('typeface') and
                               not r.find(A+'latin').get('typeface').startswith('+') for r in body.findall('.//'+A+'r/'+A+'rPr'))):
                raise ValueError('Keep panel labels as plain, explicitly formatted text boxes; do not discard label artwork')
            bodies[key]=deepcopy(body);textboxes[key]={'text':text,'box_emu':box,'body_sha256':sha256(E.tostring(body,method='c14n',exclusive=True)).hexdigest()}
    if set(n.get('name') for n in slide._element.iter(P+'cNvPr') if re.fullmatch('panel-[a-z]',n.get('name','')))!={'panel-'+k for k in keys}:
        raise ValueError('Every named template panel must have a donor; no partial reference layout')
    def overlap(a,b):return min(a[0]+a[2],b[0]+b[2])>max(a[0],b[0]) and min(a[1]+a[3],b[1]+b[3])>max(a[1],b[1])
    if any(overlap(a,b) for i,a in enumerate(slots.values()) for b in list(slots.values())[i+1:]):raise ValueError('Overlapping reference panels need an explicitly reviewed stacking plan')
    for k,lab in textboxes.items():
        if (any(other!=k and overlap(lab['box_emu'],slot) for other,slot in slots.items()) or
                any(other!=k and overlap(lab['box_emu'],box['box_emu']) for other,box in textboxes.items())):
            raise ValueError('Reference labels overlap another panel/label; provide a reviewed layering decision')
    return {'template':Path(path).name,'page_emu':page,'slots_emu':slots,'source_shape_ids':ids,'labels':textboxes},bodies


def add_label(slide,item):
    from copy import deepcopy
    box=item['_ref_label_box'];shape=slide.shapes.add_textbox(*box);shape.name=item['id']+'_label'
    old=shape._element.find(P+'txBody');old.getparent().replace(old,deepcopy(item['_ref_label_body']))


def edit_request(text):
    m=re.fullmatch(r'\s*(?:请)?(?:在这份已保存的组图副本中[，,]\s*)?(?:只)?(?:把|将)第\s*1\s*页\s*panel-([a-z])\s*的[“"]([^”"\n]{1,128})[”"]组内名为[“"]([^”"\n]{1,128})[”"]的(?:色块|形状)(?:的)?填充(?:改成|改为)\s*RGB\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)(?:[；;]\s*panel-([a-z])\s*的同名色块、相邻的[“"]([^”"\n]{1,128})[”"]、所有文字及图表数据均不改)?[。.]?\s*',text,re.I)
    if not m:return None
    vals=list(map(int,m.group(4,5,6)))
    if max(vals)>255 or m[7] and (m[7]==m[1] or m[8]==m[3]):return None
    return {'panel':m[1].lower(),'within':m[2],'name':m[3],'rgb':bytes(vals).hex().upper(),**({'protected_panel':m[7].lower(),'protected_sibling':m[8]} if m[7] else {})}


def verify_labels(result,measured):
    if len(result.slides)!=1 or any(abs(v-w)>1 for v,w in zip([result.slide_width,result.slide_height],measured['page_emu'])):
        raise ValueError('Saved page size differs from the reviewed reference page')
    slide=result.slides[0]
    for k,lab in measured['labels'].items():
        matches=[s for s in slide.shapes if s.name=='panel-'+k+'_label']
        if len(matches)!=1 or bounds(matches[0],measured['page_emu'])!=lab['box_emu']:raise ValueError('Saved label position differs from the reference')
        body=matches[0]._element.find(P+'txBody')
        if sha256(E.tostring(body,method='c14n',exclusive=True)).hexdigest()!=lab['body_sha256']:
            raise ValueError('Saved native label text/style differs from the reference')
