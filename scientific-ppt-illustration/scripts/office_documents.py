# SPDX-License-Identifier: MIT
"""Edit Office files or run Word and Excel in private Office sessions.

The module deliberately accepts small declarative edit lists. It opens a task
copy in an owned COM instance, saves a temporary Office result, re-packages it
with the existing provenance rules, then reopens the final output and checks
the requested edits. It never attaches to or edits a user's live document.
"""

import argparse
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from office_output import write


_CELL = re.compile(r"^[A-Za-z]{1,3}[1-9][0-9]{0,6}$")


def _paths(source, output, suffix):
    source, output = Path(source).resolve(), Path(output).resolve()
    if source.suffix.lower() != suffix or output.suffix.lower() != suffix:
        raise ValueError(f"source and output must both be {suffix}")
    if not source.is_file():
        raise FileNotFoundError(source)
    if source == output:
        raise ValueError("write a new output path, never edit the source in place")
    output.parent.mkdir(parents=True, exist_ok=True)
    return source, output


def _word_replacements(replacements):
    if not isinstance(replacements, list) or not replacements:
        raise ValueError("replacements must be a non-empty list")
    result = []
    for row in replacements:
        if not isinstance(row, dict) or not isinstance(row.get("find"), str):
            raise ValueError("each Word replacement needs a string find field")
        if not row["find"]:
            raise ValueError("Word find text cannot be empty")
        value = row.get("replace", "")
        if not isinstance(value, str):
            raise ValueError("Word replace text must be a string")
        result.append({"find": row["find"], "replace": value})
    return result


def _excel_updates(updates):
    if not isinstance(updates, list) or not updates:
        raise ValueError("updates must be a non-empty list")
    result = []
    for row in updates:
        if not isinstance(row, dict):
            raise ValueError("each Excel update must be an object")
        sheet, cell = row.get("sheet"), row.get("cell")
        if not isinstance(sheet, str) or not sheet.strip():
            raise ValueError("each Excel update needs a sheet name")
        if not isinstance(cell, str) or not _CELL.fullmatch(cell):
            raise ValueError(f"invalid Excel cell address: {cell!r}")
        has_value = "value" in row
        has_formula = "formula" in row
        if has_value == has_formula:
            raise ValueError(f"{sheet}!{cell}: provide exactly one of value or formula")
        if has_formula and (not isinstance(row["formula"], str) or not row["formula"].strip()):
            raise ValueError(f"{sheet}!{cell}: formula must be non-empty text")
        result.append({"sheet": sheet, "cell": cell.upper(), **({"formula": row["formula"]} if has_formula else {"value": row["value"]})})
    return result


def _word_find(document, text, replace=None):
    """Apply an exact replacement to every Word story range."""
    total = 0
    for story in document.StoryRanges:
        current = story
        while current is not None:
            find = current.Find
            find.ClearFormatting()
            find.Replacement.ClearFormatting()
            find.Text = text
            find.Forward = True
            find.Wrap = 0  # wdFindStop
            find.Format = False
            find.MatchCase = True
            find.MatchWholeWord = False
            while find.Execute():
                total += 1
                if replace is not None:
                    current.Text = replace
                current.Collapse(0)  # wdCollapseEnd
            try:
                current = current.NextStoryRange
            except Exception:
                current = None
    return total


def _word_text(document):
    return "\n".join(str(story.Text) for story in document.StoryRanges)


def edit_word(source, output, replacements, *, update_fields=True):
    """Replace exact text in a private Word session and verify after reopen."""
    source, output = _paths(source, output, ".docx")
    replacements = _word_replacements(replacements)
    from office_session import word_session

    with TemporaryDirectory(dir=output.parent) as temp:
        temp = Path(temp)
        staged = temp / source.name
        com_saved = temp / "word-com-saved.docx"
        shutil.copy2(source, staged)
        with word_session() as app:
            document = app.Documents.Open(
                str(staged), ReadOnly=False, AddToRecentFiles=False, Visible=False
            )
            counts = {}
            try:
                for row in replacements:
                    counts[row["find"]] = _word_find(document, row["find"], row["replace"])
                if update_fields:
                    try:
                        document.Fields.Update()
                    except Exception:
                        pass
                document.SaveAs2(str(com_saved), FileFormat=16, AddToRecentFiles=False)
            finally:
                document.Close(SaveChanges=False)
                del document
            write(com_saved.read_bytes(), output, source=source)
            from delivery_check import audit

            delivery = audit(output)
            reopened = app.Documents.Open(
                str(output), ReadOnly=True, AddToRecentFiles=False, Visible=False
            )
            try:
                text = _word_text(reopened)
                for row in replacements:
                    if row["find"] in text or (
                        row["replace"] and row["replace"] not in text
                    ):
                        raise ValueError(
                            f"Word verification failed for {row['find']!r}"
                        )
            finally:
                reopened.Close(SaveChanges=False)
                del reopened
            app = None
    return {
        "output": str(output),
        "replacements": counts,
        "reopened": True,
        "delivery_review": delivery["review"],
    }


def _excel_value_equal(actual, expected):
    if isinstance(expected, float) and isinstance(actual, (int, float)):
        return abs(float(actual) - expected) <= max(1e-12, abs(expected) * 1e-10)
    return actual == expected


def _excel_sheet(book, name):
    try:
        return book.Worksheets(name)
    except Exception as error:
        raise ValueError(f"Excel worksheet not found: {name}") from error


def _verify_excel(book, updates):
    for row in updates:
        cell = _excel_sheet(book, row["sheet"]).Range(row["cell"])
        if "formula" in row:
            actual = str(cell.Formula)
            expected = row["formula"]
            if not expected.startswith("="):
                expected = "=" + expected
            if actual != expected:
                raise ValueError(
                    f"Excel verification failed for {row['sheet']}!{row['cell']}: "
                    f"formula {actual!r} != {expected!r}"
                )
        elif not _excel_value_equal(cell.Value2, row["value"]):
            raise ValueError(
                f"Excel verification failed for {row['sheet']}!{row['cell']}: "
                f"value {cell.Value2!r} != {row['value']!r}"
            )


def edit_excel(source, output, updates, *, recalculate=True):
    """Update cells or formulas in a private Excel session and verify after reopen."""
    source, output = _paths(source, output, ".xlsx")
    updates = _excel_updates(updates)
    from office_session import excel_session

    with TemporaryDirectory(dir=output.parent) as temp:
        temp = Path(temp)
        staged = temp / source.name
        com_saved = temp / "excel-com-saved.xlsx"
        shutil.copy2(source, staged)
        with excel_session() as app:
            book = app.Workbooks.Open(
                str(staged), UpdateLinks=0, ReadOnly=False, AddToMru=False
            )
            try:
                for row in updates:
                    cell = _excel_sheet(book, row["sheet"]).Range(row["cell"])
                    if "formula" in row:
                        formula = row["formula"]
                        cell.Formula = formula if formula.startswith("=") else "=" + formula
                    else:
                        cell.Value = row["value"]
                if recalculate:
                    try:
                        app.CalculateFullRebuild()
                    except Exception:
                        try:
                            app.CalculateFull()
                        except Exception:
                            app.Calculate()
                book.SaveAs(str(com_saved), FileFormat=51, AddToMru=False)
            finally:
                book.Close(SaveChanges=False)
                try:
                    del cell
                except UnboundLocalError:
                    pass
                del book
            write(com_saved.read_bytes(), output, source=source)
            from delivery_check import audit

            delivery = audit(output)
            reopened = app.Workbooks.Open(
                str(output), UpdateLinks=0, ReadOnly=True, AddToMru=False
            )
            try:
                _verify_excel(reopened, updates)
            finally:
                reopened.Close(SaveChanges=False)
                del reopened
            app = None
    return {
        "output": str(output),
        "updates": len(updates),
        "reopened": True,
        "delivery_review": delivery["review"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="kind", required=True)
    text = sub.add_parser("text", help="Scan or replace literal text in DOCX/PPTX")
    text.add_argument("source", type=Path)
    text.add_argument("request", type=Path)
    text.add_argument("--output", type=Path, help="Write a new copy. Omit to scan.")
    word = sub.add_parser("word")
    word.add_argument("source", type=Path)
    word.add_argument("output", type=Path)
    word.add_argument("request", type=Path, help="JSON list or {replacements:[...]}")
    word.add_argument("--no-update-fields", action="store_true")
    excel = sub.add_parser("excel")
    excel.add_argument("source", type=Path)
    excel.add_argument("output", type=Path)
    excel.add_argument("request", type=Path, help="JSON list or {updates:[...]}")
    excel.add_argument("--no-recalculate", action="store_true")
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8-sig"))
    if args.kind == "text":
        from office_text import edit_text

        result = edit_text(
            args.source, request, args.output, base=args.request.resolve().parent
        )
    elif args.kind == "word":
        rows = request.get("replacements") if isinstance(request, dict) else request
        result = edit_word(
            args.source, args.output, rows, update_fields=not args.no_update_fields
        )
    else:
        rows = request.get("updates") if isinstance(request, dict) else request
        result = edit_excel(
            args.source, args.output, rows, recalculate=not args.no_recalculate
        )
    print(
        json.dumps(
            result, ensure_ascii=False, indent=None if args.kind == "text" else 2
        )
    )


if __name__ == "__main__":
    main()
