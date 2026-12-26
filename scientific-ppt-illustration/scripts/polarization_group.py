# SPDX-License-Identifier: MIT
"""Bind an explicitly requested native line group to one measured CV/LSV panel."""
import re
import unicodedata
from copy import deepcopy

MARK = re.compile(r"原生(?:分组|(?:曲线|折线)组)|曲线原生组|(?:曲线|折线)(?:(?:要|需(?:要)?)?成组|(?:作为|归为|合并(?:成|为)?)一组)|作为一组.{0,6}批量|组内批量(?:换|改|调)色|native (?:line|curve) group", re.I)
VETO = re.compile(r"(?:不(?:要|用|需要|必)?|勿|无须|无需|禁止|别)\s*(?:再|将(?:所有|全部)?曲线)?\s*(?:(?:创建|使用|采用|建成|作为|画成)\s*(?:一个|一)?\s*)?(?:原生)?(?:分组|成组|(?:曲线|折线)组)|do not group|ungrouped", re.I)
COUNT = re.compile(r"(?<![0-9.])([0-9]+|[〇零一两二三四五六七八九十百千]+)\s*条\s*(?:(?:CV|LSV)\s*)?(?:曲线|折线|线)",re.I)
CN_NUMBERS=dict(zip("一两二三四五六七八九十",(1,2,2,3,4,5,6,7,8,9,10),strict=True))
SCOPE = "为一个明确的 CV/LSV 图页创建一个包含全部所选曲线的原生线组；分样品子集、多个图页或排序请先在单个 figures panel 中显式定义。"
TABLE = re.compile(r"(?:第[一1]列|首列)\s*(?:作为?|为|是)\s*X(?:轴)?\s*[,，、;； ]*\s*(?:其余|其他|剩余)(?:各|所有|数据)?列\s*(?:均|全|都)?(?:作为?|为|是)\s*Y(?:轴)?",re.I)

def draw_intent(text):
    """Do not route editing a saved project/its existing palette as building new CV data."""
    if re.search(r"已(?:经)?(?:有|保存|绘制)|现有(?:工程|图页|图)|existing (?:project|graph)|saved project|(?:别|不(?:要)?)(?:重)?绘",text,re.I):return False
    return bool(re.search(r"(?<![A-Za-z])(?:CV|LSV)(?![A-Za-z])|循环伏安|线性扫描伏安",text,re.I)
                and re.search(r"绘(?:制|图)|画在|画出|叠绘|作图|\bplot\b",text,re.I) and MARK.search(text))

def request_mode(request):
    text=unicodedata.normalize("NFKC",request)
    clean=VETO.sub("",text)
    if not MARK.search(clean):return "off" if VETO.search(text) else None
    if VETO.search(text) or re.search(r"(?:不要|不用|无需|别|不必)[^，,；;。]{0,14}(?:"+MARK.pattern+")",text,re.I):raise ValueError("分组与不分组的要求冲突；请明确一个图页的成员。")
    if re.search(r"(?:仅|只)(?:将|对|把|让|选择|选取)|第[一二三四五六七八九十\d]+条|按(?:样品|条件|类别)分组|两组|多个组|多组|分别(?:成|分)组|除.+(?:之外|以外)|subset|only (?:group|the)|\bexcept\b",text,re.I):raise ValueError(SCOPE)
    # Require the group operation itself to refer to all plotted traces. In
    # particular, “把 A 和 B 建成一个原生曲线组” must not swallow a third Y.
    words=r"(?:请|帮我|希望|要求|用|使用|给|把|将|在|和|并|然后|一起|统一|这样|方便|可以|后面|后续|今后|之后|以后|后|能够|能|可|作为|合并|建成|画成|变成|建|创建|新建|生成|输出|改成|设为|组成|一个|一张|同一(?:张|个)?|一组|所有|全部|这些|这几条|这组|整组|(?:[0-9]+|[一两二三四五六七八九十])条|origin(?:pro)?|opju|cv|lsv|循环伏安|线性扫描伏安|极化|绘制|画在|叠绘|绘图|作图|画|图框|图层|图中|图上|图|里|中|上|的|曲线|折线|需要|要|须|分组|成组|按组|组内|批量|调整|修改|换色|改色|颜色|配色|线宽|与|及|plot|all|the|measured|current|traces?|curves?|in|as|one|single|[-\s])"
    for clause in re.split(r"[,，;；。.!！]",clean):
        if MARK.search(clause) and re.sub(words,"",MARK.sub("",clause),flags=re.I).strip():
            raise ValueError(SCOPE)
    if re.search(r"PPT|PowerPoint|OLE|嵌入",text,re.I):
        raise ValueError("该实测电化学组绑定直接输出新的 OPJU；尚未验证选择性粘贴后的完整曲线与数据，不能承诺 PPT 内嵌回写。")
    # The title and palette may be supplied in the figures JSON; a literal palette
    # edit is a different operation from asking for future batch editability.
    if re.search(r"#[0-9a-fA-F]{3,8}|(?:颜色|配色|线宽)(?:改为|设为|改成)",text):
        raise ValueError("请在单个 figures panel 提供明确的有序 colors/线宽配置，不忽略自然语言中的额外样式。")
    return "require"

def prepare(item, spec_count, request, mode, *, bare=False):
    if mode is None:return
    declared=item.get("group_curves")
    if mode=="off":
        if declared in ("auto","require"):raise ValueError("请求不要分组，但 figures panel 配置了原生组。")
        return
    if spec_count!=1 or str(item.get("technique","")).strip().upper() not in ("CV","LSV"):raise ValueError(SCOPE)
    if declared not in (None,"auto","require"):raise ValueError("请求原生分组，但 figures panel 禁用了分组。")
    if bare and not TABLE.search(request):raise ValueError("共享 X 的原始 CV/LSV 表需明确“第一列为 X，其余列为 Y”；多工作表或独立 X 使用 figures JSON。")
    item["group_curves"]="require"

def bound(item, headers, values, request):
    from origin_series import line_group_enabled
    from openpyxl.utils import get_column_letter
    bindings=item.get("column_map") or [dict(x=0,y=i,yerr=-1,rows=len(values)) for i in range(1,len(headers))]
    line_group_enabled(item,((b.get("kind") or "line",b["yerr"]>=0) for b in bindings))
    names=[headers[b["y"]] for b in bindings]
    if item.get("series",names)!=names:raise ValueError("显式 series 顺序必须与所选 Y 的图例身份一致；可用 curves[].name 绑定样品名，不按位置猜测。")
    if "native_line_group" in item:raise ValueError("不能把原生组的验证回执作为输入；请提供实测曲线。")
    if len(set(n.strip().casefold() for n in names))!=len(names):raise ValueError("请给每条原生组曲线不同的图例名，不能把两列绘成同名成员。")
    labels=[v["source_y"] for v in item["polarization_basis"]]
    if any(re.search(r"\b(?:SD|SE|SEM|stderr|error|uncertainty|RSD)\b|标准差|标准误|误差|不确定度",n,re.I) for n in labels):raise ValueError("不把误差列作为一条电流曲线；请在 figures JSON 中单独选择实测 Y。")
    if len(bindings)>256:raise ValueError("A native measured group is limited to 256 explicitly bound traces")
    if any(not (c["source_current_unit"] and c["source_current_unit"]==c["display_current_unit"]) for c in item["polarization_basis"]):raise ValueError("每条实测电流都需可核实的原始单位；不能把样品名当作单位证据。")
    counts=set()
    for token in COUNT.findall(request):
        if token.isascii():counts.add(int(token))
        elif token in CN_NUMBERS:counts.add(CN_NUMBERS[token])
        else:raise ValueError("十条以上的条数请用阿拉伯数字明确给出，不按末位或数据量猜测。")
    if counts and counts!={len(bindings)}:raise ValueError("请求的线条数与输入中的实测曲线数不一致。")
    palette={}
    if "colors" in item:
        from origin_series import check_line_group_palette
        colors=item["colors"];check_line_group_palette(colors)
        palette["requested_colors"]=[colors[i%len(colors)].upper() for i in range(len(bindings))]
    return {"mode":"require","status":"bound_not_created",**palette,"members":[
        {"legend":name,"source_y":label,"x_col":b["x"],"y_col":b["y"],
         "dataset":"PanelData_"+get_column_letter(b["y"]+1),"rows":b["rows"]}
        for name,label,b in zip(names,labels,bindings,strict=True)]}

def host_apply(panel, receipt):
    if not receipt:return
    if panel.get("group_curves") not in (None,"auto","require"):raise ValueError("Native CV group conflicts with the effective panel")
    panel["group_curves"]="require"

def verify(path,panel,wanted):
    from origin_native import table
    if panel.get("group_curves")!="require":raise ValueError("The native CV group was dropped before writing")
    item=deepcopy(panel);headers,nums=table(path,item,_polar_prepared=True)
    effective=bound(item,headers,nums,"")
    if "requested_colors" not in wanted:effective.pop("requested_colors",None)  # inherited palette; content still verified by native readback
    if effective!=wanted:raise ValueError("Effective native CV group members, order or worksheet roles changed")

def verify_saved(op,graph,panel,expected):
    """Called on the graph returned by native prepare(), after save/reopen, before delivery."""
    from origin_legend import legend_rows
    from origin_native import origin_text
    members=expected["members"];native=panel.get("native_line_group") or {}
    if native.get("datasets")!=[m["dataset"] for m in members] or ("requested_colors" in expected and native.get("colors")!=expected["requested_colors"]):
        raise ValueError("Reopened group does not match the bound Y datasets or palette")
    sheet=op.find_sheet("w","[PanelData]1")
    labels=list(sheet.get_labels("L")) if sheet is not None else []
    if any(m["y_col"]>=len(labels) or labels[m["y_col"]]!=origin_text(m["legend"]) for m in members):
        raise ValueError("Reopened grouped worksheet no longer links each Y column to its source series name")
    if panel.get("legend")=="hide":return
    graph.activate();layer=graph[0];layer.activate();legend=layer.label("Legend")
    rows=legend_rows(panel,legend.text) if legend and op.lt_float("legend.show")==1 else None
    if not rows or len(rows)!=len(members) or " ".join(rows).split()!=legend.text.split():
        raise ValueError("Reopened CV legend is missing a visible linked entry or has changed its declared order")
