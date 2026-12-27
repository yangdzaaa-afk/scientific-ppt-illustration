# SPDX-License-Identifier: MIT
"""Real 3-D contact geometry: pigment-only output with opt-in scoped edits."""
from pathlib import Path
import hashlib
import json
import sys
from zipfile import ZipFile

from lxml import etree as E
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from crystal_scene import load_structure
from edit_native import N, _identity, _metadata
from periodic_display_contacts import build_scene, request_policy
from scientific_ppt import run_request

QUARTZ = ROOT/'examples/data/r13-cod1011159-original.cif'
SALT = ROOT/'examples/data/r12-cod1000041-original.cif'
RULE = '画这份 CIF 的原生球棍图，Si–O 1.45–1.8 Å，仅晶胞内'


@pytest.mark.parametrize('tail', ['不要使用 Jmol 元素配色','使用 YYY 元素配色','使用 Jmol 和 CPK 元素配色',
    '使用 Jmol 元素配色，使用 CPK 元素配色','保留按源编号单独改原子基色','如果合适，使用 Jmol 元素配色',
    '使用 Jmol 元素配色？','使用 Jmol 元素配色，保持默认配色','使用 CPK 元素配色，但氧原子改为蓝色配色',
    '使用 Jmol 元素配色，但把氧改为蓝色','使用 CPK 元素配色，Na 改成 #665511',
    '按 Jmol 样式', '不要保留按显示编号单独改原子基色'])
def test_non_declarations_do_not_issue(tmp_path, tail):
    with pytest.raises(ValueError):
        request_policy(RULE+'，'+tail)
    out = tmp_path/'denied.pptx'
    r = run_request(RULE+'，'+tail, sources=QUARTZ, destination=out)
    assert r['status']=='needs_input' and not out.exists()


def test_keep_ordinary_unissued_and_color_only_independent(tmp_path):
    req = '画这份 CIF 的原生球棍图，Na–Cl 0.26–0.30 nm，仅晶胞内'
    ordinary = request_policy(req)
    assert ordinary == request_policy(req.replace('原生球棍图', 'VESTA 风格的原生球棍图'))
    assert ordinary == request_policy(req+'，保持默认配色') == request_policy(req+'，不要改颜色')
    s = load_structure(SALT)
    bare, md = build_scene(s,ordinary)
    assert 'displays' not in bare['objects'][0]['geometry'] and 'element_base_rgb' not in md
    dst = tmp_path/'color-only.pptx'
    result = run_request(req+'，使用 CPK 元素配色',sources=SALT,destination=dst)
    r = result['artifacts']['result_1']['metadata']['report']
    assert r['display_contacts']['element_base_rgb']=={'Cl':'00FF00','Na':'0000FF'}
    assert 'portable_sphere_issuance' not in r
    out = tmp_path/'no.pptx'
    e = run_request('只把第1页“distance-contacts”内的第2号原子的基色改为 #704694。',sources=dst,destination=out)
    assert e['status']=='needs_input' and not out.exists()


def parts(path):
    with ZipFile(path) as z:
        assert not any(k.startswith('ppt/media/') for k in z.namelist())
        group = E.fromstring(z.read('ppt/slides/slide1.xml')).find('.//p:spTree/p:grpSp',N)
    atoms = {_metadata(_identity(n))['identity']:n for n in group.findall('p:grpSp',N)}
    rods = [E.tostring(n) for n in group.findall('p:sp',N)]
    return atoms, rods


def stops(g):
    return [n.get('val') for n in g.findall('p:sp/p:spPr/a:gradFill/a:gsLst/a:gs/a:srgbClr',N)]


def test_only_one_displayed_image_changes_not_its_source_twins(tmp_path):
    req = RULE.replace('仅晶胞内','包含跨晶胞近邻')+'，使用 Jmol 元素配色，保留按显示编号单独改原子基色'
    dest = tmp_path/'bundle'
    result = run_request(req, sources=QUARTZ, destination=dest)
    assert result['status']=='succeeded'
    report = result['artifacts']['result_1']['metadata']['report']
    md = report['display_contacts']
    assert md['element_base_rgb']=={'O':'FF0D0D','Si':'F0C8A0'} and report['portable_sphere_issuance']
    # A translated endpoint with an unshifted sibling bound to the same source site.
    rows = md['cell_image_map']
    target, source_id, _ = next(row for row in rows if any(row[2]))
    twin = next(i for i,s,shift in rows if s==source_id and not any(shift))
    src = dest/'scenes.pptx'; original = hashlib.sha256(src.read_bytes()).digest()
    edited = tmp_path/'recolored.pptx'
    cmd = f'只把第1页“distance-contacts”内的第{target}号原子的基色改为 #704694。'
    e = run_request(cmd,sources=src,destination=edited)
    assert e['status']=='succeeded' and hashlib.sha256(src.read_bytes()).digest()==original
    before, rods = parts(src); after, edited_rods = parts(edited)
    assert twin!=target and before.keys()==after.keys() and rods==edited_rods and len(before)==18 and len(rods)==17
    assert all(E.tostring(before[i])==E.tostring(after[i]) for i in before if i!=target)
    assert json.loads(_identity(after[target]).get('descr'))['material']['base_rgb']=='704694'
    assert stops(before[target]) and stops(before[target])!=stops(after[target])
    for k,cmd in enumerate((cmd.replace(f'第{target}号原子','第99号原子'),
                '只把第1页“distance-contacts”组内源原子2（Si）的基色改为RGB(10,30,50)')):
        out=tmp_path/f'not-issued-{k}.pptx'
        r=run_request(cmd,sources=src,destination=out)
        assert r['status'] in ('needs_input','failed') and not out.exists()


def test_explicit_replay_budget_counts_images_before_emission(monkeypatch):
    import sphere_portable
    monkeypatch.setattr(sphere_portable, 'MAX_SPHERES', 9)
    structure=load_structure(QUARTZ)
    rule=RULE.replace('仅晶胞内','包含跨晶胞近邻')
    with pytest.raises(ValueError, match='including periodic images'):
        build_scene(structure,request_policy(rule+'，保留按显示编号单独改原子基色'))
    # A color-only request is not subject to the opt-in replay budget.
    _,md=build_scene(structure,request_policy(rule+'，使用 Jmol 元素配色'))
    assert md['counts']['display_atoms']==18
