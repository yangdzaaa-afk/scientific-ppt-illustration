# SPDX-License-Identifier: MIT
"""Read-only, relationship-owned evidence for ordinary saved PowerPoint charts.

This is not a chart renderer, spreadsheet evaluator or a claim that an exported
Word picture contains the current data. Never open an external source.
"""
import posixpath
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile,BadZipFile
from zlib import error as CompressionError

from lxml import etree
from native_panel_charts import C,R,SS,XLSX,is_chart_frame
from office_output import xml
from origin_package import A,P

_ODREL=R[1:-1]+"/"
_PKG="{http://schemas.openxmlformats.org/package/2006/relationships}"
_SOURCES={C+t for t in ("idx","order","tx","cat","val","xVal","yVal","bubbleSize")}
_CT="{http://schemas.openxmlformats.org/package/2006/content-types}"
_STYLE="http://schemas.microsoft.com/office/2011/relationships/"
_STYLES={_STYLE+"chartStyle":("application/vnd.ms-office.chartstyle+xml","chartStyle"),
         _STYLE+"chartColorStyle":("application/vnd.ms-office.chartcolorstyle+xml","colorStyle")}
SCHEMA="saved-classic-chart-source-v1"
_COMPONENTS=("definition","series_data","workbook","style_resources")


def _digest(blob):return sha256(blob).hexdigest()

def _include(hash_,blob):
    hash_.update(len(blob).to_bytes(8,"big"));hash_.update(blob)

def _c14(n):return etree.tostring(n,method="c14n",exclusive=True,with_comments=False)

def _workbook(blob):
    # Compare member names and independently hashed member payloads, not XLSX
    # ZIP order, compression or mtimes. Do not evaluate formulas or macros.
    if len(blob)>32*1024**2:raise ValueError("workbook_budget")
    with ZipFile(BytesIO(blob)) as z:
        infos=z.infolist();names={i.filename for i in infos}
        if (len(infos)>1500 or len(names)!=len(infos) or sum(i.file_size for i in infos)>96*1024**2
                or any(i.flag_bits&1 for i in infos)):raise ValueError("workbook_budget_or_ambiguous")
        if not {"[Content_Types].xml","xl/workbook.xml"}<=names:raise ValueError("workbook_package")
        wb=xml(z.read("xl/workbook.xml"));ct=xml(z.read("[Content_Types].xml"))
        main=[n.get("ContentType") for n in ct.findall(_CT+"Override") if n.get("PartName")=="/xl/workbook.xml"]
        if wb.tag!=SS+"workbook" or not wb.findall(SS+"sheets/"+SS+"sheet") or main!=[
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"]:
            raise ValueError("unsupported_workbook_structure")
        if wb.find(SS+"externalReferences") is not None or any(n.startswith("xl/externalLinks/") for n in names):
            raise ValueError("linked_workbook_sources_not_inspected")
        h=sha256()
        for name in sorted(n for n in names if not n.endswith("/")):
            _include(h,name.encode());_include(h,sha256(z.read(name)).digest())
        return h.hexdigest()

class PackageEvidence:
    """Bounded internal OPC reads and relationship/content-type evidence. No external resolution."""
    budget_reason="package_inspection_budget"
    def __init__(self,read,names,size):
        self.read,self.names,self.size=read,names,size
        self.rels={};self.budget=0;self.types=None

    def _read(self,part,limit):
        if part not in self.names:raise ValueError("missing_internal_part")
        n=self.size(part)
        if n>limit or self.budget+n>128*1024**2:raise ValueError(self.budget_reason)
        self.budget+=n
        return self.read(part)

    def _type(self,part):
        if self.types is None:
            ct=xml(self._read("[Content_Types].xml",4*1024**2))
            if ct.tag!=_CT+"Types":raise ValueError("invalid_package_content_types")
            overrides,defaults={},{}
            for n in ct:
                if n.tag==_CT+"Override":index,key=overrides,n.get("PartName","").lstrip("/")
                elif n.tag==_CT+"Default":index,key=defaults,n.get("Extension","").lower()
                else:continue
                if not key or key in index:raise ValueError("ambiguous_content_type")
                index[key]=n.get("ContentType")
            self.types=(overrides,defaults)
        return self.types[0].get(part,self.types[1].get(PurePosixPath(part).suffix[1:].lower()))

    def _relations(self,owner):
        if owner not in self.rels:
            folder,name=posixpath.split(owner);part=posixpath.join(folder,"_rels",name+".rels")
            rels={}
            if part in self.names:
                root=xml(self._read(part,4*1024**2))
                if root.tag!=_PKG+"Relationships":raise ValueError("invalid_relationships")
                for r in root.findall(_PKG+"Relationship"):
                    key=r.get("Id")
                    if not key or key in rels:raise ValueError("ambiguous_relationship")
                    rels[key]=r
            self.rels[owner]=rels
        return self.rels[owner]

    def _target(self,owner,rid,reltype):
        r=self._relations(owner).get(rid);kind=reltype.rsplit("/",1)[-1]
        if r is None or r.get("Type")!=reltype:raise ValueError("unresolved_"+kind+"_relationship")
        if r.get("TargetMode","Internal")!="Internal":raise ValueError("external_"+kind+"_not_inspected")
        target=r.get("Target","")
        if not target or "\\" in target or ":" in target or "#" in target or "?" in target:raise ValueError("unsupported_internal_target")
        part=posixpath.normpath(posixpath.join(posixpath.dirname(owner),target)).lstrip("/")
        if part.startswith("../") or part not in self.names:raise ValueError("missing_internal_part")
        return part


class ChartEvidence(PackageEvidence):
    """One bounded, lazily cached relationship/part index per presentation read."""
    budget_reason="chart_inspection_budget"

    def __init__(self,read,names,size):
        super().__init__(read,names,size)
        self.charts={};self.books={}

    def frame(self,node,slide_part):
        if node.tag!=P+"graphicFrame":return None
        block=node.find(A+"graphic/"+A+"graphicData")
        if block is None:return None
        if block.get("uri")=="http://schemas.microsoft.com/office/drawing/2014/chartex":
            return {"schema":SCHEMA,"state":"unverified","reason":"extended_chart_not_inspected"}
        if block.get("uri")!=C[1:-1]:return None
        info={"schema":SCHEMA};part=None
        try:
            if not is_chart_frame(node):raise ValueError("ambiguous_classic_chart_frame")
            part=self._target(slide_part,block[0].get(R+"id"),_ODREL+"chart")
            if part in self.charts:return self.charts[part].copy()
            info["chart_part"]=part
            if self._type(part)!="application/vnd.openxmlformats-officedocument.drawingml.chart+xml":
                raise ValueError("unexpected_chart_content_type")
            root=xml(self._read(part,16*1024**2))
            if root.tag!=C+"chartSpace" or len(root.findall(C+"chart"))!=1:raise ValueError("unexpected_chart_root")
            info["definition"]=_digest(_c14(root))
            series=list(root.iter(C+"ser"));data=sha256()
            for item in series:
                _include(data,item.getparent().tag.encode())
                for child in item:
                    if child.tag in _SOURCES:_include(data,_c14(child))
            info.update(series_count=len(series),series_data=data.hexdigest())
            extern=root.findall(C+"externalData")
            if not extern:info["state"]="no_declared_workbook"
            else:
                if len(extern)!=1:raise ValueError("ambiguous_data_source")
                book=self._target(part,extern[0].get(R+"id"),_ODREL+"package")
                info["workbook_part"]=book
                if self._type(book)!=XLSX:raise ValueError("unsupported_embedded_workbook_type")
                if book not in self.books:self.books[book]=_workbook(self._read(book,32*1024**2))
                info.update(state="internal_workbook",workbook=self.books[book])
            extras={}
            data_rid=extern[0].get(R+"id") if extern else None
            for rid,rel in self._relations(part).items():
                if rid==data_rid:continue
                typ=rel.get("Type","")
                if typ not in _STYLES:raise ValueError("additional_chart_dependency_not_inspected")
                ct,name=_STYLES[typ];resource=self._target(part,rid,typ)
                if name in extras or self._type(resource)!=ct or self._relations(resource):raise ValueError("unverified_chart_style_resource")
                style=xml(self._read(resource,4*1024**2))
                if style.tag!="{http://schemas.microsoft.com/office/drawing/2012/chartStyle}"+name:raise ValueError("invalid_chart_style_resource")
                extras[name]=_digest(_c14(style))
            if extras:info["style_resources"]=extras
        except (BadZipFile,KeyError,ValueError,OSError,RuntimeError,CompressionError,etree.LxmlError) as e:
            reason=str(e) if type(e) is ValueError else "unreadable_chart_or_workbook"
            info.update(state="unverified",reason=reason)
        if part is not None:self.charts[part]=info.copy()
        return info

def changes(old,new):
    if not old or not new:return ["binding"]
    # Missing/linked does not mean the old workbook or its values changed.
    # Only compare contents that were actually observed on both sides.
    delta=[k for k in _COMPONENTS if k in old and k in new and old[k]!=new[k]]
    if (old.get("state")!="unverified" and new.get("state")!="unverified"
            and ("style_resources" in old)!=("style_resources" in new)):delta.append("style_resources")
    if any(k in old and k in new and old[k]!=new[k] for k in ("chart_part","workbook_part")):delta.append("part_binding")
    if old.get("state")!=new.get("state") or old.get("reason")!=new.get("reason"):delta.append("source_state")
    return delta

def owned_frames(path, slide, owners):
    """Read only chart dependencies of the supplied top-level frames/groups, by slide-wide ID."""
    from collections import Counter
    from office_pictures import _slide

    with ZipFile(path) as z:
        if len(z.namelist()) != len(set(z.namelist())):
            raise ValueError("Ambiguous chart source ZIP members")
        part = _slide(z, slide)
        tree = xml(z.read(part)).find(P + "cSld/" + P + "spTree")
        reader = ChartEvidence(z.read, set(z.namelist()), lambda key: z.getinfo(key).file_size)
        counts = Counter(int(n.get("id")) for n in tree.iter(P + "cNvPr"))
        result = {key: {} for key in owners}

        def shape_id(node):
            props = P + ("nvGrpSpPr" if node.tag == P + "grpSp" else "nvGraphicFramePr")
            return int(node.find(props + "/" + P + "cNvPr").get("id"))

        def visit(node, owner, parents):
            key = shape_id(node)
            if node.tag == P + "grpSp":
                for child in node:
                    if child.tag in (P + "grpSp", P + "graphicFrame"):
                        visit(child, owner, [*parents, key])
                    elif any(n.get("uri") in (C[1:-1], "http://schemas.microsoft.com/office/drawing/2014/chartex")
                             for n in child.iter(A + "graphicData")):
                        raise ValueError("Review required: chart in an unsupported registered group structure")
            elif (source := reader.frame(node, part)) is not None:
                if any(counts[n] != 1 for n in [*parents, key]):
                    raise ValueError("Review required: ambiguous native chart or ancestor shape ID")
                result[owner][str(key)] = {"group_ids": parents, "source": source}

        for node in tree:
            if node.tag in (P + "grpSp", P + "graphicFrame") and (key := shape_id(node)) in owners:
                visit(node, key, [])
        return result


def selected(path, slide, ids):
    # Compatibility: return only the directly selected chart frames.
    return {key: frames[str(key)]["source"] for key, frames in owned_frames(path, slide, ids).items()
            if str(key) in frames}
