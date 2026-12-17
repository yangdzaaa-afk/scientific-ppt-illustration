# SPDX-License-Identifier: MIT
"""Produce a standalone six-object Windows interoperability sample."""

import argparse
from io import BytesIO
from pathlib import Path
import sys

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from chemdraw_ole import add_chemdraw
from check_chemdraw import inspect_presentation
from chemistry import formula_runs

MOLECULES = (
    ('Vanillin', 'COc1cc(C=O)ccc1O'),
    ('Caffeine', 'Cn1c(=O)c2c(ncn2C)n(C)c1=O'),
    ('Glycine zwitterion', '[NH3+]CC(=O)[O-]'),
    ('(S)-Lactic acid', 'C[C@H](O)C(=O)O'),
    ('(R)-Lactic acid', 'C[C@@H](O)C(=O)O'),
    ('Acetonitrile-2-^{13}C', '[13CH3]C#N'),
)


def build():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(900), Pt(510)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for i, (label, smiles) in enumerate(MOLECULES):
        x, y = 25 + (i % 3)*290, 20 + (i // 3)*237
        parts = formula_runs(label, auto_subscripts=False)
        add_chemdraw(slide, ''.join(r.text for r in parts), smiles, (x+12, y, 246, 169))
        caption = slide.shapes.add_textbox(Pt(x), Pt(y+175), Pt(270), Pt(32))
        caption.name = f'Caption {i+1}'
        frame = caption.text_frame
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        paragraph = frame.paragraphs[0]
        paragraph.alignment = PP_ALIGN.CENTER
        prefix = formula_runs(f'({chr(97+i)})   ')
        for part in prefix + parts:
            run = paragraph.add_run()
            run.text = part.text
            run.font.name = 'Arial'
            run.font.size = Pt(16)
            run.font.color.rgb = RGBColor.from_string('087E82' if part in prefix else '1E344B')
            if part.baseline is not None:
                run._r.get_or_add_rPr().set('baseline', str(part.baseline))
    result = BytesIO()
    prs.save(result)
    result.seek(0)
    checked = inspect_presentation(result)
    if [item['smiles'] for item in checked.values()] != [s for _, s in MOLECULES]:
        raise ValueError('source / saved drawing mismatch')
    return result.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    path = parser.parse_args().output
    data = build()
    with path.open('xb') as saved:
        saved.write(data)
