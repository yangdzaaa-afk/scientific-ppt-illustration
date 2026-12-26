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


def intent(request):
    """Keep quoted scientific text literal. Do not strip case, punctuation or indices inside it."""
    # Word/正文 are often separated by spaces. Never fold whitespace in the manuscript literals.
    text="".join(piece if j % 2 else re.sub(r"\s+", "", piece)
                 for j,piece in enumerate(re.split(r'([“"][^“”"\n]*[”"])', request.strip()))).rstrip("。")
    if not (re.search(r"word|正文|主文",text,re.I) and "修订" in text and re.search(r'[“"]',text)):
        return None
    suffix=re.search(r"[，,]\s*(?:其余不动|其余不变|保留其他修订|其他修订不变)$",text)
    if suffix: text=text[:suffix.start()]
    match=EDIT.fullmatch(text) or DECIDE.fullmatch(text)
    if not match:
        return {"issue":"请分别提出一处 Word 文字修订或一处接受/拒绝决定，明确引号中的原文和新文；不会默认接受全部或处理附加动作。"}
    old,new=match["old"],match["new"]
    if not old.strip() or not new.strip() or old==new or any(ord(c)<32 for c in old+new):
        return {"issue":"请提供不同且非空的单行原文与新文。"}
    action=match.groupdict().get("action")
    return {"action":("accept" if action=="接受" else "reject" if action else "replace"),"old":old,"new":new}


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


def _parts(path):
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
        return sha256(data).hexdigest(),xml(z.read("word/document.xml")),_style_tables(z)


def bind(path, edit, expected):
    from manuscript_objects import _revision_edits
    from word_tracked_edits import _locate, _segments
    from copy import deepcopy
    path=Path(path)
    if path.suffix.lower()!=".docx":raise ValueError("选择当前要修改的一份 DOCX，其他文档不动。")
    digest,root,tables=_parts(path)
    if digest!=expected:raise ValueError("Word source changed since it was frozen")
    old,new,action=edit["old"],edit["new"],edit["action"]
    old_trace,new_trace=_quoted(old),_quoted(new)
    old_glyphs=''.join(ch for ch,_ in old_trace);new_glyphs=''.join(ch for ch,_ in new_trace)
    if action=="replace":
        # A second visible occurrence in a protected field/other paragraph is not
        # permission to guess which occurrence the author meant.
        bodies=list(root.find(W+"body").iter(W+"p"))
        count=0;anchor=None
        for para in bodies:
            raw="".join(n.text or "" for n in para.iter(W+"t"))
            for hit in re.finditer("(?="+re.escape(old_glyphs)+")",_glyphs(raw)):
                count+=1
                if count==1:anchor=raw[hit.start():hit.start()+len(old_glyphs)]
        if count!=1:raise ValueError(f"需要正文中唯一可见原文，当前命中 {count} 处；不猜测、不修改。")
        row={"anchor":anchor,"replace":new}
        p,runs,start,end,_=_locate(row,list(_segments(root)),root,None)
        if p.getparent().tag!=W+"body": raise ValueError("选择普通正文段落，不修改表格、文本框或其他范围。")
        if _signature(runs,p,tables,'t',(start,end))!=old_trace:
            raise ValueError("引号中的原文与 Word 实际上下标不符；不修改。")
        if new_glyphs==old_glyphs:
            raise ValueError("Visible text is unchanged; use a separate formatting decision")
        return {"source_sha256":digest,"paragraph":bodies.index(p)+1,"operations":{"tracked_edits":[row]}}
    # Exact adjacent replacement pair, same original author/time, not a partial
    # match or unrelated simultaneous acceptance of pre-existing revisions.
    if action not in ("accept","reject"):raise ValueError("Unknown Word text decision")
    pairs=[]
    for d in root.iter(W+"del"):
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
    rows=[{"id":n.get(W+"id"),"kind":k,"action":action} for n,k in ((d,"del"),(i,"ins"))]
    if rows[0]["id"] == rows[1]["id"]:raise ValueError("Ambiguous Word revision IDs")
    _revision_edits(deepcopy(root),rows)  # validate in memory; do not write or refresh fields in discovery
    return {"source_sha256":digest,"paragraph":list(root.find(W+"body").iter(W+"p")).index(p)+1,
            "operations":{"revisions":rows}}


def apply_bound(source, target, edit, expected, receipt):
    from manuscript_objects import apply
    source,target=Path(source),Path(target)
    if target.suffix.lower()!=".docx" or target.exists() or target.is_symlink():
        raise ValueError("Supply a fresh .docx path; original and earlier versions stay untouched")
    observed=bind(source,edit,expected)
    if observed!=receipt:raise ValueError("Stale Word revision binding")
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        stage=Path(temp)/"revised.docx"
        result=apply(source,receipt["operations"],stage)
        with ZipFile(source) as a, ZipFile(stage) as b:
            if (set(a.namelist())!=set(b.namelist()) or any(a.read(k)!=b.read(k) for k in a.namelist()
                     if k not in {"word/document.xml","docProps/core.xml"})):
                raise ValueError("Non-target Word package parts changed")
        out_hash=sha256(stage.read_bytes()).hexdigest()
        if edit["action"]=="replace":
            undo=bind(stage,edit|{"action":"reject"},out_hash)
            if {r["id"] for r in undo["operations"]["revisions"]}!={r["id"] for r in result["tracked_edits"][0]["revisions"]}:
                raise ValueError("Cannot verify exact reversible Word text pair in saved DOCX")
        if sha256(source.read_bytes()).hexdigest()!=expected:raise ValueError("Frozen source changed")
        os.link(stage,target)
    return {"source_sha256":expected,"output_sha256":out_hash,"action":edit["action"],"paragraph":receipt["paragraph"],
            "revisions":(result["tracked_edits"][0]["revisions"] if edit["action"]=="replace" else receipt["operations"]["revisions"]),
            "boundary":"OOXML saved; no Word desktop, field refresh, or unrelated decision."}
