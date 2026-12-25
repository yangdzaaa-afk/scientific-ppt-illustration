# SPDX-License-Identifier: MIT
"""Editable page-space linear gradient evidence and conservative boundaries."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from pptx_primitives import page_linear_gradient
from scientific_ppt import run_request
from scene_compiler import SceneCompiler


def _rect(name, x, w, y=20, h=70):
    return {'id': name, 'type': 'rect', 'geometry': {'x': x, 'y': y, 'width': w, 'height': h}}


def _field():
    return {'stops': [[0, '002266', 100], [45, '55AAC0', 100], [100, 'FFFFCC', 100]],
            'page_linear': {'start': [20, 0], 'end': [220, 0]}}


def _scene(objects, fill=None):
    return {'schema_version': 1, 'page': {'width': 300, 'height': 150},
            'style': {'fill': _field() if fill is None else fill, 'stroke': None}, 'objects': objects}


def _stops(shape):
    return [(int(n.get('pos')), n[0].get('val')) for n in shape._element.xpath('.//a:gs')]


def test_same_page_field_across_unequal_native_shapes_and_group_transform(tmp_path):
    root = _rect('first', 20, 80)
    group = {'id': 'tile-group', 'type': 'group', 'transform': {'translate': [100, 20], 'scale': 2},
             'children': [_rect('second', 0, 60, y=0, h=35)]}
    scene = _scene([root, group])
    source = tmp_path / 'scene.json'
    source.write_text(json.dumps(scene))
    original = source.read_bytes()
    out = tmp_path / 'result.pptx'
    state = run_request('用场景 JSON 编译出可编辑 PPTX', sources=[source], destination=out)
    assert state['status'] == 'succeeded' and source.read_bytes() == original
    first, g = Presentation(out).slides[0].shapes
    second, = g.shapes
    assert _stops(first) == [(0, '002266'), (100000, '4C9BB6')]
    assert _stops(second)[0] == (0, '4C9BB6')
    assert _stops(second)[-1] == (100000, 'FFFFCC')
    assert _stops(second)[1] == (8333, '55AAC0')
    assert not first._element.xpath('.//a:blip') and not second._element.xpath('.//a:blip')


def test_reverse_vertical_field_and_constant_extension():
    local = page_linear_gradient([(0, '000000', 0), (100, 'FFFFFF', 100)],
                                 start=(0, 100), end=(0, 0), bounds=(0, -20, 40, 50))
    assert local['angle'] == 90
    assert [row[0] for row in local['stops']] == pytest.approx([0., 100 * 20 / 70, 100.])
    assert [row[1:] for row in local['stops']] == [('FFFFFF', 100.), ('FFFFFF', 100.), ('808080', 50.)]


@pytest.mark.parametrize('field', [
    {'stops': [[0, 'FFFFFF', 100], [100, '000000', 100]], 'page_linear': {'start': [0, 0], 'end': [1, 1]}},
    {'stops': [[0, 'accent1', 100], [100, '000000', 100]], 'page_linear': {'start': [0, 0], 'end': [100, 0]}},
    {'stops': [[0, 'FFFFFF', 100], [0, '000000', 100]], 'page_linear': {'start': [0, 0], 'end': [100, 0]}},
    {'stops': [[0, 'FFFFFF', 100], [100, '000000', 100]], 'page_linear': {'start': [0, 0], 'end': [100, 0]}, 'angle': 90},
])
def test_unsupported_page_field_fails_before_delivery(tmp_path, field):
    src = tmp_path / 'scene.json'
    src.write_text(json.dumps(_scene([_rect('tile', 20, 80)], field)))
    before = src.read_bytes()
    out = tmp_path / 'out.pptx'
    state = run_request('用场景 JSON 编译出可编辑 PPTX', sources=[src], destination=out)
    assert state['status'] == 'failed' and not out.exists() and src.read_bytes() == before


def test_page_field_is_not_silently_used_on_unsupported_3d_or_generic_adapter():
    body = {**_rect('tile', 20, 80), 'native3d': {'depth': 4}}
    with pytest.raises(ValueError, match='simple native 2D'):
        SceneCompiler().compile(_scene([body]))
    text = {'id': 'text', 'type': 'text', 'geometry': {'x': 20, 'y': 10, 'width': 100, 'height': 30, 'text': 'a'}}
    with pytest.raises(ValueError, match='simple native 2D'):
        SceneCompiler().compile(_scene([text]))


def test_rendered_tiles_match_one_continuous_field_not_local_repeated_gradient(tmp_path):
    soffice = shutil.which('soffice') or shutil.which('libreoffice')
    if not soffice:
        pytest.skip('LibreOffice rendering host unavailable')
    fitz = pytest.importorskip('fitz')
    np = pytest.importorskip('numpy')
    tiles = [_rect('first', 20, 80), _rect('second', 100, 120)]
    inputs = {'whole': _scene([_rect('whole', 20, 200)]), 'tiled': _scene(tiles),
              'local': _scene(tiles, {'stops': _field()['stops'], 'angle': 0})}
    files = []
    for name, scene in inputs.items():
        f = tmp_path / (name + '.pptx')
        SceneCompiler().compile(scene).canvas.save(f)
        files.append(f)
    subprocess.run([soffice, '-env:UserInstallation=' + (tmp_path/'profile').as_uri(), '--headless',
                    '--convert-to', 'pdf', '--outdir', str(tmp_path), *map(str, files)],
                   check=True, timeout=90, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    def pixels(name):
        with fitz.open(tmp_path / (name + '.pdf')) as pdf:
            p = pdf[0].get_pixmap(matrix=fitz.Matrix(1.25,1.25), alpha=False)
            return np.frombuffer(p.samples, dtype=np.uint8).reshape(p.height,p.width,3)[25:85,22:218].astype(int)
    whole, tiled, local = [pixels(n) for n in ('whole','tiled','local')]
    assert np.mean(np.abs(tiled-whole)) < 2.0
    assert np.max(np.abs(tiled-whole)) <= 8
    assert np.mean(np.abs(local-whole)) > 20.0


def test_reverse_vertical_render_remains_consistent_after_group_transform(tmp_path):
    soffice = shutil.which('soffice') or shutil.which('libreoffice')
    if not soffice:
        pytest.skip('LibreOffice rendering host unavailable')
    fitz = pytest.importorskip('fitz')
    np = pytest.importorskip('numpy')
    field = {'stops': [[0, '002266', 70], [50, '55AAC0', 70], [100, 'FFFFCC', 70]],
             'page_linear': {'start': [0, 130], 'end': [0, 20]}}
    group = {'id': 'group', 'type': 'group', 'transform': {'translate': [20, 60], 'scale': 2},
             'children': [_rect('second', 0, 75, y=0, h=35)]}
    inputs = {'whole': _scene([_rect('whole', 20, 150, y=20, h=110)], field),
              'tiled': _scene([_rect('first', 20, 150, y=20, h=40), group], field)}
    files = []
    for name, scene in inputs.items():
        f = tmp_path / (name + '.pptx')
        SceneCompiler().compile(scene).canvas.save(f)
        files.append(f)
    subprocess.run([soffice, '-env:UserInstallation=' + (tmp_path/'profile').as_uri(), '--headless',
                    '--convert-to', 'pdf', '--outdir', str(tmp_path), *map(str, files)],
                   check=True, timeout=90, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    def pixels(name):
        with fitz.open(tmp_path/(name+'.pdf')) as pdf:
            p=pdf[0].get_pixmap(matrix=fitz.Matrix(1.25,1.25), alpha=False)
            return np.frombuffer(p.samples,dtype=np.uint8).reshape(p.height,p.width,3).astype(int)
    a=np.abs(pixels('tiled')[22:128,23:167]-pixels('whole')[22:128,23:167])
    # Native translucent shapes can have a subpixel antialias seam at their
    # independent edges. Check the whole interior plus a separately bounded seam.
    interior=np.concatenate((a[:35],a[41:]))
    assert interior.mean() < 2 and interior.max() <= 8
    assert a.mean() < 3
