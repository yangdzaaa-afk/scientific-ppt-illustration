"""Preview symmetric Excel Y-error bindings without starting Origin or writing a file."""
import argparse
import json
import re
from pathlib import Path
from typing import NamedTuple

# Recognise roles, not substrings of scientific names (e.g. SeO2, Cu1 vs Cu10).
_ROLES = {
    "SD": r"标准偏差|标准差|std(?:[ ._-]*dev(?:iation)?)?|standard[ _-]+deviation|s\.?d\.?",
    "SEM": r"均值标准误差?|平均值标准误差?|standard[ _-]+error[ _-]+of[ _-]+(?:the[ _-]+)?mean|sem",
    "SE": r"标准误差?|standard[ _-]+error|se",
    "CI": (r"(?:\d+(?:\.\d+)?\s*%[ _-]*)?(?:置信区间|confidence[ _-]+interval|ci)"
           r"(?:[ _-]*\d+(?:\.\d+)?\s*%?)?(?:[ _-]*(?:半宽|half[ _-]*width))?"),
    "ERR": r"误差棒?|y[ _-]?err(?:or)?|err(?:or)?|rsd|±",
    "mean": r"平均值|均值|mean|average|avg",
}
_TAG = re.compile(
    r"(?<![A-Za-z0-9])(?:" + "|".join(f"(?P<{key}>{val})" for key, val in _ROLES.items())
    + r")(?![A-Za-z0-9])", re.I | re.ASCII,
)
_ZH = re.compile(r"均值标准误差?|平均值标准误差?|标准偏差|标准差|标准误差?|置信区间|误差棒?|平均值|均值")
_GROUP = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]|（([^（）]*)）")
_BOUND = re.compile(r"上限|下限|上界|下界|相对|(?<![a-z])(?:upper|lower|high|low|lo|hi|plus|minus|relative|rsd|cv%)(?![a-z])", re.I)


class Field(NamedTuple):
    identity: str
    unit: str
    role: str
    unsafe: bool


def _field(header):
    label = header.strip()
    # Extract a complete bracketed unit, never casefold it or the sample ID.
    groups = [g for g in _GROUP.finditer(label) if not _TAG.fullmatch(g[0][1:-1].strip())]
    unit = ""
    if groups:
        g = groups[-1]
        unit = g[0][1:-1].strip()
        label = label[:g.start()] + " " + label[g.end():]
    tags = list(_TAG.finditer(label))
    if not tags:
        tags = list(_ZH.finditer(label))
    if not tags:
        return Field(label.strip(), unit, "", False)
    tag = next((m for m in tags if _TAG.fullmatch(m[0]).lastgroup != "mean"), tags[0])
    role = _TAG.fullmatch(tag[0]).lastgroup
    left, right = label[:tag.start()], label[tag.end():]
    if left.endswith(("(", "[", "（")) and right.startswith((")", "]", "）")):
        left, right = left[:-1], right[1:]
    # Drop a single role delimiter, not terminal charge/sign characters in IDs.
    left = re.sub(r"[_:：-]$", "", left.rstrip())
    right = re.sub(r"^[_:：-]", "", right.lstrip())
    identity = (left + right).strip()
    unsafe = bool(len(tags) > 1 or _BOUND.search(label) or (left.strip(" _-:：") and right.strip(" _-:：")))
    return Field(identity, unit, role, unsafe)


def _error(field):
    return field.role not in ("", "mean")


def has_errors(headers):
    return any(_error(_field(str(h))) for h in headers)


def check_explicit(signal, error):
    f, e = _field(signal), _field(error)
    if f.unit and e.unit and f.unit != e.unit:
        raise ValueError(f"{signal!r} 和 {error!r} 单位不符；请先核对换算并提供同单位副本")
    if _BOUND.search(error):
        raise ValueError(f"{error!r} 不是已确认的同单位非负对称误差幅值")


def _resolve(names, ref):
    from origin_algorithms import resolve_strict_col_index
    try:
        return resolve_strict_col_index(names, ref)
    except (IndexError, KeyError, TypeError) as exc:
        raise ValueError(f"找不到唯一列 {ref!r}；请核对表头或用从 0 起的整数列号。") from exc


def _pair_sheet(sheet, row, names, specs, implicit):
    from openpyxl.utils import get_column_letter

    def describe(i):
        return f"{get_column_letter(i+1)}{row} {names[i]!r} (索引 {i})"

    def stop(reason, indices):
        detail = "、".join(describe(i) for i in dict.fromkeys(indices))
        raise ValueError(f"{sheet}: {reason}：{detail}。请核对原表，在 curves 中明确 x、y、yerr；重复表头用从 0 起的列号。")

    fields = [_field(name) for name in names]
    errors = [i for i, f in enumerate(fields) if _error(f)]
    if implicit:
        if 0 in errors:
            stop("第一列是误差而非 X", [0])
        specs = [{"x": 0, "y": i} for i in range(1, len(names)) if i not in errors]
    selected = [(_resolve(names, s["x"]), _resolve(names, s["y"])) for s in specs]
    reserved = {j: _resolve(names, s["yerr"]) for j, s in enumerate(specs) if "yerr" in s}
    axes = {i for xy in selected for i in xy}
    by_sample = {}
    signals = {}
    for i, field in enumerate(fields):
        if _error(field):
            if i not in reserved.values() and field.identity:
                by_sample.setdefault(field.identity, []).append(i)
        else:
            signals.setdefault(field.identity, []).append(i)
    used = set()
    pairs = []
    for j, (x, y) in enumerate(selected):
        f = fields[y]
        if _error(f) or _error(fields[x]):
            stop("误差不能作为信号或 X", [i for i in (x, y) if _error(fields[i])])
        if j in reserved:
            err = reserved[j]
        else:
            candidates = by_sample.get(f.identity)
            if not candidates:
                continue
            same = [i for i in signals[f.identity] if i != x]
            if len(candidates) != 1 or len(same) != 1 or f.unsafe:
                stop("样品或误差类型不唯一", same + candidates)
            err = candidates[0]
        e = fields[err]
        if err in axes or err in used or e.role == "mean":
            stop("同列不可兼作信号或复用误差", [y, err])
        if e.unsafe or _BOUND.search(names[err]):
            stop("不把区间端点、相对误差或不明统计量当作对称幅值；请提供同单位非负半宽", [y, err])
        if f.unit != e.unit:
            stop("误差和信号单位不同或一侧缺失；请提供同单位副本，不自动换算", [y, err])
        specs[j]["yerr"] = err
        used.add(err)
        pairs.append(dict(sheet=sheet, header_row=row, y=y, yerr=err, y_header=names[y],
                          error_header=names[err], role=e.role or "ERR", unit=f.unit,
                          method="explicit" if j in reserved else "auto"))
    unused = [i for i in errors if i not in used]
    if implicit and unused:
        unsafe = [i for i in unused if fields[i].unsafe]
        if unsafe:
            stop("区间端点、相对误差或不明统计量无唯一同名样品；请提供同单位非负半宽", unsafe)
        stop("误差没有唯一同名样品；不按毗邻列或前缀配对", unused)
    return specs, pairs, [dict(sheet=sheet, header_row=row, column=i, header=names[i]) for i in unused]


def pair_curves(fetch, item):
    """Resolve independently per worksheet and header row. Never use display aliases."""
    implicit = "curves" not in item
    raw = item.get("curves", [{}])
    if not isinstance(raw, list) or not raw or not all(isinstance(s, dict) for s in raw):
        raise ValueError("curves requires one or more XY selections")
    specs = [dict(s) for s in raw]
    groups = {}
    for s in specs:
        sheet, rows = fetch(s.get("sheet", item.get("sheet")))
        row = s.get("header_row", item.get("header_row", 1))
        if type(row) is not int or not 1 <= row < len(rows):
            raise ValueError("header_row is 1-based")
        if not implicit and not {"x", "y"} <= s.keys():
            raise ValueError("Expected x and y in each curve")
        groups.setdefault((sheet, row), []).append(s)
    report = {"pairs": [], "unused": []}
    for (sheet, row), group in groups.items():
        names = ["" if v is None else str(v) for v in fetch(sheet)[1][row-1]]
        resolved, pairs, unused = _pair_sheet(sheet, row, names, group, implicit)
        if implicit:
            specs = resolved
        report["pairs"].extend(pairs)
        report["unused"].extend(unused)
    if not report["pairs"]:
        raise ValueError(f"没有可确认的同名误差列，请指定 curves 中的 yerr。未配对：{report['unused']}")
    return specs, report


def check_formats(path, bindings):
    """A stored Excel fraction is not the displayed amplitude in percentage points."""
    from openpyxl import load_workbook
    from workbook_percent import _possible_format_override, percent_basis

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in {m["sheet"] for m in bindings}:
            spans = [(m["header_row"] + 1, m["header_row"] + m["rows"], m["source_columns"])
                     for m in bindings if m["sheet"] == sheet]
            start, end = min(a for a, _, _ in spans), max(b for _, b, _ in spans)
            rows = book[sheet].iter_rows(min_row=start, max_row=end)
            for n, row in enumerate(rows, start):
                for i in {i for a, b, ix in spans if a <= n <= b for i in ix}:
                    cell = row[i]
                    if cell.value is None or cell.data_type != "n":
                        continue
                    code = cell.number_format or "General"
                    try:
                        if _possible_format_override(cell) or (
                            "%" in code and percent_basis(code, cell.value)[0] == "stored_fraction_as_percent"
                        ):
                            raise ValueError
                    except ValueError as exc:
                        raise ValueError(f"{sheet}!{cell.coordinate}: 百分比或格式缩放未核实；"
                                         "请提供统一实际单位的数值副本，不按显示值猜测误差幅值。") from exc
    finally:
        book.close()


def preview(config):
    from origin_figures import _request
    from origin_native import table
    from origin_package import digest

    config = Path(config).resolve(strict=True)
    cfg, _, _ = _request(config)
    panels = [p for layout in cfg["figures"] for p in layout["panels"]]
    if len(panels) != 1:
        raise ValueError("请提供一个 Excel 面板")
    panel = panels[0]
    panel.pop("column_map", None)
    panel.pop("error_pairing", None)
    source = config.parent / panel["source"]
    if source.suffix.lower() != ".xlsx":
        raise ValueError("需要 .xlsx 数据源")
    fingerprint = digest(source.read_bytes())
    headers, _ = table(source, panel)
    if fingerprint != digest(source.read_bytes()):
        raise ValueError("检查期间源文件已变更，请重新检查")
    if not panel.get("error_pairing"):
        raise ValueError("未识别可配对误差；请核对表头或在 panel 使用 auto_yerr:true 和明确的 curves。")
    return dict(source_sha256=fingerprint, headers=headers, axes=panel.get("axes"),
                sheet=panel["column_map"][0]["sheet"], column_map=panel["column_map"],
                error_pairing=panel["error_pairing"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("config", type=Path)
    try:
        print(json.dumps(preview(cli.parse_args().config), ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        cli.error(str(exc))
