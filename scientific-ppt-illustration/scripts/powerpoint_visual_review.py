# SPDX-License-Identifier: MIT
"""Review a private PowerPoint roundtrip and retain reopened slide previews."""
from __future__ import annotations

import argparse
import json
from hashlib import sha256
from shutil import copyfile
from pathlib import Path
from tempfile import TemporaryDirectory


def _snapshot(deck):
    # Keep COM references inside this frame, away from private-host teardown.
    rows = []
    for slide in deck.Slides:
        shapes = slide.Shapes
        types = [int(shapes(i).Type) for i in range(1, shapes.Count + 1)]
        rows.append({"shape_count": len(types), "shape_types": types})
    return rows


def _roundtrip(app, source, saved, folder, result):
    from PIL import Image
    result["powerpoint_version"] = str(app.Version)
    result["powerpoint_reopen"] = result["native_reopen"] = "fail"
    deck = app.Presentations.Open(str(source), True, False, False)
    try:
        before = _snapshot(deck)
        deck.SaveCopyAs(str(saved), 24)
    finally:
        deck.Close()
        del deck
    deck = app.Presentations.Open(str(saved), True, False, False)
    try:
        after = _snapshot(deck)
        for stage, rows in (("before", before), ("after", after)):
            result["slides_" + stage] = rows
            result["page_count_" + stage] = len(rows)
            result["object_count_" + stage] = sum(row["shape_count"] for row in rows)
        if not before or before != after:
            raise ValueError("PowerPoint reopen changed slide or object inventory")
        result["powerpoint_reopen"] = result["native_reopen"] = "pass"
        result["visual_export"] = "fail"
        widths = result.pop("_widths", {})
        # A per-page width map is an explicit scope (figure synchronization).
        # Do not export unrelated pages, including via a whole-deck PDF.
        if any(type(i) is not int or not 1 <= i <= len(after) for i in widths):
            raise ValueError("Selected slide is not in the saved deck")
        for i in sorted(widths) if widths else range(1, len(after) + 1):
            width = widths.get(i, 1800)
            height = max(1, round(width * deck.PageSetup.SlideHeight / deck.PageSetup.SlideWidth))
            png = folder / f"page-{i}.png"
            deck.Slides(i).Export(str(png), "PNG", width, height)
            with Image.open(png) as image:
                image.load()
                if image.size != (width, height):
                    raise ValueError("Unexpected slide export dimensions")
            result["pages"].append(png.name)
        result["visual_export"] = "pass"
        if widths:
            result["pdf_export"] = "not_requested"
            return
        # ppSaveAsPDF avoids optional PrintRange marshalling in pywin32.
        pdf = folder / "visual-export.pdf"
        result["pdf_export"] = "fail"
        deck.SaveCopyAs(str(pdf), 32)
        payload = pdf.read_bytes()
        if not payload.startswith(b"%PDF-") or b"%%EOF" not in payload[-1024:]:
            raise ValueError("Invalid PowerPoint PDF export")
        result["pdf_export"] = "pass"
        # Hide only managed overlays on the private, already saved review copy.
        # Neither the caller's file nor a user-owned PowerPoint instance is edited.
        isolate = result.pop("_isolate", ())
        if isolate:
            slide = None
            try:
                slide = deck.Slides(1)
                for name in isolate:
                    slide.Shapes.Item(name).Visible = 0
                slide.Export(str(folder.parent / "underlay.png"), "PNG", width, height)
                result["underlay_export"] = "pass"
            except Exception as error:
                result["underlay_error"] = str(error)
            finally:
                deck.Saved = True
                del slide
    finally:
        deck.Close()
        del deck


def review(path, output_dir=None, *, refinement=None, isolate=(), _owned_app=None, page_widths=None):
    from contextlib import nullcontext

    from office_session import powerpoint_session
    from render_pptx import _publish, _require_empty

    path = Path(path).resolve()
    folder = Path(output_dir).resolve() if output_dir else path.with_name(path.stem + "-review")
    result = dict(file=str(path), host="Windows PowerPoint", powerpoint_reopen="not_run",
                  native_reopen="not_run", visual_export="not_run", pdf_export="not_run",
                  visual_inspection="manual_required", pages=[], cleanup="not_run")
    try:
        if not path.is_file() or path.suffix.lower() != ".pptx":
            raise ValueError("Supply an existing PPTX")
        _require_empty(folder)
        folder.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=folder.parent) as tmp:
            source = Path(tmp) / "source.pptx"
            copyfile(path, source)
            result["source_sha256"] = sha256(source.read_bytes()).hexdigest()
            stage = Path(tmp) / "exports"
            stage.mkdir()
            selected = None
            if page_widths:
                if isolate or refinement or any(type(v) is not int or not 1 <= v <= 12000 for v in page_widths.values()):
                    raise ValueError("Invalid per-slide export widths")
                result["_widths"] = dict(page_widths)
            if isolate:
                result["_isolate"] = tuple(isolate)
            with (powerpoint_session() if _owned_app is None else nullcontext(_owned_app)) as app:
                try:
                    _roundtrip(app, source, Path(tmp) / "saved.pptx", stage, result)
                except Exception as error:
                    result["error"] = str(error)
                result.pop("_isolate", None)
                if refinement and result["pdf_export"] == "pass":
                    # The optional second pass uses the same isolated host and a new file.
                    candidate = Path(tmp) / "candidate.pptx"
                    alternate = Path(tmp) / "alternate"
                    revised = dict(result, pages=[], pdf_export="not_run", visual_export="not_run")

                    def render(deck):
                        alternate.mkdir()
                        _roundtrip(app, deck, Path(tmp) / "reopened.pptx", alternate, revised)
                        return alternate / "page-1.png"

                    try:
                        if refinement(source, stage / "page-1.png", candidate, render):
                            if revised["pdf_export"] != "pass" or revised["slides_after"] != result["slides_after"]:
                                raise ValueError("Revised export or inventory not confirmed")
                            selected = candidate
                            stage = alternate
                            result = revised
                    except Exception as error:
                        result["refinement_error"] = str(error)
                result["cleanup"] = "fail"
            result["cleanup"] = "pass" if _owned_app is None else "managed_by_caller"
            if result["source_sha256"] != sha256(path.read_bytes()).hexdigest():
                raise ValueError("Deck changed during review")
            if result["visual_export"] == "pass":
                if selected:
                    # Publish a sibling in the new export folder. Never overwrite the input deck.
                    result["refined_sha256"] = sha256(selected.read_bytes()).hexdigest()
                    copyfile(selected, stage / "refined.pptx")
                _publish(stage, folder)
                result["output_dir"] = str(folder)
    except Exception as error:
        result["error"] = str(error)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pptx', type=Path)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    if args.out and args.out.exists():
        parser.error("Choose a new report file")
    result = review(args.pptx, args.output_dir)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with args.out.open('x', encoding='utf-8') as stream:
            stream.write(text + '\n')
    print(text)
    return int('error' in result or result['pdf_export'] != 'pass')


if __name__ == '__main__':
    raise SystemExit(main())
