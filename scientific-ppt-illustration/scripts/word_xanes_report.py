# SPDX-License-Identifier: MIT
"""A source-bound, portable Word/SI reference audit + shared-X half-height briefing.

Inputs stay read-only. The audit-only APIs remain audit-only: this separate
action stages a *new* report and uses a single validated spectrum table for
both interpolation and the editable Office workbook.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata

HELP = ("提供正文与 SI 两份不同的 DOCX、一份共享能量轴的 XANES CSV/TSV 及新输出目录。"
        "明确文档角色、谱数和第一列能量单位；仅核查引用、计算半高交点并生成一页原生 PPT，不修改来源。")


def candidate(text):
    """Reserve the compound intent even when a clause cannot be satisfied."""
    text = unicodedata.normalize("NFKC", text).lower()
    return bool("xanes" in text and re.search(r"powerpoint|ppt|幻灯片", text)
                and re.search(r"引用|书签|错绑|ref\s*域", text)
                and re.search(r"\.docx|正文|主文|补充材料|word", text))


def _norm(s):
    return unicodedata.normalize("NFKC", str(s)).casefold()


def bind(request, sources):
    """Bind explicit names/roles, then accept only complete supported clauses."""
    paths = [Path(p) for p in sources]
    docs = [p for p in paths if p.suffix.casefold() == ".docx"]
    tables = [p for p in paths if p.suffix.casefold() in {".csv", ".tsv"}]
    if len(paths) != 3 or len(docs) != 2 or len(tables) != 1 or len({_norm(p.name) for p in paths}) != 3:
        raise ValueError(HELP)
    text = _norm(request).strip()
    # A leading, literal working-directory reference is context, not an
    # instruction to inspect any other files/folders on the computer.
    if all(p.parent == paths[0].parent for p in paths):
        parent = _norm(paths[0].parent)
        if text.startswith(parent) and text[len(parent):].lstrip().startswith(("里是", "中是")):
            text = text[len(parent):].lstrip()
    role = {}
    for doc in docs:
        label = re.escape(_norm(doc.name))
        named = [k for k, marker in (("main", "(?:主文|正文)"), ("si", "(?:si|补充材料)"))
                 if re.search(marker + r"\s*[=:]\s*" + label + r"(?![a-z0-9_.])", text)]
        stem = _norm(doc.stem)
        known = ("main" if stem in {"main","manuscript","paper","正文","主文"} else
                 "si" if stem in {"si","supplement","supporting information","supporting-information","补充材料"} else None)
        if len(named) > 1 or (known and named and named[0] != known):
            raise ValueError("Conflicting DOCX role declarations")
        key = named[0] if named else known
        if not key or key in role:
            raise ValueError("无法绑定正文和 SI；例如指定 正文=article.docx、SI=appendix.docx。")
        role[key] = doc
    # Standalone declarations repeat validated bindings. Inline names still
    # participate in the audit grammar below.
    for key, marker in (("main", "(?:主文|正文)"), ("si", "(?:si|补充材料)")):
        name = re.escape(_norm(role[key].name))
        text = re.sub(r"(^|[,。;！!？?\n])\s*" + marker + r"\s*[=:]\s*" + name +
                      r"\s*(?=$|[,。;！!？?\n])", r"\1", text)
    for key, path in [*role.items(), ("table", tables[0])]:
        name = re.escape(_norm(path.name))
        alias = {"main": "主文", "si": "补充材料", "table": "xanes表"}[key]
        # Replace complete file names only, never an unknown path or suffix.
        text = re.sub(r"(?<![a-z0-9_.])" + name + r"(?![a-z0-9_.])", alias, text)
    text = re.sub(r"(?:正文|主文)\s*[=:]\s*主文", "主文", text)
    text = re.sub(r"(?:si|补充材料)\s*[=:]\s*补充材料", "补充材料", text)
    text = re.sub(r"\s+", "", text)
    count_pat = r"([一二两三四五六七八12345678])(?:条|组|种)"
    nums = {str("一二三四五六七八".index(n.replace("两","二"))+1) if not n.isdigit() else n
            for n in re.findall(count_pat, text)}
    units = set(re.findall(r"(?:第一列|首列|横轴)(?:为|是|的)?(?:光子)?能量(?:单位)?(?:为|是|:|=)?\(?(kev|ev)\)?", text))
    if len(nums) != 1 or len(units) != 1:
        raise ValueError("请明确同一表中的谱数（1–8）和第一列光子能量单位 eV 或 keV，不得冲突。")
    has_audit = has_deck = has_edge = False
    review = None
    # Grammar is deliberately bounded. An unbound clause (including a
    # negation or a request to modify sources) blocks the entire bundle.
    text = re.sub(r"图表[、,和及]?公式[、,和及与]*scheme", "图表公式scheme", text)
    text = text.replace("word和origin", "word或origin")
    clauses = [c for c in re.split(r"[,，。;；！!？?\n]+", text) if c]
    for c in clauses:
        c = re.sub(r"^(?:请帮我|帮我|请)", "", c)
        if re.fullmatch(r"(?:里是|中是|附件是|附上)(?:我的|两份)?(?:论文样稿|论文稿|正文和si)和" +
                        count_pat + r"(?:归一化|已归一化)?xanes(?:光)?谱", c):
            continue
        if re.fullmatch(r"(?:原生图(?:中|的)?)?(?:(?:各|所有)(?:条)?|" + count_pat + r")谱线(?:共用|共享)(?:同一|一)列(?:光子)?能量", c):
            continue
        if re.fullmatch(r"(?:第一列|首列|横轴)(?:为|是|的)?(?:光子)?能量(?:单位)?(?:为|是|:|=)?\(?(?:kev|ev)\)?", c):
            continue
        if re.fullmatch(r"(?:(?:请)?另存|保存|附上|保留|导出)(?:一份)?(?:所有|全部|完整)(?:半高)?交点(?:记录|明细|报告|数据)?", c):
            continue
        if re.fullmatch(r"(?:全部|所有)?半高交点(?:取|采用)归一化(?:强度|信号)0\.50*|(?:按|采用)相邻点线性插值", c):
            continue
        if re.fullmatch(r"(?:多个交点要说清楚|列出(?:全部|所有)交点|注明(?:所有|多个)交点|已有窗口别动|不要动已有窗口|"
                        r"(?:不要|不|勿)(?:修改|改动|覆盖|改)(?:任何|现有)?(?:原文件|源文件|原件|原稿)|"
                        r"(?:不要|不|勿)(?:启动|打开)(?:word或origin|word|origin)|"
                        r"(?:所有|全部)?结果(?:放到|放在|保存到|放入)(?:这个目录|新目录|输出目录))", c):
            continue
        host = re.fullmatch(r"(只允许|只用|使用)(?:用)?(?:自己的|独立的)?私有powerpoint(?:做)?(?:验证|核验|复核)", c)
        if host:
            if review is not None: raise ValueError("重复或冲突的 PowerPoint 验证范围")
            review = "permitted" if host[1] == "只允许" else "required"
            continue
        # Normalize only positive declarative terms. Unmatched words remain
        # visible to fullmatch (e.g. 不要生成, 仅 SI, 平滑, 导出 PDF).
        normalized = re.sub(count_pat, "N", c)
        doc_roles = r"(?:主文|正文)(?:和|与|及|、)(?:补充材料|si)"
        scope = r"(?:图表公式scheme|图表(?:和公式)?(?:及scheme)?|原生wordref域和书签|原生ref域|交叉)"
        audit = re.fullmatch(r"(?:只读)?(?:核查|核对|检查|审查)" + doc_roles +
                             r"(?:的)?" + scope + r"(?:交叉)?(?:引用|错绑)?(?:有没有|有无|是否有|是否存在)?(?:错绑(?:或|和|及)缺失)?", normalized)
        if audit:
            if has_audit: raise ValueError("重复的 Word 核查阶段，需确认范围")
            has_audit = True
            continue
        # Source can precede or follow the audit; either ordering consumes
        # the same immutable inputs and does not authorize a format/edit.
        edge = r"(?:(?:已归一化|归一化)?xanes(?:表)?(?:中|里)?N(?:条)?(?:归一化)?(?:光)?谱|N(?:归一化)?xanes谱)(?:的|各自的)?半高边位"
        deck = r"(?:整理成|汇总成|做成|生成|制作|输出)(?:一页|单页)(?:组会(?:用的|汇报)?)?(?:可编辑的?|原生的?)?(?:powerpoint|pptx?|幻灯片)(?:报告|汇报页)?"
        if re.fullmatch(r"(?:再|随后|然后)?(?:把|将)?(?:核查结果|检查结果|引用核查结果)(?:和|与|及)" + edge + deck, normalized):
            if has_edge or has_deck: raise ValueError("光谱或汇报阶段重复")
            has_edge = has_deck = True
            continue
        if re.fullmatch(r"(?:再|并)?(?:分析|计算|核对)" + edge, normalized):
            if has_edge: raise ValueError("光谱阶段重复")
            has_edge = True
            continue
        if re.fullmatch(r"(?:再|随后|然后)?(?:把|将)?(?:两项|上述|以上)(?:结果|核查结果)" + deck, normalized):
            if has_deck: raise ValueError("汇报阶段重复")
            has_deck = True
            continue
        raise ValueError("未绑定的联合汇报要求，不执行部分操作：" + c[:100])
    if not (has_audit and has_deck and has_edge):
        raise ValueError(HELP)
    return dict(source=str(role["main"]), companion=str(role["si"]), spectrum=str(tables[0]),
                sample_count=int(nums.pop()), energy_unit=units.pop(), ppt_review=review)


def _table(canvas, title, rows, x, y, widths, row_height):
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    from pptx_primitives import U

    shape = canvas.slide.shapes.add_table(len(rows), len(widths), *[round(v*U) for v in (x,y,sum(widths),len(rows)*row_height)])
    shape.name = title
    for column, width in zip(shape.table.columns, widths, strict=True): column.width = round(width*U)
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            cell = shape.table.cell(i,j)
            cell.text = str(value)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor.from_string("223F56" if not i else "EFF4F5" if i%2 else "FFFFFF")
            p = cell.text_frame.paragraphs[0]
            p.font.name, p.font.size, p.font.bold = "Arial", Pt(12), not i
            p.font.color.rgb = RGBColor.from_string("FFFFFF" if not i else "183347")
    return shape


def _write_deck(path, audit, report, table):
    import numpy as np
    from pptx_primitives import Canvas, U
    from panel_delivery import _chart
    from shared_axis_xy import SharedAxisXY
    from reference_chart_figure import verify_chart_tables

    c = Canvas(1280,720,portable=True)
    c.text("Title", "交叉引用核查与 XANES 半高边位", 30,17,1210,52,27,bold=True)
    rows = np.array(table["columns"], dtype=float).T.copy()
    rows[:,0] *= report["energy_scale_to_eV"]
    names = table["header"]
    # Size the plot for a one-page deck; the existing chart writer retains
    # every supplied XY pair in editable series and an embedded workbook.
    panel = dict(id="XANES",kind="line",axes=["光子能量 (eV)", "吸收信号（源值）"])
    brackets = [v for sample in report["crossings"] for e in sample["events"] for v in e["bracket_eV"]]
    lo, hi = min(brackets), max(brackets)
    source_min, source_max = rows[:,0].min(), rows[:,0].max()
    # Viewport only. Include every crossing bracket plus context. Preserve
    # all measured rows and their original order in the workbook and cache.
    margin = hi-lo
    xmin, xmax = max(source_min,lo-margin), min(source_max,hi+margin)
    zoom = xmax-xmin < .75*(source_max-source_min)
    if zoom:
        from math import ceil, floor, log10
        approx = (xmax-xmin)/5
        decade = 10**floor(log10(approx))
        tick = next(t*decade for t in (1,2,5,10) if t*decade>=approx)
        panel["drawing"] = {"xlim":(max(source_min,tick*floor(xmin/tick)),min(source_max,tick*ceil(xmax/tick)),tick)}
    c.text("Plot label", "XANES  |  交点邻域（工作簿保留全谱）" if zoom else "XANES  |  源表曲线",
           30,86,620,45,18,bold=True)
    # Source is contractually a shared-X table. Independent copies would look
    # identical until a scientist edited a single energy cell in PowerPoint.
    x_title = "Photon energy (eV)"
    chart = _chart(c, panel, names, rows, 650,425, xy_data=SharedAxisXY(x_title))
    chart.left,chart.top,chart.width,chart.height = [round(v*U) for v in (26,142,622,410)]
    c.text("Audit label","Word  |  原生域与题注引用",690,86,555,42,18,bold=True)
    ref_rows = [["文件","域不符","未寻见¹","待核域","待核题注²"]]
    for title,part in (("正文",audit),("SI",audit["companion"])):
        refs = part["native_word_references"]
        counts = refs["counts"]
        mismatch = sum(counts.get(k,0) for k in ("caption_kind_mismatch","caption_series_mismatch","caption_panel_mismatch"))
        missing = counts.get("not_found_in_main_story",0)
        other = sum(counts.values())-mismatch-missing-counts.get("saved_text_matches",0)
        text_pending = sum(row["status"] in ("missing","ambiguous","parent_only_unverified") for row in part["citation_bindings"])
        ref_rows.append([title,mismatch,missing,other,text_pending])
    _table(c,"Reference counts",ref_rows,690,132,[72,101,100,100,150],32)
    c.text("Edge label","半高交点  |  首次上穿仅作约定",690,248,560,40,17,bold=True)
    edge_rows = [["样品","首次上穿 / eV","上穿","下穿"]]
    for sample in report["crossings"]:
        n_up = sum(e["direction"]=="up" for e in sample["events"])
        edge_rows.append([sample["sample"],f'{sample["first_up_eV"]:.4f}',n_up,len(sample["events"])-n_up])
    _table(c,"Crossings",edge_rows,690,292,[212,154,75,73],min(31,245//len(edge_rows)))
    ambiguous = [s for s in report["crossings"] if s["ambiguous"]]
    if ambiguous:
        example = ambiguous[0]
        head = example["events"][:3]
        tagged = "、".join(("↑" if e["direction"]=="up" else "↓") + f'{e["energy_eV"]:.3f}' for e in head)
        prefix = "前 3 次：" if len(head)<len(example["events"]) else "："
        c.text("Ambiguity", f'多交点示例 | {example["sample"]}{prefix}{tagged} eV。插值差异不等于仪器分辨率。', 30,553,1215,38,14)
    c.text("Interpretation","仅当边阶已归一至 0–1 时，0.5 交点可解释为半高。多次穿越不代表唯一边位；详见 crossings.json。",30,600,1215,40,14)
    c.text("Scope","¹ 仅核查本文件活动主文档故事，未寻见不等于断链。² 题注文字的目标缺失、歧义或分面待核，非原生域统计。逐条证据见 references.json。",30,648,1215,52,13)
    c.save(path)
    verify_chart_tables(path, [(panel,names,rows)], shared_x_title=x_title)
    return len(rows), (list(map(float,panel["drawing"]["xlim"][:2])) if zoom else "full_spectrum")


def build(request, sources, frozen, destination, *, allow_host=False):
    from cli_runtime import publish_new_directory
    from manuscript_lint import lint
    from origin_spectra import raw_xanes_report_with_table

    args = bind(request,sources)
    main, si, csv = (Path(args[k]) for k in ("source","companion","spectrum"))
    if args["ppt_review"] == "required" and not allow_host:
        raise ValueError("私有 PowerPoint 验证需明确 --allow-host 并具备 Windows 桌面。")
    if allow_host and not args["ppt_review"]:
        raise ValueError("未绑定私有 PowerPoint 验证请求。")
    for p in (main,si,csv):
        if sha256(p.read_bytes()).hexdigest() != frozen[p]:
            raise ValueError("Input changed since planning")
    audit = lint(main, companion=si, native_refs=True)
    report, table = raw_xanes_report_with_table(csv, expected_sha256=frozen[csv], question="half_height",
                    energy_unit=args["energy_unit"], sample_count=args["sample_count"])
    if audit["source_sha256"] != frozen[main] or audit["companion"]["source_sha256"] != frozen[si]:
        raise ValueError("Word inputs changed during review")
    # Publish by no-replace move only after numeric, package and optional
    # Windows checks all pass (a failure cannot leave half a report).
    dst = Path(destination).absolute()
    with TemporaryDirectory(dir=dst.parent) as tmp:
        stage = Path(tmp)/"bundle"
        stage.mkdir()
        deck = stage/"briefing.pptx"
        nrows, viewport = _write_deck(deck,audit,report,table)
        host_check = "not_run"
        if allow_host:
            from powerpoint_visual_review import review
            checked = review(deck, stage/"powerpoint-review")
            if any(checked.get(k) != "pass" for k in ("powerpoint_reopen","visual_export","pdf_export","cleanup")):
                raise ValueError("Private PowerPoint validation failed: " + str(checked.get("error","review incomplete")))
            host_check = "reopen_and_export_passed"
        sources = {k:{"file":p.name,"sha256":frozen[p]} for k,p in (("main",main),("si",si),("xanes",csv))}
        summary = dict(scope="new_editable_report_only", sources=sources, review_required=True,
            files=["briefing.pptx","references.json","crossings.json","receipt.json"],
            deck_sha256=sha256(deck.read_bytes()).hexdigest(), chart_rows=nrows, chart_series=len(report["crossings"]),
            display_energy_range_eV=viewport,
            chart_data_binding="one_shared_energy_column_eV",
            crossing_table_updates="static_snapshot_rerun_from_sources",
            powerpoint_validation=host_check, word_or_origin_started=False, references_refreshed=False)
        for name,obj in (("references.json",audit),("crossings.json",report),("receipt.json",summary)):
            (stage/name).write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2)+"\n",encoding="utf-8")
        if any(sha256(p.read_bytes()).hexdigest()!=frozen[p] for p in (main,si,csv)):
            raise ValueError("A source changed before publication")
        publish_new_directory(stage,dst)
    return summary
