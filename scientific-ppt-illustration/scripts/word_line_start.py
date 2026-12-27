# SPDX-License-Identifier: MIT
"""A confirmed main-story line-number origin, not a journal-name default or a text edit."""
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import re
from zipfile import ZipFile
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

HELP="Supply a standalone main-manuscript profile and a unique visible first paragraph immediately after its named heading. Number eligible main-story text only; no other edits or host refresh."
def requested(text):
    t=text or ''
    return bool(re.search(r'行号|逐行编号',t) and re.search(r'从|起点',t))

def _intent(t):
    q=re.sub(r'\s+','',t or '')
    # Bind the purpose and anchor, not every instruction containing the word "number".
    m=re.fullmatch(r'(?:请)?按(?:我)?(?:所|附带|提供)?附?的?期刊规范排版(?:这篇)?(?:Word)?主文[,，;；]只改行号[:：]'
                   r'从(?:摘要正文的|[“"](?P<head>[^”"]{1,100})[”"]标题后的)[“"](?P<prefix>[^”"]{1,100})[”"]段(?:开始|起)连续逐行编号[,，;；]'
                   r'(?:前面的标题页和摘要标题不编号|标题和前文不编号)[。.;；，,]?(?:(?:其余格式、文献域、公式、图和SI保持不变|其余不动)[。.]?)?',q,re.I)
    if not m:raise ValueError(HELP)
    # Spaces in literal headings are significant; preserve them from the original request.
    labels=re.findall(r'[“"]([^”"]+)[”"]',t)
    if len(labels)!=(2 if m['head'] else 1):raise ValueError(HELP)
    return (labels[0] if m['head'] else 'Abstract'),labels[-1]

def _flag(node):
    if node is None:return None
    v=node.get(W+'val','true')
    if v not in ('1','0','true','false','on','off'):raise ValueError('Unknown Word on/off value in numbering or visibility')
    return v in ('1','true','on')

def _style_flag(styles,root,p,group,prop,run=None):
    """Direct → character/paragraph ancestry → document defaults; fail closed on unresolvable styles."""
    def flag(elem,path):
        nodes=elem.findall(path) if elem is not None else []
        if len(nodes)>1:raise ValueError('Ambiguous Word style or property')
        return _flag(nodes[0]) if nodes else None
    path=W+group+'/'+W+prop
    for obj in ([run] if run is not None else [])+[p]:
        value=flag(obj,path)
        if value is not None:return value
    ids=[]
    if run is not None:
        node=run.find(W+'rPr/'+W+'rStyle')
        if node is not None:ids.append(node.get(W+'val'))
    n=p.find(W+'pPr/'+W+'pStyle')
    ids.append(n.get(W+'val') if n is not None else next((key for key,el in styles.items() if el.get(W+'type')=='paragraph' and el.get(W+'default') in ('1','true','on')),None))
    for key in ids:
        visited=set()
        while key:
            if key in visited or key not in styles:raise ValueError('Unknown or cyclic Word style ancestry in numbering scope')
            visited.add(key);sty=styles[key];value=flag(sty,path)
            if value is not None:return value
            n=sty.find(W+'basedOn');key=n.get(W+'val') if n is not None else None
    return bool(flag(root,W+'docDefaults/'+W+group+'Default/'+path))

def _literal(p,styles,styroot):
    from manuscript_semantics import _visible_text
    markprops=p.find(W+'pPr/'+W+'rPr')
    if markprops is not None and any(_flag(markprops.find(W+tag)) for tag in ('vanish','webHidden','specVanish')):
        raise ValueError('Do not bind a hidden paragraph mark as the numbering origin')
    for child in p:
        if child.tag in (W+'pPr',W+'bookmarkStart',W+'bookmarkEnd',W+'proofErr'):continue
        if child.tag!=W+'r' or any(c.tag not in (W+'t',W+'rPr') for c in child):
            raise ValueError('The heading or line-number origin is not an ordinary visible text paragraph')
        if any(_style_flag(styles,styroot,p,'rPr',flag,child) for flag in ('vanish','webHidden')):
            raise ValueError('Do not bind a hidden heading or abstract origin')
    return _visible_text(p).strip()

def _source_rule(path,request):
    if path is None or isinstance(path,dict):raise ValueError(HELP)
    src=Path(path)
    if src.suffix.lower()!='.json' or src.stat().st_size>128*1024:raise ValueError(HELP)
    raw=src.read_bytes()
    def unique(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError('Duplicate profile property')
            d[k]=v
        return d
    spec=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique)
    if (not isinstance(spec,dict) or set(spec)-{'schema','name','roles','provenance','layout'} or spec.get('roles',{})!={}
            or spec.get('schema','scientific-manuscript-spec-v1')!='scientific-manuscript-spec-v1'):raise ValueError(HELP)
    prov=spec.get('provenance');layout=spec.get('layout');heading,prefix=_intent(request)
    if (not isinstance(prov,dict) or not all(isinstance(prov.get(k),str) and prov[k].strip() for k in ('journal','article_type','url'))
            or prov.get('part')!='main' or prov.get('stage') not in ('initial','revision','final') or not isinstance(layout,dict)):
        raise ValueError('Explicit author-confirmed journal, article type, stage, main role and guideline source required; not a catalog fallback')
    if set(layout)=={'line_numbers_from'}:
        if layout['line_numbers_from']!={'after_heading':heading,'paragraph_prefix':prefix}:raise ValueError('Request and reviewed line origin disagree')
        sections=None
    elif set(layout)=={'sections'}:
        rows=layout['sections']
        if (not isinstance(rows,list) or not rows or any(not isinstance(x,dict) or set(x)!={'index','line_numbers'} or
                type(x['index'])!=int or type(x['line_numbers'])!=int or x['line_numbers']!=1 for x in rows)):raise ValueError(HELP)
        sections=[x['index'] for x in rows]
    else:raise ValueError(HELP)
    return heading,prefix,sections,prov,sha256(raw).hexdigest()

def bind(request, paths):
    from journal_document_roles import _hint, verify_pair
    files=[Path(p) for p in paths];docs=[p for p in files if p.suffix.lower()=='.docx'];specs=[p for p in files if p.suffix.lower()=='.json']
    if len(specs)!=1 or len(docs) not in (1,2) or len(files)!=len(docs)+1:raise ValueError(HELP)
    si=None
    if len(docs)==2:
        si_docs=[p for p in docs if _hint(p)=='si']
        if len(si_docs)!=1:raise ValueError('Identify the separate protected companion as SI.docx; do not infer main/SI from order')
        si=si_docs[0];docs.remove(si);verify_pair(docs[0],si)
    if _hint(docs[0])=='si':raise ValueError('A known supplementary file is not the requested main manuscript')
    h,q,secs,prov,digest=_source_rule(specs[0],request)
    return {'source':str(docs[0]),'spec':str(specs[0]),**({'protected_si':str(si)} if si else {}),
            'line_origin':{'profile_sha256':digest,'heading':h,'paragraph_prefix':q,'journal':prov['journal'],
                           'article_type':prov['article_type'],'stage':prov['stage'],'part':'main'}}

def _canon(node):
    from lxml import etree as E
    return E.tostring(node,method='c14n',exclusive=True)
def _retained(props):
    return (W+'rPr',W+'sectPr') if props.tag==W+'pPr' else (W+'headerReference',W+'footerReference')

def resolve_marks(root,receipt,reject):
    """Accept/reject *only this pass* in memory. Marker snapshots exclude unmodified references/section breaks."""
    selected={r['id']:r for r in receipt}
    marks=[m for m in root.iter(W+'pPrChange',W+'sectPrChange') if m.get(W+'id') in selected]
    if (len(selected)!=len(receipt) or len(marks)!=len(selected) or any(len(m)!=1 or
            m.get(W+'author')!='Scientific PPT Illustration' or
            m.tag!=W+selected[m.get(W+'id')]['kind'] or m[0].tag!=m.getparent().tag for m in marks)):
        raise ValueError('Tracked numbering receipt does not match document')
    for mark in marks:
        props=mark.getparent();key=mark.get(W+'id');prior=deepcopy(mark[0]);props.remove(mark)
        if reject:
            keeps=[n for n in props if n.tag in _retained(props)]
            if props.tag==W+'sectPr':
                for i,n in enumerate(keeps):prior.insert(i,n)
            else:
                for n in keeps:prior.append(n)
            if selected[key]['parent_existed']:props.getparent().replace(props,prior)
            else:props.getparent().remove(props)

def apply(source,profile,destination,request,allow_host=False,*,expected_main=None,expected_profile=None,protected_companion=None):
    from lxml import etree as E
    from manuscript_semantics import _visible_text
    from docx import Document
    from docx.oxml import OxmlElement
    from word_layout import _section_page
    from word_revision_inventory import inspect
    from tempfile import TemporaryDirectory
    import os
    from journal_document_roles import _hint
    if (_hint(source)=='si' or destination.suffix.lower()!='.docx' or destination.exists() or destination.is_symlink()):
        raise ValueError('Select a main manuscript and a new Word candidate path, not a supplement or an existing file')
    if allow_host:raise ValueError('This scoped numbering operation is offline only')
    h,prefix,expected,prov,profile_sha=_source_rule(profile,request)
    data=source.read_bytes()
    if ((expected_main is not None and sha256(data).hexdigest()!=expected_main) or
            (expected_profile is not None and profile_sha!=expected_profile)):raise ValueError('The checked main manuscript or profile changed; rebind current inputs')
    doc=Document(BytesIO(data));root=doc.element
    with ZipFile(BytesIO(data)) as archive:
        if len(archive.namelist())!=len(set(archive.namelist())) or any(n.startswith('_xmlsignatures/') for n in archive.namelist()):raise ValueError('Duplicate or signed package; refusing numbering changes')
        rv=inspect(archive,root);settings=E.fromstring(archive.read('word/settings.xml'))
        if rv['unresolved_revision_elements'] or rv['track_changes_setting'] not in ('absent','off') or settings.find(W+'documentProtection') is not None:raise ValueError('Resolve existing revisions, active tracking or document protection before this scoped formatting change')
        styroot=E.fromstring(archive.read('word/styles.xml'));styles={s.get(W+'styleId'):s for s in styroot.findall(W+'style')}
        if len(styles)!=len(styroot.findall(W+'style')):raise ValueError('Duplicate Word style identities')
        if 'word/numbering.xml' in archive.namelist() and E.fromstring(archive.read('word/numbering.xml')).find('.//'+W+'suppressLineNumbers') is not None:
            raise ValueError('Custom list numbering suppresses manuscript lines; review the template first')
        extra='word/stylesWithEffects.xml'
        if extra in archive.namelist() and any(_flag(n) for n in E.fromstring(archive.read(extra)).iter(W+'suppressLineNumbers')):
            raise ValueError('Review alternate effect-style suppression before applying line numbers')
        body=root.body;ps=list(body.findall(W+'p'));visible=[_visible_text(p).strip() for p in ps]
        if any(n.tag not in (W+'p',W+'tbl',W+'sectPr') for n in body):raise ValueError('Unknown or nested main-story blocks; cannot certify a numbering origin')
        heads=[i for i,v in enumerate(visible) if v==h];hits=[i for i,v in enumerate(visible) if re.match(re.escape(prefix)+r'(?:$|[\s:：.。;；,，—–-])',v)]
        if len(heads)!=1 or len(hits)!=1 or hits[0]!=heads[0]+1 or ps[heads[0]].getnext() is not ps[hits[0]]:
            raise ValueError('Require exactly one visible heading immediately followed by the specified first abstract paragraph')
        first=hits[0];_literal(ps[first-1],styles,styroot);_literal(ps[first],styles,styroot)
        # An ordinary-looking run can still be the cached result of a field opened in an earlier paragraph.
        depth=0
        for el in root.iter():
            if el in (ps[first-1],ps[first]) and depth:raise ValueError('The proposed origin is inside a cross-paragraph Word field')
            if el.tag==W+'fldChar':
                event=el.get(W+'fldCharType')
                if event=='begin':depth+=1
                elif event=='end':depth-=1
                elif event!='separate':raise ValueError('Unknown Word field boundary')
                if depth<0:raise ValueError('Incomplete Word field boundaries')
        if depth:raise ValueError('Incomplete Word field across manuscript text')
        if any(_style_flag(styles,styroot,p,'pPr','suppressLineNumbers') for p in ps[first:]):
            raise ValueError('A body paragraph already suppresses line numbers directly or through its style; review or resolve the conflicting template')
        known=[n for q in ps if (n:=q.find(W+'pPr/'+W+'sectPr')) is not None]+body.findall(W+'sectPr')
        if len(body.findall(W+'sectPr'))!=1 or list(root.iter(W+'sectPr'))!=known:raise ValueError('Unknown or nested section break; review before numbering')
        sections=list(doc.sections);idx=1+sum(p.find(W+'pPr/'+W+'sectPr') is not None for p in ps[:first])
        if expected is not None and expected!=list(range(idx,len(sections)+1)):raise ValueError('Reviewed section selection does not match all sections from the anchored abstract onward')
        if any(len(sec._sectPr.findall(W+'lnNumType'))>1 or any(set(e.attrib)-{W+x for x in ('countBy','start','restart','distance')}
                for e in sec._sectPr.findall(W+'lnNumType')) for sec in sections):
            raise ValueError('Unsupported existing line-number metadata; review before changing the template')
        if any(s._sectPr.find(W+'lnNumType') is not None for s in sections[:idx-1]):raise ValueError('A front section already has an independent numbering policy; review it first')
        original=_canon(root);receipt=[];serial=max((int(i) for n in root.iter() if (i:=n.get(W+'id','')).isdigit()),default=0)
        stamp=datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
        def mark(props,old,had):
            ch=OxmlElement('w:'+E.QName(props).localname+'Change');key=str(serial+len(receipt)+1)
            for k,v in [('id',key),('author','Scientific PPT Illustration'),('date',stamp)]:ch.set(W+k,v)
            for n in list(old):
                if n.tag in _retained(props):old.remove(n)
            if any(not isinstance(n.tag,str) or not n.tag.startswith(W) for n in old.iter()):
                raise ValueError('Unsupported extended previous Word formatting; no ambiguous revision written')
            ch.append(old);props.append(ch);receipt.append({'id':key,'kind':E.QName(ch).localname,'parent_existed':had})
        for p in ps[:first]:
            if _style_flag(styles,styroot,p,'pPr','suppressLineNumbers'):continue
            had=p.pPr is not None;prop=p.get_or_add_pPr();old=deepcopy(prop)
            suppress=prop.find(W+'suppressLineNumbers')
            if suppress is None:
                suppress=OxmlElement('w:suppressLineNumbers')
                later='pBdr shd tabs suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange'
                prop.insert_element_before(suppress,*['w:'+n for n in later.split()])
            suppress.set(W+'val','1');mark(prop,old,had)
        for i,sec in enumerate(sections[idx-1:],idx):
            prop=sec._sectPr;old=deepcopy(prop);_section_page(sec,{'line_numbers':1});num=prop.find(W+'lnNumType')
            if i==idx:num.set(W+'start','0')
            else:num.attrib.pop(W+'start',None)
            if _canon(old)!=_canon(prop):mark(prop,old,True)
        if not receipt:raise ValueError('Already has the requested line-number origin; no new document written')
        rolled=deepcopy(root);resolve_marks(rolled,receipt,True)
        if _canon(rolled)!=original:raise ValueError('Word line-number revision reversal mismatch; no output')
        saved=E.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True);buf=BytesIO()
        with ZipFile(buf,'w') as output:
            for f in archive.infolist():output.writestr(deepcopy(f), saved if f.filename=='word/document.xml' else archive.read(f))
    companion=None
    if protected_companion:
        from workflow_engine import _digest
        si,expected_si=protected_companion
        if _digest(si)!=expected_si:raise ValueError('The supplied protected SI changed during verification; no candidate written')
        companion={'filename':si.name,'sha256':expected_si,'modified':False}
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        staged=Path(temp)/'candidate.docx';staged.write_bytes(buf.getvalue());os.link(staged,destination)
    return {'source_sha256':sha256(data).hexdigest(),'profile_sha256':profile_sha,'changed_part':'word/document.xml','spec':prov['journal'],
            'protected_si':companion,'line_numbering':{'heading':h,'first_paragraph':first+1,'first_section':idx,'last_section':len(sections),'interval':1,
            'first_line':1,'scope':{k:prov[k] for k in ('journal','article_type','stage','part','url')},'property_revisions':receipt,
            'rollback_check':'Rejecting these native paragraph/section properties restores the original document XML; original file retained.',
            'boundary':'Eligible main-story lines only; Word does not number every table cell, image, text box or header/footer line. No Word desktop acceptance, page count or journal-wide compliance verified.'}}
