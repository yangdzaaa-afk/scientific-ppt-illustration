# SPDX-License-Identifier: MIT
"""Formal electron-pair destinations in real, editable metal-event drawings."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from pptx import Presentation
import pytest
from rdkit import Chem

K = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(K / "scripts"))
from check_chemdraw import inspect_presentation
from edit_native import _identity, _metadata
from organic_events import compile_events
from organic_links import KEY
from scientific_ppt import run_request

Q = "按作者给出的反应物、产物和箭头绘制有机反应机理图，保留原生电子箭头和可编辑分子结构"
CDX = pytest.mark.skipif(not getattr(Chem, "HasChemDrawCDXSupport", lambda: False)(), reason="CDX required")


def mol(name, smiles):
    return {"id": name, "smiles": smiles}


def ref(name, i, field='atom'):
    return {"mol": name, field: i}


def inverse():
    free, substrate, bound = 'P->[Pd]<-P', 'CCCl', 'CC[Pd](Cl)(<-P)<-P'
    return {'kind': 'mechanism', 'title': 'Formal addition and elimination', 'steps': [
        {'label': 'Oxidative addition', 'reactants': [mol('pall', free), mol('rx', substrate)],
         'products': [mol('adduct', bound)], 'events': [
             {'type': 'oxidative_addition', 'metal': ref('pall', 1, 'metal'), 'oxidation': [0, 2],
              'bond': ref('rx', [1, 2], 'sigma')}]},
        {'label': 'Reductive elimination', 'reactants': [mol('adduct', bound)],
         'products': [mol('pall_out', free), mol('rx_out', substrate)], 'events': [
             {'type': 'reductive_elimination', 'metal': ref('adduct', 2, 'metal'), 'oxidation': [2, 0],
              'a': ref('adduct', 1), 'b': ref('adduct', 3)}]}]}


def carbonyl(spectator='[Na+]', first=True):
    source = mol('complex', 'C[Pd](<-P)(<-P)(<-[C-]#[O+])')
    product = mol('product', 'CC(=O)[Pd](<-P)<-P')
    row = {'label': 'Carbonyl insertion', 'reactants': [source], 'products': [product],
           'events': [{'type': 'migratory_insertion', 'metal': ref('complex', 1, 'metal'),
                       'oxidation': [2, 2], 'migrating': ref('complex', 0), 'carbonyl': ref('complex', 4)}]}
    if spectator is not None:
        for key, name in [('reactants', 'sp'), ('products', 'spout')]:
            row[key].insert(0 if first else 1, mol(name, spectator))
    return {'kind': 'mechanism', 'title': 'Explicit carbonyl insertion', 'steps': [row]}


@pytest.mark.parametrize('reverse', [False, True])
def test_reductive_sigma_electron_ledger(reverse):
    page = inverse()
    e = page['steps'][1]['events'][0]
    if reverse:
        e['a'], e['b'] = e['b'], e['a']
    out = compile_events(page)['steps'][1]['arrows']
    a, b = e['a']['atom'], e['b']['atom']
    assert out == [
        {'from': ref('adduct', [2, a], 'sigma'), 'to': {'forming': [['adduct', a], ['adduct', b]]}, 'electrons': 2},
        {'from': ref('adduct', [2, b], 'sigma'), 'to': ref('adduct', 2), 'electrons': 2}]


@pytest.mark.parametrize('spectator,first', [(None, True), ('[Na+]', True), ('O', True), ('O', False)])
def test_carbonyl_anchor_is_local_after_expanding_all_prior_species(spectator, first):
    arrows = compile_events(carbonyl(spectator, first))['steps'][0]['arrows']
    assert arrows[1] == {'from': ref('complex', [4, 5], 'pi'),
                         'to': ref('complex', 5), 'electrons': 2}


@pytest.mark.parametrize('page', ['metal', 'carbonyl'])
def test_suppressing_overlays_does_not_relax_same_formula_product_check(page):
    p = inverse() if page == 'metal' else carbonyl()
    row = p['steps'][-1]; row['events'][0]['flow'] = False
    assert compile_events(p)['steps'][-1]['arrows'] == []
    # Free ethyl + chlorine radicals, or enol-Pd: same elemental totals, different graph.
    row['products'][-1]['smiles'] = 'C[CH2].[Cl]' if page == 'metal' else 'OC=C[Pd](<-P)<-P'
    with pytest.raises(ValueError, match='supplied products'):
        compile_events(p)


def actual_curve(shape):
    """Decode native cubic and arrowhead (not a stored curve or metadata label)."""
    cmds = shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')
    assert len(cmds) == 1
    path = cmds[0]
    assert [c.tag.split('}')[-1] for c in path] == ['moveTo', 'cubicBezTo']
    assert shape._element.xpath("./p:spPr/a:ln/a:tailEnd[@type='triangle']")
    dims = np.array([int(path.get(k)) for k in ('w', 'h')])
    origin = np.array([shape.left, shape.top])
    extent = np.array([shape.width, shape.height])
    return [(origin + extent * np.array([int(pt.get(k)) for k in ('x', 'y')]) / dims) / 10160
            for pt in path.xpath('./*/a:pt')]


def bindings(path, row):
    slide = Presentation(path).slides[0]
    shapes = {s.name: s for s in slide.shapes}
    owner = shapes[f'Electron flow {row}.1']
    data = _metadata(_identity(owner._element))[KEY]
    xy = {}
    for rec in data['records']:
        f = next(s for s in slide.shapes if s.shape_id == rec['shape'])
        xy[rec['id']] = (np.array([f.left, f.top]) + np.array(rec['points']) * [f.width, f.height]) / 10160
    return shapes, xy, data


def unclipped(curve, r0, r1):
    u, p, q, v = curve
    unit = lambda xy: xy / np.linalg.norm(xy)
    return u + r0 * unit(u-p), v + r1 * unit(v-q)


def readback(path, example):
    """Compare the stored curve's actual clipped tangents to expected atoms/bonds."""
    shapes, xy, data = bindings(path, 2 if example == 'metal' else 1)
    bond = data['bond']; label = data['label']
    atom_gap, bond_gap, forming_gap = .42*label + .055*bond, .055*bond, .025*bond
    if example == 'metal':
        C, M, Cl = xy['adduct'][[1, 2, 3]]
        expect = [((M+C)/2, C + .75*(Cl-C), bond_gap, forming_gap),
                  ((M+Cl)/2, M, bond_gap, atom_gap)]
    else:
        methyl, M, C, O = xy['complex'][[0, 1, 4, 5]]
        d = O-C
        normal = np.array([-d[1], d[0]]) / np.linalg.norm(d)
        expect = [((M+methyl)/2, methyl + .75*(C-methyl), bond_gap, forming_gap),
                  ((C+O)/2 + .09*bond*normal, O, bond_gap, atom_gap)]
    records = []
    for j, (src, dst, r0, r1) in enumerate(expect, 1):
        curve = actual_curve(shapes[f'Electron flow {data["prefix"]}.{j}'])
        a, b = unclipped(curve, r0, r1)
        records.append((float(np.linalg.norm(a-src)), float(np.linalg.norm(b-dst))))
    return records


@CDX
@pytest.mark.parametrize('example', ['metal', 'carbonyl'])
def test_unified_action_cdx_and_native_endpoints(tmp_path, example):
    page = inverse() if example == 'metal' else carbonyl()
    spec = {'style': 'mechanism', 'size': [810, 510], 'pages': [page]}
    src, out = tmp_path/'source.json', tmp_path/'scheme.pptx'
    src.write_text(json.dumps(spec), encoding='utf-8')
    saved = sha256(src.read_bytes()).digest()
    result = run_request(Q, sources=[src], destination=out)
    assert result['status'] == 'succeeded' and saved == sha256(src.read_bytes()).digest()
    actual = {k: v['smiles'] for k, v in inspect_presentation(out, edited=True).items()}
    expected = {f"1/Step {j} / {m['id']}": Chem.CanonSmiles(m['smiles'])
                for j, row in enumerate(page['steps'], 1) for side in ('reactants', 'products') for m in row[side]}
    assert actual == expected
    assert np.max(readback(out, example)) < .003
    if example == 'metal':
        # Both full pair arrows must still follow these same source-local sites after a rigid move.
        deck = Presentation(out)
        frame = next(s for s in deck.slides[0].shapes if s.name == 'Step 2 / adduct')
        frame.left += 36000
        moved, relinked = tmp_path/'translated.pptx', tmp_path/'relinked.pptx'
        deck.save(moved); before = sha256(moved.read_bytes()).digest()
        req = '第1页分子已平移，请把电子箭头重新对齐到原来的原子和键，保留分子结构和其他页面'
        assert run_request(req, sources=[moved], destination=relinked)['status'] == 'succeeded'
        assert sha256(moved.read_bytes()).digest() == before and np.max(readback(relinked, example)) < .003
        assert inspect_presentation(relinked, edited=True) == inspect_presentation(out, edited=True)
