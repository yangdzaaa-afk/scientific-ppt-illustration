"""Bind saved project workflows to the same frozen sources used at execution."""

import json
from pathlib import Path
import re

ROUTES = {
    "origin_named_panels": (
        "origin_named_panels.replace",
        ".pptx",
        "按图名与 Figure 子图号绑定 OPJU 和 PPTX；仅换独占的 Origin OLE/EMF，需私有 Origin、剪贴板和 PowerPoint。",
    ),
    "origin_layout_page": (
        "origin_projects.layout",
        ".opju",
        "布局 JSON、所列工程和复用布局收据；仅私有 Origin，新 OPJU 和布局收据。",
    ),
    "origin_author_style": (
        "origin_author_style.build_style",
        ".json",
        "参考样式 JSON 或可信单图工程；读取工程需私有 Origin。",
    ),
    "origin_error_preview": (
        "origin_errors.preview",
        "",
        "一份 Excel 的只读列配对与单位预检；不建图、不启动宿主。",
    ),
}


def intent(text):
    text = re.sub(r"\s+", "", text).strip("。？?.")
    if re.search(
        r"如何|怎样|怎么|禁止|不要|暂不|不允许|先别|别再|无需|只解释|howto", text, re.I
    ):
        return
    if (
        re.search(r"opju|Origin工程", text, re.I)
        and re.search(r"替换|换掉|换成|换为|更新", text)
        and re.search(r"(?:Fig(?:ure)?\.?|图)S?\d", text, re.I)
        and not re.search(r"Word|docx?|正文|图注|参考文献|只读|仅检查", text, re.I)
    ):

        return "origin_named_panels"
    if re.fullmatch(
        r"(?:请)?(?:帮我)?(?:按|根据|用)(?:这份|所附)?(?:原有|已有|手调的?)?布局(?:配置|方案|JSON)?(?:重新)?(?:做|生成|新建|更新|复用)(?:一个|一份)?Origin(?:LayoutPage|布局页|组图页)",
        text,
        re.I,
    ):
        return "origin_layout_page"
    prefix = r"(?:请)?(?:帮我)?(?:只读|仅)?"
    if re.fullmatch(
        prefix
        + r"(?:(?:按|根据|用|从)(?:这|所附)?(?:些|[一二两三四五六七八九十0-9]+[份张个])?参考(?:图|样式)(?:中|里)?)?(?:提取|学习|生成|汇总)(?:一下)?Origin(?:的)?(?:作者|个人)?(?:样式|风格)(?:预设)?",
        text,
        re.I,
    ):
        return "origin_author_style"
    if re.fullmatch(
        prefix
        + r"(?:检查|看看|核对|确认|预检)(?:一下)?(?:这[个张份])?(?:Origin)?(?:Excel表格?|Excel|表格?|工作簿)(?:里|中)?的?(?:误差列|误差棒|标准差|标准误|SD|SEM)(?:列)?(?:配对|对应关系|匹配)?(?:和单位)?(?:是否正确|对不对|有没有配错)?",
        text,
        re.I,
    ):
        return "origin_error_preview"


def _layout(files):
    plans = [
        p
        for p in files
        if p.suffix.lower() == ".json" and not p.name.lower().endswith(".layout.json")
    ]
    if len(plans) != 1:
        raise ValueError("请提供一份布局方案 JSON。")
    spec = plans[0]
    cfg = json.loads(spec.read_text(encoding="utf-8-sig"))
    if not isinstance(cfg, dict) or not isinstance(cfg.get("panels"), list):
        raise ValueError("布局方案缺 panels。")
    needed = {spec}
    for p in cfg["panels"]:
        if not isinstance(p, dict) or not isinstance(p.get("source"), str):
            raise ValueError("每个面板需明确 source。")
        needed.add((spec.parent / p["source"]).resolve())
    if "layout_from" in cfg:
        if not isinstance(cfg["layout_from"], str):
            raise ValueError("layout_from 需指向已有布局工程。")
        previous = (spec.parent / cfg["layout_from"]).resolve()
        needed.update([previous, Path(str(previous) + ".layout.json")])
    if needed != set(files):
        raise ValueError(
            "仅附方案及所列源文件；缺少："
            + "、".join(sorted(p.name for p in needed - set(files)))
        )
    if any(
        p.suffix.lower() not in (".opj", ".opju")
        for p in needed
        if not p.name.lower().endswith(".layout.json") and p != spec
    ):
        raise ValueError("仅接受可信的 Origin 工程。")
    from origin_layout_bindings import plan

    plan(cfg, spec.parent)
    return spec, cfg


def bind(route, text, paths):
    files = [Path(p).resolve() for p in paths]
    if intent(text) != route or len(set(files)) != len(files):
        raise ValueError("任务不匹配或重复附加源文件。")
    host = True
    params = {}
    if route == "origin_named_panels":
        from origin_named_panels import parse, slots

        figure, pairs = parse(text)
        selected = []
        for ext, what in ((".opju", "源 OPJU"), (".pptx", "原稿 PPTX")):
            choices = [p for p in files if p.suffix.lower() == ext]
            if len(choices) != 1:
                raise ValueError("请指定唯一一份" + what + "。")
            selected.append(choices[0])
        if len(files) != 2:
            raise ValueError("仅绑定一份原稿与一份源工程。")
        source, deck = selected
        params = dict(
            figure=figure,
            panels=slots(deck, figure, pairs),
            deck=str(deck),
            graph_check="pending private Origin",
        )
    elif route == "origin_layout_page":
        source, cfg = _layout(files)
        params = dict(panels=cfg["panels"])
    elif route == "origin_error_preview":
        if len(files) != 1 or files[0].suffix.lower() != ".xlsx":
            raise ValueError("请附一份 .xlsx。")
        source, host = files[0], False
    else:
        if not files or any(
            p.suffix.lower() not in (".opju", ".opj", ".json") for p in files
        ):
            raise ValueError("请提供参考图工程或已提取的样式 JSON。")
        source = files[0]
        host = any(p.suffix.lower() != ".json" for p in files)
        params = dict(references=list(map(str, files)))
    return dict(source=str(source), origin_bound=params, needs_host=host)


def missing(route, args):
    if not args:
        return [ROUTES[route][2]]
    if issue := args.get("source_role_issue"):
        return [issue]
    issues = []
    suffix = ROUTES[route][1]
    if suffix and Path(args.get("destination") or "").suffix.lower() != suffix:
        issues.append("新输出路径 " + suffix)
    if not suffix and args.get("destination"):
        issues.append("只读预检不传 --output")
    if args.get("needs_host") and not args.get("allow_host"):
        issues.append("--allow-host（仅在已授权时）")
    return issues


def execute(route, text, frozen, args):
    from workflow_engine import _digest

    for path, pin in frozen.items():
        if not pin or _digest(path) != pin:
            raise ValueError("源文件发生变化，请重新绑定。")
    checked = bind(route, text, frozen)
    if (
        checked["origin_bound"] != args.get("origin_bound")
        or checked["needs_host"]
        and args.get("allow_host") is not True
    ):
        raise ValueError("绑定或宿主权限不匹配。")
    source = Path(checked["source"])
    if route == "origin_error_preview":
        from origin_errors import preview

        return None, preview(source)
    target = Path(args["destination"])
    if route == "origin_named_panels":
        from origin_named_panels import replace

        info = checked["origin_bound"]
        report = replace(source, Path(info["deck"]), info["panels"], target, frozen)
    elif route == "origin_layout_page":
        from origin_layout_bindings import WARNING
        from origin_projects import layout

        spec, cfg = _layout(frozen)
        from contextlib import redirect_stdout
        from io import StringIO

        with redirect_stdout(StringIO()):
            layout(cfg, spec.parent, target)
        report = dict(
            layout=str(target), scope=WARNING, receipt=str(target) + ".layout.json"
        )
    else:
        from origin_author_style import build_style

        report = build_style(list(frozen), target)
    return target, report
