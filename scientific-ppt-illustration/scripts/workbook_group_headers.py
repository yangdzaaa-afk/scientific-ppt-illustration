# SPDX-License-Identifier: MIT
"""Preserve explicit condition labels for shared-X Origin groups, not general Excel rendering."""
from decimal import Decimal
import re


def labels(cells, sheet):
    from workbook_percent import _possible_format_override
    result=[]
    for j,c in enumerate(cells):
        value=c.value
        if value is None:
            result.append(value);continue  # ordinary nonempty-header guard in table()
        def issue(reason):
            raise ValueError(f"{sheet.title}!{c.coordinate}: {reason}。请用核实的可见条件和单位在副本写出明确文字表头；不要更改测量行。")
        if c.data_type=='e' or isinstance(value,bool):issue("Excel 错误或逻辑值不是可靠的条件表头")
        if isinstance(value,str):
            result.append(value);continue
        if type(value) not in (float,int):issue("日期、时间等非文字表头的显示格式未核实")
        if j==0:issue("原生曲线组需要明确命名的 X 列；不能把首个实测点当作表头")
        override=_possible_format_override(c,header=True)
        if override:issue(override)
        fmt=c.number_format or 'General'
        if fmt.casefold()=='general':
            result.append(str(value));continue
        # One literal fixed-point section. Never evaluate conditions, locale,
        # dates, cached formulas, style overrides, or infer a physical unit.
        m=re.fullmatch(r'(0{1,12})(?:\.(0{1,12}))?(%)?(?:"([ \wµμ°%./·⁻¹²³-]{1,48})")?',fmt)
        if not m:issue("无法核实数值条件表头的 Excel 格式 "+repr(fmt))
        raw=Decimal(str(value));scaled=raw*(100 if m[3] else 1)
        precision=len(m[2] or '')
        if not scaled.is_finite() or abs(scaled.adjusted())>24:
            issue("超出可核实的固定小数条件表头范围")
        shown=f"{abs(scaled):.{precision}f}"
        if Decimal(shown)!=abs(scaled):issue("格式会舍入实测条件值 "+str(value))
        whole,point,frac=shown.partition('.')
        result.append(('-' if scaled<0 else '')+whole.zfill(len(m[1]))+point+frac+(m[3] or '')+(m[4] or ''))
    return tuple(result)
