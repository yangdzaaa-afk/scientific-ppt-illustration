# SPDX-License-Identifier: MIT
"""Explicit object/metric keys for saved workbook and Word tables. No abbreviation inference."""
from collections import defaultdict
from native_scripts import W
from office_output import xml

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings"
SST = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"


def validate(identity):
    from office_documents import _CELL
    if (not isinstance(identity,dict) or set(identity)!={"object","object_cell","object_header","metric_header"}
            or any(not isinstance(v,str) or not v.strip() or v!=v.strip() or len(v)>200 for v in identity.values())
            or not _CELL.fullmatch(identity["object_cell"]) or identity["object_header"]==identity["metric_header"]):
        raise ValueError("Supply one object_cell, exact object, object_header and metric_header")


def _sheet_index(sheet):
    from openpyxl.worksheet.cell_range import CellRange
    with sheet._get_source() as stream:
        data=stream.read(8*1024**2+1)
    if len(data)>8*1024**2:raise ValueError("source_sheet_outside_binding_budget")
    root=xml(data);cells={};merges=[]
    data_nodes=root.findall(S+"sheetData")
    if root.tag!=S+"worksheet" or len(data_nodes)!=1:raise ValueError("unproved_source_sheet_grid")
    for c in data_nodes[0].iterfind(S+"row/"+S+"c"):
        loc=c.get("r","");r=c.getparent().get("r","")
        if loc in cells or not r.isascii() or not r.isdigit() or loc.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")!=r:cells[loc]=None
        else:cells[loc]=c
    for m in root.iter(S+"mergeCell"):merges.append(CellRange(m.get("ref","")))
    return cells,merges


def _literal(sheet,cell):
    n=cell.find(S+"is")
    if cell.get("t")=="s":
        from native_chart_evidence import PackageEvidence
        book=sheet.parent
        if not hasattr(book,"_metric_shared_strings"):
            z=book._archive;names=z.namelist()
            if len(names)!=len(set(names)):raise ValueError("ambiguous_workbook_members")
            rd=PackageEvidence(z.read,set(names),lambda k:z.getinfo(k).file_size)
            ids=[k for k,v in rd._relations("xl/workbook.xml").items() if v.get("Type")==REL]
            if len(ids)!=1:raise ValueError("unproved_shared_string_part")
            part=rd._target("xl/workbook.xml",ids[0],REL)
            if rd._type(part)!=SST:raise ValueError("unproved_shared_string_type")
            root=xml(rd._read(part,8*1024**2))
            if root.tag!=S+"sst":raise ValueError("unproved_shared_string_table")
            book._metric_shared_strings=root.findall(S+"si")
        raw=cell.findtext(S+"v","")
        if not raw.isascii() or not raw.isdigit() or len(raw)>9:raise ValueError("invalid_shared_string")
        i=int(raw)
        if i>=len(book._metric_shared_strings):raise ValueError("missing_shared_string")
        n=book._metric_shared_strings[i]
    elif cell.get("t")!="inlineStr":
        raise ValueError("source_identity_not_literal_text")
    if (cell.find(S+"f") is not None or n is None or len(n)!=1 or n[0].tag!=S+"t" or len(n[0])
            or list(c.tag for c in cell)!=[S+("v" if cell.get("t")=="s" else "is")]):
        raise ValueError("source_identity_not_plain_literal_text")
    return n[0].text or ""


def source_binding(sheet, reference):
    from openpyxl.utils.cell import coordinate_from_string
    ident=reference["identity"]
    col,row=coordinate_from_string(reference["cell"].upper())
    hcol,hrow=coordinate_from_string(reference["unit_cell"].upper())
    kcol,krow=coordinate_from_string(ident["object_cell"].upper())
    if col!=hcol or krow!=row or row<=hrow or kcol==col:
        raise ValueError("Source object must be in the value row; metric header in the value column above it")
    locations={"object":kcol+str(row),"object_header":kcol+str(hrow),"metric_header":col+str(hrow)}
    info={"cells":dict(locations,value=col+str(row)), "expected":{k:ident[k] for k in locations}}
    try:
        from manuscript_quantities import HEADER_UNIT, _unit
        label=ident["metric_header"];m=HEADER_UNIT.search(label)
        title=label[:m.start()].strip() if m else ""
        if not any(c.isalpha() for c in title) or _unit(title) is not None:
            raise ValueError("a_unit_alone_does_not_name_a_metric")
        book=sheet.parent
        if not hasattr(book,"_metric_unique_members"):
            names=book._archive.namelist();book._metric_unique_members=len(names)==len(set(names))
        if not book._metric_unique_members or book.sheetnames.count(sheet.title)!=1:
            raise ValueError("ambiguous_source_workbook_or_sheet")
        if not hasattr(sheet,"_metric_cell_index"):sheet._metric_cell_index=_sheet_index(sheet)
        cells,merged=sheet._metric_cell_index
        if any(cells.get(a) is None or any(a in m for m in merged) for a in info["cells"].values()):
            raise ValueError("missing_duplicate_or_merged_source_identity")
        observed={k:_literal(sheet,cells[a]) for k,a in locations.items()}
        # Resolve only these three label styles from the already opened workbook.
        # Do not stream the entire read-only worksheet again for each header.
        for a in locations.values():
            style=cells[a].get("s","0");book=sheet.parent
            if not style.isascii() or not style.isdigit() or len(style)>8 or int(style)>=len(book._cell_styles):
                raise ValueError("unproved_source_identity_style")
            fid=book._cell_styles[int(style)].fontId
            if not 0<=fid<len(book._fonts) or book._fonts[fid].vertAlign is not None:
                raise ValueError("source_identity_uses_nonbaseline_script")
        info["observed"]=observed
        if observed!=info["expected"]:raise ValueError("source_labels_differ_from_declaration")
        return dict(info,status="verified_saved_labels")
    except (ValueError,KeyError,TypeError) as e:
        return dict(info,status="unverified_source_identity",reason=str(e))


def _plain_cell(cell, groups):
    from manuscript_objects import _text
    from manuscript_quantities import _anchor
    ps=cell.findall(W+"p")
    if (len(ps)!=1 or any(c.tag not in {W+"p",W+"tcPr"} and not _anchor(c) for c in cell)
            or len(gs:=groups.get(ps[0],()))!=1):
        raise ValueError("not_one_ordinary_identity_cell")
    g=gs[0]
    if (g.before or g.after or g.visibility or g.levels or _text(ps[0])!=g.raw
            or any(n.tag in {W+"rPrChange",W+"pPrChange"} for n in ps[0].iter())):
        raise ValueError("identity_cell_is_managed_scripted_or_view_dependent")
    return g.text


def _grid(word, number, header):
    from manuscript_quantities import _anchor
    tables=word.findall(W+"body/"+W+"tbl")
    if number>len(tables):raise ValueError("missing_table")
    tbl=tables[number-1];rows=tbl.findall(W+"tr")
    if not header<len(rows)<=2000 or any(c.tag not in {W+"tblPr",W+"tblGrid",W+"tr"} and not _anchor(c) for c in tbl):
        raise ValueError("missing_or_unsupported_table_grid")
    grid=[]
    for r in rows[header-1:]:
        if (any(c.tag not in {W+"trPr",W+"tc"} and not _anchor(c) for c in r)
                or any(n.tag in {W+k for k in ("ins","del","trPrChange","gridBefore","gridAfter")}
                       for pr in r.findall(W+"trPr") for n in pr.iter())):
            raise ValueError("indeterminate_table_row")
        cells=r.findall(W+"tc")
        if not 1<=len(cells)<=64 or (grid and len(cells)!=len(grid[0])):
            raise ValueError("irregular_table_grid")
        if any(n.tag in {W+k for k in ("gridSpan","hMerge","vMerge","cellIns","cellDel","cellMerge","tcPrChange")}
               for c in cells for pr in c.findall(W+"tcPr") for n in pr.iter()):
            raise ValueError("merged_or_revised_table_grid")
        grid.append(cells)
    return grid


def named_value(loc,word,groups,binding,cache):
    """Resolve exactly one saved row key and column header, then reuse the existing quantity reader."""
    from manuscript_quantities import _table_value
    if not binding or binding["status"]!="verified_saved_labels":
        return dict(loc,status="unverified_source_identity",reason="No verified author-declared source labels")
    labels=binding["expected"];out=dict(loc,identity=labels)
    try:
        # Per snapshot/table, not one document scan per scalar.
        key=("metric_grid",word,loc["table"],loc["unit_row"]);key2=("metric_groups",word)
        if key2 not in cache:
            by_p=defaultdict(list)
            for g in groups:by_p[g.paragraph].append(g)
            cache[key2]=by_p
        if key not in cache:
            grid=_grid(word,loc["table"],loc["unit_row"])
            cache[key]=(grid,[_plain_cell(c,cache[key2]) for c in grid[0]])
        grid,heads=cache[key]
        def unique(entries,expected,reason):
            # A padded lookalike cannot silently establish a second visually identical key.
            hits=[i for i,entry in enumerate(entries) if entry.strip()==expected]
            if len(hits)!=1 or entries[hits[0]]!=expected:raise ValueError(reason)
            return hits[0]
        ci,oi=(unique(heads,labels[k],"missing_or_ambiguous_metric_or_object_header")
               for k in ("metric_header","object_header"))
        row_key=(*key,"row_keys",oi)
        if row_key not in cache:cache[row_key]=[_plain_cell(r[oi],cache[key2]) for r in grid[1:]]
        keys=cache[row_key]
        row=loc["unit_row"]+1+unique(keys,labels["object"],"missing_or_ambiguous_object_row")
        resolved=dict(document=loc["document"],table=loc["table"],unit_row=loc["unit_row"],row=row,column=ci+1)
        result=_table_value(resolved,word,groups)
        return dict(result,**out,object_column=oi+1,evidence_scope="verified_saved_object_and_metric_labels")
    except ValueError as e:
        return dict(out,status="unverified_word_table_identity",reason=str(e))
