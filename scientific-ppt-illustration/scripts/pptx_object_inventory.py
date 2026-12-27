# SPDX-License-Identifier: MIT
"""A deliberately finite read-only PPTX object-list intent, not an Origin editor."""
from __future__ import annotations
import re
import unicodedata


# Keep the quoted spelling, case, punctuation and internal spaces as saved. Normalize
# only the command wrapper; a display name is not text content or a semantic ID.
_NAME = re.compile(r'“([^“”"\r\n]{1,180})”|"([^“”"\r\n]{1,180})"')


def name_lookup(text):
    if not isinstance(text,str) or len(text)>700 or not ('"' in text or '“' in text):
        return None
    quotes=list(_NAME.finditer(text))
    if len(quotes)!=1:return None
    hit=quotes[0]; name=hit[1] if hit[1] is not None else hit[2]
    if not name.strip() or any(ord(c)<32 for c in name):return None
    before,after=text[:hit.start()],text[hit.end():]
    if "@" in before+after:return None
    cmd=unicodedata.normalize('NFKC',before+'@'+after).casefold().strip().rstrip('。.!?')
    deck=r'(?:pptx?|powerpoint|演示文稿|幻灯片)'
    page=r'(?:第([1-9][0-9]{0,3})页(?:上|内|中)?)?'
    scope=r'(?:这份|这个|这套|当前|所附|附件中的)?'+deck+r'(?:文件)?(?:里|中|内)?(?:的)?'+page
    head=r'(?:请)?(?:帮我)?(?:只读|只|仅)?(?:查找|查|定位|找出|查一下)(?:在)?'
    labels=r'(?:名为|名称为|对象名为)@的?(?:原生)?(?:对象|形状|文本框)'
    what=r'(?:在哪一页|在哪些页|的位置|的页码和对象编号)?'
    tail=r'(?:[,;]?(?:列出|给出|报告)(?:页码和对象编号|页码和形状id|页码和对象id))?(?:[,;]?(?:不要|不|不必|无需)(?:改稿|修改(?:文件|原文件|原稿)?|更改文件))?'
    compact=re.sub(r'\s+','',cmd)
    m=(re.fullmatch(head+scope+labels+what+tail,compact)
       or re.fullmatch(r'(?:请)?(?:帮我)?(?:只读|只|仅)?在'+scope+r'(?:查找|定位|找出)'+labels+what+tail,compact))
    if m:return {"exact_name":name,"slide":int(m[1]) if m[1] else None}
    en=(r'(?:please )?(?:find|locate) (?:the |all )?(?:objects?|shapes?) named @ '
        r'in (?:the |this |my |the attached )?(?:pptx?|presentation|slide deck)(?: on slide ([1-9][0-9]{0,3}))?'
        r'(?:[,;]? (?:list|report) (?:the )?slide numbers? and (?:shape|object) ids?)?'
        r'(?:[,;]? (?:read[- ]only|without editing(?: it)?|do not edit(?: it)?))?')
    m=re.fullmatch(en,' '.join(cmd.split()))
    return {"exact_name":name,"slide":int(m[1]) if m and m[1] else None} if m else None


def intent(text):
    """Consume the whole request. Quoted commands, other tasks and domain-specific checks do not match."""
    by_name=name_lookup(text)
    if by_name:return by_name
    s=unicodedata.normalize("NFKC",str(text or "")).casefold().strip().rstrip(".。!?！？")
    deck=r"(?:pptx?|powerpoint|幻灯片|演示文稿)"
    target=(r"(?:可编辑(?:的)?(?:图形|图表|图元|对象|图)|原生(?:可编辑|矢量)?(?:图形|图表|对象|形状|组)|"
            r"(?:origin(?:ole)?(?:嵌入(?:式)?(?:的)?)?(?:图表|图形|对象|图)|嵌入(?:式)?(?:的)?origin(?:ole)?(?:图表|图形|对象|图)?)|"
            r"嵌入(?:式)?(?:的)?(?:ole)?对象|ole(?:对象)?|矢量路径|自定义路径|形状组|分组|组|图片|连接线|文本框)")
    items=target+rf"(?:(?:以及|还有|和|与|及|、|,){target})*"
    page=r"(?P<page>[1-9][0-9]{0,3})"
    scope=rf"(?:(?:这份|这套|这个|此|当前|现有|所附|附件(?:中|里)的)?{deck}(?:文件)?(?:中|内|里面|里)?(?:的?第{page}页)?(?:的)?)"
    tail=(r"(?:[,;]?(?:(?:先)?(?:不要|不用|无需|勿|不|别)(?:改动|修改|改|更改)"
          r"(?:源文件|原文件|原稿|文件|任何内容)?|保持(?:原稿|源文件|原文件)不变))?")
    zh=(rf"(?:请)?(?:帮我)?(?:先|只|仅|只读)?(?:清点|盘点|列出|统计)(?:一下)?{scope}"
        rf"(?:所有|全部|(?P<across>各页的|每页的))?{items}{tail}")
    question=(rf"(?:请问|(?:请)?(?:帮我)?(?:看看|查看))?{scope}(?:包含哪些|有哪些|哪些是|有多少){target}"
              rf"(?:(?:、|,|以及|及|和)(?:哪些是|有多少|有哪些)?{target})*{tail}")
    if len(s)>512:return None
    compact=re.sub(r"\s+","",s)
    match=re.fullmatch(zh,compact) or re.fullmatch(question,compact)
    if match:
        if match["page"] and match.groupdict().get("across"):return None
        return {"slide":int(match["page"]) if match["page"] else None}
    # Alternate clause order is still one explicitly numbered page and one read-only list.
    charts=r"(?:原生|可编辑)图表"
    pair=rf"(?:{charts}(?:和|与|、)图片|图片(?:和|与|、){charts})"
    check=re.fullmatch(rf"(?:请)?只读(?:检查|查看){scope},(?:分别)?列出{pair}{tail}",compact)
    if check and check["page"]:return {"slide":int(check["page"])}
    obj=r"(?:editable (?:figures?|charts?|shapes?|objects?)|native (?:shapes?|groups?|charts?)|vector paths?|pictures?|(?:embedded )?origin (?:ole )?(?:objects?|charts?|figures?)|embedded ole objects?)"
    source=r"(?:this|the|my|the attached) (?:pptx|powerpoint(?: presentation)?|slide deck)"
    read_only=r"(?:[,;]? (?:read[- ]only|(?:do not|don't) (?:edit|modify|change)(?: it| the file)?|without (?:editing|modifying)(?: it| the file)?))?"
    en=(rf"(?:please )?(?:list|inventory|enumerate) (?:the |all )?{obj}(?:(?:, | and |, and ){obj})*"
        rf" (?:(?:in|from) |on slide {page} of ){source}{read_only}")
    pair_en=r"(?:(?:native|editable) charts? and pictures?|pictures? and (?:native|editable) charts?)"
    deck_first=rf"(?:please )?(?:list|inventory|enumerate) (?:the |all )?{pair_en} in {source} on slide {page}{read_only}"
    words=" ".join(s.split())
    match=re.fullmatch(en,words) or re.fullmatch(deck_first,words)
    return {"slide":int(match["page"]) if match["page"] else None} if match else None


def requested(text):
    return intent(text) is not None


def _name_rows(root, slide, part, exact_name):
    from collections import Counter
    from edit_native import _entries, _identity, _local, IDENTITY_PATHS, N
    present=list(_entries(root))
    ids=Counter(int(_identity(node).get("id")) for node,_ in present)
    p="{"+N["p"]+"}"
    skipped=0; supported={p+k for k in IDENTITY_PATHS}
    for tree in root.iter(p+"spTree",p+"grpSp"):
        for child in tree:
            if child.tag in (p+"nvGrpSpPr",p+"grpSpPr",p+"extLst"):continue
            if child.tag not in supported or _identity(child) is None:skipped+=1
    rows=[]
    for node,parents in present:
        ident=_identity(node)
        if ident.get("name")!=exact_name:continue
        sid=int(ident.get("id"))
        rows.append({"slide":slide,"shape_id":sid,"type":_local(node),"part":part,
                     "parent_groups":[{"name":r["name"],"shape_id":r["shape_id"]} for r in parents],
                     "slide_hidden":root.get("show") in ("0","false","off"),
                     "object_or_parent_hidden":any(_identity(n).get("hidden") in ("1","true","on")
                         for n in (node,*node.iterancestors(p+"grpSp"))),
                     "unique_slide_id":sid>0 and ids[sid]==1})
    return rows,skipped


def inspect(path, expected_sha256, *, slide=None, exact_name=None):
    """Reuse native inventory rows and the package audit's embed/signature checks, without a host."""
    from hashlib import sha256
    from pathlib import PurePosixPath
    from zipfile import ZipFile
    from audit_pptx import _embedded_objects, _relationships
    from edit_native import N, _parse, _shapes, _slide_order

    report={"source_sha256":expected_sha256,"slides":[],
            "bounds_coordinates":"parent-local EMU; inherited transforms are not resolved",
            "editability_boundary":("Package structure only. Groups and custom paths are drawing objects, not proof of "
                "unlocked UI edits. Pictures are not native curve data. An OLE ProgID is a declaration; a named "
                "packaged compound object also requires an internal embedded relationship and a compound-file signature. "
                "No linked targets or OLE servers were opened; datasets, curve grouping and double-click editing were not verified.")}
    with path.open("rb") as stream, ZipFile(stream) as z:
        names=set(z.namelist())
        if len(names)!=len(z.infolist()):raise ValueError("Duplicate ZIP members are not supported")
        # Budget just the XML inspected: a large embedded project or media file is never expanded.
        work=0
        def read_xml(part):
            nonlocal work
            size=z.getinfo(part).file_size;work+=size
            if size>32_000_000 or work>128_000_000:raise ValueError("PPTX inventory XML read budget exceeded")
            return z.read(part)
        ordered=_slide_order(names,read_xml)  # Presentation order, not slideNN.xml.
        if slide is not None:
            if type(slide) is not int or not 1<=slide<=len(ordered):
                raise ValueError(f"Requested slide is outside presentation order (1..{len(ordered)}); no substitute slide inspected")
            report["page_selection"]={"slide":slide,"total_slides":len(ordered),
                "boundary":"Object evidence is for this slide in presentation order only. The full file was hashed; other slides and native chart data/workbooks were not inspected."}
            ordered=[ordered[slide-1]]
        if exact_name is not None:
            if not isinstance(exact_name,str) or not exact_name.strip():raise ValueError("Supply one exact saved name")
            lookup={"name":exact_name,"requested_slide":slide,"inspected_slides":len(ordered),
                    "matches":[],"unresolved_containers":0}
            report={"source_sha256":expected_sha256,"exact_name_lookup":lookup,
                    "boundary":"Exact saved slide-shape name only, including ordinary nested groups and hidden slides; never slide text, semantic roles, masters, notes, alternate branches, linked or embedded project contents. IDs are page-local to this file fingerprint, not edit authorization. No host opened."}
        for index,part in ordered:
            root=_parse(read_xml(part));slide_part=PurePosixPath(part)
            if exact_name is not None:
                rows,skipped=_name_rows(root,index,part,exact_name)
                lookup["matches"].extend(rows);lookup["unresolved_containers"]+=skipped
                continue  # No OLE stream, chart data, worksheet, shape paint or slide relationship needed.
            rp=str(slide_part.parent/"_rels"/(slide_part.name+".rels"))
            xml={part:root}
            if rp in names:xml[rp]=_parse(read_xml(rp))
            checks={"errors":[],"external_relationships":[]};embeds=_relationships(xml,names,checks)
            if checks["errors"]:raise ValueError("Invalid slide relationships: "+checks["errors"][0])
            rows=[];structure={"groups":0,"custom_path_shapes":[],"native_shapes":0,"connectors":0,"picture_shapes":0,
                               "native_text_shapes":0,"chart_frames":0,"table_frames":0,"declared_ole_frames":[],"packaged_compound_objects":[],
                               "slide_hidden":root.get("show") in ("0","false","off")}
            for row,node in _shapes(root):
                rows.append(row);typ=row["type"];name=row["name"];sid=row["shape_id"]
                key={"grpSp":"groups","sp":"native_shapes","cxnSp":"connectors","pic":"picture_shapes"}.get(typ)
                if key:structure[key]+=1
                if slide is not None and typ=="pic" and structure["picture_shapes"]<=6:
                    structure.setdefault("picture_examples",[]).append({"shape_id":sid,"name":name})
                if typ=="sp" and (row.get("text") or "").strip():structure["native_text_shapes"]+=1
                if node.find("p:spPr/a:custGeom",N) is not None:structure["custom_path_shapes"].append(name)
                if typ=="graphicFrame":
                    if node.find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart") is not None:
                        structure["chart_frames"]+=1
                        if slide is not None and structure["chart_frames"]<=6:
                            structure.setdefault("chart_frame_examples",[]).append({"shape_id":sid,"name":name})
                    if node.find(".//a:tbl",N) is not None:structure["table_frames"]+=1
                if "ole" in row:
                    structure["declared_ole_frames"].append({"name":name,"shape_id":sid,**row["ole"]})
                    for evidence in _embedded_objects(z,part,[node],embeds):
                        structure["packaged_compound_objects"].append({"name":name,"shape_id":sid,**evidence})
            # The native inventory intentionally walks ordinary shape/group children, not both
            # branches of a compatibility container as if they were two displayed objects.
            mc="{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"
            skipped=sum(1 for n in root.iter(mc) if n.getparent().tag in ("{"+N["p"]+"}spTree","{"+N["p"]+"}grpSp"))
            if skipped:structure["unresolved_alternate_shape_containers"]=skipped
            report["slides"].append({"slide":index,"part":part,"shapes":rows,"object_structure":structure})
        # Hash compressed package bytes, not decompressed project streams.
        stream.seek(0);digest=sha256()
        for chunk in iter(lambda:stream.read(1024*1024),b""):digest.update(chunk)
        if digest.hexdigest()!=expected_sha256:raise ValueError("PPTX changed since source freezing")
    if exact_name is not None:
        rows=lookup["matches"];lookup["match_count"]=len(rows)
        lookup["status"]=("ambiguous" if len(rows)>1 else "partial_scope" if lookup["unresolved_containers"]
                          else "not_found_in_scope" if not rows else "non_unique_slide_id" if not rows[0]["unique_slide_id"]
                          else "one_match_in_scope")
    return report
