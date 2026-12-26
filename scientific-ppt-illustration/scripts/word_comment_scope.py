# SPDX-License-Identifier: MIT
"""Bind a quoted, single-paragraph note to its saved native Word range, not to an instruction."""
import posixpath
import re

from native_scripts import W, script_char

_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
_PACKAGE_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
_QUOTE = r'(?:“[^“”"\r\n]{1,240}”|"[^“”"\r\n]{1,240}")'
_PREFIX = re.compile(r'^(?:请)?(?:按|针对|仅针对|仅限)批注(?P<note>'+_QUOTE+r')[，,]')
_SUFFIX = re.compile(r'[，,](?:仅限|仅针对|只处理)批注(?P<note>'+_QUOTE+r')(?:所选(?:的)?(?:范围|原文|文字))?$')


def peel(request):
    """Only an explicit delimited note at a clause boundary narrows the edit."""
    m = _PREFIX.search(request)
    if m:
        return request[m.end():],m['note'][1:-1]
    m = _SUFFIX.search(request)
    if m:
        return request[:m.start()],m['note'][1:-1]
    return request,None


def _note_trace(note,tables):
    """Read the visible scientific baseline, including saved style inheritance, without changing the note."""
    from copy import deepcopy
    from word_literal_revision import _one,_signature
    if (len(note)!=1 or note[0].tag!=W+'p'
            or any(n.tag not in (W+'pPr',W+'r') for n in note[0])):
        raise ValueError("仅能核实普通单段批注文字；不从域、回复或复杂对象推断批注意思。")
    paragraph=note[0]
    prop=_one(paragraph,'pPr')
    style=_one(prop,'pStyle')
    if (style is not None and style.get(W+'val')=='CommentText'
            and all(('paragraph','CommentText') not in styles for _,styles,_ in tables)):
        # Common writers emit this conventional comment pStyle without a
        # definition in either saved style part. It adds no saved overrides;
        # retain the default paragraph/character style and document defaults.
        paragraph=deepcopy(paragraph)
        pp=_one(paragraph,'pPr');pp.remove(_one(pp,'pStyle'))
    runs=[]
    for run in paragraph.findall(W+'r'):
        # The annotation number is native Word UI, not part of the quoted
        # note. Never skip an annotation run that also contains text.
        if any(c.tag not in (W+'rPr',W+'t',W+'annotationRef') for c in run):
            raise ValueError("不能从批注中的域或非文字对象确认逐字引文。")
        if run.find(W+'annotationRef') is not None:
            if run.find(W+'t') is not None:raise ValueError("混合批注标号与正文的 run 无法核实。")
            continue
        runs.append(run)
    return _signature(runs,paragraph,tables,'t')


def resolve(archive, root, literal, tables):
    """The backing revision writer uses word/comments.xml. Prove this is the linked part."""
    from office_output import xml
    from word_tracked_edits import _comment
    rel_part = 'word/_rels/document.xml.rels'
    rels = [] if rel_part not in archive.namelist() else [
        n for n in xml(archive.read(rel_part)).findall(_PACKAGE_REL) if n.get('Type')==_REL]
    if len(rels)!=1 or rels[0].get('TargetMode','Internal')!='Internal':
        raise ValueError("找不到唯一、内部绑定的 Word 批注部件；不修改。")
    target=posixpath.normpath(posixpath.join('word',rels[0].get('Target',''))).lstrip('/')
    if target!='word/comments.xml' or target not in archive.namelist():
        raise ValueError("当前原生修订器不能核实该批注部件的路径；不修改。")
    comments=xml(archive.read(target))
    if comments.tag!=W+'comments':
        raise ValueError("Invalid main-story Word comments part")
    # Use the same saved scientific script/visibility proof as the target
    # text, not just w:t. A quote in a note is literal: CO_{2} is not CO₂.
    from manuscript_semantics import _visible_text
    wanted=tuple(script_char(ch) for ch in literal)
    key=''.join(ch for ch,_ in wanted)
    candidates=[]; possible_hidden=[]
    for n in comments.findall(W+'comment'):
        stored='\n'.join(_visible_text(p) for p in n.iter(W+'p'))
        flat=''.join(script_char(ch)[0] for ch in stored)
        if flat==key:candidates.append(n)
        elif len(flat)>len(key):
            # A second note with omitted hidden characters could display the
            # same quote. Check only text that can actually collapse to it.
            it=iter(flat)
            if all(c in it for c in key):possible_hidden.append(n)
    if len(candidates)!=1:
        raise ValueError(f"所引批注全文及科学字形须唯一，匹配或近似 {len(candidates)} 条；不退回作者或序号。")
    note=candidates[0]
    if _note_trace(note,tables)!=wanted:
        raise ValueError("所引批注与保存的实际上下标不符；不改正文。")
    for other in possible_hidden:
        _note_trace(other,tables)  # unresolved or concealed text prevents a unique visible-note claim
    identity=note.get(W+'id','')
    if not re.fullmatch(r'(?:0|[1-9][0-9]{0,9})',identity) or int(identity)>2147483647:
        raise ValueError("批注标识不是可核实的唯一整数")
    kinds=('commentRangeStart','commentRangeEnd','commentReference')
    for n in [*comments.findall(W+'comment'),*root.iter(*(W+k for k in kinds))]:
        raw=n.get(W+'id','')
        m=re.fullmatch(r'([+-]?)([0-9]+)',raw)
        if raw!=identity and m:
            digits=m[2].lstrip('0') or '0'
            if (m[1]!='-' or digits=='0') and digits==identity:
                raise ValueError("Ambiguous native comment ID spelling")
    selected=_comment(root,comments,identity)
    ref=next(n for n in root.iter(W+'commentReference') if n.get(W+'id')==identity)
    end=next(n for n in root.iter(W+'commentRangeEnd') if n.get(W+'id')==identity)
    p=end.getparent();r=ref.getparent()
    if (not selected or p.getparent().tag!=W+'body' or r.tag!=W+'r' or r.getparent() is not p
            or p.index(r)<=p.index(end) or any(n.tag not in (W+'rPr',W+'commentReference') for n in r)):
        raise ValueError("批注范围及引用标记须指向同一个普通正文段落；不猜测跨段或嵌套对象。")
    return identity,comments,selected
