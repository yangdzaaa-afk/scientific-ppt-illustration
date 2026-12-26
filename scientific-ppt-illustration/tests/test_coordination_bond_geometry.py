# SPDX-License-Identifier: MIT
"""Read actual authored coordination marks, not just their names and counts."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Mm
import pytest

K = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(K / 'scripts'))
from edit_native import N
from organic_biomolecules import verify_coordination
from scientific_ppt import run_request

DRAW = '绘制桥联配体和配位几何示意图'
CIS = '把第1页的顺式 Pt 配位组整体向右移动 1 mm，反式保持不变'
FAC = '把第2页的面式 Co 配位组整体向上移动 1 mm，经式保持不变'


def controls():
    gallery = json.loads((K / 'examples/coordination-bridges.json').read_text(encoding='utf-8'))
    square = {'kind': 'biomolecules', 'view': 'coordination', 'title': 'Two idealized Pt isomers',
              'entries': [{'centre': 'Pt', 'geometry': 'square_planar', 'charge': -2,
                           'ligands': sites, 'stereochemistry': tag} for tag, sites in [
                  ('cis', ['Br', 'Br', 'Cl', 'Cl']), ('trans', ['Br', 'Cl', 'Br', 'Cl'])]]}
    return {'style': 'journal', 'pages': [square, gallery['pages'][2]]}


@pytest.fixture(scope='module')
def source(tmp_path_factory):
    root = tmp_path_factory.mktemp('coord-marks')
    spec = root / 'declared.json'
    spec.write_text(json.dumps(controls(), ensure_ascii=False), encoding='utf-8')
    src = root / 'source.pptx'
    assert run_request(DRAW, sources=[spec], destination=src)['status'] == 'succeeded'
    return src


def mutate(doc, case):
    octa = case in ('wedge-tip', 'hatch-double', 'reorder-hatches', 'hollow', 'duplicate-triangle')
    grp = [g for g in doc.slides[int(octa)].shapes if hasattr(g, 'shapes')][0]
    marks = list(grp.shapes)
    line = next((s for s in marks if s.name == 'Site 1'), None)
    wedge = next((s for s in marks if s.name == 'Site 4 toward'), None)
    hatches = [s for s in marks if s.name == 'Site 2 away']
    if case == 'loose':
        line.left += Mm(8)  # Identical count, path coordinates, metadata and labels.
    elif case == 'collapse':
        pts = line._element.xpath('.//a:path/*/a:pt')
        pts[-1].set('y', pts[0].get('y'))  # Same xfrm and correct name, zero-length path.
    elif case == 'wedge-tip':
        path = wedge._element.xpath('.//a:path')[0]
        for pt in path.xpath('./*/a:pt'):  # Same triangle bounding box, broad end now at metal.
            for k, extent in [('x', 'w'), ('y', 'h')]:
                pt.set(k, str(int(path.get(extent)) - int(pt.get(k))))
    elif case == 'hatch-double':
        a, b = hatches[:2]
        b._element.replace(b._element.spPr, deepcopy(a._element.spPr))
    elif case == 'hollow':
        wedge._element.spPr.xpath('./a:solidFill')[0].tag = qn('a:noFill')
    elif case == 'path-suppressed':
        line._element.xpath('.//a:path')[0].set('stroke', 'false')
    elif case == 'transparent':
        color = line._element.spPr.xpath('./a:ln/a:solidFill/*')[0]
        E.SubElement(color, qn('a:alpha'), val='0')
    elif case == 'hidden':
        line._element.xpath('./p:nvSpPr/p:cNvPr')[0].set('hidden', '1')
    elif case == 'arrowhead':
        E.SubElement(line._element.spPr.xpath('./a:ln')[0], qn('a:tailEnd'), type='triangle')
    elif case == 'dashed':
        E.SubElement(line._element.spPr.xpath('./a:ln')[0], qn('a:prstDash'), val='dash')
    elif case == 'rotate':
        line.rotation = 37
    elif case == 'group-scale':
        grp.width += Mm(2)
    elif case == 'extra':
        line._element.addnext(deepcopy(line._element))
        nv = line._element.getnext().find('.//' + qn('p:cNvPr'))
        nv.set('id', '5000'); nv.set('name', 'unassigned visible bond')
    elif case == 'duplicate-triangle':
        extra = deepcopy(wedge._element)
        extra.find('.//' + qn('p:cNvPr')).set('id', '5000')
        wedge._element.addnext(extra)
    elif case == 'missing':
        line._element.getparent().remove(line._element)
    elif case == 'swap-names':
        other = next(s for s in marks if s.name == 'Site 2')
        line.name, other.name = other.name, line.name
    elif case == 'reorder-hatches':
        hatches[0]._element.addprevious(hatches[-1]._element)
    elif case == 'recolor':
        line._element.spPr.xpath('./a:ln/a:solidFill/a:srgbClr')[0].set('val', 'B44A30')
    else:
        raise AssertionError(case)
    return FAC if octa else CIS


BAD = ['loose', 'collapse', 'wedge-tip', 'hatch-double', 'hollow', 'path-suppressed',
       'transparent', 'hidden', 'rotate', 'group-scale', 'extra', 'duplicate-triangle',
       'missing', 'swap-names', 'arrowhead', 'dashed']


@pytest.mark.parametrize('case', BAD)
def test_refuse_changed_or_unsupported_marks(source, tmp_path, case):
    doc = Presentation(source)
    request = mutate(doc, case)
    changed = tmp_path / 'input.pptx'
    doc.save(changed)
    initial = sha256(changed.read_bytes()).digest()
    with pytest.raises(ValueError):
        verify_coordination(changed, controls()['pages'])
    out = tmp_path / 'never.pptx'
    result = run_request(request, sources=[changed], destination=out)
    assert result['status'] == 'needs_input' and not out.exists()
    assert sha256(changed.read_bytes()).digest() == initial


@pytest.mark.parametrize('case', ['reorder-hatches', 'recolor'])
def test_appearance_only_and_rigid_move(source, tmp_path, case):
    doc = Presentation(source)
    request = mutate(doc, case)
    index = 2 if request == FAC else 1
    before = tmp_path / 'before.pptx'; doc.save(before)
    out = tmp_path / 'after.pptx'
    assert verify_coordination(before, controls()['pages']) == [2, 2]
    assert run_request(request, sources=[before], destination=out)['status'] == 'succeeded'
    assert verify_coordination(out, controls()['pages']) == [2, 2]
    with ZipFile(before) as a, ZipFile(out) as b:
        assert not any(n.startswith(('ppt/media/', 'ppt/embeddings/')) for n in b.namelist())
        for n in a.namelist():
            if n.startswith('ppt/slides/') and n != f'ppt/slides/slide{index}.xml':
                assert a.read(n) == b.read(n)
        name = f'ppt/slides/slide{index}.xml'
        old, new = [E.fromstring(z.read(name)) for z in (a, b)]
        old_off, new_off = [r.xpath('.//p:spTree/p:grpSp[1]/p:grpSpPr/a:xfrm/a:off', namespaces=N)[0]
                            for r in (old, new)]
        assert tuple(int(new_off.get(v)) - int(old_off.get(v)) for v in ('x', 'y')) == (
            (0, -36000) if request == FAC else (36000, 0))
        new_off.attrib.update(old_off.attrib)
        assert E.tostring(old, method='c14n') == E.tostring(new, method='c14n')


def test_explicit_style_edit_does_not_certify_identity(source, tmp_path):
    doc = Presentation(source)
    mutate(doc, 'loose')
    line = next(s for s in doc.slides[0].shapes[1].shapes if s.name == 'Site 1')
    damaged = tmp_path / 'detached.pptx'; doc.save(damaged)
    out = tmp_path / 'explicit.pptx'
    edit = {'slide': 1, 'shape_id': line.shape_id, 'line_rgb': 'B44A30'}
    assert run_request('这份 PPT 只改颜色', sources=[damaged], destination=out,
                       operations=[edit])['status'] == 'succeeded'
    with ZipFile(damaged) as a, ZipFile(out) as b:
        k = 'ppt/slides/slide1.xml'
        old, new = [E.fromstring(z.read(k)) for z in (a, b)]
        xp = f'.//p:sp[p:nvSpPr/p:cNvPr[@id="{line.shape_id}"]]/p:spPr/a:ln/a:solidFill/a:srgbClr'
        old_rgb, new_rgb = [r.xpath(xp, namespaces=N)[0] for r in (old, new)]
        assert new_rgb.get('val') == 'B44A30'
        new_rgb.set('val', old_rgb.get('val'))
        assert E.tostring(old, method='c14n') == E.tostring(new, method='c14n')
    with pytest.raises(ValueError):
        verify_coordination(out, controls()['pages'])
