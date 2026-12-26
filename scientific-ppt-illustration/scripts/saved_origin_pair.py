# SPDX-License-Identifier: MIT
"""Bind a whole, previously exported Origin OLE/EMF occurrence between two named PPTX files."""
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

HELP="请写明原稿和供稿的 PPTX 文件名、各自页码与已保存的 Origin 对象名。只替换整幅嵌入图，不选择内部图层、重建曲线或修改其他对象。"
BOUNDARY="One existing whole Origin OLE and its EMF; preserve the original frame and other slide objects. No Origin/PowerPoint activation, layer edit, data validation or live writeback."

def requested(text):
    s=text.strip().rstrip("。.").strip()
    if len(s)>1000 or not re.search(r"Origin",s,re.I) or not re.search(r"替换|换成|换为|replace",s,re.I):
        return None
    if len(re.findall(r"\.pptx\b|\.pptx(?=[”》\"])",s,re.I))<2 and not (re.search("供稿|供图",s) and re.search("原稿|底稿",s)):
        return None
    # Do not take over broad graph-building, Word/Origin editing or read-only questions.
    if re.match(r"(?:如何|怎样|怎么|解释|只读|检查|how to|how can|inspect)",s,re.I):return None
    q=r'(?:“([^”\n]{1,180})”|"([^"\n]{1,180})"|《([^》\n]{1,180})》)'
    def ref(base):
        role=r"(?:原稿|底稿)?" if base else r"(?:供稿|供图)?"
        return (role+r'\s*'+q+r'\s*(?:中|里)?的?\s*第\s*([1-9]\d{0,3})\s*页(?:中|里)?的?\s*'
                r'(?:已保存的|已有的)?\s*(?:嵌入(?:的|式)?\s*)?Origin\s*(?:OLE\s*)?(?:嵌入(?:的|式)?\s*)?(?:对象|图表|图|面板)\s*'+q)
    parts=re.split(r'[,，;；]',s);head=parts[0].strip()
    fixed=r"(?:原(?:来|有|始)?的?)?(?:对象框位|原生框|框位|位置|大小|尺寸|其他(?:原生)?对象|其余对象|其他图形|其他图表)"
    fields=fixed+r"(?:(?:、|和|与|及|以及)"+fixed+r")*"
    pieces=[x.strip() for x in parts[1:]]
    # Chinese commas can separate protected fields as well as clauses.
    tail="、".join(pieces)
    def keep(v):
        return re.fullmatch(r"(?:(?:保持|保留|不改变|不改动|不修改|不动)"+fields+r"(?:不变|不动)?|"+fields+r"(?:保持)?(?:不变|不动)|preserv(?:e|ing) (?:the )?(?:original )?position and size)",v,re.I)
    if pieces and not keep(tail) and not all(keep(x) for x in pieces):
        return {"issue":HELP}
    m=re.fullmatch(r'(?:请)?(?:帮我)?用\s*'+ref(False)+r'\s*(?:原位)?替换\s*'+ref(True),head,re.I)
    reverse=m is None
    if not m:m=re.fullmatch(r'(?:请)?(?:帮我)?(?:把|将)\s*'+ref(True)+r'\s*(?:原位)?(?:替换为|替换成|换成|换为)\s*'+ref(False),head,re.I)
    if not m:
        en=r'(?:the )?(?:embedded )?Origin (?:OLE )?(?:object|chart|panel)\s*'+q+r' on slide ([1-9]\d{0,3}) (?:of|in) '+q
        m=re.fullmatch(r'(?:please )?replace '+en+r' with '+en,head,re.I)
        if not m:return {"issue":HELP}
        words=m.groups()
        def eref(w):return (next(v for v in w[4:7]if v),int(w[3]),next(v for v in w[:3]if v))
        base,donor=eref(words[:7]),eref(words[7:])
    else:
        def get(w):return (next(v for v in w[:3]if v),int(w[3]),next(v for v in w[4:7]if v))
        first,second=get(m.groups()[:7]),get(m.groups()[7:]);base,donor=(first,second) if reverse else (second,first)
    if base[0]==donor[0] or any(Path(n).name!=n or not n.lower().endswith('.pptx') or '\\' in n for n in (base[0],donor[0])):
        return {"issue":HELP}
    return {"base":base[0],"donor":donor[0],"target_key":f"{base[1]}/{base[2]}","donor_key":f"{donor[1]}/{donor[2]}"}

def _ordinary(path):
    from origin_package import P,xml
    with ZipFile(path) as z:
        ct=xml(z,"[Content_Types].xml")
        main=ct.xpath("//*[local-name()='Override' and @PartName='/ppt/presentation.xml']/@ContentType")
        if (main!=["application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"]
            or any(n.lower().startswith("_xmlsignatures/") or n.lower().endswith("vbaproject.bin") for n in z.namelist())
            or any(re.search(r'macroenabled|vbaproject|digital-signature',v,re.I)for v in ct.xpath("//@ContentType"))
            or xml(z,"ppt/presentation.xml").find(P+"modifyVerifier") is not None):
            raise ValueError("仅处理未签名、未启用宏且不受写保护的普通 PPTX；不更改保护。")

def bind(paths,edit,pins):
    if not edit or edit.get("issue"):raise ValueError(HELP)
    paths=[Path(p).resolve() for p in paths];by_name={p.name:p for p in paths}
    if len(paths)!=2 or set(by_name)!={edit['base'],edit['donor']} or set(paths)!=set(pins):
        raise ValueError("Attach exactly the two uniquely named PPTX files in the request; source order is not a selector")
    base,donor=by_name[edit['base']],by_name[edit['donor']]
    try:
        from lxml.etree import XMLSyntaxError
        import olefile  # Project Contents is required for a real binding, not for discovery.
        from origin_package import P,contents,private_targets,scan,xml
    except ImportError as e:
        raise ValueError("Install lxml and olefile to inspect real Origin OLE/EMF pairs; no edit was made") from e
    from workflow_engine import _digest
    try:
        rows=[];target_views=[]
        for path,key in ((base,edit['target_key']),(donor,edit['donor_key'])):
            if not pins[path] or _digest(path)!=pins[path]:raise ValueError("A selected PPTX has changed; rebind both sources")
            _ordinary(path);inventory=scan(path)
            if key not in inventory:raise ValueError(f"Missing Origin frame {key} in {path.name}; inspect actual slide/object keys")
            row=inventory[key]
            with ZipFile(path)as z:
                slide=xml(z,row['slide_part'])
                frames=[s for s in slide.iter(P+'graphicFrame')if s.find(P+'nvGraphicFramePr/'+P+'cNvPr').get('name')==key.split('/',1)[1]]
                if (not re.fullmatch(r"Origin(?:Pro)?(?:[0-9]+)?\.Graph(?:\.\d+)?",row['progId'],re.I)
                    or not contents(z.read(row['ole'])).startswith(b"CPYUA")):
                    raise ValueError("The portable replacement needs a recognized Origin graph class and saved Origin project Contents")
                hidden=lambda n:n is not None and n.get('hidden','0') not in ('0','false')
                if (slide.get('show','1') not in ('1','true') or any(
                    hidden(s.find(P+'nvGraphicFramePr/'+P+'cNvPr')) or
                    any(hidden(g.find(P+'nvGrpSpPr/'+P+'cNvPr')) for g in s.iterancestors(P+'grpSp')) for s in frames)):
                    raise ValueError("Hidden slide, group or frame; no Origin replacement is bound")
                if path==base:target_views=private_targets(z,[key],inventory,paired_previews=True)[key]
                else:
                    from origin_alternate_views import attest
                    attest(z,[key],inventory)
            rows.append(row)
        old,new=rows;w,h=old['box_mm'][2:];nw,nh=new['box_mm'][2:]
        if min(w,h,nw,nh)<=0 or old['progId']!=new['progId'] or abs(w*nh/(h*nw)-1)>.003:
            raise ValueError("Origin class or aspect mismatch; cannot preserve the target frame without distortion")
        if old['contents_sha256']==new['contents_sha256'] or old['emf_sha256']==new['emf_sha256']:
            raise ValueError("Need a distinct verified Origin Contents stream and EMF preview; no partial/no-op replacement")
        return base,donor,{**edit,"base_sha256":pins[base],"donor_sha256":pins[donor],
                    **({"target_alternate_previews":target_views} if target_views else {}),
                    "target_box_mm":old['box_mm'],"prog_id":old['progId'],
                    "before_contents_sha256":old['contents_sha256'],"after_contents_sha256":new['contents_sha256'],
                    "before_preview_sha256":old['emf_sha256'],"after_preview_sha256":new['emf_sha256']}
    except (BadZipFile,XMLSyntaxError,KeyError,IndexError,StopIteration,AttributeError,TypeError) as e:
        raise ValueError("Invalid or ambiguous saved Origin package/frame; inspect the two original exports first") from e

def apply(paths,edit,pins,binding,target):
    from origin_package import replace
    from origin_figures import compare
    from workflow_engine import _digest
    base,donor,checked=bind(paths,edit,pins)
    if checked!=binding:raise ValueError("The Origin source/target pair changed")
    target=Path(target)
    if target.suffix.lower()!='.pptx' or target.exists() or target.is_symlink():raise ValueError("Supply a new PPTX destination")
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent)as tmp:
        staged=Path(tmp)/'chart.pptx';key=edit['target_key']
        rows=replace(base,donor,{key:edit['donor_key']},staged);compare(base,staged,edited=[key])
        allowed={rows[key]['ole'],rows[key]['emf'],'docProps/core.xml',*checked.get('target_alternate_previews',[])}
        with ZipFile(base)as a,ZipFile(staged)as b:
            if set(a.namelist())!=set(b.namelist()) or any(a.read(k)!=b.read(k) for k in a.namelist() if k not in allowed):
                raise ValueError("An unselected package part changed; candidate not published")
        if any(_digest(p)!=pins[p] for p in (base,donor)):raise ValueError("An input changed during replacement")
        os.link(staged,target)
    return dict(checked,changed_panels=[key],frame_retained=True,windows_activation="not tested",
                origin_layers_or_data="not inspected; whole donor object and its export preview copied")
