# SPDX-License-Identifier: MIT
"""Resolve the selected Faradaic efficiencies as percentage points, not workbook-wide rescaling."""

from collections import Counter


def workbook_points(path, job, names, data):
    """Return overrides for FE series only when native percentage storage needs conversion.

    The ordinary numeric reader already froze and validated these same observations.
    Inspect the selected cells' saved styles/cache and verify those values agree. A
    neighboring non-FE job must still see its unmodified input table.
    """
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    from workbook_percent import read_percent

    series = job.get("series")
    if (not isinstance(series, list) or not series
            or not all(isinstance(k, str) and k.strip() for k in series)
            or len(set(series)) != len(series)):
        raise ValueError("partial_current requires distinct named Faradaic-efficiency series")
    fields = [job["x"], job["current"], *series]
    if job["current"] in series or any(names.count(name) != 1 for name in fields):
        raise ValueError("Supply known columns; total current cannot also be an FE series")
    columns = job.get("columns")
    indexes = [names.index(k) for k in series]
    physical = [columns[k] if columns is not None else i+1 for k, i in zip(series, indexes)]
    first = job["rows"][0] if columns is not None else job.get("header_row", 1)+1
    last = first + len(data)-1
    counts = {k: Counter() for k in series}
    book = load_workbook(path, read_only=True, data_only=True)
    overrides = {}
    try:
        sheet = book[job.get("sheet", book.sheetnames[0])]
        start = min(physical)
        rows = sheet.iter_rows(min_row=first, max_row=last, min_col=start, max_col=max(physical))
        total = 0
        for i, row in enumerate(rows):
            for k, col, j in zip(series, physical, indexes):
                cell = row[col-start]
                raw = cell.value
                if (raw is None or isinstance(raw, bool) or cell.data_type not in ("n", "s", "str", "inlineStr")
                        or float(raw) != data[i,j]):
                    raise ValueError(f"{sheet.title}!{get_column_letter(col)}{first+i}: inconsistent Faradaic-efficiency observation")
                # This mode expects percentages (42 means 42%). Only an active
                # numeric Excel percent mask turns stored 0.42 into 42 points.
                # Use the stored numeric precision, never formatted/rounded text.
                item = read_percent({"status":"read","raw":str(raw),"value":str(raw)}, cell,
                                    ("fraction", "0.01", "%"))
                evidence = item["excel_percent"]
                if item["status"] != "read":
                    reason = evidence.get("reason", item["status"])
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: unverified Faradaic-efficiency percentage basis: {reason}")
                basis = evidence["basis"]
                counts[k][basis] += 1
                if basis == "stored_fraction_as_percent":
                    if k == job["x"]:
                        raise ValueError(f"{sheet.title}!{cell.coordinate}: selected percentage also supplies X; "
                                         "provide a separate, unambiguous numeric X column and unit")
                    if k not in overrides:
                        overrides[k] = data[:,j].copy()
                    overrides[k][i] = float(item["value"])
            total += 1
        if total != len(data):
            raise ValueError("Missing selected Excel Faradaic-efficiency rows")
        info = {
            "unit": "percentage points",
            "sheet": sheet.title, "rows": [first, last],
            "series": {k: {"source_column": get_column_letter(c), "basis_counts": dict(counts[k])}
                       for k, c in zip(series, physical)},
            "scope": "Only selected FE cells: active Excel numeric percent uses stored fraction ×100; "
                     "plain numbers or a literal percent use stored points. No formula recalculation, "
                     "normalization to 100%, or change to total current or the source workbook. Derived Y values are "
                     "signed partial currents in the total-current units; curve keys identify their source FE series.",
        }
        return overrides, info
    finally:
        book.close()
