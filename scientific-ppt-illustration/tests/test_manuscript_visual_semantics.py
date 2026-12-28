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

def test_microscopy_role_needs_a_technique_not_an_ordinary_word(tmp_path):
    doc = Document()
    rows = [
        'Figure 1. The housing system records the temperature.',
        'A system assembly and items from stemmed vessels were compared.',
        '用TEM观察；FESEM images and HAADF–STEM/EDS were also acquired.',
        'HRTEM reveals the lattice; SEM images agree.',
        'Synthetic demonstration | CC0 1.0 | No external measurement.',
        'Licensed under CC0. The independently named sample CC0 and Cu foil were tested.',
    ]
    for row in rows: doc.add_paragraph(row)
    path = tmp_path / 'materials.docx'; doc.save(path)
    report = analyze(path)
    structure, = [r for r in report['scientific_storyline']['roles'] if r['role']=='structure']
    assert [r['paragraph'] for r in structure['evidence_sources']] == [3,4]
    cc, = [r for r in report['entities'] if r['id']=='CC0']
    assert cc['occurrences']==[{'kind':'manuscript','paragraph':6}]
    assert any(r['id']=='Cu foil' for r in report['entities'])

def test_license_annotation_does_not_erase_an_unrelated_sample_label():
    from manuscript_visual_semantics import _entities
    assert _entities('授权：CC0 1.0；样品 CC0 与 CuO。') == {'CC0':['CC0'], 'CuO':['CuO']}
    assert _entities('Data: CC0 1.0 Universal; CuO.') == {'CuO':['CuO']}

def test_plural_techniques_and_explicit_homonyms():
    from manuscript_visual_semantics import _roles
    for text in ('Images were acquired on two SEMs.', 'TEMs produced these images.', 'STEM', '用stem成像', 'FE-SEM/EDS'):
        assert 'structure' in _roles(text), text
    for text in ('Mean ± SEM', 'mean +/- SEM', '均值标准误（SEM）', 'standard error of the mean (SEM)',
                 'SEM (standard error of the mean)', 'Images of stem cells', 'The plant stem grew.', 'STEM education'):
        assert 'structure' not in _roles(text), text
    assert 'structure' in _roles('Mean ± SEM; SEM micrographs show the surface.')

def test_explicit_attribution_is_not_a_material_occurrence():
    from manuscript_visual_semantics import _entities
    for text in ('SPDX-License-Identifier: CC0-1.0.', 'released under Creative Commons CC0 1.0.',
                 '声明：CC0 1.0 Universal。'):
        assert not _entities(text), text
    assert _entities('Sample CC0 was imaged. SPDX-License-Identifier: CC0-1.0.') == {'CC0':['CC0']}
