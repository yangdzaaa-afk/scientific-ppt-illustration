# SPDX-License-Identifier: MIT
"""Prove one selected OLE across authored MC views; do not choose a consumer version."""
from collections import Counter
from copy import deepcopy
from lxml import etree
from origin_package import A, MC, P, R, digest, relationships, xml


def _leaves(container):
    """Only a single picture/frame/payload per authored branch; no inferred slot in a group."""
    if container.tag == MC+"AlternateContent":
        branches = list(container)
        if (not branches or branches[0].tag != MC+"Choice"
                or any(n.tag not in (MC+"Choice",MC+"Fallback") for n in branches)
                or any(n.tag==MC+"Fallback" for n in branches[:-1])):
            raise ValueError("Unverified Origin alternate branches")
        for branch in branches:
            yield from _leaves(branch)
        return
    items = [n for n in container if isinstance(n.tag,str)]
    if not items and container.tag == MC+"Fallback":
        return  # No legacy artwork was authored; do not create one.
    if len(items)!=1:
        raise ValueError("Unverified Origin alternate display slot; need one representation per branch")
    if items[0].tag == MC+"AlternateContent":
        yield from _leaves(items[0])
    else:
        yield items[0]


def _identity(shape):
    tags={P+"graphicFrame":"nvGraphicFramePr",P+"pic":"nvPicPr"}
    if shape.tag in tags:
        node=shape.find(P+tags[shape.tag]+"/"+P+"cNvPr")
        if node is not None: return (node.get("id"),node.get("name"))


def _picture(pic, rels):
    # Equal raw EMF alone cannot identify cropped/rotated/conditionally replaced artwork.
    blip=pic.find(P+"blipFill/"+A+"blip")
    if (blip is None or len(list(pic.iter(A+"blip")))!=1 or next(pic.iter(MC+"AlternateContent"),None) is not None
            or [(n,k) for n in pic.iter() for k in n.attrib if k.startswith(R)] != [(blip,R+"embed")]):
        raise ValueError("Unverified alternate Origin preview: expected one internal EMF picture")
    part,kind=rels.get(blip.get(R+"embed"),(None,None))
    if kind!="image" or not part.lower().endswith(".emf"):
        raise ValueError("Unverified alternate Origin preview relationship")
    neutral=deepcopy(pic)
    props=neutral.find(P+"nvPicPr/"+P+"cNvPr")
    if props is None: raise ValueError("Unverified alternate picture identity")
    for k in ("name","id"):props.attrib.pop(k,None)
    neutral.find(P+"blipFill/"+A+"blip").attrib.pop(R+"embed")
    return part,blip,etree.tostring(neutral,method="c14n",exclusive=True)


def _branch_path(pic):
    # Relative feature branches, not absolute shape order or relationship IDs (the latter may be isolated).
    return tuple(reversed([(n.getparent().index(n), n.tag, tuple(sorted(
        n.nsmap.get(k, k) for k in n.get("Requires","").split())))
        for n in pic.iterancestors() if n.tag in (MC+"Choice", MC+"Fallback")]))


def attest(z, selected, inventory, *, private=False, same_part_occurrences=None, coverage=None):
    """Return additional verified EMF targets. Never rewrite slide XML or scientific project data."""
    out={}; groups={}
    for key in dict.fromkeys(selected):groups.setdefault(inventory[key]["slide_part"],[]).append(key)
    extra_owners={}
    for part,keys in groups.items():
        slide=xml(z,part); rels=relationships(z,part)
        frames=list(slide.iter(P+"graphicFrame"))
        for key in keys:
            row=inventory[key];name=key.split("/",1)[1]
            if coverage is not None: coverage[key] = ()
            found=[f for f in frames if (identity:=_identity(f)) and identity[1]==name]
            if not found or len({_identity(f) for f in found})!=1:
                raise ValueError(f"{key}: ambiguous selected Origin frame identity")
            # Ordinary unconditional payloads remain governed by the existing
            # OLE/EMF guards; unrelated branch markup is not this object's identity.
            if all(next(f.iterancestors(MC+"AlternateContent"),None) is None and
                   next(f.iter(MC+"AlternateContent"),None) is None for f in found):
                out[key] = set()
                continue
            reference=set(); alternatives=set()
            for f in found:
                data=f.find(A+"graphic/"+A+"graphicData")
                if data is None or data.get("uri")!="http://schemas.openxmlformats.org/presentationml/2006/ole":
                    raise ValueError(f"{key}: unverified alternate Origin frame")
                for ole in _leaves(data):
                    if (ole.tag!=P+"oleObj" or ole.get("progId")!=row["progId"]
                            or ole.find(P+"link") is not None
                            or rels.get(ole.get(R+"id"))!=(row["ole"],"oleObject")
                            or next(ole.iter(MC+"AlternateContent"),None) is not None):
                        raise ValueError(f"{key}: alternate payload is not the same embedded Origin object")
                    pics=list(ole.iter(P+"pic"))
                    if pics:
                        if len(pics)!=1 or pics[0].getparent() is not ole:
                            raise ValueError(f"{key}: unverified Origin preview structure")
                        reference.add(pics[0])
                for alt in f.iterancestors(MC+"AlternateContent"):
                    for shape in _leaves(alt):
                        if _identity(shape)!=_identity(f):
                            raise ValueError(f"{key}: alternate display slot has a different scientific object identity")
                        if shape.tag==P+"pic": alternatives.add(shape)
                        elif shape not in found:
                            raise ValueError(f"{key}: alternate display slot is not the selected graph")
            out[key]=set()
            if not alternatives:continue
            if coverage is not None: coverage[key] = tuple(sorted(_branch_path(p) for p in alternatives))
            templates=[_picture(p,rels) for p in reference]
            if not templates or any(p!=row["emf"] for p,_,_ in templates):
                raise ValueError(f"{key}: cannot verify the saved reference EMF")
            for pic in alternatives:
                asset,blip,view=_picture(pic,rels)
                if any(view!=v for _,_,v in templates) or digest(z.read(asset))!=row["emf_sha256"]:
                    raise ValueError(f"{key}: alternate picture is not an exact same-appearance copy of the selected EMF")
                out[key].add(asset)
                if asset==row["emf"]:
                    if same_part_occurrences is not None:
                        same_part_occurrences.add((part, slide.getroottree().getpath(blip)))
                elif private:
                    owner,refs=extra_owners.setdefault(asset,(key,set()))
                    if owner!=key:raise ValueError("Origin alternate preview shared across target frames")
                    refs.add(blip)
            if private:
                for asset in out[key]-{row["emf"]}:
                    rids={rid for rid,(target,_) in rels.items() if target==asset}
                    for n in slide.iter():
                        for attr,rid in n.attrib.items():
                            if attr.startswith(R) and rid in rids and not (attr==R+"embed" and n in extra_owners[asset][1]):
                                raise ValueError(f"{key}: alternate preview also referenced outside selected slot")
    if extra_owners:
        import posixpath
        from urllib.parse import unquote
        counts=Counter()
        for name in z.namelist():
            if name == "_rels/.rels":
                targets=(n.get("Target","") for n in xml(z,name) if n.get("TargetMode")!="External")
            elif name.endswith(".rels") and "/_rels/" in name:
                targets=(p for p,_ in relationships(z,name.replace("/_rels/","/")[:-5]).values())
            else: continue
            counts.update(posixpath.normpath(unquote(p)).lstrip("/") for p in targets)
        if any(counts[p]!=1 for p in extra_owners):
            raise ValueError("Origin alternate preview does not have a private package relationship")
    return {k:sorted(v) for k,v in out.items()}
