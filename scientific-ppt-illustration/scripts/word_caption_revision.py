# SPDX-License-Identifier: MIT
"""One numbered main-story Figure caption, not an artwork, field update or scientific rewrite."""
import re
from copy import deepcopy
from pathlib import Path
from lxml import etree
from native_scripts import W

# Match only the initial scope, before quoted manuscript text. Preserve the
# Figure-space-S boundary; compacting "Figures 2" must not select Figure S2.
_SCOPE=re.compile(
    r'^(?P<lead>\s*(?:请\s*)?(?:(?:只|仅)?\s*(?:接受|拒绝|撤销)\s*|在\s*)?)'
    r'(?P<doc>(?:Word(?:\s*文档)?(?:\s*(?:正文|主文|SI|补充材料|补充信息))?|正文|主文|SI|补充材料|补充信息))\s*(?:中|里)?\s*的?\s*'
    r'(?:Figure(?=\s|[0-9])|Fig\.(?=\s|[s0-9])|Fig(?=\s|[0-9])|图)\s*(?P<n>S?[1-9][0-9]{0,8})\s*'
    r'(?:的\s*)?(?:图注|题注)',re.I)

def peel(request):
    m=_SCOPE.match(request)
    if not m:
        prefix=re.split(r'[“"]',request,maxsplit=1)[0]
        if "修订" in request and re.search(r"(?:图注|题注)",prefix) and re.search(r"Word|SI|主文|正文|补充材料|补充信息",prefix,re.I):
            return request,{"issue":"请在修订指令开头逐字指定一个完整 Word 图注编号（如 Figure 2 或 SI 图 S2）。"}
        return request,{}
    label=m['n'].upper();d=m['doc'].casefold();role='si' if re.search(r'si|补充材料|补充信息',d) else 'main' if re.search(r'正文|主文',d) else None
    if role=='si' and not label.startswith('S'):return request,{"issue":"请给出 SI 图注的完整 S 编号；不把 Figure 2 猜为 Figure S2。"}
    return m['lead']+'Word正文'+request[m.end():],{"figure_caption":label,**({"document_role":role} if role else {})}

def document(paths,edit):
    from journal_document_roles import _hint,verify_pair
    docs=[Path(p).resolve(strict=True) for p in paths]
    if not docs or len(set(docs))!=len(docs) or any(p.suffix.lower()!='.docx' for p in docs):raise ValueError("请仅提供当前 DOCX；附加数据或其他文稿不会作为修订依据。")
    role=edit.get('document_role')
    if len(docs)==1 and (not role or _hint(docs[0]) in (None,role)):return docs[0]
    if len(docs)==2 and role and (edit.get('figure_caption') or (role,edit.get('preserve_document'))==('main','si')):
        by={_hint(p):p for p in docs}
        if set(by)=={'main','si'}:
            verify_pair(by['main'],by['si']);return by[role]
    raise ValueError("只修改明确的一份正文或 SI。两份文稿同时提供时必须点名角色，且文件名能唯一确认各自身份。")

def select(archive,root,number):
    from linked_figure_identity import _caption_style
    from manuscript_objects import _text
    from word_figure_image import _number, _candidate
    from word_figure_label_style import _LABEL,require_label_style
    if not isinstance(number,str) or not re.fullmatch(r'S?[1-9][0-9]{0,8}',number):raise ValueError("需要完整 Figure 编号；不处理子图、区间或重编号。")
    from office_text import _field_runs
    body=root.find(W+'body');matches=[];protected=None
    for p in body.iter(W+'p'):
        if not _candidate(p,number):continue
        text=_text(p);label=_LABEL.match(text)
        if not label or (label[2]+label[3]).upper()!=number:continue
        # Examine only the number and its separator. References, OMML and prior
        # revisions later in the description do not determine caption identity.
        stub=etree.Element(W+'p');stubbody=etree.Element(W+'body');stubbody.append(stub);length=0;original_runs=[]
        for n in p:
            original_runs.extend(n.iter(W+'r'));stub.append(deepcopy(n));length+=len(_text(n))
            if length>=label.end():break
        codes=[x.get(W+'instr',x.text or '').strip() for x in stub.iter(W+'fldSimple',W+'instrText')]
        if any(re.match(r'(?:PAGE)?REF\b',v,re.I) for v in codes):continue
        if not _caption_style(p) and not any(re.match(r'SEQ\s+Figure\b',v,re.I) for v in codes):continue
        if (p.getparent() is not body or _number(stub,supplemental=number.startswith('S'))!=number
                or next(stub.iter(W+'ins',W+'del',W+'moveFrom',W+'moveTo'),None) is not None):
            raise ValueError("图注编号范围不明确、含修订或不是普通正文图注；不改。")
        # A displayed label can belong to a REF/TOC begun in a preceding
        # paragraph, even when the target words after its end are editable.
        # Allow the verified local SEQ itself, never a surrounding field.
        if protected is None:protected=_field_runs(root)
        local_protected=_field_runs(stubbody)
        if any(old in protected and new not in local_protected for old,new in zip(original_runs,stub.iter(W+'r'),strict=True)):
            continue
        matches.append((p,label.end()))
    if len(matches)!=1:raise ValueError(f"Figure {number} 需要一条唯一已核实的图注，找到 {len(matches)} 条；不按正文提及或相邻段落猜测。")
    p,end=matches[0];require_label_style(archive,root,p,number)
    return p,end

def require_target(root,p,runs,start,end,prefix_end):
    """Do not alter the identifier, or a live bookmark's target/content."""
    from manuscript_objects import _text
    before=sum(len(_text(n)) for n in p[:p.index(runs[0])])
    if before+start<prefix_end:raise ValueError("图号、分隔符和原生 SEQ 不在图注正文修订范围。")
    offset=0;touch=set()
    for r in runs:
        size=len(_text(r))
        if r.tag==W+'del':size=sum(len(n.text or '') for n in r.iter(W+'delText'))
        if offset<end and offset+size>start:touch.add(r)
        offset+=size
    active=set()
    for n in root.iter():
        if n.tag==W+'bookmarkStart':active.add(n.get(W+'id'))
        elif n.tag==W+'bookmarkEnd':active.discard(n.get(W+'id'))
        elif n in touch and active:raise ValueError("该选区是书签的内容；改写可能使 REF 缓存失真，请先核对书签。")

def unchanged_outside(a,b,number,archive_a,archive_b):
    from office_text import _field_runs
    def native_neighbors(root,caption):
        # Copies of fields (including cached runs), bookmark/relationship
        # anchors, equations, drawings and paragraph formatting must not be
        # recreated merely to change a literal piece of caption text.
        protected=_field_runs(root)
        return [etree.tostring(n,method='c14n',exclusive=True) for n in caption
                if n.tag not in (W+'del',W+'ins') and (n.tag!=W+'r' or n in protected or
                any(child.tag not in (W+'rPr',W+'t') for child in n))]
    p,_=select(archive_a,a,number);q,_=select(archive_b,b,number)
    if native_neighbors(a,p)!=native_neighbors(b,q):raise ValueError("Protected objects, fields or anchors within the caption changed")
    if a.find(W+'body').index(p)!=b.find(W+'body').index(q):raise ValueError("Saved caption location changed")
    for node in (p,q):node.getparent().replace(node,etree.Element(W+'p'))
    if etree.tostring(a,method='c14n',exclusive=True)!=etree.tostring(b,method='c14n',exclusive=True):
        raise ValueError("A non-target Word paragraph or native structure changed")
