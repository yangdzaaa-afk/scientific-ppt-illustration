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


def resolve(archive, root, literal):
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
    # Compare complete stored paragraph text; do not execute, paraphrase, search
    # substrings or use an author/displayed comment ordinal to infer identity.
    from manuscript_semantics import _visible_text
    skeleton=lambda value: ''.join(script_char(ch)[0] for ch in value)
    key=skeleton(literal)
    candidates=[]
    for n in comments.findall(W+'comment'):
        stored='\n'.join(_visible_text(p) for p in n.iter(W+'p'))
        if skeleton(stored)==key:
            candidates.append((n,stored))
    if len(candidates)!=1:
        raise ValueError(f"所引批注全文需唯一，实际匹配或上下标字形近似 {len(candidates)} 条；不改同词的其他位置。")
    note,stored=candidates[0]
    if stored!=literal:
        raise ValueError("所引文字与保存的批注字形并非精确匹配。")
    if (len(note)!=1 or note[0].tag!=W+'p'
            or any(n.tag not in (W+'pPr',W+'r') for n in note[0])
            or any(n.tag not in (W+'rPr',W+'t',W+'annotationRef') for r in note[0].findall(W+'r') for n in r)):
        raise ValueError("仅能核实普通单段批注文字；不从域、回复或复杂对象推断批注意思。")
    for r in note[0].findall(W+'r'):
        if r.find(W+'t') is None:
            continue
        rp=r.find(W+'rPr')
        if rp is None:
            continue
        safe={'vertAlign':{'baseline'}, 'position':{'0'}, 'vanish':{'0','off','false'},
              'webHidden':{'0','off','false'}, 'specVanish':{'0','off','false'}}
        for prop, values in safe.items():
            nodes=rp.findall(W+prop)
            if len(nodes)>1 or nodes and nodes[0].get(W+'val','') not in values:
                raise ValueError("批注文字本身有特殊字位或可见性设置，不能据此确认所引批注。")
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
