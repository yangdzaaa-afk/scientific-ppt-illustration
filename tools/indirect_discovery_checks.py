# SPDX-License-Identifier: MIT
"""Later, separately dated C080/C108 audit controls. Never part of the product router."""
from collections import Counter
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import re
import sys

REQUEST = {
    "C080": "把6个氧原子改为#3978A3，保留O/3不变",
    "C108": "按照路径文字配置中的折线路径，生成可编辑变宽带，不加文字。",
}
FILENAMES = {"C080": ("oxygen.pptx", "chosen.pptx"), "C108": ("taper.json", "taper.pptx")}
ROUTE = {"C080": "localized_style_edit", "C108": "path_text_edit"}
TECH_QUERY = "变宽 笔刷"
TECH_ENTRY = "scripts/path_algorithms.py:variable_width_outline"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def observe(cid, task, scripts, start_monitor):
    """Trace the *discovery* entry separately; don't attribute its calls to run_request."""
    import query_capabilities
    import scientific_ppt

    root = scripts.parent
    prefix=os.path.normcase(os.path.abspath(root))+os.sep
    source, = task["sources"]
    receipt = {"source_before": digest(source), "phases": {}}
    opened = None
    def audit(event, args):
        # Python open events, not kernel reads, bytes or tokens. A closed gate
        # leaves this isolated worker's later source-freeze and audit unobserved.
        if opened is not None and event == "open" and isinstance(args[0], str):
            absolute=os.path.normcase(os.path.abspath(args[0]))
            if not absolute.startswith(prefix):return
            f = absolute[len(prefix):].replace(os.sep, "/")
            if f in {"assets/capabilities.json", "assets/techniques.json"} or (
                    f.startswith("references/") and f.endswith(".md")):
                opened[f] += 1
    sys.addaudithook(audit)
    for index, phase in enumerate(("cold", "warm") if cid == "C080" else ("hit", "category_miss")):
        hits, _, stop = start_monitor({os.path.normcase(str(scripts / "query_capabilities.py")): "query_capabilities"})
        opened = Counter()
        try:
            if cid == "C080":
                route = scientific_ppt.plan_request(task["request"], sources=[source])["route"]
                data = {k: route[k] for k in ("route", "entry", "documents", "load_order")}
            else:
                args = ["--techniques", "--query", TECH_QUERY, "--category", ("geometry","workflow")[index],
                        "--exact", "--limit", "1"]
                output = StringIO()
                with redirect_stdout(output):
                    query_capabilities.main(args)  # the actual public CLI argument parser and JSON output
                data = {"arguments": args, "rows": json.loads(output.getvalue())}
        finally:
            opens, opened = opened, None
            stop()
        receipt["phases"][phase] = {**data, "functions": sorted(hits.get("query_capabilities", ())),
                                    "catalog_and_reference_opens": dict(sorted(opens.items()))}
    return receipt


def artifact(cid, path):
    """Read the actual native objects, independently of the action's success report."""
    from pptx import Presentation
    deck=Presentation(path)
    if len(deck.slides)!=1:raise ValueError("expected exactly one slide")
    shapes = list(deck.slides[0].shapes)
    if cid == "C080":
        expected_names = [f"O / {i}" for i in range(1,7)]
        if [s.name for s in shapes] != expected_names:
            raise ValueError("missing/extra native atom")
        return {"fills": {s.name:str(s.fill.fore_color.rgb) for s in shapes}}
    if len(shapes)!=1 or shapes[0].name!="transfer / ribbon":
        raise ValueError("expected one editable ribbon, no extra text or picture")
    s=shapes[0];paths=s._element.xpath("p:spPr/a:custGeom/a:pathLst/a:path")
    if len(paths)!=1:raise ValueError("expected one native path")
    from lxml.etree import QName
    p,=paths
    if [QName(v).localname for v in p] != ["moveTo", *(["lnTo"]*11), "close"]:
        raise ValueError("expected one closed 12-vertex editable band")
    # Physical cross sections: x=20..178 on a 90-dpi source canvas, y=68,
    # widths 18..4. Test both sides, not a generic filled outline or bbox.
    w,h=int(p.get("w")),int(p.get("h"))
    points=[[s.left+round(s.width*int(v.get("x"))/w),s.top+round(s.height*int(v.get("y"))/h)]
            for v in p.xpath("*/a:pt")]
    return {"shape": s.name, "fill": str(s.fill.fore_color.rgb), "outline_emu": points}


def validate(cid, proof, entered):
    phases=proof["phases"]
    def require(value,reason):
        if not value:raise ValueError(reason)
    require(re.fullmatch(r"[0-9a-f]{64}",proof["source_before"]), "missing original fingerprint")
    for stage in phases.values():
        require(not any(n.startswith("references/") for n in stage["catalog_and_reference_opens"]),
                "unexpected Markdown body open during discovery")
    if cid=="C080":
        cold,warm=phases["cold"],phases["warm"]
        docs=["references/local-editing.md","references/semantic-palette.md"]
        for stage in (cold,warm):
            require(stage["route"]==ROUTE[cid] and stage["entry"]=="scripts/edit_native.py" and stage["documents"]==docs
                    and stage["load_order"]==["task_router.py","query_capabilities.py",stage["entry"],*docs],
                    "wrong scoped route, documentation or load order")
            require(set(stage["catalog_and_reference_opens"])=={"assets/capabilities.json"}
                    and stage["catalog_and_reference_opens"]["assets/capabilities.json"]>0,
                    "missing capability freshness check or unrelated catalog read")
        require({"discover","query","_read_catalog_uncached"} <= set(cold["functions"]) and
                {"catalog_generation","_validated_snapshot","_catalog_digest"} <= set(warm["functions"]) and
                not {"discover","_read_catalog_uncached"}.intersection(warm["functions"]),
                "cold validation and warm checked reuse were not independently observed")
        require("catalog_generation" in entered.get("query_capabilities",()), "unified dispatch did not enter catalog")
        require(proof["original_native"]["fills"]=={f"O / {i}":"8899AA" for i in range(1,7)},
                "missing original native paint control")
        require(proof["native"]["fills"]=={f"O / {i}":("8899AA" if i==3 else "3978A3") for i in range(1,7)},
                "wrong native fills or excluded object")
    else:
        hit,miss=phases["hit"],phases["category_miss"]
        for stage,cat in ((hit,"geometry"),(miss,"workflow")):
            require(stage["arguments"]==["--techniques","--query",TECH_QUERY,"--category",cat,"--exact","--limit","1"] and
                    set(stage["catalog_and_reference_opens"])=={"assets/techniques.json"} and
                    stage["catalog_and_reference_opens"]["assets/techniques.json"]>0 and
                    {"main","read_techniques","_rank"}<=set(stage["functions"]), "unmeasured technique query")
        require("_read_techniques_uncached" in hit["functions"] and not miss["rows"] and len(hit["rows"])==1,
                "missing positive lookup or negative category control")
        card,=hit["rows"]
        require(card["id"]=="variable-width-band" and card["entry"]==TECH_ENTRY and
                card["doc"]=="references/techniques.md" and "不是圆管" in card["limitations"],
                "wrong technique or missing flat-band boundary")
        require("variable_width_outline" in proof["linked_execution"].get("path_algorithms",()) and
                "run_request" in entered.get("scientific_ppt",()), "matched function not entered during separate unified execution")
        um=10160
        lower=[[round((20+i*158/5)*um),round((68+9-i*7/5)*um)] for i in range(6)]
        upper=[[round((20+i*158/5)*um),round((68-9+i*7/5)*um)] for i in reversed(range(6))]
        require(proof["native"]=={"shape":"transfer / ribbon","fill":"B86C37","outline_emu":lower+upper},
                "wrong native variable-width cross sections")
