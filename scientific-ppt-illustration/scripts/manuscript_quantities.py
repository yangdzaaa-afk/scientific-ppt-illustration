# SPDX-License-Identifier: MIT
"""Read declared scalar quantities from a workbook, manuscript, and SI."""

from contextlib import ExitStack
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple
import re
from zipfile import ZipFile

from manuscript_objects import MAIN, W, _text
from office_documents import _CELL
from office_output import xml
from office_text import _editable_groups
from word_quantity_visibility import WordQuantityVisibility

NUMBER = (
    r"[+\-−]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
    r"(?:[eE][+\-−]?[0-9]{1,3}|\s*×\s*10[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,3})?"
)
QUANTITY = re.compile(rf"(?P<number>{NUMBER})\s*(?P<unit>[A-Za-z%°µμ].*?)")
SUPERSCRIPTS = str.maketrans("0123456789+-−", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻")
SUBSCRIPTS = str.maketrans("0123456789+-−", "₀₁₂₃₄₅₆₇₈₉₊₋₋")
EXPONENT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
UNIT_CHARACTERS = str.maketrans("−⁻¹²µ", "--12μ")
HEADER_UNIT = re.compile(r"(?:\(([^()]+)\)|\[([^\[\]]+)\])$")
UNITS = {
    "mol": ("amount", "1", "0"),
    "mmol": ("amount", "0.001", "0"),
    "μmol": ("amount", "0.000001", "0"),
    "nmol": ("amount", "0.000000001", "0"),
    "C": ("charge", "1", "0"),
    "mC": ("charge", "0.001", "0"),
    "μC": ("charge", "0.000001", "0"),
    "Ah": ("charge", "3600", "0"),
    "mAh": ("charge", "3.6", "0"),
    "mol/L": ("concentration", "1", "0"),
    "mmol/L": ("concentration", "0.001", "0"),
    "μmol/L": ("concentration", "0.000001", "0"),
    "M": ("concentration", "1", "0"),
    "mM": ("concentration", "0.001", "0"),
    "μM": ("concentration", "0.000001", "0"),
    "K": ("temperature", "1", "0"),
    "°C": ("temperature", "1", "273.15"),
    "V": ("potential", "1", "0"),
    "mV": ("potential", "0.001", "0"),
    "V/s": ("scan_rate", "1", "0"),
    "mV/s": ("scan_rate", "0.001", "0"),
    "A": ("current", "1", "0"),
    "mA": ("current", "0.001", "0"),
    "μA": ("current", "0.000001", "0"),
    "nA": ("current", "0.000000001", "0"),
    "A/m2": ("current_density", "1", "0"),
    "A/cm2": ("current_density", "10000", "0"),
    "mA/cm2": ("current_density", "10", "0"),
    "μA/cm2": ("current_density", "0.01", "0"),
    "s": ("duration", "1", "0"),
    "ms": ("duration", "0.001", "0"),
    "min": ("duration", "60", "0"),
    "h": ("duration", "3600", "0"),
    "%": ("fraction", "0.01", "0"),
    "fraction": ("fraction", "1", "0"),
}
ELECTRODES = ("RHE", "SHE", "NHE", "SCE", "Ag/AgCl")


def _unit(raw):
    key = re.sub(r"[\s·⋅^]", "", raw.translate(UNIT_CHARACTERS))
    key = re.sub(r"(cm|m|s)-(2|1)$", r"/\1\2", key)
    key = key.replace("molL-1", "mol/L")
    if key.endswith("/s1"):
        key = key[:-1]
    for electrode in ELECTRODES:
        if key.endswith(electrode):
            base = key.removesuffix(electrode).removesuffix("vs.").removesuffix("vs")
            base = base.removesuffix("_")
            if base in {"V", "mV"}:
                return (f"potential_{electrode}", *UNITS[base][1:])
    return UNITS.get(key)


def _fields(row, required, optional=()):
    return isinstance(row, dict) and set(required) <= row.keys() <= (
        set(required) | set(optional)
    )


def _number(raw):
    if type(raw) in {int, float}:
        raw = str(raw)
    if isinstance(raw, str) and re.fullmatch(NUMBER, raw.strip()):
        value = raw.strip().replace("−", "-")
        if "×" in value:
            mantissa, exponent = value.split("×")
            value = mantissa.strip() + "e" + exponent.strip()[2:].translate(EXPONENT)
        return Decimal(value)
    return None


def _read_value(record, raw, unit):
    record.update(raw=str(raw), unit=unit)
    value = _number(raw)
    if value is None:
        return dict(record, status="not_scalar")
    record["value"] = str(value)
    if _unit(unit or "") is None:
        return dict(record, status="unsupported_unit")
    return dict(record, status="read")


def _project_runs(p, runs, resolver):
    """One source character to one comparison character; retain actual native levels."""
    original, text, levels, flags, offset = [], [], [], [], 0
    context = resolver.context(p)
    for run in runs:
        raw = run.findtext(W + "t")
        original.append(raw)
        state = resolver.run_state(context, run)
        prop = state.get("vertAlign")
        issues = resolver.flags(state)
        if issues:
            flags.append((offset, offset + len(raw), issues))
        for key in ("position", "vertAlign"):
            if key in state:
                levels.append((offset, offset + len(raw), key, *state[key]))
        level = prop[0] if prop else None
        text.append(raw.translate(SUPERSCRIPTS) if level == "superscript" else
                    raw.translate(SUBSCRIPTS) if level == "subscript" else raw)
        offset += len(raw)
    return "".join(original), "".join(text), levels, flags


class _WordGroup(NamedTuple):
    paragraph: object
    raw: str
    text: str
    ordinal: int
    before: str | None
    after: str | None
    visibility: list
    levels: list


_ANCHORS={W+k for k in ("bookmarkStart","bookmarkEnd","proofErr","commentRangeStart","commentRangeEnd")}


def _anchor(node):
    return node.tag in _ANCHORS and not len(node)


def _next_content(node, *, preceding=False):
    """Skip only non-displaying Word anchors/empty runs, not fields or revisions."""
    for sibling in node.itersiblings(preceding=preceding):
        if _anchor(sibling):
            continue
        if sibling.tag==W+"pPr" and sibling.getprevious() is None:
            continue
        if sibling.tag==W+"r" and all(c.tag==W+"rPr" or (c.tag==W+"t" and not c.text) for c in sibling):
            continue
        return sibling
    return None


def _boundary(node):
    if node is None:return None
    if node.tag==W+"r":
        child=next((c for c in node if c.tag!=W+"rPr" and not (c.tag==W+"t" and not c.text)),None)
        if child is not None:return "w:r/"+_boundary(child)
    if not isinstance(node.tag,str):return "other_markup"
    return "w:"+node.tag[len(W):] if node.tag.startswith(W) else node.tag


def contiguous_word_groups(root):
    """Group ordinary editable runs across empty annotations, never across another text owner."""
    owner, pending = None, []
    for p, runs in _editable_groups(root, W):
        # Annotating ordinary text does not divide a quantity or sample name.
        # A field, insertion, drawing, tab, break, etc. is NOT empty.
        if owner is p and _next_content(pending[-1]) is runs[0]:
            pending.extend(runs)
        else:
            if pending:
                yield owner, pending
            owner, pending = p, runs
    if pending:
        yield owner, pending


def _word(path):
    with ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate Word package members cannot establish quantity or label identity")
        root = xml(archive.read(MAIN))
        visibility = WordQuantityVisibility(archive)
    ordinals={p:i for i,p in enumerate(root.iter(W+"p"),1)}
    groups=[]
    for p, runs in contiguous_word_groups(root):
        after=_boundary(_next_content(runs[-1]))
        if after is None:
            # A tracked paragraph mark can join/separate this text from the
            # next paragraph. Never silently choose a revision display state.
            mark=p.find(W+"pPr/"+W+"rPr")
            if mark is not None:
                after=next(("w:pPr/w:rPr/w:"+k for k in ("del","ins","moveFrom","moveTo")
                            if mark.find(W+k) is not None),None)
        raw, display, levels, flags = _project_runs(p, runs, visibility)
        groups.append(_WordGroup(p,raw,display,ordinals[p],
            _boundary(_next_content(runs[0],preceding=True)),after,flags,levels))
    return root,groups


def _unverified(row,group,side,kind,**location):
    return dict(row,status="unverified_word_quantity_boundary",paragraph=group.ordinal,
                unresolved_boundary={"side":side,"node":kind},
                reason="The ordinary saved text is not the complete selected value/unit. No conversion or difference was inferred.",**location)


def _visibility_review(row, group, start, end, **location):
    # SUPERSCRIPTS maps each source character to one character; saved/run
    # intervals and the parser's normalized string therefore share offsets.
    issues = next((flags for a,b,flags in group.visibility if a < end and b > start), None)
    if issues:
        return dict(row, status="unverified_word_quantity_visibility", paragraph=group.ordinal,
                    visibility=issues, reason="Selected saved text has view-dependent or unresolved visibility; "
                    "no displayed value, conversion or difference was inferred.", **location)


def _script_review(row, group, start, end, parts=(), **location):
    """Only the existing scalar grammar can authorize a native exponent or reference index."""
    relevant = [(max(a, start), min(b, end), prop, level, source) for a,b,prop,level,source in group.levels
                if a < end and b > start]
    if not relevant:
        return None
    allowed = []
    for kind, offset, text in parts:
        if kind == "literal":
            # The caller explicitly typed the projected glyph in an anchor.
            # This does not authorize a level change inside the quantity.
            allowed.append((offset,offset+len(text),"literal"))
        if kind == "number" and _number(text) is not None:
            m = re.search(r"×\s*10([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,3})$", text)
            if m:
                allowed.append((offset+m.start(1), offset+m.end(1), "superscript"))
        if kind == "unit" and (unit := _unit(text)) is not None:
            m = re.search(r"(?<=[mLs])(?:⁻[¹²]|²)$", text)
            if m:
                allowed.append((offset+m.start(), offset+m.end(), "superscript"))
            for electrode in ELECTRODES:
                if unit[0] == "potential_"+electrode and text.endswith(electrode):
                    a, b = offset+len(text)-len(electrode), offset+len(text)
                    # An entire authored subscript RHE etc., not a single raised
                    # footnote letter or a mixture of baselines within its name.
                    if all(any(x <= i < y and prop == "vertAlign" and v == "subscript" for x,y,prop,v,_ in relevant)
                           for i in range(a,b)):
                        allowed.append((a,b,"subscript"))
    for a,b,prop,level,source in relevant:
        for i in range(a,b):
            if group.raw[i].isspace():
                continue
            if prop == "vertAlign" and any(
                lo <= i < hi and (role == level or role == "literal" and group.raw[i] != group.text[i])
                for lo,hi,role in allowed
            ) and (level != "superscript" or group.raw[i] in "0123456789+−-"):
                continue
            return dict(row, status="unverified_word_quantity_script", paragraph=group.ordinal,
                        script={"property":"w:"+prop, "level":level, "source":source},
                        reason="Native script is not a proven part of the selected scalar or unit; "
                        "no flattened value, conversion or difference was inferred.", **location)


def _text_value(row, groups):
    values = []
    suffix = row.get("suffix")
    prefix = re.escape(row["prefix"])
    for group in groups:
        text=group.text
        for anchor in re.finditer(prefix, text):
            tail = text[anchor.end():]
            if suffix is None:
                spans = [(tail.strip().removesuffix(".").rstrip(), len(text))]
            else:
                spans = [(tail[:m.start()].strip(), anchor.end() + m.end())
                         for m in re.finditer(re.escape(suffix), tail)]
            parsed = [(m, end) for span, end in spans
                      if (m := QUANTITY.fullmatch(span)) is not None and _unit(m["unit"]) is not None]
            if len(parsed) == 1:
                match, end = parsed[0]
                origin = anchor.end() + len(tail) - len(tail.lstrip())
                parts = [(k, origin + match.start(k), match[k]) for k in ("number", "unit")]
                parts.append(("literal", anchor.start(), anchor[0]))
                if suffix is not None:
                    parts.append(("literal", end-len(suffix), suffix))
                if suffix is None and group.after is not None:
                    # Do not replace the more fundamental incomplete-unit warning.
                    values.append(_unverified(row,group,"after",group.after))
                else:
                    review = _visibility_review(row, group, anchor.start(), end)
                    review = review or _script_review(row, group, anchor.start(), end, parts)
                    values.append(review or _read_value(dict(row), match["number"], match["unit"]))
            elif len(parsed) > 1:
                values.append(dict(row, status="missing_or_ambiguous_text", matches=len(parsed)))
            elif len(spans) == 1:
                span, end = spans[0]
                match = QUANTITY.fullmatch(span)
                review = _visibility_review(row, group, anchor.start(), end)
                review = review or _script_review(row, group, anchor.start(), end)
                if review and suffix is None and group.after is not None:
                    review = _unverified(row, group, "after", group.after)
                if review:
                    if match and _unit(match["unit"]) is None:
                        review["saved_unit_status"] = "unsupported_unit"
                    values.append(review)
                elif match:
                    values.append(_read_value(dict(row), match["number"], match["unit"]))
                else:
                    values.append(dict(row, status="not_scalar", observed=[span]))
            else:
                values.append(dict(row, status="not_scalar", observed=[span for span, _ in spans]))
    if len(values) != 1:
        return dict(row, status="missing_or_ambiguous_text", matches=len(values))
    return values[0]


def _table_value(row, root, groups):
    tables = root.findall(W + "body/" + W + "tbl")
    if row["table"] > len(tables):
        return dict(row, status="missing_table")
    rows = tables[row["table"] - 1].findall(W + "tr")
    texts, visibility, script = [], None, None
    for number in (row["row"], row["unit_row"]):
        if number > len(rows):
            return dict(row, status="missing_table_row")
        current = rows[number - 1]
        cells = current.findall(W + "tc")
        if current.find(W + "trPr/" + W + "gridBefore") is not None or any(
            cell.find(W + "tcPr/" + W + tag) is not None
            for cell in cells
            for tag in ("gridSpan", "vMerge", "hMerge")
        ):
            return dict(row, status="merged_or_offset_row")
        if row["column"] > len(cells):
            return dict(row, status="missing_table_column")
        cell = cells[row["column"] - 1]
        if any(c.tag not in {W+"tcPr",W+"p"} and not _anchor(c) for c in cell):
            return dict(row,status="not_plain_table_cell",cell_role="value" if not texts else "unit",cell_row=number)
        selected = [g for g in groups if g.paragraph.getparent() is cell]
        if len(selected) != 1 or len(cell.findall(W + "p")) != 1:
            return dict(row, status="not_plain_table_cell")
        group=selected[0]
        if group.before or group.after:
            side="before" if group.before else "after"
            return _unverified(row,group,side,group.before or group.after,
                               cell_role="value" if not texts else "unit",cell_row=number)
        if group.raw != _text(group.paragraph):
            return dict(row, status="not_plain_table_cell")
        trimmed = group.text.rstrip()
        unit = HEADER_UNIT.search(trimmed) if texts else None
        # A hidden comment-like label outside an explicit "(unit)" isn't
        # the unit itself. Inspect the declared characters and delimiters.
        start = unit.start() if unit else len(trimmed) - len(trimmed.lstrip())
        if visibility is None:
            visibility = _visibility_review(row, group, start, len(trimmed),
                                           cell_role="value" if not texts else "unit", cell_row=number)
        if script is None:
            if unit:
                field = 1 if unit[1] is not None else 2
                parts = [("unit", unit.start(field), unit[field])]
            else:
                parts = [("unit" if texts else "number", start, trimmed[start:])]
            script = _script_review(row, group, start, len(trimmed), parts,
                                    cell_role="unit" if texts else "value", cell_row=number)
        texts.append(group.text.strip())
    if visibility or script:
        return visibility or script
    value, header = texts
    return _read_value(dict(row, table_header=header, evidence_scope="declared_coordinates_only"), value, _header_unit(header))


def _header_unit(header):
    if not isinstance(header, str):
        return None
    match = HEADER_UNIT.search(header.strip())
    return (match[1] or match[2]) if match else header.strip()


def _reference(row, root, sources, books, stack):
    required = {"source", "sheet", "cell"}
    unit_keys = {"unit", "unit_cell"}
    identity = row.get("identity") if isinstance(row, dict) else None
    if isinstance(row, dict) and "identity" in row:
        from quantity_table_identity import validate
        validate(identity)
        if "unit_cell" not in row:raise ValueError("An object/metric identity needs a source unit_cell heading")
    if (
        not _fields(row, required, unit_keys | {"identity"})
        or any(
            not isinstance(value, str) or not value.strip() for k, value in row.items() if k != "identity"
        )
        or len(unit_keys & row.keys()) != 1
        or row["source"] not in sources
        or not _CELL.fullmatch(row["cell"])
        or ("unit_cell" in row and not _CELL.fullmatch(row["unit_cell"]))
    ):
        raise ValueError(
            "Quantity reference needs a workbook source, sheet, cell and one unit or unit_cell"
        )
    path = root / sources[row["source"]]["path"]
    if path.suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("Quantity references require an Excel workbook")
    if not path.is_file():
        return dict(row, status="missing_source")
    if path not in books:
        from openpyxl import load_workbook

        books[path] = load_workbook(path, read_only=True, data_only=True)
        stack.callback(books[path].close)
    book = books[path]
    if row["sheet"] not in book.sheetnames:
        return dict(row, status="missing_sheet")
    sheet = book[row["sheet"]]
    cell = sheet[row["cell"].upper()]
    if cell.value is None:
        return dict(row, status="blank_or_uncached")
    if cell.data_type == "e":
        return dict(row, status="excel_error")
    unit = row.get("unit")
    evidence = {}
    if "unit_cell" in row:
        header_cell = sheet[row["unit_cell"].upper()]
        heading = header_cell.value
        unit = _header_unit(heading)
        if (isinstance(heading,str) and HEADER_UNIT.search(heading.strip()) and header_cell.data_type=="s"
                and header_cell.column==cell.column and header_cell.row<cell.row):
            evidence["source_header"] = heading
    if identity is not None:
        from quantity_table_identity import source_binding
        evidence["source_identity"] = source_binding(sheet,row)
        if evidence["source_identity"]["status"] != "verified_saved_labels":
            return dict(row, **evidence, status="unverified_source_identity")
    record = _read_value(dict(row, **evidence), cell.value, unit)
    if record["status"] == "read":
        from workbook_percent import read_percent
        return read_percent(record, cell, _unit(unit))
    return record


def _observation(row, root, documents, cache, *, binding=None, formula=None):
    text = _fields(row, {"document", "prefix"}, {"suffix"})
    table = _fields(row, {"document", "table", "row", "column", "unit_row"})
    named = _fields(row, {"document","table","unit_row","match"}) and row["match"] == "source_labels"
    if (
        not (text or table or named)
        or not isinstance(row["document"], str)
        or row["document"] not in documents
        or text
        and any(
            not isinstance(row[k], str) or not row[k].strip()
            for k in row.keys() & {"prefix", "suffix"}
        )
        or (named or table)
        and any(
            type(row[k]) is not int or row[k] < 1 for k in row.keys() - {"document","match"}
        )
    ):
        raise ValueError(
            "Select a document and a text prefix or one-based Word table coordinates"
        )
    path = Path(root / documents[row["document"]]["source"])
    if path not in cache:
        cache[path] = _word(path)
    word, groups = cache[path]
    if named:
        from quantity_table_identity import named_value
        return named_value(row,word,groups,binding,cache)
    if text:
        item = _text_value(row,groups)
        if binding is not None:item["evidence_scope"]="author_declared_literal_text_anchor"
        return item
    record = _table_value(row,word,groups)
    if formula and record["status"] == "read" and _unit(record["unit"])[0] == _unit("%")[0]:
        from derived_percent_heading import inspect
        record["formula_heading"] = inspect(row, word, groups, cache, formula)
    return record


def _compare(reference, observation, tolerance):
    if observation["status"] != "read":
        return observation
    if reference["status"] != "read":
        return dict(observation, status="reference_unavailable")
    dim, factor, offset = _unit(reference["unit"])
    other_dim, other_factor, other_offset = _unit(observation["unit"])
    if dim != other_dim:
        return dict(observation, status="unit_mismatch")
    original = Decimal(reference["value"])
    converted = (
        Decimal(observation["value"]) * Decimal(other_factor)
        + Decimal(other_offset)
        - Decimal(offset)
    ) / Decimal(factor)
    difference = converted - original
    status = "found" if abs(difference) <= tolerance else "different"
    detail = {}
    # Compatible units (even the same electrode) do not establish the same
    # metric: onset and half-wave potentials can both be expressed in V vs RHE.
    # Retain the numeric check at the declared cells, never jump to another column.
    if (observation.get("evidence_scope") == "declared_coordinates_only"
            and reference.get("source_header") and observation.get("table_header")):
        def title(h):
            m=HEADER_UNIT.search(h.strip())
            return h.strip()[:m.start()].strip() if m else ""
        a,b=map(title,(reference["source_header"],observation["table_header"]))
        if a and b and a!=b:
            detail={"coordinate_comparison":status,
                    "metric_headings":{"source":reference["source_header"],"observation":observation["table_header"]},
                    "reason":"Different saved metric headings; these converted values compare coordinates only, not the same physical metric."}
            status="unverified_table_metric_heading"
    if "formula_heading" in observation and observation["formula_heading"]["status"] != "same_formula_family":
        detail = {"coordinate_comparison": status,
                  "reason": "The numeric comparison at the declared Word cell does not establish the derived formula or its denominator. No other column was selected."}
        status = "unverified_derived_metric_heading"
    return dict(
        observation, **detail,
        status=status,
        reference_unit=reference["unit"],
        converted=str(converted),
        difference=str(difference),
    )


def compare_measured_value(value, unit, observations, *, root, documents, tolerance=0):
    """Compare an explicitly selected measured value to bound Word locations."""
    reference = _read_value({}, value, unit)
    limit = _number(tolerance)
    if reference["status"] != "read" or limit is None or limit < 0:
        raise ValueError("Supply a supported reference unit and nonnegative tolerance")
    cache = {}
    results = [
        _compare(reference, _observation(row, root, documents, cache), limit)
        for row in observations
    ]
    return {
        "reference": reference,
        "observations": results,
        "status": "found"
        if all(item["status"] == "found" for item in results)
        else "review",
    }


def _derived(spec, root, sources, books, stack):
    """Use declared amounts, never infer stoichiometry or the sign of charge."""
    denominators = {"FE": "charge", "yield": "theoretical", "selectivity": "total"}
    kind = spec["formula"]
    if not isinstance(kind, str) or kind not in denominators:
        raise ValueError("Choose FE, yield or selectivity")
    denominator = denominators[kind]
    fields = {"formula", "product", denominator}
    factor = Decimal(100)
    if kind == "FE":
        fields.update({"electrons", "faraday_C_per_mol"})
        electrons = spec.get("electrons")
        faraday = _number(spec.get("faraday_C_per_mol"))
        if (
            type(electrons) is not int
            or electrons <= 0
            or faraday is None
            or faraday <= 0
        ):
            raise ValueError(
                "Supply positive integer electrons and positive faraday_C_per_mol"
            )
        factor *= electrons * faraday
    if set(spec) != fields:
        raise ValueError(f"{kind} needs {sorted(fields)}")
    result = dict(spec, unit="%")
    values = {}
    for key in ("product", denominator):
        source = _reference(spec[key], root, sources, books, stack)
        result[key] = source
        if source["status"] != "read":
            return dict(result, status="input_unavailable")
        dimension, scale, _ = _unit(source["unit"])
        if dimension != ("charge" if key == "charge" else "amount"):
            return dict(result, status="input_unit_mismatch")
        values[key] = Decimal(source["value"]) * Decimal(scale)
    if values["product"] < 0 or values[denominator] <= 0:
        return dict(result, status="invalid_input_sign_or_zero")
    value = values["product"] * factor / values[denominator]
    return dict(
        result, status="read", value=str(value), outside_percent_range=value > 100
    )


def check_quantities(checks, *, root, sources, documents):
    if not isinstance(checks, list):
        raise ValueError("quantities must be a list")
    records, books, cache, seen = [], {}, {}, set()
    with ExitStack() as stack:
        for row in checks:
            if (
                not _fields(
                    row, {"id", "reference", "observations"}, {"tolerance", "equation"}
                )
                or not isinstance(row["id"], str)
                or not row["id"].strip()
                or row["id"] in seen
                or not isinstance(row["observations"], list)
                or not row["observations"]
            ):
                raise ValueError(
                    "Each quantity needs a unique id, reference and observations"
                )
            seen.add(row["id"])
            tolerance = _number(row.get("tolerance", 0))
            if tolerance is None or tolerance < 0:
                raise ValueError(
                    "Quantity tolerance must be nonnegative in the reference unit"
                )
            spec = row["reference"]
            reader = (
                _derived if isinstance(spec, dict) and "formula" in spec else _reference
            )
            reference = reader(spec, root, sources, books, stack)
            observations = [
                _compare(
                    reference, _observation(item, root, documents, cache, binding=reference.get("source_identity"),
                                             formula=reference.get("formula") if reference["status"] == "read" else None), tolerance
                )
                for item in row["observations"]
            ]
            records.append(
                dict(
                    id=row["id"],
                    reference=reference,
                    observations=observations,
                    tolerance=str(tolerance),
                    status="found"
                    if all(item["status"] == "found" for item in observations)
                    else "review",
                )
            )
            record = records[-1]
            if reference.get("outside_percent_range"):
                record["status"] = "review"
            if "equation" in row:
                from scientific_review import check_equation

                check = check_equation(row["equation"], root, documents, cache)
                record["equation"] = check
                if check["status"] != "found":
                    record["status"] = "review"
    return records
