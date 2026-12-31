"""Replace named graph pages in fixed, individually owned PPT Origin frames."""

from pathlib import Path
import json
import math
import os
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


def parse(text):
    s = text.strip().rstrip("。.")
    if len(s) > 800:
        raise ValueError("请核对一个 Figure 的命名图页与板位。")
    match = re.fullmatch(
        r"(?:请)?(?:帮我)?(?:从|用|把|将)?\s*(?:同一份|同一个|一份|这份)?\s*(?:Origin\s*)?(?:OPJU|工程)"
        r"(?:文件|工程)?\s*(?:里|中|内)?\s*(?:(?:按|凭)图名)?(?:精准|精确)?(?:的|取出|取|选取|选择|提取)?\s*(?:图名为|图页)?\s*"
        r"(?P<graphs>.+?)\s*[,，]?\s*(?:分别)?(?:原位)?(?:替换|换掉|更新)\s*(?:现有|已有|原稿)?\s*(?:PPTX?\s*(?:副本)?(?:中|里)?的?)?\s*"
        r"(?:Figure|Fig\.?|图)\s*(?P<fig>S?[1-9]\d*)\s*(?:中)?的?\s*(?:子图|面板)?\s*"
        r"(?P<letters>[(（]?[a-z][)）]?(?:\s*(?:和|与|及|、|/|,|，|&)\s*[(（]?[a-z][)）]?)*)"
        r"(?:\s*(?:两个)?(?:子图|面板))?(?P<tail>.*)",
        s,
        re.I,
    )
    if not match:
        raise ValueError(
            "请明确图名和对应子图，例如「从同一份 OPJU 里取 LSV 和 Nyquist，替换 Figure 3 的 b、c」。"
        )
    names = re.split(r"\s*(?:和|与|及|、|/|,|，|&)\s*", match["graphs"])
    names = [n.strip(' “”"《》') for n in names]
    letters = re.findall("[a-z]", match["letters"].lower())
    if not all(re.fullmatch(r"[\w. +()%-]{1,100}", n) for n in names):
        raise ValueError("请核对需要选取的准确图名。")
    if len(names) < len(letters):
        raise ValueError("还需指定对应图名：" + "、".join(letters[len(names) :]))
    if len(names) > len(letters):
        raise ValueError("还需指定对应子图：" + "、".join(names[len(letters) :]))
    if len(set(names)) != len(names) or len(set(letters)) != len(letters):
        raise ValueError("请确认重复的图名或子图编号。")
    for part in re.split("[，,；;。]", match["tail"]):
        part = re.sub(r"\s+", "", part)
        if part and not re.fullmatch(
            r"(?:其他|其余)(?:都|全部|面板|对象|子图)?不(?:动|变|改)|"
            r"(?:保留|保持)?(?:原有|原)?(?:位置|尺寸|大小|编号|字号|标签|和|及|与|、)+(?:不变|不动)?|"
            r"(?:另存|输出|保存|生成)(?:为|成)?(?:一份|一个|新的?)?(?:可编辑的?)?PPTX?(?:副本)?|"
            r"(?:保持|保留)?(?:Origin)?(?:OLE)?(?:原生)?可编辑",
            part,
            re.I,
        ):
            raise ValueError("还有未绑定的要求，未执行部分替换：" + part)
    return match["fig"].upper(), dict(zip(letters, names))


def slots(deck, figure, pairs):
    from origin_package import scan, private_targets, xml, P, contents
    from origin_peer_style import _validate_frame
    from saved_origin_pair import _ordinary
    from lxml.etree import XMLSyntaxError

    figure_key = rf"(?:Figure|Fig\.?|图)\s*{figure}"
    try:
        _ordinary(deck)
        rows = scan(deck)
        with ZipFile(deck) as z:
            targets = {}
            for label, name in pairs.items():
                choices = []
                for key, row in rows.items():
                    _, obj = key.split("/", 1)
                    slide = xml(z, row["slide_part"])
                    tag = rf"(?:panel[ _-]*)?[(（]?{label}[)）]?"
                    if not re.fullmatch(figure_key + r"[ _./-]*" + tag, obj, re.I):
                        if not re.fullmatch(tag, obj, re.I):
                            continue
                        titles = [
                            "".join(s.itertext()).strip()
                            for s in slide.iter(P + "txBody")
                        ]
                        titles.append(slide.find(P + "cSld").get("name", ""))
                        figures = {
                            m.group(1).upper()
                            for t in titles
                            if (
                                m := re.fullmatch(
                                    r"(?:Figure|Fig\.?|图)\s*(S?\d+)", t, re.I
                                )
                            )
                        }
                        if figures != {figure}:
                            continue
                    choices.append(key)
                if len(choices) != 1:
                    raise ValueError(
                        f"请为 Figure {figure}{label} 指定唯一 Origin 对象（选择窗格可命名为 Figure {figure}{label}）；候选：{choices}"
                    )
                key = choices[0]
                row = rows[key]
                _validate_frame(z, row, key)
                slide = xml(z, row["slide_part"])
                frame = next(
                    s
                    for s in slide.iter(P + "graphicFrame")
                    if s.find(P + "nvGraphicFramePr/" + P + "cNvPr").get("name")
                    == key.split("/", 1)[1]
                )
                if (
                    slide.get("show", "1") not in ("1", "true")
                    or frame.find(P + "nvGraphicFramePr/" + P + "cNvPr").get(
                        "hidden", "0"
                    )
                    not in ("0", "false")
                    or not re.fullmatch(
                        r"Origin(?:Pro)?(?:[0-9]+)?\.Graph(?:\.\d+)?",
                        row["progId"],
                        re.I,
                    )
                    or min(row["box_mm"][2:]) <= 0
                    or not contents(z.read(row["ole"])).startswith(b"CPYUA")
                ):
                    raise ValueError(f"{key}: 需可见的原生 Origin 图对象。")
                targets[label] = dict(graph=name, key=key, box_mm=row["box_mm"])
            if len({v["key"].split("/", 1)[0] for v in targets.values()}) != 1:
                raise ValueError("目标分属不同页面，请核对 Figure 页。")
            private_targets(
                z, [v["key"] for v in targets.values()], rows, paired_previews=True
            )
            return targets
    except (
        BadZipFile,
        XMLSyntaxError,
        KeyError,
        IndexError,
        StopIteration,
        AttributeError,
        TypeError,
    ) as exc:
        raise ValueError("无法核对原稿的 Origin 对象和预览。") from exc


def _fonts(op, graph, box):
    from origin_typography import inspect_graph

    if len(graph) != 1:
        raise ValueError("需单图层的完整 Origin 图页；不把插图或多层图当单图。")
    graph.activate()
    graph[0].activate()
    old = int(op.lt_float("layer.unit"))
    try:
        op.lt_exec("layer.unit=1;")
        ratios = [op.lt_float("layer." + k) / 100 for k in ("width", "height")]
        op.lt_exec("layer.unit=4;")
        if min(ratios) <= 0:
            raise ValueError("图层尺寸不可用。")
        size = [
            op.lt_float("layer." + k) / r for k, r in zip(("width", "height"), ratios)
        ]
    finally:
        op.lt_exec(f"layer.unit={old};")
    if (
        not all(math.isfinite(x) and x > 0 for x in size)
        or abs(box[2] * size[1] / (box[3] * size[0]) - 1) > 0.003
    ):
        raise ValueError("原框与图页宽高比不符，不拉伸或裁切。")
    audit = inspect_graph(op, graph, {"legend_pt": None}, {})
    layer = audit["layers"][0]
    if layer["custom"] or any("inline font scaling" in w for w in audit["warnings"]):
        raise ValueError("图内含自定义编号、标注或行内缩放；请核对，不覆盖。")
    if not layer["factor"] or layer["factor"] <= 0:
        raise ValueError("无法核对实际图层缩放。")
    scale = layer["factor"] * box[3] / size[1]
    pts = {key: field["pt"] * scale for key, field in layer["fields"].items()}
    if not pts or not all(math.isfinite(v) and v > 0 for v in pts.values()):
        raise ValueError("无法核验坐标或图例字号。")
    return size, pts, scale


def _check_fonts(goal, actual, key):
    if goal.keys() != actual.keys() or any(
        abs(v - actual[k]) > 0.005 for k, v in goal.items()
    ):
        raise ValueError(f"{key}: 实际字号或文字角色不符，未覆盖原图。")


def _prepare(op, graph, frame, goal, path, key):
    """Adjust only the temporary donor's native type sizes; compare at final scale."""
    from origin_native import reopen
    from origin_publication import stored_points
    from origin_typography import TITLES

    name = graph.name
    size, actual, scale = _fonts(op, graph, frame)
    if goal.keys() != actual.keys():
        raise ValueError(f"{key}: 图例或坐标文字角色不匹配。")
    if any(abs(pt - actual[k]) > 0.005 for k, pt in goal.items()):
        values = stored_points({k: v / scale for k, v in goal.items()})
        for field, point in values.items():
            if field in ("x", "y", "x2", "y2"):
                op.lt_exec(f"layer.{field}.label.pt={point};")
            elif field == "spectrum1":
                op.lt_exec(f"spectrum1.labels.fsize={point};")
            elif field in TITLES or field.lower() == "legend":
                graph[0].label(field).set_float("fsize", point)
            else:
                raise ValueError("无法核对字号角色：" + field)
        if not op.save(str(path)):
            raise ValueError("无法保存字号调整副本。")
        graph = reopen(op, path, name)
        size, actual, _ = _fonts(op, graph, frame)
    _check_fonts(goal, actual, key)
    return size


def _snapshot(op, graph):
    from origin_refresh_guard import probe, bindings
    from origin_panel_data import _plots

    graph.activate()
    with probe(op):
        state = bindings(op, graph)
    return state, _plots(op, graph, state)


def _verify_sheet(op, plots, state):
    """Reject hidden extra graphs or unplotted workbook columns, even in a valid OLE."""
    import numpy as np
    from origin_projects import column_formulas

    books = list(op.pages("w"))
    if len(list(op.graph_list("p"))) != 1 or list(op.pages("m")) or not books:
        raise ValueError("嵌入内容不是独立的单图工程和原始工作表。")
    expected = {}
    for curve in state["curves"]:
        for y in (curve["dataset"], curve["error"]):
            if y:
                expected[y] = plots[y][1]
                expected[curve["x"]] = plots[y][0]
    seen = set()
    for book in books:
        if len(book) != 1:
            raise ValueError("嵌入工程含未核对的其他工作表。")
        sheet = book[0]
        if any(column_formulas(sheet)):
            raise ValueError("需独立数值列，未验证嵌入公式的外部依赖。")
        for i in range(sheet.cols):
            key = book.name + "_" + sheet.obj[i].Name
            data = sheet.to_list(i)
            if key not in expected:
                if any(
                    v is not None
                    and v != ""
                    and not (isinstance(v, float) and math.isnan(v))
                    for v in data
                ):
                    raise ValueError(f"{key}: 检出未选数据。")
                continue
            if key in seen or not np.array_equal(
                np.asarray(data, dtype=float), expected[key], equal_nan=True
            ):
                raise ValueError(f"{key}: 嵌入原始列与选定图不匹配。")
            seen.add(key)
    if seen != expected.keys():
        raise ValueError("未核对到全部曲线和误差棒的原生数据列。")


def source_bindings(op, requests):
    """Resolve every name and native XY binding on the open disposable project.

    No PowerPoint, clipboard access or original deck is needed. Returned data is
    internal comparison evidence, not a report to print.
    """
    from origin_layout_bindings import resolve_graph

    if not requests or any(not isinstance(v, str) or not v.strip() for v in requests.values()):
        raise ValueError("请为每个选中的板位指定图名。")
    graphs = list(op.graph_list("p"))
    selected = {k: resolve_graph(graphs, name) for k, name in requests.items()}
    names = {k: graph.name for k, graph in selected.items()}
    if len(set(names.values())) != len(names):
        raise ValueError("多个选择指向同一图页，需确认对应关系。")
    return names, {k: _snapshot(op, graph) for k, graph in selected.items()}


def replace(project, deck, targets, output, pins):
    from origin_figures import publish
    from origin_native import reopen
    from origin_package import replace as splice, scan, contents
    from origin_panel_data import _same_plots
    from origin_projects import stage
    from origin_session import origin_session
    from workflow_engine import _digest

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp).resolve()
        base = root / "base.pptx"
        base.write_bytes(deck.read_bytes())
        copy = stage(project, root)
        if _digest(base) != pins[deck] or _digest(copy) != pins[project]:
            raise ValueError("源工程或原稿已变化。")
        inventory = scan(base)
        pairs = {}
        expected = {}
        sheets = []
        with origin_session() as op:
            op.new()
            if not op.open(str(copy)):
                raise ValueError("无法打开源 OPJU 的副本。")
            selected, originals = source_bindings(
                op, {k: v["graph"] for k, v in targets.items()}
            )
            for i, (label, t) in enumerate(targets.items(), 1):
                key = t["key"]
                frame = t["box_mm"]
                saved = root / f"old-{i}.opju"
                with ZipFile(base) as z:
                    saved.write_bytes(contents(z.read(inventory[key]["ole"])))
                _, goal, _ = _fonts(op, reopen(op, saved, None), frame)
                graph = reopen(op, copy, selected[label])
                state, plots = originals[label]
                prepared = root / f"prepared-{i}.opju"
                size = _prepare(op, graph, frame, goal, prepared, key)
                expected[key] = (plots, goal, state)
                w, h = frame[2:]
                item = dict(
                    id=label,
                    size=size,
                    frame=[0, 0, w, h],
                    ink=[0, 0, w, h],
                    _project=prepared if prepared.is_file() else copy,
                    graph=selected[label],
                )
                sheets.append(
                    dict(
                        options=dict(
                            page=[500, 500], labels=False, strict_clipboard=True
                        ),
                        panels=[item],
                        layout=dict(frames={label: [10, 10, w, h]}),
                    )
                )
                pairs[key] = f"{i}/{label}"
            publish(op, root, sheets)
            candidate = root / "candidate.pptx"
            check = splice(base, root / "figures.pptx", pairs, candidate)
            for i, (label, t) in enumerate(targets.items(), 1):
                key = t["key"]
                saved = root / f"readback-{i}.opju"
                with ZipFile(candidate) as z:
                    saved.write_bytes(contents(z.read(check[key]["ole"])))
                graph = reopen(op, saved, None)
                plots, goal, state = expected[key]
                _check_fonts(goal, _fonts(op, graph, t["box_mm"])[1], key)
                actual, values = _snapshot(op, graph)
                if (
                    graph.name != selected[label]
                    or actual != state
                    or not _same_plots(plots, values)
                ):
                    raise ValueError(f"{key}: 嵌入图名或原始 XY 数据不匹配。")
                _verify_sheet(op, plots, state)
        if any(_digest(p) != pin for p, pin in pins.items()):
            raise ValueError("源文件已变化。")
        report = dict(
            panels={
                k: dict(
                    v,
                    short_name=selected[k],
                    effective_pt=expected[v["key"]][1],
                    contents_sha256=check[v["key"]]["contents_sha256"],
                )
                for k, v in targets.items()
            },
            other_panels_verified=len(check) - len(pairs),
            output_sha256=_digest(candidate),
        )
        json.dumps(report, allow_nan=False)
        os.link(candidate, output)
        return report
