# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
from docx import Document
from pptx import Presentation
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from manuscript_visual_semantics import analyze

def test_joint_manuscript_caption_and_figure_semantics(tmp_path):
    doc = Document()
    doc.add_paragraph('Figure 3. Cu and H₂ reference signals. (a) structure (b) performance.')
    doc.add_paragraph('CO2 reduction on TiO2/Ti.')
    doc.save(tmp_path / 'article.docx')
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, 100, 100).text_frame.text = 'Figure 3 Cu H₂'
    deck.save(tmp_path / 'figure.pptx')
    result = analyze(tmp_path / 'article.docx', figure=tmp_path / 'figure.pptx')
    assert {row['id'] for row in result['entities']} == {'H₂', 'Cu', 'CO₂', 'TiO₂/Ti'}
    assert result['figure_mentions'][0]['panels'] == ['a', 'b']
    assert result['figure_slides'][0]['figure_mentions'] == ['Figure 3']
    assert 'performance' in [row['role'] for row in result['scientific_storyline']['roles']]
    assert result['palette_decisions']
