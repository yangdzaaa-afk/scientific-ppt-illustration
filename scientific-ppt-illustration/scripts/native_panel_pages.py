# SPDX-License-Identifier: MIT
"""Explicit one-deck page selection in presentation order (never guess from slide part names)."""
from hashlib import sha256
import posixpath,re,unicodedata
from zipfile import ZipFile
from lxml import etree as E

HELP='给出同一 PPT 的完整、不重复、有序页码，例如“把同一份 PPT 的第4、2、5、3页按所列顺序拼成一页 2×2 论文 Figure”；也可给单个升序连续区间。不会猜第一页、隐藏页或未选页。'
NUM=r'(?:[1-9]\d{0,3}|[一二三四五六七八九十两]{1,3})'
SEP=r'(?:\s*[,、]\s*|\s*[和及与]\s*)'
ZH=re.compile(r'第\s*(?P<sel>'+NUM+r'(?:\s*页)?\s*(?:到|至|[-–—~])\s*(?:第\s*)?'+NUM+r'|'+NUM+r'(?:\s*页)?(?:'+SEP+r'(?:第\s*)?'+NUM+r'(?:\s*页)?){1,25}|'+NUM+r')\s*页?')
EN=re.compile(r'(?<![a-z0-9_])(?:slides?|pages?)\s+(?P<sel>[1-9]\d{0,3}(?:\s*(?:to|through|[-–—~])\s*[1-9]\d{0,3}|(?:\s*(?:,\s*(?:and\s+)?|and\s+)[1-9]\d{0,3}){1,25})?)(?![a-z0-9_])',re.I)
CUE=re.compile(r'第\s*[+0-9一二三四五六七八九十两〇零负.-][+0-9一二三四五六七八九十两〇零负.、,，和及与到至–—~\s-]{0,180}页|(?:选|指定)(?:取)?页|(?<![a-z0-9_])(?:slides?|pages?)\s+(?:[0-9]|from\b)|\bselected slides\b',re.I)
def nonfirst_donor_pages(text):
    """The multi-file shorthand is one slide per deck, never an implicit page selection."""
    t=unicodedata.normalize('NFKC',text)
    # Consume *only* an isolated first-slide reference. A prefix of a range/list is not isolated.
    continuation=r'(?!\s*(?:[-–—~至到]|through\b|to\b|[,、和及与]\s*(?:第|slides?\s*)?(?:[0-9一二三四五六七八九十两〇零]|slide)|and\s+(?:slides?\s*)?\d))'
    first=r'(?:第\s*(?:1|一)\s*页|(?<![a-z0-9_])(?:slide|page)\s*1(?![a-z0-9_]))'
    reduced=re.sub(first+continuation,' ',t,flags=re.I)
    return bool(CUE.search(reduced) or re.search(r'(?<![a-z0-9_])(?:slides?|pages?)\s*(?:[+.-]?\d|one\b|two\b)|第\s*[+0-9一二三四五六七八九十两〇零负.-]+\s*(?:张|个)?幻灯片',reduced,re.I))

def number(s):
    if s.isascii():return int(s)
    d={'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
    if s in d:return d[s]
    if not re.fullmatch(r'[一二三四五六七八九]?十[一二三四五六七八九]?',s):raise ValueError(HELP)
    a,b=s.split('十');return (d[a] if a else 1)*10+(d[b] if b else 0)

def selection(text,count,source_name=None,*,rows=None,columns=None):
    """One positive clause plus only bounded assembly modifiers. Refuse unknown tails rather than composing them."""
    # Quoted source names are data, not a second page selector.
    quotes=list(re.finditer(r'“([^“”"\r\n]+)”|"([^“”"\r\n]+)"',text))
    if quotes:
        if len(quotes)!=1 or (quotes[0][1] or quotes[0][2])!=source_name:raise ValueError(HELP)
        q=quotes[0];text=text[:q.start()]+' PPT '+text[q.end():]
    t=unicodedata.normalize('NFKC',text);matches=[*ZH.finditer(t),*EN.finditer(t)]
    if len(t)>1500 or len(matches)!=1:raise ValueError(HELP)
    m=matches[0];raw=m['sel'];is_zh=m.re is ZH
    if is_zh and not m[0].rstrip().endswith('页'):raise ValueError(HELP)
    values=[number(n) for n in re.findall(NUM,raw)]
    if re.search(r'到|至|[-–—~]|\bto\b|\bthrough\b',raw,re.I):
        if len(values)!=2 or not 0<values[1]-values[0]<26:raise ValueError(HELP)
        values=list(range(values[0],values[1]+1))
    if len(values)!=count or len(set(values))!=count:raise ValueError(HELP)
    rest=t[:m.start()]+' '+t[m.end():]
    # Strip only unambiguous requested layout quantities and labels before checking residual prose.
    rest=re.sub(r'(?<!\d)\d{1,2}\s*[xX×✕*]\s*\d{1,2}(?!\d)',' ',rest)
    rest=re.sub(r'(?:总宽(?:度)?|图宽(?:度)?|版宽(?:度)?|宽度|(?:figure )?width)\s*(?:为|是|=|:)?\s*\d+(?:\.\d+)?\s*(?:mm|cm|毫米|厘米)\b',' ',rest,flags=re.I)
    label=r'(?<![a-z])([a-z])\s*[-–—]\s*([a-z])(?![a-z])'
    ranges=re.findall(label,rest,re.I)
    if ranges and (len(ranges)!=1 or ranges[0][0].lower()!='a' or ranges[0][1].lower()!=chr(96+count)
            or ranges[0][0].isupper()!=ranges[0][1].isupper() or re.search(r'(?:不加|不要|不需要|无需)\s*(?:面板)?(?:标签|编号)|(?:without|no)\s+(?:panel )?labels?',rest,re.I)):
        raise ValueError('Panel labels must be the complete requested a..last range, not a partial or conflicting list')
    if ranges and (ranges[0][0].isupper() and re.search(r'小写|lowercase',rest,re.I) or ranges[0][0].islower() and re.search(r'大写|uppercase',rest,re.I)):
        raise ValueError('Conflicting panel label case')
    if re.search(r'大写|uppercase',rest,re.I) and re.search(r'小写|lowercase',rest,re.I):raise ValueError('Conflicting panel label case')
    if re.search(r'(?:不加|不要|不需要|无需)\s*(?:面板)?(?:标签|编号)|(?:without|no)\s+(?:panel )?labels?',rest,re.I) and re.search(r'大写|小写|uppercase|lowercase',rest,re.I):raise ValueError('Conflicting panel label request')
    rest=rest.replace('按从左到右从上到下','行优先')
    if ('从上到下' in rest and columns!=1) or ('从左到右' in rest and rows!=1):raise ValueError('State row-major reading order for a two-dimensional figure')
    rest=re.sub(label,' ',rest,flags=re.I)
    rest=re.sub(r'(?:不加|不要|不需要|无需)\s*(?:面板)?(?:标签|编号)|(?:without|no)\s+(?:panel )?labels?',' ',rest,flags=re.I)
    rest=re.sub(r'(?:添加|加上|加)\s*(?:(?:大写|小写)\s*)?(?:面板)?(?:标签|编号)',' ',rest)
    # Complete source action only: preserve existing content, do not infer extra edits, visibility or page reordering.
    words=('按所列顺序','按照所列顺序','按上述顺序','按给定顺序','按所列页码顺序','按顺序','依次','行优先','按行阅读顺序',
           '按从左到右从上到下','按行','逐行','从左到右','从上到下','保留','保持','面板','标签','编号','小写','大写',
           '可编辑','原生','图表','形状','图形','对象','数据','不变','和','与','的','请','帮我','从','这一个','这份','这个','同一份',
           '同一个','一份','附件','所附','所给','中','里','里面','把','将','PPTX','PPT','PowerPoint','抽取','选取','取出','取','选','原稿','源稿','源',
           '拼成','合成','合并为','合并成','整合成','组合成','组装成','排成','排列成','排为','生成','为','一页','一张','论文','文章','科研','Figure','组图',
           'in the listed order','in the specified order','in row-major order','as listed','row major','row-major','the attached',
           'assemble','combine','arrange','into','from','of','as','with','deck','presentation','this','existing','supplied','attached','a single','single','page','a','one','paper','scientific','figure','multi-panel','grid',
           'preserving','preserve','keep','native','editable','charts','shapes','objects','panels','panel','labels','uppercase','lowercase','and','the')
    # ASCII words require a real boundary, so words are not accepted as substrings of an unrelated edit.
    pat='|'.join((r'(?<![a-z])'+re.escape(w)+r'(?![a-z])' if w.isascii() else re.escape(w)) for w in sorted(set(words),key=len,reverse=True))
    rest=re.sub(pat,' ',rest,flags=re.I);rest=re.sub(r'[\s,;:、。.!]+','',rest)
    if rest:raise ValueError(HELP+' 不执行额外编辑、反向排序或未绑定的条件。')
    return values

P='{http://schemas.openxmlformats.org/presentationml/2006/main}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
def selected_parts(path,nums):
    if not isinstance(nums,list) or not 2<=len(nums)<=26 or any(type(n) is not int or not 1<=n<=9999 for n in nums) or len(set(nums))!=len(nums):raise ValueError(HELP)
    with ZipFile(path) as z:
        names=z.namelist();members=set(names)
        if len(names)>65536 or len(names)!=len(members):raise ValueError('Ambiguous or oversized PPTX member inventory')
        def read(n,limit):
            if n not in members or z.getinfo(n).file_size>limit:raise ValueError('Missing or oversized selected presentation part')
            data=z.read(n)
            try:node=E.fromstring(data,E.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
            except E.XMLSyntaxError as e:raise ValueError('Malformed selected presentation XML') from e
            return node,data
        package,_=read('_rels/.rels',2*1024**2)
        main=[a for a in package if a.get('Type')==R[1:-1]+'/officeDocument']
        if len(main)!=1 or main[0].get('TargetMode','Internal')!='Internal' or main[0].get('Target') not in ('ppt/presentation.xml','/ppt/presentation.xml'):
            raise ValueError('Expected a unique local PowerPoint presentation part')
        pres,_=read('ppt/presentation.xml',4*1024**2);rr,_=read('ppt/_rels/presentation.xml.rels',4*1024**2)
        ids=pres.findall(P+'sldIdLst/'+P+'sldId')
        if not ids or len(ids)>9999 or max(nums)>len(ids):raise ValueError('Selected slide number lies outside the actual presentation order (1..'+str(len(ids))+')')
        rels={a.get('Id'):a for a in rr}
        if len(rels)!=len(rr):raise ValueError('Ambiguous presentation relationship')
        index=[];seen=set();sids=set()
        for e in ids:
            sid=e.get('id','');rid=e.get(R+'id');rel=rels.get(rid)
            if not re.fullmatch(r'[1-9]\d{0,9}',sid) or int(sid)>4294967295 or int(sid) in sids or rel is None or rel.get('Type')!=R[1:-1]+'/slide' or rel.get('TargetMode','Internal')!='Internal':
                raise ValueError('Ambiguous slide identity or non-local presentation page relationship')
            dest=rel.get('Target','');part=(dest[1:] if dest.startswith('/') else posixpath.normpath(posixpath.join('ppt',dest)))
            if part in seen or not re.fullmatch(r'ppt/slides/[^/\\?#:]+\.xml',part) or part not in members:
                raise ValueError('Slide order does not identify distinct existing local slide parts')
            seen.add(part);sids.add(int(sid));index.append((int(sid),part))
        result=[]
        for n in nums:
            sid,part=index[n-1];s,raw=read(part,16*1024**2)
            if s.tag!=P+'sld' or s.get('show','1') not in ('true','1'):raise ValueError('Selected page is hidden or not an ordinary visible native slide: '+str(n))
            result.append({'page':n,'slide_id':sid,'part':part,'slide_xml_sha256':sha256(raw).hexdigest()})
    return result
