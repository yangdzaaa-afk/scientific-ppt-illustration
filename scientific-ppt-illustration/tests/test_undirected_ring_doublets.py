# SPDX-License-Identifier: MIT
"""An explicit undirected double bond cannot choose between tied shortest cycles."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from lxml import etree as E

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from bond_layout import bond_offsets, ring_centroid, ring_path
from structure_data import parse_xyz


def graph(edges, points=None):
    count = max(max(e) for e in edges)
    points = points or [(-1, 0, 0), (1, 0, 0)] + [(i, 1, 0) for i in range(2, count)]
    raw = f'{count}\nexplicit graph\n' + ''.join('C %s %s %s\n' % tuple(p) for p in points)
    table = {'schema': 'structure-bonds-v1', 'index_base': 1,
             'source_sha256': sha256(raw.encode()).hexdigest(),
             'bonds': [dict(a=a,b=b,order=1 if i else 2) for i,(a,b) in enumerate(edges)]}
    return parse_xyz(raw, length_unit='angstrom', bonds=table), raw, table


def pair(s, b, normal=(0, 1, 0), radius=.2):
    return bond_offsets(s, b, .03, 1.5, normal, endpoint_radius=radius)


@pytest.mark.parametrize('edges', [
    [(1,2),(1,3),(3,2),(1,4),(4,2)],
    # The fork rejoins before the target; counting only its final predecessors is wrong.
    [(1,2),(1,3),(3,4),(3,5),(4,6),(5,6),(6,2)],
])
def test_ambiguous_cycles_stay_centred_and_named_without_enumerating_paths(edges):
    s, _, _ = graph(edges)
    b = s.bonds[0]
    assert ring_path(s, b)[::len(ring_path(s, b))-1] == [1,2]
    assert ring_centroid(s, b) is None
    for reverse in [False, True]:
        edge = replace(b, a=2, b=1) if reverse else b
        sign = -1 if reverse else 1
        offsets, is_ring = pair(s, edge, (0, sign, 0))
        assert is_ring and [sign*x for x in offsets] == pytest.approx([-.045, .045])
    with pytest.raises(ValueError, match='disc'):
        pair(s, b, radius=.075)


def test_longer_alternate_is_not_a_tie_and_open_bonds_are_unaffected():
    s, _, _ = graph([(1,2),(1,3),(3,2),(1,4),(4,5),(5,2)])
    b = s.bonds[0]
    assert ring_path(s,b) == [1,3,2] and ring_centroid(s,b)[1] > 0
    offsets, is_ring = pair(s,b)
    assert is_ring and offsets == pytest.approx([0,.09])
    s, _, _ = graph([(1,2),(2,3)])
    for order, expected in [(1,[0]), (2,[-.045,.045]), (3,[-.09,0,.09])]:
        b = replace(s.bonds[0], order=order)
        assert ring_path(s,b) is None and ring_centroid(s,b) is None
        offsets, is_ring = pair(s,b)
        assert not is_ring and offsets == pytest.approx(expected)


def test_many_equal_routes_are_bounded_by_graph_size():
    # 2**35 co-shortest routes in only 107 nodes.
    edges, node = [(1,2)], 1
    for i in range(35):
        a,b,c=3+3*i,4+3*i,5+3*i
        edges.extend([(node,a),(node,b),(a,c),(b,c)])
        node=c
    s, _, _ = graph(edges + [(node,2)])
    assert ring_centroid(s,s.bonds[0]) is None
    assert pair(s,s.bonds[0])[0] == pytest.approx([-.045,.045])


def test_public_native_conversion_keeps_named_strands_and_authored_topology(tmp_path):
    from edit_native import N, _identity, _metadata
    from scientific_ppt import run_request
    q='把附件中的分子结构画成原生可编辑的球棍图，使用 Jmol 样式，坐标单位为 Å，方位角 0°，仰角 0°。'
    seen = []
    for flip in [False,True]:
        edges=[(2,1) if flip else (1,2), (1,3),(3,5),(5,2),(1,6),(6,4),(4,2)]
        _, raw, topo=graph(edges, [(-1,0,0),(1,0,0),(-1.8,1.4,0),(1.8,-1.4,0),(1.8,1.4,0),(-1.8,-1.4,0)])
        src=tmp_path/'model.xyz'; src.write_text(raw)
        side=tmp_path/f'{flip}.json'; side.write_text(json.dumps(topo))
        pp=tmp_path/f'{flip}.pptx'
        assert run_request(q,sources=[src,side],destination=pp)['status']=='succeeded'
        with ZipFile(pp) as z:
            assert not any(n.startswith('ppt/media/') for n in z.namelist())
            root=E.fromstring(z.read('ppt/slides/slide1.xml'))
        state={}
        for shape in root.xpath('//p:sp',namespaces=N):
            ident=_identity(shape); m=_metadata(ident)
            if m.get('bond_identity')!=1:
                continue
            assert m['endpoints']==list(edges[0])
            xf=shape.find('p:spPr/a:xfrm',N)
            y=(int(xf.find('a:off',N).get('y'))+int(xf.find('a:ext',N).get('cy'))/2)/10160
            # Written DrawingML contour extent, not just a model-space attribute.
            state[ident.get('name')]=(y,m['offset_world'][1])
        assert len(state)==2
        seen.append(state)
    for name in seen[0]:
        assert seen[0][name]==pytest.approx(seen[1][name], abs=.001)
    assert sorted(y for y,_ in seen[0].values())==pytest.approx([300-150*.045,300+150*.045],abs=.001)
