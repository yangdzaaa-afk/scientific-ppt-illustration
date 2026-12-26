# SPDX-License-Identifier: MIT
"""Bound default header/footer writes by their effective saved section ownership."""
from collections import Counter, defaultdict
from bisect import bisect_right, insort
from copy import deepcopy
from hashlib import sha256
import posixpath
from typing import NamedTuple

from docx.opc.constants import RELATIONSHIP_TYPE as RT, CONTENT_TYPE as CT
from docx.text.paragraph import Paragraph
from lxml import etree

from native_scripts import W

_RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_TYPES = ("default","first","even")


def _direct(doc, section, kind):
    refs = {}
    for n in section._sectPr.findall(W+kind+"Reference"):
        variant, rid = n.get(W+"type"), n.get(_RID)
        rel = doc.part.rels.get(rid)
        if (variant not in _TYPES or variant in refs or rel is None or rel.is_external
                or rel.reltype != {"header":RT.HEADER,"footer":RT.FOOTER}[kind]):
            raise ValueError("section_story_scope: 页眉/页脚关系重复、缺失或无法核实；不修改。")
        part = rel.target_part
        if getattr(part,"element",None) is None or part.element.tag != W+{"header":"hdr","footer":"ftr"}[kind]:
            raise ValueError("section_story_scope: 关系没有指向正确的原生页眉/页脚。")
        refs[variant] = (rid,part)
    return refs


def has_line(part, value):
    return part is not None and any(Paragraph(p,None).text==value for p in part.element.findall(W+"p"))


def plain_inherited(part):
    """Only a simple inherited label/blank may be replaced by an explicit independent label."""
    if part is None:
        return True
    if part.rels:
        return False
    root=part.element
    # A structured field, image, revision, comment, table or multi-line label
    # is not an ordinary string the caller authorized us to discard.
    protected={W+k for k in ("pPrChange","rPrChange","sectPr","ins","del","moveFrom","moveTo",
                             "commentRangeStart","commentRangeEnd","commentReference","bookmarkStart","bookmarkEnd")}
    if any(n.tag in protected for n in root.iter()):
        return False
    return (all(p.tag==W+"p" and all(r.tag==W+"pPr" or
                r.tag==W+"r" and all(c.tag in (W+"rPr",W+"t") for c in r) for r in p) for p in root)
            and sum(bool(Paragraph(p,None).text) for p in root) <= 1)


class _Story(NamedTuple):
    part_name: str
    fingerprint: bytes
    relationships: tuple
    lines: tuple
    instructions: tuple
    simple: bool


def _stamp(part):
    if part is None:
        return None
    root=part.element
    return _Story(str(part.partname),sha256(etree.tostring(root,method="c14n",exclusive=True)).digest(),
                  tuple(sorted((r.rId,r.reltype,r.target_ref,r.is_external) for r in part.rels.values())),
                  tuple(line for p in root.findall(W+"p") if (line:=Paragraph(p,None).text)),
                  tuple((n.text or n.get(W+"instr","")).strip() for n in root.iter(W+"instrText",W+"fldSimple")),
                  plain_inherited(part))


def _states(doc,kinds,*,objects=None,direct_owners=None):
    sections=list(doc.sections)
    known={s._sectPr for s in sections}
    if (any(s.find(W+"sectPrChange") is not None for s in known)
            or any(n not in known and not any(a.tag in {W+"tbl",W+"txbxContent"} for a in n.iterancestors())
                   for n in doc.element.body.iter(W+"sectPr"))):
        raise ValueError("section_story_scope: 分节边界有修订或包裹结构，无法证明存储节序。")
    active, stamps, states = {}, {}, {}
    for i,section in enumerate(sections,1):
        for kind in kinds:
            direct=_direct(doc,section,kind)
            for variant in _TYPES:
                rid=None
                if variant in direct:
                    rid,active[kind,variant]=direct[variant]
                    if direct_owners is not None:direct_owners[i,kind,variant]=active[kind,variant]
                part=active.get((kind,variant))
                if part not in stamps:
                    stamps[part]=_stamp(part)
                states[i,kind,variant]=(rid,stamps[part])
                if objects is not None:objects[i,kind,variant]=part
    return states


class StoryScope:
    def __init__(self,doc,specs):
        self.requested={}
        for spec in specs:
            if not isinstance(spec,dict):raise ValueError("Use section dictionaries")
            if "page_number" in spec and type(spec["page_number"]) is not bool:
                raise ValueError("page_number must be a boolean")
            for kind in ("header","footer"):
                if kind in spec and not isinstance(spec[kind],str):
                    raise ValueError("Use a literal header/footer string")
                if kind in spec or kind=="footer" and spec.get("page_number"):
                    self.requested[spec["index"],kind,"default"]=spec
        self.kinds={k for _,k,_ in self.requested}
        self.direct={}
        self.before=_states(doc,self.kinds,direct_owners=self.direct) if self.kinds else {}
        self.default_indices=defaultdict(list)
        self.clients=defaultdict(set)
        for key,part in self.direct.items():
            i,kind,variant=key
            self.clients[part].add(key)
            if variant=="default":self.default_indices[kind].append(i)
        self.original_parts={str(p.partname).lstrip("/"):sha256(p.blob).digest() for p in
                             self._parts(doc)} if self.kinds else {}

    @staticmethod
    def _parts(doc):
        return (p for p in doc.part.package.iter_parts() if p.content_type in {CT.WML_HEADER,CT.WML_FOOTER})

    def package_writes(self,doc,old,new):
        """Keep untouched story bytes; never overwrite an orphan or inherit its rels by name."""
        if not self.kinds:return {}
        changes={}
        for part in self._parts(doc):
            name=str(part.partname).lstrip("/")
            if name not in self.original_parts:
                directory,base=posixpath.split(name)
                if name in old.namelist() or posixpath.join(directory,"_rels",base+".rels") in old.namelist():
                    raise ValueError("section_story_scope: 新页眉/页脚部件名与作者包中既有内容冲突；不覆盖。")
            changes[name]=sha256(new.read(name)).digest()!=self.original_parts.get(name)
        return changes

    def default_part(self,index,kind):
        # section.header._element materializes even an unselected blank owner.
        # Resolve current direct owners without activation or a backwards scan.
        indices=self.default_indices[kind]
        pos=bisect_right(indices,index)
        return self.direct[indices[pos-1],kind,"default"] if pos else None

    def remember(self,index,kind,part):
        key=(index,kind,"default")
        prior=self.direct.get(key)
        if prior is part:return
        if prior is None:insort(self.default_indices[kind],index)
        else:self.clients[prior].discard(key)
        self.direct[key]=part
        self.clients[part].add(key)

    def initial_simple(self,index,kind,*,label_authorized):
        prior=self.before[index,kind,"default"][1]
        return prior is None or prior.simple and (label_authorized or not prior.lines)

    def isolate_explicit_alias(self,doc,section,index,kind,part):
        """Only the chosen own reference is rebound, never an unselected section link."""
        if part is None:return
        target=section._sectPr
        native=[n for n in target.findall(W+kind+"Reference") if n.get(W+"type")=="default"]
        if not native:return
        def requested(key):
            spec=self.requested.get(key)
            return None if spec is None else (spec.get(kind),kind=="footer" and bool(spec.get("page_number")))
        own_request=requested((index,kind,"default"))
        if not any(requested(key)!=own_request for key in self.clients[part]):return
        # A shared part can be safely copied only when it contains a plain
        # label, no relationships or identity-bearing markup. Never duplicate
        # bookmarks, images, collaborators, fields, or persistent paragraph IDs.
        basic={W+k for k in ("hdr","ftr","p","pPr","pStyle","r","rPr","rStyle","t","jc",
                              "spacing","ind","rFonts","sz","szCs","b","i","color","lang")}
        if not plain_inherited(part) or any(n.tag not in basic or
                any(etree.QName(k).localname.lower().endswith("id") for k in n.attrib) for n in part.element.iter()):
            raise ValueError("section_story_scope: 默认 story 与其他节、首页或偶页共用非简单部件，"
                             "不能复制域、媒体或标识来冒充隔离；未交付。")
        new,rid=(doc.part.add_header_part() if kind=="header" else doc.part.add_footer_part())
        new._element=deepcopy(part.element)
        native[0].set(_RID,rid)
        self.remember(index,kind,new)

    def verify(self,doc,has_page):
        if not self.kinds:return None
        parts={}
        after=_states(doc,self.kinds,objects=parts)
        if self.before.keys()!=after.keys():raise ValueError("section_story_scope: 分节序号已变化。")
        for key,(rid,state) in after.items():
            spec=self.requested.get(key);old=self.before[key]
            if old == (rid,state):continue
            i,kind,variant=key
            if spec is None:
                raise ValueError(f"section_story_scope: 变更还会影响未授权的第 {i} 节 {variant} {kind}（继承或共享部件）；"
                                 "不交付此副本。请在 Word 核对链接，或明确需要同一修改的各节。")
            # A page-number-only request is not consent to new literal footer
            # text leaked from another selected owner, nor vice versa.
            prior=old[1]
            texts=Counter(state.lines if state else ())-Counter(prior.lines if prior else ())
            codes=Counter(state.instructions if state else ())-Counter(prior.instructions if prior else ())
            if texts-Counter([spec[kind]] if kind in spec else []) or codes-Counter(["PAGE"] if kind=="footer" and spec.get("page_number") else []):
                raise ValueError(f"section_story_scope: 第 {i} 节 {kind} 会得到未指定的文字或域；不交付副本。")

        for (i,kind,variant),spec in self.requested.items():
            part=parts[i,kind,variant]
            if ((kind in spec and not has_line(part,spec[kind])) or
                    (kind=="footer" and spec.get("page_number") and (part is None or not has_page(part.element)))):
                raise ValueError(f"section_story_scope: 重开候选后无法在第 {i} 节 {kind} 核实所请求的保存内容。")
        return {"addressed_kinds":sorted(self.kinds),"selected_defaults":len(self.requested),
                "changed_saved_defaults":sum(self.before[k]!=after[k] for k in self.requested),
                "other_slots_in_addressed_kinds_verified":len(after)-len(self.requested)}
