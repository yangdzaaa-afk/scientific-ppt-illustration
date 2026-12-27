# SPDX-License-Identifier: MIT
"""One literal condition, one measured-column mean, one explicitly requested delivery."""
import csv
from decimal import Decimal
import hashlib
import io
import math
import os
import re
import statistics
import zipfile
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

BOUNDARY = "One arithmetic mean of exact matching rows in original column units. No plotting, fitting, imputation or desktop host."
HELP = "Specify one exact quoted text condition, one quoted measurement and either numeric stdout or a CSV summary; no other operation."
QUOTE = re.compile(r'“([^”\n]{1,120})”|"([^"\n]{1,120})"')
CLAUSE = re.compile(r"(?:请)?(?:只取|仅取|只选|筛选)(?:工作表@中)?@列(?:等于|为)@的行[,，](?:计算|求)@列的(?:算术)?平均值[；;,，](只(?:给|输出)(?:一个|一张)?CSV汇总表|只报告数值)[,，]不画图[。.]?", re.I)
LIMIT = 20_000
DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def requested(text):
    if "平均值" not in text or not any(x in text for x in ("只取","仅取","只选","筛选")):
        return None
    labels = []
    def quoted(match):
        labels.append(next(x for x in match.groups() if x is not None))
        return "@"
    grammar = re.sub(r"\s+", "", QUOTE.sub(quoted, text))
    if not re.match(r"(?:请)?(?:只取|仅取|只选|筛选)(?:工作表@中)?@列(?:等于|为)@的行", grammar):
        return None
    m = CLAUSE.fullmatch(grammar)
    if not m or "@" in QUOTE.sub("", text) or not 3 <= len(labels) <= 4:
        return {"issue": HELP}
    sheet, fields = (labels[0], labels[1:]) if len(labels)==4 else (None, labels)
    condition, value, measure = fields
    if condition == measure or not all(s.strip() and not any(ord(c)<32 for c in s) for s in labels):
        return {"issue": HELP}
    delivery = "csv" if "csv" in m[1].lower() else "stdout"
    if delivery == "csv" and any(s.lstrip().startswith(("=", "+", "-", "@")) for s in fields):
        return {"issue": "Unsafe formula-like text label for an editable CSV; use numeric-only delivery."}
    return dict(sheet=sheet, condition_column=condition, condition_value=value, measurement_column=measure, delivery=delivery)


def output_issue(spec, output):
    if spec["delivery"]=="stdout":
        return "Numeric-only output is stdout; do not pass --output" if output else None
    if not output:
        return "destination"
    p = Path(output)
    if p.suffix.lower() != ".csv" or p.exists() or p.is_symlink() or not p.parent.is_dir():
        return "Use one new .csv in an existing directory; never overwrite"


def _source(path):
    if path.suffix.lower() not in (".csv",".xlsx") or path.stat().st_size > 4*1024**2:
        raise ValueError("Supply one UTF-8 CSV or .xlsx, at most 4 MiB")
    return path.read_bytes()


@contextmanager
def rows(path, data, sheet):
    if path.suffix.lower()==".csv":
        if sheet is not None: raise ValueError("CSV has no worksheets")
        try:
            yield csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True), False
        except csv.Error as exc:
            raise ValueError("Invalid CSV: "+str(exc)) from exc
        return
    if sheet is None: raise ValueError("Name the exact worksheet explicitly; do not assume the active/first sheet")
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    from xml.etree.ElementTree import ParseError
    from lxml.etree import XMLSyntaxError
    book = None
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
            if len(parts)>2000 or sum(p.file_size for p in parts)>32*1024**2:
                raise ValueError("Workbook package exceeds the supported bound")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        if sheet not in book.sheetnames: raise ValueError("Exact requested worksheet not found: "+sheet)
        ws = book[sheet]
        if not hasattr(ws,"reset_dimensions"):raise ValueError("A data worksheet, not a chart sheet, is required")
        ws.reset_dimensions()
        yield ws.iter_rows(), True
    except (zipfile.BadZipFile, InvalidFileException, KeyError, ParseError, XMLSyntaxError, IndexError) as exc:
        raise ValueError("Invalid XLSX data worksheet") from exc
    finally:
        if book: book.close()


def fields(row_iter, excel, spec):
    header = next(row_iter, ())
    if excel and any(c.data_type not in ("s","inlineStr") for c in header):
        raise ValueError("Use plain text column headers in row 1")
    names = [c.value for c in header] if excel else list(header)
    if not 2<=len(names)<=128 or any(not isinstance(n,str) or not n.strip() for n in names) or len(set(names))!=len(names):
        raise ValueError("Use 2–128 unique, nonempty header names in row 1")
    keys = (spec["condition_column"],spec["measurement_column"])
    if any(k not in names for k in keys): raise ValueError("An exact requested header is missing: "+repr(keys))
    return len(names), names.index(keys[0]), names.index(keys[1])


def validate(path, spec):
    with rows(path,_source(path),spec["sheet"]) as (it,excel):
        fields(it,excel,spec)


def run(path, expected_sha, text, output=None):
    spec = requested(text)
    if not spec or "issue" in spec: raise ValueError(HELP)
    if issue := output_issue(spec, output): raise ValueError(issue)
    data = _source(path)
    if hashlib.sha256(data).hexdigest()!=expected_sha:raise ValueError("Source table changed since binding")
    vals, examples = [], []
    with rows(path,data,spec["sheet"]) as (it,excel):
        width,ci,mi = fields(it,excel,spec)
        for i,row in enumerate(it,2):
            if i>LIMIT+1 or len(row)>width or (not excel and len(row)!=width):
                raise ValueError(f"Source row {i}: row limit or header width mismatch")
            # Sparse, unrelated trailing workbook cells may be absent.
            condition = row[ci] if ci<len(row) else None
            if excel:
                if condition is None or condition.data_type not in ("s","inlineStr"):
                    raise ValueError(f"Source row {i}: exact membership needs a stored text condition")
                condition = condition.value
            if not isinstance(condition,str) or not condition.strip():
                raise ValueError(f"Source row {i}: missing text condition")
            if condition != spec["condition_value"]: continue
            v = row[mi] if mi<len(row) else None
            if excel:
                if v is None or v.data_type!="n" or type(v.value) not in (int,float):
                    raise ValueError(f"Source row {i}: require a stored numeric measurement in original column units")
                from workbook_percent import percent_basis, _possible_format_override
                if (_possible_format_override(v,header=True) or
                        percent_basis(v.number_format or "General",v.value)[0]!="stored_numeric"):
                    raise ValueError(f"Source row {i}: scaled or unresolved Excel measurement format")
                v = v.value
            elif not DECIMAL.fullmatch(v.strip()):
                raise ValueError(f"Source row {i}: invalid selected measurement; no rows dropped")
            value = float(v)
            if (not value and not excel and Decimal(v.strip())!=0):raise ValueError(f"Source row {i}: measurement below supported numeric precision")
            if not math.isfinite(value):raise ValueError(f"Source row {i}: selected measurement is not finite")
            vals.append(value)
            if len(examples)<8:examples.append(i)
    if not vals:raise ValueError("No source rows match the exact condition; no mean or file produced")
    report = {**spec, "n":len(vals), "arithmetic_mean":statistics.mean(vals), "source_sha256":expected_sha,
              "first_matching_rows":examples, "host_started":False, "figure_created":False}
    if hashlib.sha256(_source(path)).hexdigest()!=expected_sha:raise ValueError("Source table changed during analysis")
    if output:
        p = Path(output)
        with TemporaryDirectory(dir=p.parent) as folder:
            stage = Path(folder)/"summary.csv"
            with stage.open("w",encoding="utf-8-sig",newline="") as stream:
                writer=csv.writer(stream)
                keys=("condition_column","condition_value","measurement_column","n","arithmetic_mean")
                writer.writerow(keys)
                writer.writerow([report[k] for k in keys])
            os.link(stage,p)
    return Path(output) if output else None, report
