# SPDX-License-Identifier: MIT
"""One bounded, read-only join: declared quantity observations + explicitly scoped saved Word fields."""
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re

HELP = "需要一份已有的稿件审查 JSON：quantities 绑定 Excel 和文稿，lint 启用所选 main/SI 文稿；不推断路径或增加任务。"
BOUNDARY = "Read declared Excel/Word quantities and only the selected documents’ saved local REF/PAGEREF evidence. No field refresh, writeback or cross-file bookmark resolution."
_READ = r"(?:核查|核对|检查|复核|审查)"
_NO = r"(?:不要|不用|无需|不必|别|不)"
_ROLE = r"(?:正文|主文|主稿|main|si|补充材料|补充信息)"
_JOIN = r"(?:与|和|及|、|/)"
_FIELDS = (r"(?:原生|已保存|本地)?(?:word)?(?:原生)?(?:ref(?:/pageref)?|pageref(?:/ref)?)"
           r"(?:字段|域)?(?:(?:与|及|和|、)书签)?")
_NUMBER = r"(?:实验|测量)?(?:数值|量值|数值一致性|数据一致性)"
_CONTEXT = (r"(?:把|将|对)?(?:(?:" + _ROLE + r"|excel(?:数据|表格|工作簿)?)(?:" + _JOIN + r")?){1,3}"
            r"(?:放在)?(?:一起)?(?:做|进行)?(?:联合审查|跨文件审查|跨文件核对)")
_KEEP = r"(?:不修改|不改动|不写回|不修改任何|保留)(?:原稿|原件|源文件|原文件)(?:不变)?"
_PHASE = re.compile(r"[,，;；。]|(?:并且|同时|然后|随后|并)(?=(?:只读|仅|只|再|另|不要|不必|不|无需|不用|别)*" + _READ + r")", re.I)


def requested(text):
    """None means unrelated; an invalid candidate is never handed back as a partial success."""
    s = re.sub(r"\s+", "", text).strip("。.")
    if not (re.search(_READ + _NUMBER, s) and re.search(r"REF|书签", s, re.I)):
        return None
    wanted, excluded, exclusive = set(), set(), set()
    quantity = field_clause = False
    for part in filter(None, _PHASE.split(s)):
        part = re.sub(r"^(?:请|然后|随后|同时|并且|另行|再)+", "", part)
        if re.fullmatch(_CONTEXT + "|" + _KEEP, part, re.I):
            continue
        if re.fullmatch(r"(?:只读)?" + _READ + _NUMBER + r"(?:和表格列的指标归属)?", part):
            quantity = True
            continue
        if re.fullmatch(_NO + _READ + r"(?:任何)?" + _FIELDS, part, re.I):
            excluded.update(("main", "si"))
            field_clause = True
            continue
        match = re.fullmatch(r"(?P<no>" + _NO + r")?(?P<only>只|仅)?(?:只读)?" + _READ +
                             r"(?P<roles>" + _ROLE + r"(?:" + _JOIN + _ROLE + r")?)"
                             r"(?:文档)?(?:中|内|里)?的?" + _FIELDS, part, re.I)
        if not match:
            return {"issue": "联合数值/原生域核查包含未绑定或不明确的子任务；不会只执行其中一部分。"}
        roles = {"si" if x.lower() in {"si", "补充材料", "补充信息"} else "main"
                 for x in re.findall(_ROLE, match["roles"], re.I)}
        (excluded if match["no"] else wanted).update(roles)
        if match["only"]:
            exclusive.add(tuple(sorted(roles)))
        field_clause = True
    if (not quantity or not field_clause or wanted & excluded or len(exclusive) > 1
            or (exclusive and wanted != set(next(iter(exclusive))))):
        return {"issue": "请明确需要核对的数值和每个原生域的文稿范围；不合并矛盾范围。"}
    return {"native_ref_roles": [k for k in ("main", "si") if k in wanted]}


def _keys(obj, key):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                if not isinstance(v, str):
                    raise ValueError(HELP)
                yield v
            else:
                yield from _keys(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v, key)


def _sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def bind(paths, scope):
    if "issue" in scope:
        raise ValueError(scope["issue"])
    if len(paths) != 1 or Path(paths[0]).suffix.lower() != ".json":
        raise ValueError(HELP)
    path = Path(paths[0])
    encoded = path.read_bytes()
    cfg = json.loads(encoded.decode("utf-8-sig"))
    if not isinstance(cfg, dict) or not all(isinstance(cfg.get(k), dict) and cfg[k] for k in ("sources", "documents", "objects")):
        raise ValueError(HELP)
    rows, docs = cfg.get("quantities"), cfg["documents"]
    if not isinstance(rows, list) or not rows:
        raise ValueError(HELP)
    roles = {}
    for name in docs:
        role = name.casefold()
        if role in {"main", "si"}:
            if role in roles:
                raise ValueError("Ambiguous manuscript role: " + role)
            roles[role] = name
    native = scope["native_ref_roles"]
    lint = cfg.get("lint", False)
    if isinstance(lint, dict):
        if lint.keys() - {"documents", "spec_name"}:
            raise ValueError("Unsupported lint options")
        lint = lint.get("documents", True)
    enabled = list(docs) if lint is True else [] if lint is False else lint
    if (not isinstance(enabled, list) or any(not isinstance(k, str) or k not in docs for k in enabled)
            or len(set(enabled)) != len(enabled) or any(roles.get(r) not in enabled for r in native)):
        raise ValueError(HELP)
    sources, documents = {}, {}
    def pin(name, extensions):
        if not isinstance(name, str) or not name:
            raise ValueError(HELP)
        source = path.parent / name
        if source.suffix.lower() not in extensions or not source.is_file():
            raise ValueError("Missing or incompatible bound source: " + name)
        return {"path": name, "sha256": _sha(source)}
    for key in sorted(set(_keys(rows, "source"))):
        sources[key] = pin(cfg["sources"].get(key), {".xlsx", ".xlsm"})
    selected = set(_keys(rows, "document")) | {roles[r] for r in native}
    if not sources or not selected or not selected <= set(roles.values()):
        raise ValueError(HELP)
    for key in sorted(selected):
        if not isinstance(docs[key], dict):
            raise ValueError(HELP)
        documents[key] = pin(docs[key].get("source"), {".docx"})
    files = [path.parent / d["path"] for d in documents.values()]
    if len({(f.stat().st_dev, f.stat().st_ino) for f in files}) != len(files):
        raise ValueError("Distinct declared roles need distinct Word documents")
    # An excluded role may still alias the selected file even when it has
    # no quantity observations. Never inspect a protected alias as another role.
    if native and set(roles) == {"main", "si"}:
        aliases = [docs[roles[r]].get("source") if isinstance(docs[roles[r]], dict) else None for r in ("main", "si")]
        if all(isinstance(a, str) and (path.parent / a).is_file() for a in aliases):
            if (path.parent / aliases[0]).samefile(path.parent / aliases[1]):
                raise ValueError("Distinct declared roles need distinct Word documents")
    return cfg, {"manifest_sha256": sha256(encoded).hexdigest(), "native_ref_roles": native, "native_documents": {r: roles[r] for r in native},
                 "sources": sources, "documents": documents}


def run(source, text, expected):
    from manuscript_quantities import check_quantities
    from manuscript_semantics import build_index
    from manuscript_lint import lint_index

    scope = requested(text)
    if scope is None:
        raise ValueError(HELP)
    cfg, binding = bind([source], scope)
    if binding != expected:
        raise ValueError("A declared source or selected role changed since binding")
    quantities = check_quantities(cfg["quantities"], root=source.parent, sources=binding["sources"], documents=cfg["documents"])
    reports = []
    for role, name in binding["native_documents"].items():
        index = build_index(source.parent / binding["documents"][name]["path"], native_refs=True)
        if index["source_sha256"] != binding["documents"][name]["sha256"]:
            raise ValueError("Word document changed during field inspection")
        lint = lint_index(index, document_role=role)
        findings = [v for v in lint["findings"] if v["code"].startswith("word_ref_")]
        reports.append({"document": name, "source_sha256": index["source_sha256"],
                        "status": ("review" if findings else "found" if lint["native_word_references"]["fields"]
                                   else "no_saved_fields_in_main_story"), "findings": findings,
                        "native_word_references": lint["native_word_references"]})
    for item in [*binding["sources"].values(), *binding["documents"].values()]:
        if _sha(source.parent / item["path"]) != item["sha256"]:
            raise ValueError("Declared source changed during review")
    return {"manifest_sha256": binding["manifest_sha256"], "checks": {"quantities": quantities, "lint": reports}, "document_scope": scope,
            "sources": binding["sources"], "documents": binding["documents"], "boundary": BOUNDARY}
