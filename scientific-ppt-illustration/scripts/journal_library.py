# SPDX-License-Identifier: MIT
"""Resolve offline, scoped author instructions without importing Word or network libraries."""
from __future__ import annotations

import copy
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "assets/journals/catalog.json"
_TYPES = {
    "Research Article": r"research articles?|研究论文",
    "Article": r"articles?|研究长文",
    "Minireview": r"mini[- ]?reviews?|小综述",
    "Review": r"reviews?|综述",
    "Communication": r"communications?|快报|通讯(?!作者)",
    "Letter": r"letters?|短文",
    "Perspective": r"perspectives?|观点",
    "Account": r"accounts?",
    "Analysis": r"analysis",
    "Energy Express": r"energy express",
    "Note": r"notes?",
}
_STAGES = {"initial":r"initial|初投|初次投稿", "revision":r"revised|revision|修回|修订稿|返修",
           "final":r"final|accepted|接收后|终稿"}
_PARTS = {"main":r"正文|主稿|main (text|manuscript)",
          "si":r"si|supplementary (information|materials?)|supporting information|补充材料|补充信息"}


def _normal(text):
    text = unicodedata.normalize("NFKC",text).casefold().replace(".", "")
    return " ".join(re.sub(r"\s*&\s*|(?<![a-z])and(?![a-z])"," & ",text).split())


def _issn_names(journal):
    """Hyphenated and compact forms of every ISSN recorded for a journal."""
    out=[]
    for code in [*journal.get("issn",[]),*journal.get("issn_bibliographic",[])]:
        text=str(code).strip()
        if not text:
            continue
        out.append(text)
        compact=text.replace("-","")
        if compact!=text:
            out.append(compact)
    return out


@lru_cache(maxsize=2)
def _read(path, mtime, size):
    cat=json.loads(path.read_bytes())
    names={}
    for key,j in cat["journals"].items():
        for name in [key,j["name"],*j["aliases"],*_issn_names(j)]:
            alias=_normal(name)
            if names.setdefault(alias,key)!=key:
                raise ValueError("Ambiguous journal alias: "+alias)
    pattern=re.compile(r"(?<![a-z0-9])(?:"+"|".join(map(re.escape,sorted(names,key=len,reverse=True)))+r")(?![a-z0-9])")
    return cat,names,pattern


def _catalog(path=CATALOG):
    p=Path(path).resolve()
    st=p.stat()
    return _read(p,st.st_mtime_ns,st.st_size)


def _choice(text, mapping, default):
    hits=set()
    for name,expr in mapping.items():
        text, n=re.subn(r"(?<![a-z])(?:"+expr+r")(?![a-z])"," ",text)
        if n:
            hits.add(name)
    if len(hits)>1:
        return None
    return next(iter(hits),default)


def lookup(request, *, stage=None, part=None, article_type=None, template=None, catalog=CATALOG):
    cat,names,pattern=_catalog(catalog)
    text=_normal(request)
    if re.search(r"jacs\s*au|不要用|不按|不要按|不用该|不采用|do not (use|apply)|instead of",text):
        return None
    hits={names[m[0]] for m in pattern.finditer(text)}
    if len(hits)!=1:
        return None
    key=hits.pop()
    journal=cat["journals"][key]
    pub=cat["publishers"].get(journal["publisher"],{})
    rest=pattern.sub(" ",text)
    stage=stage or _choice(rest,_STAGES,"initial")
    part=part or _choice(rest,_PARTS,"main")
    type_basis = "explicit" if article_type or _choice(rest, _TYPES, None) else "catalog_default"
    article_type=article_type or _choice(rest,_TYPES,journal["default_type"])
    if not stage or not part or not article_type:
        return None
    if stage not in _STAGES or part not in _PARTS or article_type not in _TYPES:
        raise ValueError("Unknown manuscript type, stage or part")
    if template is None:
        text=re.sub(r"不用模板|未用模板|不使用模板|无模板|without (?:a |the )?template", "",rest)
        template=bool(re.search(r"模板|template",text))
    if type(template) is not bool:
        raise ValueError("Expected template true or false")
    result=dict(id=key,journal=journal["name"],publisher=journal["publisher"],source=journal["source"],
                issn=list(journal.get("issn",[])) or list(journal.get("issn_bibliographic",[])),
                version=cat["version"],checked=cat["checked"],article_type=article_type,stage=stage,
                part=part,template=template,article_type_basis=type_basis,rules=[],pending=list(journal.get("pending",[])))
    if pub.get("source"):
        result["publisher_source"]=pub["source"]
    for scope,entry in (("publisher",pub),("journal",journal)):
        for group in entry.get("groups",[]):
            if group["type"] not in ("*",article_type) or group["part"] not in (part,"both"):
                continue
            if group["stage"]!=stage and not(group["stage"]=="submission" and stage in ("initial","revision")):
                continue
            if group.get("template",template)!=template:
                continue
            for rule in group["rules"]:
                row = dict(rule, scope=scope)
                url = group.get("url") or entry.get("source", {}).get("url")
                if url:
                    row["source"] = url
                result["rules"].append(row)
    if not any(r.get("scope")=="journal" for r in result["rules"]):
        # Publisher-level shared rules (e.g. ACS SI and figure requirements) also cover this scope.
        result["pending"].append("没有适用于本次稿件类型、阶段和部分的期刊专属规则；仅按出版社共享规则或通用政策给出，具体排版要求见 pending 外的原文条目。")
    if result["source"]["method"]=="indexed":
        result["pending"].append("仅核对官网索引内容，提交前须检查官网原文。")
    return copy.deepcopy(result)


_CONSTRAINT_ROLES={"manuscript","body","reference_item","title","abstract","running_title","Figure","Table",
                   "figure_title","table_title","heading1","heading2","subtitle","supplementary","keywords"}
_CONSTRAINT_PROPERTIES={"words","characters","characters_with_spaces","line_spacing","size_pt",
                        "font_candidates","bold","italic","alignment"}
_TYPOGRAPHY={"size_pt","font_candidates","line_spacing","bold","italic"}
_UNITS={"size_pt":"pt","line_spacing":"multiple","words":"words","characters":"characters",
        "characters_with_spaces":"characters_with_spaces","font_candidates":"font"}


def _constraint(row,report):
    """Carry catalog rules in the same structured shape produced by the guideline parser."""
    row=dict(row)
    row.setdefault("unit",_UNITS.get(row["property"]))
    if isinstance(row.get("value"),list):
        row.setdefault("values",list(row["value"]))
    if row.get("scope") == "journal":
        row.setdefault("source",report["source"]["url"])
    return row


def _spec(report):
    provenance={k:v for k,v in report.items() if k!="rules"}
    provenance["url"]=report["source"]["url"]
    spec=dict(schema="scientific-manuscript-spec-v1",name=report["id"],roles={},constraints=[],
              policies=[],provenance=provenance)
    for row in report["rules"]:
        if (row.get("role") in _CONSTRAINT_ROLES and row.get("property") in _CONSTRAINT_PROPERTIES
                and row.get("kind") in {"fixed","allowed","range","minimum","maximum"}
                and row.get("strength") in {"required","recommended","prohibited"}):
            spec["constraints"].append(_constraint(row,report))
        else:
            spec["policies"].append(row)
    return spec


def library_spec(request, **scope):
    """Offline, reusable manuscript spec from the reviewed journal catalog."""
    report = lookup(request, **scope)
    if not report:
        raise ValueError("Specify one journal and an unambiguous scope in the offline library")
    spec = _spec(report)
    spec["name"] = report["journal"]
    spec["provenance"].update(journal_id=report["id"], article_type=report["article_type"],
                              stage=report["stage"], part=report["part"],
                              library_version=report["version"])
    return spec


def unresolved_lint_scope(request):
    """A positive journal-specific check cannot be fulfilled by unscoped Word lint."""
    text = _normal(request)
    # Excluding the named journal is not a request to lint against it. A
    # separate, positively requested guideline clause still needs a binding.
    clauses = re.split(r"[,，;；。!?！？]", re.sub(r"(?:不用|不使用|不要用)(?:官方)?模板", "", text))
    if not any(re.search(r"投稿(?:要求|规范|指南)|期刊(?:要求|规范|指南)|(?:journal|submission|author) guidelines?", c)
               and not re.search(r"不按|不要按|不用期刊|不使用期刊|不要用期刊|do not (?:use|apply)|without .*guidelines", c)
               for c in clauses):
        return None
    _,names,pattern = _catalog()
    hits = {names[m[0]] for m in pattern.finditer(text)}
    rest = pattern.sub(" ", text)
    uncertain_type = re.search(r"(?:稿型|稿件类型)(?:尚未确定|未确定|未定|不明|待定)|(?:尚未|未)确定稿型", rest)
    if len(hits) == 1 and (uncertain_type or not _choice(rest, _TYPES, "default")):
        return "请确认本次要核对的一个稿型；不会默认套用 Article 或以通用 Word 检查代替。"
    if len(hits) == 1 and not _choice(rest, _STAGES, "default"):
        return "请确认本次投稿阶段（初投、修回或终稿）；不同阶段的规则不能混为一次检查。"
    if len(hits) != 1 or not lookup(request, part="main"):
        return "请确认一个可识别的目标期刊，或提供该期刊与稿型的规则文件；未执行投稿要求检查。"
    return None


def lint_profile(request, *, part=None):
    """Return only scoped checks. Additional policies are available through lookup."""
    if part is None and _choice(_normal(request),_PARTS,"main") is None:
        part = "main"
    report=lookup(request, part=part)
    if not report:
        return None
    spec=_spec(report)
    if report["part"] == "main" and profile(request, part="main")=="jacs_article":
        spec["extends"]="jacs_article"
        spec["name"]="jacs_article"
    # Even an entirely policy-only scope must disclose that no rule was executed.
    return spec


def profile(request, *, part=None):
    """Explicit naming of a journal with a body-typography rule authorizes its profile.

    The legacy ``jacs_article`` ID is kept for JACS.  Other indexed journals now
    resolved from downloaded official guidelines return their scoped spec only
    when the request explicitly names the journal and the spec has a required
    body (or manuscript) typography rule; vague requests still return None.
    """
    report=lookup(request, part=part)
    if not report or report["template"] or report["source"]["method"]=="indexed":
        return None
    # An explicit journal name is required (a bare alias-free phrase must not apply rules).
    text=_normal(request)
    names=set()
    for alias in [report["id"],report["journal"],*_catalog()[0]["journals"][report["id"]].get("aliases",[])]:
        if _normal(alias) and _normal(alias) in text:
            names.add(_normal(alias))
    if not names:
        return None
    spec=_spec(report)
    if not any(row["role"] in {"body","manuscript"} and row["property"] in _TYPOGRAPHY
               and row["strength"]=="required" for row in spec["constraints"]):
        return None
    if report["id"]=="jacsat":
        return "jacs_article"
    return spec


def compare(old,new):
    """Compare two reviewed catalog snapshots, including shared policy changes."""
    rows={}
    for part in ("journals","publishers"):
        left,right=old[part],new[part]
        for key in sorted(left.keys()|right.keys()):
            a,b=left.get(key,{}),right.get(key,{})
            if a==b:
                continue
            def flatten(entry):
                return [{**{k:v for k,v in group.items() if k!="rules"},**r}
                        for group in entry.get("groups",[]) for r in group["rules"]]
            before,after=flatten(a),flatten(b)
            rows[key]={"removed":[r for r in before if r not in after],"added":[r for r in after if r not in before],
                       "source_changed":a.get("source")!=b.get("source")}
    return rows


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request",nargs="?")
    parser.add_argument("--stage",choices=_STAGES)
    parser.add_argument("--part",choices=_PARTS)
    parser.add_argument("--article-type",choices=_TYPES)
    parser.add_argument("--template",action="store_true",default=None)
    parser.add_argument("--compare",type=Path)
    parser.add_argument("--check-source",action="store_true")
    args=parser.parse_args()
    if args.compare:
        result=compare(_catalog()[0],_catalog(args.compare)[0])
    elif args.request:
        result=lookup(args.request,stage=args.stage,part=args.part,article_type=args.article_type,template=args.template)
        if not result:
            parser.error("Specify one journal and an unambiguous scope")
        if args.check_source:
            from journal_guidelines import fetch
            from hashlib import sha256
            url,payload=fetch(result["source"]["url"])
            result["check"]={"url":url,"sha256":sha256(payload).hexdigest(),"review_required":True}
    else:
        result={k:v["name"] for k,v in _catalog()[0]["journals"].items()}
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
