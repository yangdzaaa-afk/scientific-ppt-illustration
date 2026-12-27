# SPDX-License-Identifier: MIT
"""Execute one or two reviewed scalar edits, on actual saved Native reference decks."""
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as E

from cli_runtime import publish_new_directory
from edit_native import N, patch_pptx, read_inventory
from reference_version_chain import intent, pair_intent


def require(yes, message):
    if not yes:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def _read(path, maximum):
    require(path.is_file() and path.stat().st_size <= maximum, "Missing or oversized source: "+path.name)
    return path.read_bytes()


def _json(raw):
    def unique(items):
        require(len(dict(items)) == len(items), "Duplicate JSON key")
        return dict(items)
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def _step(s, i, *, pair=False):
    require(isinstance(s, dict) and set(s)=={"version","from","semantic_id","name","field","before","after"}, "Specify exactly one named scalar change per step")
    require(s["version"]==f"version_{i}" and s["from"] in (["version_1"] if i==2 else ["version_1","version_2"]), "Invalid earlier parent version")
    for k in ("name","semantic_id","before","after","field"):
        require(isinstance(s[k],str), k+" must be text")
    require(re.fullmatch(r"[\w][\w .-]{0,63}" if pair else r"[A-Za-z][A-Za-z0-9_.-]{0,63}",s["semantic_id"]), "Require a literal authored Scene IR id")
    def simple(v):
        return v==v.strip() and re.fullmatch(r"[\w -]{1,40}",v)
    require(simple(s["name"]) and s["before"]!=s["after"], "Require a simple literal name and an actual change")
    if s["field"]=="fill_rgb":
        require(all(re.fullmatch(r"[0-9A-F]{6}",s[k]) for k in ("before","after")), "Require exact six-digit uppercase RGB values")
    else:
        require(s["field"]=="text" and all(simple(s[k]) for k in ("before","after")), "Only an explicit solid RGB fill or single plain text run is supported")


def wording(steps, scope, zh=False):
    """The supplied request must independently agree with both explicit scalar edits."""
    def phrase(s):
        n,b,a=(s[k] for k in ("name","before","after"))
        if s["field"]=="fill_rgb":
            return f'把“{n}”的填充从 #{b} 改为 #{a}' if zh else f'change the fill of "{n}" from #{b} to #{a}'
        return f'把“{n}”的文字从“{b}”改为“{a}”' if zh else f'rename the label "{n}" from "{b}" to "{a}"'
    original=steps[1]["from"]=="version_1"
    if zh:
        return ("请按参考图重建可编辑 PPT，保留原稿；第二版"+phrase(steps[0])+"。然后从"+
                ("第一版" if original else "第二版")+"继续，"+phrase(steps[1])+"。"+
                ("请分别交付三份文件。" if scope=="all_three" else "只给我最终版。"))
    return ("Reconstruct an editable PPT from the reference. Keep the original; for a second version, "+
            phrase(steps[0])+". Then, starting with the "+("original" if original else "second")+
            " version, "+phrase(steps[1])+". "+("Return all three files." if scope=="all_three" else "Return only the final deck."))


def _authorize_pair(request, raster_name, step, scope):
    """Match only the one genuine edit clause; the original producer is reviewed and hash-bound."""
    parsed=pair_intent(request,raster_name,include_edit=True)
    require(parsed and parsed[1]==scope and parsed[0][0]["input_from"]=="reviewed_reference_plan"
            and parsed[0][1]["input_from"]==step["from"],"Unresolved reference, parent or delivery scope; no files written")
    producer=parsed[0][0]["request"]
    # Check every explicit filename, including names inside quotes and in Chinese.
    # The attachment may also be identified as 'this figure' without a filename.
    rest=re.sub(r'(?:^|(?<=[^\w.-])|(?<=按)|(?<=据)|(?<=将)|(?<=把))'+re.escape(raster_name)+r'(?![A-Za-z0-9_-]|\.[A-Za-z0-9])',' ',producer,flags=re.I)
    require(not re.search(r'\.(?:png|jpe?g)(?![A-Za-z0-9_])',rest,re.I),"The literal request names a different raster")
    # A reviewed scene is not authority to omit unknown original-stage actions.
    # Restrict the producer's remaining words to reference reconstruction;
    # edit and delivery verbs belong to the separately matched clauses below.
    en=set("please recreate rebuild remake reconstruct reproduce redraw make the a an this my attached supplied provided reference figure image diagram slide as from into of in to one single use shapes and text editable fully native powerpoint ppt pptx matching match its original appearance style layout faithfully exactly".split())
    zh=r"请|按|根据|照着|参照|把|将|这张|所附|提供的|参考图|附图|图像|图片|这幅|图示|图|原样|忠实|重建|重绘|复刻|重画|为|成|可编辑|的|原生|保持原貌"
    for token in re.findall(r'[A-Za-z]+|[\u3400-\u9fff]+|[^\s.,;:!，。；：！“”「」"\']',rest):
        require(token.casefold() in en or re.fullmatch('(?:'+zh+')+',token),
                "Unbound original-stage wording; require only reference reconstruction")

    def literal(value):
        # Names and text are case-sensitive even though English command verbs are not.
        v='(?-i:'+re.escape(value)+')'
        return '(?:'+v+'|"'+v+'"|“'+v+'”|「'+v+'」|'+ "'"+v+"')"
    n=literal(step["name"]); old=step["before"]; new=step["after"]
    clause=parsed[0][1]["edit_clause"].strip(); zh=not clause[:1].isascii()
    if zh:
        prop=r'填充(?:颜?色)?' if step["field"]=='fill_rgb' else r'(?:文字|文本|标签文字)'
        before,after=('#'+old,'#'+new) if step["field"]=='fill_rgb' else (literal(old),literal(new))
        change=r'(?:只|仅)?(?:把|将)\s*(?:现有|已命名的|名为)?(?:原生)?(?:对象|图形|标签)?\s*'+n+r'\s*(?:的)?'+prop+r'\s*(?:(?:从|由)\s*'+before+r'\s*)?(?:改为|改成|更改为|换成|替换为)\s*'+after
        keep=r'(?:[，,；;。]\s*(?:其他|其余)(?:内容|对象|元素|部分)?(?:均|都)?(?:保持)?(?:不变|不动))?'
    else:
        prop=r'(?:solid\s+)?fill(?:\s+colou?r)?' if step["field"]=='fill_rgb' else r'(?:label\s+text|text|label)'
        before,after=('#'+old,'#'+new) if step["field"]=='fill_rgb' else (literal(old),literal(new))
        target=r'(?:(?:(?:named|native)\s+){0,2}(?:object|shape)\s+)?'+n
        obj=r'(?:the\s+)?(?:'+prop+r'\s+(?:of\s+(?:the\s+)?)?'+target+'|'+target+r"(?:['’]s)?\s+"+prop+')'
        op=r'(?:changing|recolou?ring)' if step["field"]=='fill_rgb' else r'(?:changing|renaming|replacing)'
        change=op+r'\s+(?:(?:just|only)\s+)?'+obj+r'\s+(?:from\s+'+before+r'\s+)?(?:to|with)\s+'+after
        stated=r'in\s+which\s+the\s+only\s+change\s+is\s+'+obj+r'\s*[:,;]\s*(?:set|change)\s+it\s+(?:from\s+'+before+r'\s+)?to\s+'+after
        change='(?:'+change+'|'+stated+')'
        keep=r'(?:[.;,]\s*(?:please\s+)?(?:keep|leave)\s+(?:everything else|all other (?:objects|elements)|the rest)\s+(?:unchanged|as is))?'
    require(re.fullmatch(change+keep+r'\s*[.。！!]?\s*',clause,re.I),
            "Unbound scalar edit: require the exact object and requested RGB/text; extra actions or unsupported wording are not executed")


def _bind(request, image, plan, binding):
    b=_json(binding)
    require(isinstance(b,dict) and set(b)=={"schema","image_sha256","reviewed_plan_sha256","request_sha256","deliver","steps"} and b["schema"]=="reviewed-native-versions-v1", "Expected reviewed-native-versions-v1 bindings")
    require((b["image_sha256"],b["reviewed_plan_sha256"],b["request_sha256"])==(digest(image[1]),digest(plan[1]),digest(request.encode())), "Reference image, reviewed plan or literal request hash conflict")
    steps=b["steps"]; scope=b["deliver"]
    require(isinstance(steps,list) and len(steps) in (1,2),"Provide one or two reviewed scalar edits")
    pair=len(steps)==1
    require(scope in (("original_and_second","final_only") if pair else ("all_three","final_only")),"Output count does not match the authored edit steps")
    for i,s in enumerate(steps,2):
        _step(s,i,pair=pair)
    if pair:
        _authorize_pair(request,image[0].name,steps[0],scope)
    else:
        require(request in (wording(steps,scope),wording(steps,scope,zh=True)), "Request wording does not exactly authorize the bound names, values, parent and delivery scope")
        parsed=intent(request)
        require(parsed and parsed[1]==scope and parsed[0][-1]["input_from"]==steps[1]["from"],"Unresolved or conflicting delivery/parent; no files written")
    spec=_json(plan[1]); require(isinstance(spec,dict) and spec.get("source")==image[0].name and spec.get("sha256")==b["image_sha256"],"Reviewed scene does not bind this exact image")
    require(spec.get("delivery_mode")=="Native" and spec.get("visual_review") is False and not spec.get("embed_reference"),"A reviewed Native host-free scene plan with visual_review=false is required")
    require(set(spec)<= {"source","sha256","scene_ir","width_mm","region_px","review_regions","delivery_mode","require_split","embed_reference","visual_review","style_policy"},"Only a standalone reviewed scene is supported")
    scene=spec.get("scene_ir")
    require(isinstance(scene,dict) and set(scene)=={"schema_version","page","objects"} and scene["schema_version"]==1,"Provide inline Scene IR v1 with no external dependencies")
    nodes=scene["objects"]
    require(isinstance(nodes,list) and 1<=len(nodes)<=128 and all(isinstance(o,dict) and o.get("type") in {"rect","ellipse","text"} for o in nodes),"This bounded command accepts a flat reviewed scene of editable rect/ellipse/text primitives")
    for s in steps:
        matches=[o for o in nodes if o.get("id")==s["semantic_id"] and o.get("name",o.get("id"))==s["name"]]
        require(len(matches)==1,"Require the same exact stable id and object name in the reviewed plan")
    return b


def _scalar_xml(xml, shape_id, step, value):
    tree=E.fromstring(xml)
    ids=tree.xpath(".//p:sp/p:nvSpPr/p:cNvPr[@id=$i]",i=str(shape_id),namespaces=N)
    require(len(ids)==1 and ids[0].get("name")==step["name"],"Reopened target identity conflict")
    shape=ids[0].getparent().getparent()
    if step["field"]=="fill_rgb":
        nodes=shape.xpath("./p:spPr/a:solidFill/a:srgbClr",namespaces=N)
        require(len(nodes)==1 and nodes[0].get("val")==value and not len(nodes[0]),"Require a plain, untransformed solid RGB fill")
        nodes[0].set("val","000000")
    else:
        nodes=shape.xpath("./p:txBody/a:p/a:r/a:t",namespaces=N)
        require(len(nodes)==1 and nodes[0].text==value,"Require the exact single native text run")
        nodes[0].text="TOKEN"
    return E.tostring(tree,method="c14n")


def _edit(parent, dest, step, parent_hash):
    inv=read_inventory(parent)
    require(inv["source_sha256"]==parent_hash and len(inv["slides"])==1,"Unexpected parent hash or slide count")
    slide=inv["slides"][0]
    matches=[r for r in slide["shapes"] if r["name"]==step["name"] and step["semantic_id"] in r.get("semantic_ids",())]
    require(len(matches)==1,"Stable target is missing or ambiguous in actual saved parent")
    r=matches[0]; target=r["shape_id"]; part=slide["part"]
    with ZipFile(parent) as z:
        before=_scalar_xml(z.read(part),target,step,step["before"])
    report=patch_pptx(parent,dest,[{"slide":1,"shape_id":target,"name":r["name"],"semantic_id":step["semantic_id"],step["field"]:step["after"]}],expected_sha256=parent_hash)
    require(len(report["changes"])==1 and report["changed_parts"]==[part], "Edit changed parts outside the selected slide or made no change")
    with ZipFile(parent) as a, ZipFile(dest) as b:
        require(a.namelist()==b.namelist() and all(a.read(p)==b.read(p) for p in a.namelist() if p!=part), "Non-target package parts changed")
        require(before==_scalar_xml(b.read(part),target,step,step["after"]), "Content outside the exact authorized scalar changed")
    require(report["source_sha256"]==parent_hash and report["output_sha256"]==digest(dest.read_bytes()), "Edited copy hash changed")
    return dict(version=step["version"],parent=step["from"],parent_sha256=parent_hash,sha256=report["output_sha256"],semantic_id=step["semantic_id"],shape_id=target,field=step["field"],only_requested_scalar_changed=True)


def run(request, sources, bindings, output=None, *, execute=False):
    require(len(sources)==2,"Provide the reference PNG/JPEG followed by its reviewed JSON plan")
    p=tuple(Path(x).resolve(strict=True) for x in [*sources,bindings])
    require(len(set(p))==3 and p[0].suffix.lower() in {".png",".jpg",".jpeg"} and all(x.suffix.lower()==".json" for x in p[1:]),"Expected distinct image, reviewed plan and binding JSON")
    data=tuple(_read(f,cap) for f,cap in zip(p,(20<<20,2<<20,32<<10)))
    b=_bind(request,(p[0],data[0]),(p[1],data[1]),data[2])
    work_versions=["version_1",*(step["version"] for step in b["steps"])]
    versions=work_versions[-1:] if b["deliver"]=="final_only" else work_versions
    if not execute:
        require(output is None,"Planning does not take a destination")
        return {"status":"planned_not_executed","deliver":versions,"steps":b["steps"],"boundary":"Actual saved target state and package integrity checked during execution."}
    require(output is not None,"Provide a new output directory")
    out=Path(output).absolute()
    require(out.parent.is_dir() and not (out.exists() or out.is_symlink()),"Output directory must be new under an existing parent")
    from reference_reconstruction import build
    from pptx import Presentation
    with TemporaryDirectory(prefix=".reviewed-versions-",dir=out.parent) as t:
        root=Path(t); frozen=root/"inputs"; frozen.mkdir()
        for f,content in zip(p[:2],data[:2]):
            (frozen/f.name).write_bytes(content)
        build(frozen/p[1].name,root/"original")
        original=root/"original"/"figure.pptx"
        require(original.is_file() and len(Presentation(original).slides)==1,"Original is not a reopened one-slide PPTX")
        with ZipFile(original) as z:
            require(not any(n.startswith("ppt/media/") for n in z.namelist()),"Original has non-native media")
        files={"version_1":original}; hashes={"version_1":digest(original.read_bytes())}; edits=[]
        for s in b["steps"]:
            v,prior=s["version"],s["from"]; files[v]=root/(v+".pptx")
            edits.append(_edit(files[prior],files[v],s,hashes[prior])); hashes[v]=edits[-1]["sha256"]
        stage=root/"delivery";stage.mkdir()
        for v,f in files.items():
            require(digest(f.read_bytes())==hashes[v] and len(Presentation(f).slides)==1, "Saved version changed or could not reopen")
            if v in versions:
                f.rename(stage/(v+".pptx"))
        require(all(digest(f.read_bytes())==digest(raw) for f,raw in zip(p,data)),"Input changed during construction")
        result={"status":"succeeded","route":"reviewed_native_reference_versions","requested_deliverables":[{"version":v,"status":"written","path":str(out/(v+".pptx")),"sha256":hashes[v]} for v in versions],"edits":edits,"native_packages_reopened":True,"powerpoint_verified":False,"visual_fidelity":"unverified","source_sha256":b["image_sha256"],"reviewed_plan_sha256":b["reviewed_plan_sha256"],"bindings_sha256":digest(data[2]),"boundary":"Native packages reopened; scientific fidelity and desktop PowerPoint appearance still require review."}
        publish_new_directory(stage,out)
        return result
