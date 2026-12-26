# SPDX-License-Identifier: MIT
"""Bind one quoted native Word text revision in a frozen manuscript copy."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile

from native_scripts import W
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
        return sha256(data).hexdigest(),xml(z.read("word/document.xml"))


def bind(path, edit, expected):
    from manuscript_objects import _revision_edits
    from word_tracked_edits import _locate, _segments
    from native_scripts import scientific_segments
    from copy import deepcopy
    path=Path(path)
    if path.suffix.lower()!=".docx":raise ValueError("选择当前要修改的一份 DOCX，其他文档不动。")
    digest,root=_parts(path)
    if digest!=expected:raise ValueError("Word source changed since it was frozen")
    old,new,action=edit["old"],edit["new"],edit["action"]
    if action=="replace":
        # A second visible occurrence in a protected field/other paragraph is not
        # permission to guess which occurrence the author meant.
        bodies=list(root.find(W+"body").iter(W+"p"))
        occ=sum(len(list(re.finditer("(?="+re.escape(old)+")","".join(n.text or "" for n in p.iter(W+"t"))))) for p in bodies)
        if occ!=1:raise ValueError(f"需要正文中唯一可见原文，当前命中 {occ} 处；不猜测、不修改。")
        row={"anchor":old,"replace":new}
        p,_,_,_,_=_locate(row,list(_segments(root)),root,None)
        if p.getparent().tag!=W+"body": raise ValueError("选择普通正文段落，不修改表格、文本框或其他范围。")
        if "".join(t for t,_ in scientific_segments(new))==old:
            raise ValueError("Visible text is unchanged; use a separate formatting decision")
        return {"source_sha256":digest,"paragraph":bodies.index(p)+1,"operations":{"tracked_edits":[row]}}
    # Exact adjacent replacement pair, same original author/time, not a partial
    # match or unrelated simultaneous acceptance of pre-existing revisions.
    if action not in ("accept","reject"):raise ValueError("Unknown Word text decision")
    visible_new="".join(t for t,_ in scientific_segments(new))
    pairs=[]
    for d in root.iter(W+"del"):
        i=d.getnext()
        if i is None or i.tag!=W+"ins":continue
        if "".join(n.text or "" for n in d.iter(W+"delText"))!=old or "".join(n.text or "" for n in i.iter(W+"t"))!=visible_new:continue
        pairs.append((d,i))
    if len(pairs)!=1:raise ValueError("未找到唯一匹配原文与新文的相邻删除/插入修订对；不会只处理一半。")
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
