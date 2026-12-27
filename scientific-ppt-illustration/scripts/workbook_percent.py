# SPDX-License-Identifier: MIT
"""Bounded Excel percentage-scale evidence; not an Excel formatter or formula evaluator."""
from decimal import Decimal
import re

_COLORS = re.compile(r'(?:black|blue|cyan|green|magenta|red|white|yellow|color\s*(?:[1-9]|[1-4]\d|5[0-6]))',re.I)
_MASK = re.compile(r'(?:[#0?]+(?:,[#0?]{3})*(?:\.[#0?]+)?|\.[#0?]+)(?:[Ee][0#]+)?\Z')


def _sections(code):
    """Separate real section delimiters, active characters and display-only literals."""
    if not isinstance(code,str) or not code or len(code)>512:
        raise ValueError('unverified number format')
    sections=[[]];i=0
    while i<len(code):
        ch=code[i];i+=1
        if ch==';':
            sections.append([]);continue
        if ch in ('"', '['):
            stop='"' if ch=='"' else ']';end=code.find(stop,i)
            if end<0:raise ValueError('unclosed format literal or directive')
            sections[-1].append(('literal' if ch=='"' else 'directive', code[i:end]));i=end+1
        elif ch in '\\_*':
            if i==len(code):raise ValueError('trailing format escape')
            sections[-1].append(('literal' if ch=='\\' else 'spacing',code[i]));i+=1
        else:
            sections[-1].append(('code',ch))
    if len(sections)>4:raise ValueError('too many number format sections')
    return sections


def percent_basis(code, number):
    sections=_sections(code); numeric=sections[:3]
    # Conditions can change which section applies. Do not evaluate conditions
    # or treat a semicolon inside a quoted/escaped literal as a new section.
    if any(kind=='directive' and re.match(r'\s*[<>=]',v) for section in numeric for kind,v in section):
        raise ValueError('conditional number format')
    n=2 if number==0 and len(numeric)>2 else 1 if number<0 and len(numeric)>1 else 0
    tokens=numeric[n]
    if any(kind=='directive' and not _COLORS.fullmatch(v) for kind,v in tokens):
        raise ValueError('unverified number format directive')
    code_text=''.join(v for kind,v in tokens if kind=='code')
    literal=''.join(v for kind,v in tokens if kind=='literal')
    if any(c not in ' %+-−()' for c in literal):
        raise ValueError('ambiguous format literal')
    active=code_text.count('%'); display=literal.count('%')
    if active+display>1:
        raise ValueError('multiple percentage markers')
    if active or display:
        where=next(i for i,(k,v) in enumerate(tokens) if k in ('code','literal') and '%' in v)
        digits=lambda part:any(k=='code' and v in '0#?' for k,v in part)
        if digits(tokens[:where]) and digits(tokens[where+1:]):
            raise ValueError('embedded percentage marker')
    if code_text.strip().lower()=='general' and not active:
        return ('stored_numeric_literal_percent' if display else 'stored_numeric'), n+1
    mask=re.sub(r'[\s%+−()\-]','',code_text)
    if not _MASK.fullmatch(mask):
        raise ValueError('hidden, scaled or unsupported numeric mask')
    return ('stored_fraction_as_percent' if active else 'stored_numeric_literal_percent'
            if display else 'stored_numeric'), n+1


def _possible_format_override(cell, *, header=False):
    """Reject unresolved number-format overrides without evaluating any Excel formula.

    Read the sheet XML at most once per open worksheet, and only if a relevant
    override is possible. A colour-only differential style does not change scale.
    Standard row/column inheritance is conservatively left for review.
    """
    from openpyxl.styles.numbers import BUILTIN_FORMATS, BUILTIN_FORMATS_MAX_SIZE
    from openpyxl.worksheet.cell_range import MultiCellRange
    from lxml import etree
    sheet=cell.parent;book=sheet.parent
    def pct_style(style):
        i=style.numFmtId
        code=BUILTIN_FORMATS.get(i,'') if i<BUILTIN_FORMATS_MAX_SIZE else book._number_formats[i-BUILTIN_FORMATS_MAX_SIZE]
        return '%' in code
    book_key='_condition_header_styles' if header else '_quantity_percent_styles'
    sheet_key='_condition_header_index' if header else '_quantity_format_index'
    if not hasattr(book,book_key):
        changes={i for i,s in enumerate(book._differential_styles.styles) if s.numFmt is not None}
        inherited={i for i,s in enumerate(book._cell_styles) if (s.numFmtId!=0 if header else pct_style(s))}
        setattr(book,book_key,(changes,inherited))
    changes,inherited=getattr(book,book_key)
    default_mask=(cell.number_format or 'General').casefold()=='general'
    if not changes and (not default_mask or not inherited):
        return None
    if not hasattr(sheet,sheet_key):
        rows={};cols=[];conditional=[]
        ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
        with sheet._get_source() as stream:
            for _,n in etree.iterparse(stream,events=('end',),resolve_entities=False,no_network=True):
                if n.tag==ns+'row' and n.get('s') and int(n.get('s')) in inherited:
                    rows[int(n.get('r'))]=n.get('s')
                elif n.tag==ns+'col' and n.get('style') and int(n.get('style')) in inherited:
                    cols.append((int(n.get('min')),int(n.get('max'))))
                elif n.tag==ns+'cfRule' and n.get('dxfId') is not None and int(n.get('dxfId')) in changes:
                    conditional.append(MultiCellRange(n.getparent().get('sqref')))
                n.clear()
                while n.getprevious() is not None:
                    del n.getparent()[0]
        setattr(sheet,sheet_key,(rows,cols,conditional))
    rows,cols,conditional=getattr(sheet,sheet_key)
    if any(cell.coordinate in region for region in conditional):
        return 'conditional formatting may override the selected cell number format'
    if default_mask and (cell.row in rows or any(lo<=cell.column<=hi for lo,hi in cols)):
        return 'unverified inherited row/column header number format' if header else 'unverified inherited row/column percentage format'
    return None


def read_percent(record, cell, unit_info):
    """Keep the underlying value unrounded; comparisons use the declared reference unit."""
    dimension,scale,_=unit_info
    declared_percent=dimension=='fraction' and Decimal(scale)==Decimal('0.01')
    code=cell.number_format or 'General'
    if record['status']!='read' or ('%' not in code and dimension!='fraction'):
        return record
    if cell.data_type!='n':
        return dict(record,excel_percent={'number_format':code,'basis':'text_value_no_numeric_percent_scaling'})
    info={'number_format':code,'stored_numeric':record['raw'],
          'calculation':'saved numeric value or formula cache only; not recalculated'}
    result=dict(record,excel_percent=info)
    try:
        override=_possible_format_override(cell)
        if override:raise ValueError(override)
        basis,section=percent_basis(code,Decimal(record['value']))
    except ValueError as e:
        info['reason']=str(e)
        return dict(result,status='unverified_excel_percent_format')
    info.update(basis=basis,selected_numeric_section=section)
    if basis!='stored_numeric' and (dimension!='fraction' or
            basis=='stored_numeric_literal_percent' and not declared_percent):
        return dict(result,status='percent_format_unit_mismatch')
    if basis=='stored_fraction_as_percent' and declared_percent:
        result['value']=str(Decimal(record['value'])*100)
    return result


def grouped_axis_rows(sheet, axes, header_row, *, combo=None, condition_headers=False):
    """Read shared-X rows unchanged; reject a displayed percent axis on stored fractions.

    Only a declared percentage axis is in scope. Normal measured numbers, including
    0.125 percentage points, are not scaled or inferred from their magnitude.
    """
    import unicodedata

    def percentage_axis(title):
        title = unicodedata.normalize("NFKC", str(title)).strip()
        # A sample/condition such as "Signal at 10% strain" is not an axis unit.
        unit = r"(?:%|percent(?:age)?(?:\s+points?)?|百分比|百分数|百分点)"
        return bool(re.fullmatch(unit, title, re.I) or re.search(
            rf"\(\s*{unit}\s*\)|\[\s*{unit}\s*\]|[,/]\s*{unit}$"
            r"|(?<=[^\d\s])\s+%$|(?:百分比|百分数|百分点)$", title, re.I))

    columns = ()
    roles = {}
    bases = {}  # The active numeric section depends only on format and sign.
    for n, cells in enumerate(sheet.iter_rows(), 1):
        row = tuple(cell.value for cell in cells)
        if n == header_row and row:
            if condition_headers:
                from workbook_group_headers import labels
                row=labels(cells,sheet)
            first = (0,) if percentage_axis(axes[0] or row[0]) else ()
            if combo is None:
                columns = first + (tuple(range(1, len(row))) if percentage_axis(axes[1]) else ())
            else:
                from origin_combo import column_roles
                left, right = column_roles(list(map(str, row)), combo)
                roles = {i: side for side, indices, title in (
                    ("X 轴", first, axes[0] or row[0]), ("左轴", left, axes[1]),
                    ("右轴", right, combo["right_title"])) if percentage_axis(title) for i in indices}
                columns = roles
        elif n > header_row:
            for j in columns:
                if j >= len(cells):
                    continue
                cell = cells[j]
                if cell.value is None or cell.data_type != "n" or isinstance(cell.value, bool):
                    continue
                graph = "原生堆叠双轴图" + roles[j] if combo is not None else "原生曲线组"
                try:
                    override = _possible_format_override(cell)
                    if override:
                        raise ValueError(override)
                    key = (cell.number_format or "General", (cell.value > 0) - (cell.value < 0))
                    if key not in bases:
                        bases[key] = percent_basis(key[0], cell.value)[0]
                    basis = bases[key]
                except ValueError as exc:
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: {graph}百分比坐标轴的 Excel 数值格式无法核实：{exc}。请在副本中明确百分数数值。") from exc
                if basis == "stored_fraction_as_percent":
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: Excel 将存储分数 {cell.value} 显示为百分比；{graph}保留原值，不直接标成 %。若需百分比轴，请在副本中提供百分数数值；若全部存储值确为分数，请明确用分数轴。")
        yield row
