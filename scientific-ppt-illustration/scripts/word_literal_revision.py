# SPDX-License-Identifier: MIT
"""Bind one quoted native Word text revision in a frozen manuscript copy."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile

from native_scripts import W, scientific_segments, script_char
from office_output import xml

OLD = r'[“"](?P<old>[^“”"\n]{1,240})[”"]'
NEW = r'[“"](?P<new>[^“”"\n]{1,240})[”"]'
PAIR = r"(?:把|将)" + OLD + r"(?:改为|改成|替换为|替换成)" + NEW
EDIT = re.compile(r"(?:请)?(?:在)?(?:Word(?:文档|正文)?|正文|主文)(?:中|里)?[，,、 ]*(?:请)?(?:用|以|采用)?修订(?:模式|痕迹)?[，,、 ]*" + PAIR, re.I)
DECIDE = re.compile(r"(?:请)?(?:只|仅)?(?P<action>接受|拒绝|撤销)(?:Word(?:正文|文档)?|正文|主文)(?:中|里)?(?:的)?" + PAIR + r"(?:的)?(?:这(?:一)?(?:处|项)|此处)?(?:文字|文本)?修订", re.I)


_KEEP_SI=re.compile(r"[,，;；]\s*(?:(?:SI|补充材料|补充信息)\s*(?:保持不变|不动|不改动|不变)|(?:不修改|不改动)\s*(?:SI|补充材料|补充信息))\s*[。.]?\s*$",re.I)
_EXPLICIT_MAIN=re.compile(r"^\s*(?P<please>请\s*)?(?P<lead>(?:(?:只|仅)?\s*在)|(?:(?:只|仅)?\s*(?:接受|拒绝|撤销)))?\s*(?:Word\s*(?:文档\s*)?)?(?:正文|主文)(?=[\s，中里的用以采修把将,])",re.I)


def intent(request):
    """Keep quoted scientific text literal. Do not strip case, punctuation or indices inside it."""
    from word_caption_revision import peel as peel_caption
    # A trailing hold clause is a scope restriction, never an extra action or
    # permission to infer the target from the excluded document alone. Quoted
    # source/replacement text ends with its quotation mark, not this clause.
    hold={}
    suffix=_KEEP_SI.search(request)
    if suffix and "修订" in request and re.search(r'[“"]',request):
        m=_EXPLICIT_MAIN.match(request)
        if not m:return {"issue":"请正面指定只修订主文/正文；不从“SI 不动”或附件顺序推断目标。"}
        lead=re.sub(r"(?:只|仅)\s*在","在",m["lead"] or "")
        request=(m["please"] or "")+lead+"主文"+request[m.end():suffix.start()]
        hold={"document_role":"main","preserve_document":"si"}
    request,caption=peel_caption(request)
    if caption.get("issue"):return caption
    # Word/正文 are often separated by spaces. Never fold whitespace in the manuscript literals.
    text="".join(piece if j % 2 else re.sub(r"\s+", "", piece)
                 for j,piece in enumerate(re.split(r'([“"][^“”"\n]*[”"])', request.strip()))).rstrip("。")
    if not (re.search(r"word|正文|主文",text,re.I) and "修订" in text and re.search(r'[“"]',text)):
        return None
    suffix=re.search(r"[，,]\s*(?:其余不动|其余不变|保留其他修订|其他修订不变)$",text)
    if suffix: text=text[:suffix.start()]
    from word_comment_scope import peel
    text,note=peel(text)
    match=EDIT.fullmatch(text) or DECIDE.fullmatch(text)
    if not match:
        return {"issue":"请分别提出一处 Word 文字修订或一处接受/拒绝决定，明确引号中的原文和新文；不会默认接受全部或处理附加动作。"}
    old,new=match["old"],match["new"]
    if not old.strip() or not new.strip() or old==new or any(ord(c)<32 for c in old+new):
        return {"issue":"请提供不同且非空的单行原文与新文。"}
    if note is not None and caption:return {"issue":"请只用一个唯一定位条件；不会丢弃图注编号或批注约束。"}
    if note is not None and (not note.strip() or any(ord(c)<32 for c in note)):
        return {"issue":"请逐字引用一条非空的单段批注。"}
    action=match.groupdict().get("action")
    return {**caption,**hold,"action":("accept" if action=="接受" else "reject" if action else "replace"),"old":old,"new":new,**({"comment_text":note} if note is not None else {})}


def _quoted(text):
    """Braced notation means scientific script in the request, not in a stored run."""
    return tuple((ch, level) for part, level in scientific_segments(text) for ch in part)


def _one(parent, name):
    nodes = [] if parent is None else parent.findall(W + name)
    if len(nodes) > 1:
        raise ValueError("Conflicting Word run or style properties")
    return nodes[0] if nodes else None


def _value(parent, name, default=None):
    node = _one(parent, name)
    return default if node is None else node.get(W + 'val', '')


def _style_tables(z):
    """Consider saved internal Word style variants, never external templates."""
    from posixpath import normpath, join
    rels = 'word/_rels/document.xml.rels'
    links = () if rels not in z.namelist() else xml(z.read(rels))
    paths = []
    for link in links:
        if link.get('Type','').rsplit('/',1)[-1] not in ('styles','stylesWithEffects'):
            continue
        target = link.get('Target','')
        path = normpath(target.lstrip('/') if target.startswith('/') else join('word',target))
        if link.get('TargetMode','Internal') != 'Internal' or path not in z.namelist():
            raise ValueError("Cannot verify the saved Word style part")
        if path not in paths:
            paths.append(path)
    tables = []
    for path in paths:
        root = xml(z.read(path)); styles = {}; defaults = {}
        for style in root.findall(W+'style'):
            kind, key = style.get(W+'type'), style.get(W+'styleId')
            if kind not in ('paragraph','character'):
                continue
            if not key or (kind,key) in styles:
                raise ValueError("Ambiguous Word style identity")
            styles[kind,key] = style
            if style.get(W+'default','0') in ('1','true','on'):
                if kind in defaults:
                    raise ValueError("Ambiguous default Word style")
                defaults[kind] = key
        tables.append((root.find(W+'docDefaults/'+W+'rPrDefault/'+W+'rPr'),styles,defaults))
    return tables or [(None,{}, {})]


def _run_level(run, paragraph, tables):
    direct = _one(run,'rPr'); levels = set()
    for base,styles,defaults in tables:
        props = [base]
        for kind,key in [('paragraph',_value(_one(paragraph,'pPr'),'pStyle',defaults.get('paragraph'))),
                         ('character',_value(direct,'rStyle',defaults.get('character')))]:
            chain = []; seen = set()
            while key is not None:
                if key in seen or (kind,key) not in styles:
                    raise ValueError("Unknown or cyclic Word style on the quoted text")
                seen.add(key); style = styles[kind,key]
                chain.append(_one(style,'rPr')); key = _value(style,'basedOn')
            props.extend(reversed(chain))
        state = {}
        for block in [*props,direct]:
            if block is not None and any(c.tag.endswith('}AlternateContent') for c in block):
                raise ValueError("Conditional Word formatting on the quoted text is unsupported")
            if any(_value(block,k,'0').lower() not in ('0','off','false')
                   for k in ('vanish','webHidden','specVanish')):
                raise ValueError("Cannot certify a hidden or conditionally hidden revision")
            for tag in ('vertAlign','position'):
                value = _value(block,tag)
                if value is not None:
                    state[tag] = value
        align = {'baseline':None,'superscript':30000,'subscript':-25000}
        if state.get('vertAlign','baseline') not in align or int(state.get('position',0)) != 0:
            raise ValueError("Cannot confirm a visible ordinary/subscript/superscript run")
        levels.add(align[state.get('vertAlign','baseline')])
    if len(levels) != 1:
        raise ValueError("Word style variants disagree about scientific script placement")
    return levels.pop()


def _signature(runs, paragraph, tables, tag, span=None):
    """Read actual current text/placement, never historical w:rPrChange formatting."""
    trace = []; offset = 0
    for run in runs:
        if run.tag != W+'r' or any(c.tag not in (W+'rPr',W+tag) for c in run):
            raise ValueError("Quoted revision contains a field, break or other nonliteral object")
        text = ''.join(n.text or '' for n in run.findall(W+tag))
        lo,hi = (0,len(text)) if span is None else (max(0,span[0]-offset),min(len(text),span[1]-offset))
        offset += len(text)
        if hi <= lo:
            continue
        level = _run_level(run,paragraph,tables)
        for ch in text[lo:hi]:
            glyph,encoded = script_char(ch)
            if encoded is not None and level is not None:
                raise ValueError("Unicode and native Word scripts are both applied; placement is ambiguous")
            trace.append((glyph,encoded or level))
    return tuple(trace)


def _glyphs(text):
    return ''.join(script_char(c)[0] for c in text)


def _parts(path, note=None, *, caption=None):
    data=path.read_bytes()
    with ZipFile(BytesIO(data)) as z:
        names=z.namelist()
        if (len(names)!=len(set(names)) or any(n.lower().startswith("_xmlsignatures/") for n in names)
                or "word/vbaProject.bin" in names):
            raise ValueError("Refusing signed, duplicate-part or macro document")
        if "word/settings.xml" in names:
            s=xml(z.read("word/settings.xml"))
            if any(n.get(W+"enforcement","").casefold() in ("true","1","on") for n in s.iter(W+"documentProtection")):
                raise ValueError("Word document protection is enforced; do not bypass it")
        root=xml(z.read("word/document.xml"))
        scope=None
        tables=_style_tables(z)
        if note is not None:
            from word_comment_scope import resolve
            scope=resolve(z,root,note,tables)
        if caption is not None:
            from word_caption_revision import select
            scope=select(z,root,caption)
        return sha256(data).hexdigest(),root,tables,scope


def bind(path, edit, expected):
    from manuscript_objects import _revision_edits
    from word_tracked_edits import _locate, _segments
    from copy import deepcopy
    path=Path(path)
    if path.suffix.lower()!=".docx":raise ValueError("选择当前要修改的一份 DOCX，其他文档不动。")
    figure=edit.get("figure_caption")
    if figure or edit.get("preserve_document"):
        from word_caption_revision import document
        document([path],edit)
    digest,root,tables,scope=_parts(path,edit.get("comment_text"),caption=figure)
    caption,scope=(scope,None) if figure else (None,scope)
    if digest!=expected:raise ValueError("Word source changed since it was frozen")
    old,new,action=edit["old"],edit["new"],edit["action"]
    old_trace,new_trace=_quoted(old),_quoted(new)
    old_glyphs=''.join(ch for ch,_ in old_trace);new_glyphs=''.join(ch for ch,_ in new_trace)
    if action=="replace":
        # A second visible occurrence in a protected field/other paragraph is not
        # permission to guess which occurrence the author meant.
        bodies=list(root.find(W+"body").iter(W+"p"))
        if scope:
            identity,comments,selected=scope
            if any(n.tag!=W+"r" for n in selected):
                raise ValueError("批注所选范围不是完整、可编辑的普通原文。")
            anchor="".join(n.findtext(W+"t","") for n in selected)
            if _glyphs(anchor)!=old_glyphs:
                raise ValueError("批注的完整选区与引号原文不同；不会退回全稿查找。")
            row={"anchor":anchor,"replace":new,"comment":identity}
        else:
            count=0;anchor=None;comments=None
            for para in ([caption[0]] if caption else bodies):
                raw="".join(n.text or "" for n in para.iter(W+"t"))
                for hit in re.finditer("(?="+re.escape(old_glyphs)+")",_glyphs(raw)):
                    count+=1
                    if count==1:anchor=raw[hit.start():hit.start()+len(old_glyphs)]
            if count!=1:raise ValueError(f"需要正文中唯一可见原文，当前命中 {count} 处；如有精确选区，可在原请求末尾加“仅限批注”并逐字引用该条批注。不会猜测或修改。")
            row={"anchor":anchor,"replace":new,**({"figure_caption":figure} if figure else {})}
        p,runs,start,end,_=_locate(row,list(_segments(root)),root,comments,caption=caption)
        if p.getparent().tag!=W+"body": raise ValueError("选择普通正文段落，不修改表格、文本框或其他范围。")
        if _signature(runs,p,tables,'t',(start,end))!=old_trace:
            raise ValueError("引号中的原文与 Word 实际上下标不符；不修改。")
        if new_glyphs==old_glyphs:
            if old_trace==new_trace:
                raise ValueError("Same scientific text and script placement; no revision")
            # Raw Word run text can be identical when a scientific index moves.
            # Carry the checked OLD trace into execution; never derive an index
            # correction from a bare anchor or another occurrence.
            row["script_origin"] = old
        return {"source_sha256":digest,"paragraph":bodies.index(p)+1,"operations":{"tracked_edits":[row]},
                **({"comment_id":scope[0]} if scope else {})}
    # Exact adjacent replacement pair, same original author/time, not a partial
    # match or unrelated simultaneous acceptance of pre-existing revisions.
    if action not in ("accept","reject"):raise ValueError("Unknown Word text decision")
    pairs=[]
    if scope and (len(scope[2])!=2 or [n.tag for n in scope[2]]!=[W+"del",W+"ins"]):
        raise ValueError("批注完整选区不是这一对相邻的删除与插入修订；其他修订不作决定。")
    for d in ([scope[2][0]] if scope else caption[0].iter(W+"del") if caption else root.iter(W+"del")):
        i=d.getnext()
        if i is None or i.tag!=W+"ins":continue
        if (_glyphs("".join(n.text or "" for n in d.iter(W+"delText")))!=old_glyphs
                or _glyphs("".join(n.text or "" for n in i.iter(W+"t")))!=new_glyphs):
            continue
        p=d.getparent()
        if _signature(d,p,tables,'delText')==old_trace and _signature(i,p,tables,'t')==new_trace:
            pairs.append((d,i))
    if len(pairs)!=1:raise ValueError("未找到唯一匹配原文、新文及逐字上下标的相邻删除/插入修订对；不修改。")
    d,i=pairs[0];p=d.getparent()
    if (p.tag!=W+"p" or p.getparent().tag!=W+"body" or not d.get(W+"author") or not d.get(W+"date")
            or d.get(W+"author")!=i.get(W+"author") or d.get(W+"date")!=i.get(W+"date")):
        raise ValueError("修订对的段落、作者或时间不能相互核验。")
    if caption:
        from word_caption_revision import require_target
        if p is not caption[0]:raise ValueError("修订对不是指定图注的直接文字。")
        require_target(root,p,[d],0,len(old_glyphs),caption[1])
    rows=[{"id":n.get(W+"id"),"kind":k,"action":action} for n,k in ((d,"del"),(i,"ins"))]
    if rows[0]["id"] == rows[1]["id"]:raise ValueError("Ambiguous Word revision IDs")
    _revision_edits(deepcopy(root),rows)  # validate in memory; do not write or refresh fields in discovery
    return {"source_sha256":digest,"paragraph":list(root.find(W+"body").iter(W+"p")).index(p)+1,
            "operations":{"revisions":rows},**({"comment_id":scope[0]} if scope else {})}


def apply_bound(source, target, edit, expected, receipt, *, companion=None):
    from manuscript_objects import apply
    source,target=Path(source),Path(target)
    if target.suffix.lower()!=".docx" or target.exists() or target.is_symlink():
        raise ValueError("Supply a fresh .docx path; original and earlier versions stay untouched")
    def check_companion():
        if companion and (not (edit.get("figure_caption") or (edit.get("document_role"),edit.get("preserve_document"))==("main","si"))
                          or sha256(companion[0].read_bytes()).hexdigest()!=companion[1]):
            raise ValueError("Frozen main/SI companion changed")
    check_companion()
    observed=bind(source,edit,expected)
    if observed!=receipt:raise ValueError("Stale Word revision binding")
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        stage=Path(temp)/"revised.docx"
        result=apply(source,receipt["operations"],stage)
        with ZipFile(source) as a, ZipFile(stage) as b:
            if figure:=edit.get("figure_caption"):
                from word_caption_revision import unchanged_outside
                unchanged_outside(xml(a.read("word/document.xml")),xml(b.read("word/document.xml")),figure,a,b)
            if (set(a.namelist())!=set(b.namelist()) or any(a.read(k)!=b.read(k) for k in a.namelist()
                     if k not in {"word/document.xml","docProps/core.xml"})):
                raise ValueError("Non-target Word package parts changed")
        out_hash=sha256(stage.read_bytes()).hexdigest()
        if edit["action"]=="replace":
            undo=bind(stage,edit|{"action":"reject"},out_hash)
            if "comment_id" in receipt and (undo.get("comment_id"),undo["paragraph"])!=(receipt["comment_id"],receipt["paragraph"]):
                raise ValueError("Saved revision no longer belongs to the selected comment")
            if {r["id"] for r in undo["operations"]["revisions"]}!={r["id"] for r in result["tracked_edits"][0]["revisions"]}:
                raise ValueError("Cannot verify exact reversible Word text pair in saved DOCX")
        elif "comment_id" in receipt:
            # Reopen the decided copy: the same note must still enclose exactly
            # the requested visible text, not a neighboring duplicate pair.
            _,root,tables,scope=_parts(stage,edit["comment_text"])
            identity,_,selected=scope
            p=selected[0].getparent()
            literal=edit["new"] if edit["action"]=="accept" else edit["old"]
            if (identity!=receipt["comment_id"] or list(root.find(W+"body").iter(W+"p")).index(p)+1!=receipt["paragraph"]
                    or _signature(selected,p,tables,"t")!=_quoted(literal)):
                raise ValueError("Cannot verify the decided native text at the original comment range")
        if sha256(source.read_bytes()).hexdigest()!=expected:raise ValueError("Frozen source changed")
        check_companion()
        os.link(stage,target)
    return {**({"unchanged_companion":{"file":companion[0].name,"sha256":companion[1]}} if companion else {}),**({"figure_caption":edit["figure_caption"]} if edit.get("figure_caption") else {}),"source_sha256":expected,"output_sha256":out_hash,"action":edit["action"],"paragraph":receipt["paragraph"],
            **({"comment_id":receipt["comment_id"]} if "comment_id" in receipt else {}),
            "revisions":(result["tracked_edits"][0]["revisions"] if edit["action"]=="replace" else receipt["operations"]["revisions"]),
            "boundary":"OOXML saved; no Word desktop, field refresh, or unrelated decision."}
