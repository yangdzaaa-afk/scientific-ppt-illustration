# SPDX-License-Identifier: MIT
"""PowerPoint-hosted reopen and export review.

The review uses the project's isolated COM session. It never attaches to or
closes a user's existing PowerPoint instance. PDF export proves host export,
while visual inspection remains explicitly manual unless a reviewer confirms
it through the command line.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory


def _shape_count(presentation):
    return sum(int(slide.Shapes.Count) for slide in presentation.Slides)


def _slide_snapshot(presentation):
    result = []
    for slide in presentation.Slides:
        types = []
        for index in range(1, int(slide.Shapes.Count) + 1):
            try:
                shape = slide.Shapes(index)
                types.append(str(shape.Type))
            except Exception:
                types.append('unreadable')
        result.append({'shape_count': len(types), 'shape_types': types})
    return result


def review(path, output_dir=None, *, confirm_visual=False):
    path = Path(path).resolve()
    result = {
        'file': str(path),
        'host': 'Windows PowerPoint',
        'powerpoint_reopen': 'not_run',
        'native_reopen': 'not_run',
        'visual_export': 'not_run',
        'visual_inspection': 'confirmed' if confirm_visual else 'manual_required',
        'limitations': [
            'COM reopen and PDF export do not prove scientific correctness',
            'Visual inspection is manual unless explicitly confirmed',
            'Windows PowerPoint results are not generalized to macOS, Linux or WPS',
        ],
    }
    if not path.is_file():
        result['error'] = f'PPTX not found: {path}'
        return result
    try:
        from office_session import powerpoint_session
    except Exception as error:
        result['error'] = f'PowerPoint session unavailable: {error}'
        return result
    temporary = output_dir is None
    folder_context = TemporaryDirectory() if temporary else None
    try:
        folder = Path(folder_context.name) if folder_context else Path(output_dir)
        folder.mkdir(parents=True, exist_ok=True)
        copy_path = folder / 'reopened-copy.pptx'
        pdf_path = folder / 'visual-export.pdf'
        with powerpoint_session() as app:
            original = app.Presentations.Open(str(path), True, False, False)
            try:
                before_pages = int(original.Slides.Count)
                before_objects = _shape_count(original)
                before_snapshot = _slide_snapshot(original)
                original.SaveCopyAs(str(copy_path))
            finally:
                original.Close()
            reopened = app.Presentations.Open(str(copy_path), True, False, False)
            try:
                after_pages = int(reopened.Slides.Count)
                after_objects = _shape_count(reopened)
                after_snapshot = _slide_snapshot(reopened)
                result.update({
                    'page_count_before': before_pages,
                    'page_count_after': after_pages,
                    'object_count_before': before_objects,
                    'object_count_after': after_objects,
                    'slides_before': before_snapshot,
                    'slides_after': after_snapshot,
                })
                if (before_pages != after_pages or before_objects != after_objects or
                        before_snapshot != after_snapshot):
                    result['error'] = 'PowerPoint reopen changed page or object inventory'
                else:
                    result['powerpoint_reopen'] = 'pass'
                    result['native_reopen'] = 'pass'
                try:
                    # ppFixedFormatTypePDF = 2. Exporting the reopened copy
                    # exercises the host's actual layout and font resolution.
                    reopened.ExportAsFixedFormat(str(pdf_path), 2)
                    if pdf_path.is_file() and pdf_path.stat().st_size > 0:
                        result['visual_export'] = 'pass'
                    else:
                        result['visual_export'] = 'fail'
                except Exception as error:
                    result['visual_export'] = 'fail'
                    result['export_error'] = str(error)
            finally:
                reopened.Close()
    except Exception as error:
        result['error'] = str(error)
        # Preserve a completed reopen result when only export or host cleanup
        # failed. The caller must be able to distinguish those stages.
    finally:
        if folder_context:
            folder_context.cleanup()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pptx', type=Path)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--confirm-visual', action='store_true',
                        help='record that a human reviewed the exported appearance')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    result = review(args.pptx, args.output_dir, confirm_visual=args.confirm_visual)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text + '\n', encoding='utf-8')
    print(text)
    return 0 if result.get('powerpoint_reopen') == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
