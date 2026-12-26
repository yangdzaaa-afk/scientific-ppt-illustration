# SPDX-License-Identifier: MIT
"""Bind narrow, explicit stages of scientific figure revision. No host on import."""
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata

SYNC = "word_figure_sync"
PEER = "origin_peer_style"
DOC = "已保存的 Word 正文和主图 PPT、完整 Scheme/Figure 编号；先核对原图及局部，再凭已审阅的 review.json 与指纹只生成候选稿。"
STYLE = "明确给出目标 OPJU 和至少两个同类型单层原生线图 peer（独立 OPJU 或一个已保存 PPT 的页号/对象名），另存新 OPJU。"
QUADRANTS = ((0, 0, .55, .55), (.45, 0, 1, .55), (0, .45, .55, 1), (.45, .45, 1, 1))
KIND = r"(?:figure|fig\.?|scheme|图)"
LABEL = KIND + r"\s*[1-9][0-9]*(?:\s*[-–—至]\s*(?:" + KIND + r"\s*)?[1-9][0-9]*)?"
LIST = LABEL + r"(?:(?:\s*(?:、|和|与|及|,|，)\s*)" + LABEL + r")*"
DIGEST = r"[a-f0-9]{64}"


def norm(s):
    return unicodedata.normalize("NFKC", str(s)).casefold()


def route_for(request):
    """Reserve multi-clause tasks; an unsupported extra action cannot be dropped."""
    text = norm(request)
    # Ordinary cross-file read-only comparisons and single-deck export are other
    # workflows. Reserve a mutation directed from a named source deck to Word
    # (or an expressly requested replacement review), not mentions of both apps.
    direction = (r"(?:pptx?|powerpoint|幻灯片)[^。；;!?]*?(?:同步|更新|替换)"
                 r"(?:至|到)?\s*(?:(?:已保存|指定)的?)?(?:word|[^，,。;；\s]{0,48}\.docx|正文)")
    if ((re.search(direction, text)
         or re.search(r"(?:准备|生成|先看|只出|输出)换图(?:预览|审阅包)", text))
            and re.search(r"word|\.docx|正文", text) and re.search(r"ppt|powerpoint|幻灯片", text)
            and re.search(r"scheme\s*[0-9]|fig(?:ure|\.)?\s*[0-9]|图\s*[0-9]|换图|组图|图片", text)):
        return SYNC
    if (re.search(r"同组|同类|peer|不同图组|占位|复合插图", text)
            and re.search(r"(?:参照|参考|按).*?\.opju|(?:参照|参考|按).*?\.pptx", text) and re.search(r"绘图区|有效图框|图框规格", text)
            and re.search(r"origin|\.opju", text)):
        return PEER
    return None


def _parse_labels(raw):
    labels = []
    for hit in re.finditer(LABEL, raw):
        parts = re.split(r"\s*[-–—至]\s*", hit[0])
        kind = "Scheme" if parts[0].startswith("scheme") else "Figure"
        first = int(re.search(r"[0-9]+$", parts[0])[0])
        last = first
        if len(parts) == 2:
            second = re.fullmatch(r"(" + KIND + r")?\s*([1-9][0-9]*)", parts[1])
            if second[1] and (second[1] == "scheme") != (kind == "Scheme"):
                raise ValueError("不能跨 Figure/Scheme 编号扩展范围")
            last = int(second[2])
        if not (first <= last < first + 30) or last > 100000:
            raise ValueError("请逐一核对真实的有限图号范围")
        for number in range(first, last + 1):
            name = f"{kind} {number}"
            if name in labels or len(labels) >= 30:
                raise ValueError("不允许重复或过多的图号")
            labels.append(name)
    return labels


def _bind_sync(request, paths):
    docs = [p for p in paths if p.suffix.casefold() == ".docx"]
    decks = [p for p in paths if p.suffix.casefold() == ".pptx"]
    receipts = [p for p in paths if p.name == "review.json"]
    if len(docs) != 1 or len(decks) != 1 or len(receipts) > 1 or len(paths) != 2 + len(receipts):
        raise ValueError(DOC)
    text = norm(request).strip()
    # A named folder is context only when it is the actual shared parent.
    parent = docs[0].parent
    if parent == decks[0].parent:
        for prefix in (norm(parent), norm(parent.name)):
            if prefix and text.startswith(prefix):
                context = re.match(r"\s*(?:里|中)是(?:仿真|合成)?论文(?:样稿)?。", text[len(prefix):])
                if context:
                    text = text[len(prefix) + context.end():]
                    break
    for p, kind in ((docs[0], "word"), (decks[0], "ppt")):
        text = re.sub(r"(?<![a-z0-9_.])" + re.escape(norm(p.name)) + r"(?![a-z0-9_.])", kind, text)
    # Mask complete label lists before splitting punctuation; never accept 1a or a range by prefix.
    labels = []
    def collect(m):
        labels.extend(_parse_labels(m[0]))
        return "@figs"
    text = re.sub(LIST, collect, text)
    if not labels or len(set(labels)) != len(labels):
        raise ValueError("请逐一列出不同的完整 Figure/Scheme 编号，不推断子图或范围")
    text = re.sub(r"\s+", "", text)
    clauses = [s for s in re.split(r"[;。!?，,]+", text) if s]
    deck = r"(?:(?:已保存|指定|最新)的?)?(?:主图)?(?:pptx?|powerpoint)"
    word = r"(?:(?:已保存|指定)的?)?(?:word(?:正文)?|正文)"
    scope = word + r"(?:中|里|内)?(?:的)?@figs"
    source = r"(?:用|从|按照|按|根据)(?:我指定的)?" + deck + r"(?:中|里|内)?(?:的)?"
    sync = source + r"(?:同步|更新|替换|核对|对照)" + scope
    forward = r"(?:把|将)" + deck + r"(?:中|里|内)?(?:的)?@figs(?:同步|更新|替换)(?:到|至)" + word + r"(?:中|里|内)?"
    reverse = r"(?:核对|对照)" + scope + r"(?:与|和)" + deck + r"(?:中的?|里的?)?(?:对应)?(?:整图|组图|图像|组图版本)"
    approved = looked = False
    approval = None
    action = False
    prepare_only = False
    visual_checks = []
    local_folder = False
    for clause in clauses:
        c = re.sub(r"^(?:请帮我|请|帮我)", "", clause)
        if re.fullmatch("|".join((sync, forward, reverse)), c):
            if action: raise ValueError("重复或歧义的图件范围")
            action = True
        elif re.fullmatch(r"(?:先|只|仅)(?:看|查看|核对|对照|生成|准备)(?:换图)?(?:全图和局部|原图和局部|全图与局部|局部和全图|审阅包|核对预览|换图预览)", c):
            prepare_only = True
        elif re.fullmatch(r"(?:先)?把审阅包放到(?:指定的|这个目录下的)新文件夹", c):
            local_folder = local_folder or "这个目录" in c
            prepare_only = True
        elif re.fullmatch(r"(?:附上|给出|返回)审阅指纹", c):
            prepare_only = True
        elif re.fullmatch(r"(?:检查|核对|简单告诉我|告诉我)(?:晶面标注和放大圈|晶面标注|放大圈)(?:原来)?(?:有没有|是否已有|是否存在)", c):
            visual_checks.extend(k for k in ("晶面标注", "放大圈") if k in c and k not in visual_checks)
            prepare_only = True
        elif re.fullmatch(r"已(?:核对|查看|审阅|确认)(?:了)?(?:原图和局部|全图和局部|全图与局部)", c):
            looked = True
        elif re.fullmatch(r"(?:确认|批准|同意)(?:按(?:上次|已核对的|已审阅的)?(?:审阅)?记录)?(?:生成|另存|写出|制作)(?:新|word)?候选稿", c):
            approved = True
        elif re.fullmatch(r"(?:审阅|核对)指纹(?:sha256)?[=:]?" + DIGEST, c):
            if approval: raise ValueError("重复的审阅指纹")
            approval = c[-64:]
        elif re.fullmatch(r"(?:先不换图|不生成候选稿|只出预览)", c):
            prepare_only = True
        elif re.fullmatch(r"(?:(?:正文|图注|题注|si|交叉引用|引用|裁剪|尺寸|原文件|原件|原稿)(?:[、和及与](?:正文|图注|题注|si|交叉引用|引用|裁剪|尺寸|原文件|原件|原稿))*(?:均|都)?(?:别动|不变|不改))|(?:不覆盖|不修改|不改)(?:原件|原稿|原文件)|不刷新(?:引用|域)|仅允许私有powerpoint验证", c):
            continue
        else:
            raise ValueError("未绑定的图件操作（不部分执行）：" + c[:90])
    if not action:
        raise ValueError(DOC)
    mode = "review"
    if receipts or approval or looked or approved:
        if not (receipts and approval and looked and approved) or prepare_only:
            raise ValueError("候选稿需要明确的已看图和局部、确认生成候选稿、已审阅指纹及对应 review.json；不得与仅预览混用")
        mode = "candidate"
    return dict(source=str(docs[0]), deck=str(decks[0]), mode=mode, labels=labels,
                **({"visual_checks": visual_checks} if visual_checks else {}),
                **({"local_folder": True} if local_folder else {}),
                **(dict(receipt=str(receipts[0]), approval=approval) if receipts else {}))


def _bind_style(request, paths):
    """All role identifiers must appear in the actual request, not positionally."""
    if not paths or len({norm(p.name) for p in paths}) != len(paths):
        raise ValueError(STYLE)
    text = norm(request).strip().strip("。")
    key_paths = {}
    # Preserve spaces in filenames. Replace literal full basenames before parsing.
    for i, p in enumerate(paths):
        k = "@src" + str(i)
        text = re.sub(r"(?<![a-z0-9_.])" + re.escape(norm(p.name)) + r"(?![a-z0-9_.])", k, text)
        key_paths[k] = p
    # Embedded object names are exact/case-sensitive. This mode uses raw request
    # names in quotes, then binds them back by index. No guessing slide numbers.
    selectors = []
    def key(m):
        selectors.append(m[1])
        return "@obj" + str(len(selectors)-1)
    raw = unicodedata.normalize("NFKC", str(request))
    raw_keys = re.findall(r'[「“"]([1-9][0-9]*/[^「」“”"\\/\n]{1,96})[」”"]', raw)
    text = re.sub(r'[「“"]([1-9][0-9]*/[^「」“”"\\/\n]{1,96})[」”"]', key, text)
    if len(raw_keys) != len(selectors):
        raise ValueError(STYLE)
    # Unknown, negated, mixed-scope instructions do not enter the Origin host.
    text = re.sub(r"\s+", "", text)
    pat = (r"(?:请)?(?:参照|参考|按)(?:(@src\d+)(?:中|里)的?)?"
           r"((?:@src\d+|@obj\d+)(?:[、,和与及](?:@src\d+|@obj\d+))+)(?:(?:这)?(?:两|几)个)?"
           r"(?:同组|同类)(?:单层)?(?:原生)?(?:线图|折线图|曲线图)的?(?:实际|有效)?(?:绘图区|图框规格)"
           r"(?:[、,]字号(?:和|及|与)线宽)?(?:调整|统一)")
    if len(paths) == 1 and paths[0].suffix.casefold() == ".pptx":
        hit = re.fullmatch(pat + r"(@obj\d+)[,;。]只将该origin图写回新ppt副本", text)
        if not hit or hit[1] != "@src0" or "@src" in hit[2]:
            raise ValueError("明确同一份 PPT 的同页参考和唯一目标，且只将该 Origin 图写回新 PPT 副本")
        if (len(set(raw_keys)) != len(raw_keys) or len({k.split('/')[0] for k in raw_keys}) != 1
                or any(re.search(r"占位|插图|放大图|placeholder|inset|dummy", norm(k)) for k in raw_keys)):
            raise ValueError("Select distinct same-slide line charts, excluding placeholders and insets")
        return dict(source=str(paths[0]), mode="peer_ppt", peers=raw_keys[:-1], target_panel=raw_keys[-1])
    pat += (r"(@src\d+)(?:的规格|的样式)?"
           r"[,;。](?:另存|输出|生成)(?:为)?(?:一份)?新(?:的)?(?:origin工程|opju)"
           r"(?:[,;。](?:不改原件|不修改原文件|不要用目标占位尺寸|保留原数据和曲线分组))*[。.]?")
    hit = re.fullmatch(pat, text)
    if not hit: raise ValueError(STYLE + " 暂不组合写回 PPT、换图、改数据或其他要求。")
    deck, peers, target = hit[1], re.findall(r"@(?:src|obj)\d+", hit[2]), hit[3]
    if key_paths[target].suffix.casefold() != ".opju" or len(set(peers)) != len(peers):
        raise ValueError(STYLE)
    if deck:
        if key_paths[deck].suffix.casefold() != ".pptx" or {deck,target} != set(key_paths) or any(not k.startswith("@obj") for k in peers):
            raise ValueError(STYLE)
        refs = [raw_keys[int(k[4:])] for k in peers]
        if len(set(refs)) != len(refs) or len({r.split("/", 1)[0] for r in refs}) != 1:
            raise ValueError("选择同一页同组图内不同且可比的原生对象；跨组不推断")
    else:
        if any(k not in key_paths or key_paths[k].suffix.casefold() != ".opju" for k in peers) or target in peers or set(peers+[target]) != set(key_paths):
            raise ValueError("目标/占位或未明确选择的文件不得作为同组参考")
        refs = [str(key_paths[k]) for k in peers]
    names = [r.split("/", 1)[1] for r in refs] if deck else [Path(r).stem for r in refs]
    if any(re.search(r"占位|插图|放大图|placeholder|(?:^|[^a-z])(?:inset|dummy)(?:[^a-z]|$)", norm(n)) for n in names):
        raise ValueError("占位或局部插图不可作为规格参考")
    return dict(source=str(key_paths[target]), mode="peer_style", peers=refs, **({"deck":str(key_paths[deck])} if deck else {}))


def bind(route, request, sources):
    if re.search(r"@(?:src|obj|figs)", norm(request)):
        raise ValueError("Invalid synthetic source token")
    paths = [Path(p) for p in sources]
    return (_bind_sync if route == SYNC else _bind_style)(request, paths)


def missing(route, args):
    dst = args.get("destination")
    if not dst: return ["explicit new output directory" if args.get("mode") == "review" else "explicit new candidate path"]
    path = Path(dst)
    if not path.parent.is_dir() or path.exists() or path.is_symlink():
        return ["new output under an existing parent (no overwrite)"]
    if args.get("local_folder") and any(path.resolve().parent != Path(args[k]).resolve().parent for k in ("source","deck")):
        return ["审阅包必须位于两份来源文件所在的同一目录下"]
    if args.get("mode") == "review" and path.suffix.lower() in {".docx",".pptx",".opju",".json"}:
        return ["choose a new review directory, not a document filename"]
    if args.get("mode") == "candidate":
        if args.get("allow_host") or path != Path(args["receipt"]).parent/"candidate.docx":
            return ["host-free candidate only at the approved review folder/candidate.docx"]
    elif args.get("mode") == "peer_ppt":
        if not args.get("allow_host") or path.suffix.lower() != ".pptx":
            return ["new .pptx and --allow-host for private Origin, clipboard and PowerPoint"]
    elif not args.get("allow_host"):
        return ["--allow-host for private PowerPoint review" if route == SYNC else "--allow-host for private Origin"]
    elif route == PEER and path.suffix.lower() != ".opju":
        return ["new .opju output"]
    return []


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _images(rows):
    pairs = []
    for row in rows:
        i = row["slide"]
        pairs.append({"label":row["label"], "old":f"old-{i}.png","new":f"slides/page-{i}.png",
                      "old_roi":[f"old-{i}-roi-{j+1}.png" for j in range(len(QUADRANTS))],
                      "new_roi":[f"slides/page-{i}-roi-{j+1}.png" for j in range(len(QUADRANTS))]})
    return pairs


def execute(route, request, frozen, dst, allow_host):
    args = bind(route, request, list(frozen))
    missing_args = missing(route, dict(args, destination=dst, allow_host=allow_host))
    if missing_args: raise ValueError("; ".join(missing_args))
    if any(_digest(p) != sha for p,sha in frozen.items()):
        raise ValueError("A saved input changed after binding")
    doc = Path(args["source"])
    if route == PEER and args["mode"] == "peer_ppt":
        from origin_peer_style import return_to_deck
        return dst, return_to_deck(doc, dst, args["target_panel"], args["peers"], frozen[doc])
    if route == PEER:
        from origin_peer_style import run
        deck = Path(args["deck"]) if args.get("deck") else None
        refs = args["peers"]
        with TemporaryDirectory(dir=dst.parent) as td:
            stage = Path(td)/"matched.opju"
            report = run(doc,stage,refs,deck)
            if report["sources"] != [frozen[p] for p in ([doc,deck] if deck else [doc,*map(Path,refs)])]:
                raise ValueError("Peer or target changed after binding")
            if _digest(stage) != report["output_sha256"]:
                raise ValueError("Peer match output changed")
            os.link(stage,dst)
        return dst, dict(report, stage="style_candidate", output=str(dst), ppt_written=False)
    from figure_sync import prepare, candidate
    deck = Path(args["deck"])
    if args["mode"] == "candidate":
        receipt = Path(args["receipt"])
        if frozen[receipt] != args["approval"]:
            raise ValueError("Approval must match the supplied review receipt")
        record = json.loads(receipt.read_bytes())
        if record.get("inputs") != {"word":str(doc), "pptx":str(deck)} or record["pins"] != [frozen[doc],frozen[deck]]:
            raise ValueError("The approved files or saved versions differ")
        if record.get("schema") != "peer-figure-review-v1" or record.get("visual_status") != "unconfirmed":
            raise ValueError("Unsupported review receipt")
        from figure_sync import bindings
        evidence = _images(bindings(doc, deck, args["labels"]))
        names = [rel for pair in evidence for rel in (pair["old"],pair["new"],*pair["old_roi"],*pair["new_roi"])]
        if set(record["preview_sha256"]) != set(names):
            raise ValueError("Incomplete reviewed evidence")
        for rel in names:
            path = receipt.parent / rel
            if path.is_symlink() or path.resolve().parent not in (receipt.parent, receipt.parent / "slides"):
                raise ValueError("Preview is no longer local to the review")
            if _digest(path) != record["preview_sha256"][rel]:
                raise ValueError("Reviewed images or ROIs changed")
        result = candidate(doc,deck,args["labels"],receipt.parent,args["approval"])
        return dst, dict(result, stage="candidate", host_started=False, original_modified=False)
    from cli_runtime import publish_new_directory
    with TemporaryDirectory(dir=dst.parent) as td:
        stage = Path(td)/"review"
        prepare(doc,deck,args["labels"],stage,QUADRANTS)
        path = stage/"review.json"
        record = json.loads(path.read_bytes())
        if record["pins"] != [frozen[doc],frozen[deck]]:
            raise ValueError("Source changed before rendering")
        images, hashes = _images(record["rows"]), {}
        for pair in images:
            for rel in [pair["old"],pair["new"],*pair["old_roi"],*pair["new_roi"]]:
                hashes[rel] = _digest(stage/rel)
            pair.update(old_sha256=hashes[pair["old"]], new_sha256=hashes[pair["new"]])
        if args.get("visual_checks"):
            record["visual_checks"] = dict.fromkeys(args["visual_checks"], "unconfirmed")
        record.update(schema="peer-figure-review-v1", inputs={"word":str(doc),"pptx":str(deck)},preview_sha256=hashes)
        if record["host"].get("output_dir"):
            record["host"]["output_dir"] = str(dst/"slides")
        path.write_text(json.dumps(record,ensure_ascii=False,indent=2), encoding="utf-8")
        approval = _digest(path)
        publish_new_directory(stage,dst)
    return dst/"review.json", dict(stage="review", review=str(dst/"review.json"), review_sha256=approval,
            visual_checks=record.get("visual_checks", {}), visual_status="unconfirmed", candidate_written=False, input_sha256={"word":frozen[doc],"pptx":frozen[deck]}, images=images,
            continuation="核对列出的全图和局部；未看清不能判为缺失，已看到的标注不要补画。若获准，用同一请求图号、原两份文件和 review.json，注明已核对、批准生成候选稿及审阅指纹。")
