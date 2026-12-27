# SPDX-License-Identifier: MIT
"""Unclipped source winding, not a screenshot or a fabricated background-colored hole."""
import hashlib
import importlib.util
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request, _brief_result
from svg_import import import_svg

A='M20 20 H80 V65 H20 Z'
B='M55 20 H115 V65 H55 Z'
B_REVERSED='M55 20 V65 H115 V20 Z'
HOLE='M40 32 V51 H62 V32 Z'
REQUEST='按参考图重建可编辑PPT'
requires_geometry=pytest.mark.skipif(importlib.util.find_spec('shapely') is None,reason='optional geometry backend')


def doc(d, attr='fill-rule="nonzero"', group='', extra=''):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="180" height="100">'
            f'<g {group}><path id="signal" d="{d}" fill="#5496A0" {attr}/></g>{extra}</svg>').encode()


def leaf(scene):
    return scene['objects'][0]['children'][0]['children'][0]


@requires_geometry
@pytest.mark.parametrize('d,attr,group,area,islands,holes',[
    (A+' '+B,'fill-rule="nonzero"','',4275,1,0),
    (A+' '+B,'fill-rule="evenodd"','',3150,2,0),
    (A+' '+B_REVERSED,'fill-rule="nonzero"','',3150,2,0),
    (A+' '+HOLE,'fill-rule="nonzero"','',2282,1,1),
    (A+' '+A,'fill-rule="nonzero"','',2700,1,0),
    (A+' '+B+' '+HOLE,'fill-rule="inherit"','fill-rule="nonzero"',3990,1,1),
    (A+' '+B,'fill-rule="nonzero" style="fill-rule:evenodd"','',3150,2,0),
    (A+' '+B,'','fill-rule="nonzero" transform="matrix(-1 0 0 2 180 0)"',8550,1,0),
])
def test_region_math_and_editable_contour_count(d,attr,group,area,islands,holes):
    s=import_svg(doc(d,attr,group));o=leaf(s);r=o['metadata']['svg_compound_fill']
    assert (r['area_before_quantization'],r['area_after_quantization'])==pytest.approx((area,area))
    assert (r['islands'],r['holes'])==(islands,holes)
    assert sum(c==['Z'] for c in o['geometry']['commands'])==islands+holes
    assert o['type']=='path' and o['style']['fill']=='5496A0' and o['metadata']['source_id']=='signal'


@requires_geometry
@pytest.mark.parametrize('d,attr,reason',[
    (A+' M55 20 Q60 10 115 20 V65 H55 Z','fill-rule="nonzero"','simple straight'),
    (A+' '+B,'fill-rule="nonzero" stroke="black"','stroke/gradient'),
    (A+' '+A,'fill-rule="evenodd"','cancels completely'),
    (A+' M15 15 L65 60 L15 60 L65 15 Z','fill-rule="nonzero"','Invalid polygon'),
    (A+' M80 65 h20 v20 h-20 Z','fill-rule="nonzero"','islands touch'),
    (A+' M30 30 h0.0002 v3 h-0.0002 Z','fill-rule="evenodd"','native precision'),
    (' '.join([A]*17),'fill-rule="nonzero"','ring budget'),
    (' '.join([A]*26),'fill-rule="nonzero"','command budget'),
])
def test_unsupported_or_lost_topology_never_repaired(d,attr,reason):
    with pytest.raises(ValueError,match=reason):import_svg(doc(d,attr))


@requires_geometry
def test_only_fill_closes_open_subpaths_no_unapproved_stroke():
    src=doc(A[:-1]+' '+B[:-1])
    row=leaf(import_svg(src))['metadata']['svg_compound_fill']
    assert row['implicit_fill_closures']==2 and row['islands']==1 and row['area_before_quantization']==4275
    with pytest.raises(ValueError,match='original stroke'):
        import_svg(doc(A[:-1]+' '+B[:-1],attr='fill-rule="nonzero" stroke="black"'))


def test_independent_curve_and_visible_stroke_not_rewritten():
    # Conservative control boxes have a gap on x; each original outline is untouched.
    d=A+' M100 20 Q130 14 155 20 V65 H100 Z'
    row=leaf(import_svg(doc(d,'fill-rule="nonzero" stroke="black"')))
    assert row['type']=='svg_path' and row['geometry']['d']==d and row['style']['stroke']=='000000'


def test_unbound_control_and_single_simple_source_stay_original():
    plain=import_svg(doc(A))
    assert leaf(plain)['type']=='svg_path' and 'compound_fills' not in plain['metadata']
    u=import_svg(doc(A+' '+B,attr='fill-rule="inherit"'))
    assert leaf(u)['type']=='svg_path' and u['metadata']['compound_fills']['unbound_legacy_paths']==1
    basic=import_svg(doc(A,extra='<rect x="120" y="20" width="25" height="20" fill-rule="evenodd"/>'))
    assert basic['objects'][0]['children'][1]['type']=='svg_path'


@requires_geometry
def test_independent_clipped_sibling_does_not_override_source_fill():
    s=import_svg(doc(A+' '+B,attr='fill-rule="evenodd"',
        extra='<defs><clipPath id="c"><rect width="130" height="90"/></clipPath></defs>'
              '<rect x="116" y="30" width="24" height="20" clip-path="url(#c)"/>'))
    assert leaf(s)['metadata']['svg_compound_fill']['islands']==2
    assert len(s['metadata']['clipping']['omissions'])==0


@requires_geometry
def test_real_saved_ppt_remains_one_scoped_native_fill(tmp_path):
    raw=doc(A+' '+B+' '+HOLE,'fill-rule="nonzero" fill-opacity=".6"',
            extra='<rect x="126" y="20" width="20" height="30" fill="#C28921"/>')
    src=tmp_path/'bound.svg';src.write_bytes(raw);dest=tmp_path/'native.pptx'
    state=run_request(REQUEST,sources=[src],destination=dest)
    report=state['artifacts']['result_1']['metadata']['report']
    assert report['source_svg_sha256']==hashlib.sha256(raw).hexdigest()
    assert report['compound_fills']['source_rule_resolved']==1
    brief=_brief_result(state)['result']['metadata']['report']
    assert brief['compound_fills']==report['compound_fills'] and 'generator_kinds' not in brief
    out=tmp_path/'local-edit.pptx'
    assert run_request('只把第1页形状“svg:signal”的填充色改为 #B25346',sources=[dest],destination=out)['status']=='succeeded'
    with ZipFile(dest) as before, ZipFile(out) as after:
        assert not any(n.startswith('ppt/media/') for n in before.namelist())
        assert before.namelist()==after.namelist()
        for name in before.namelist():
            if name not in ('ppt/slides/slide1.xml','docProps/core.xml'):assert before.read(name)==after.read(name)
        left,right=[E.fromstring(z.read('ppt/slides/slide1.xml')) for z in (before,after)]
        ns=right.nsmap
        assert len(right.xpath('.//p:sp',namespaces=ns))==2
        color,=right.xpath('.//p:sp/p:spPr/a:solidFill/a:srgbClr[@val="B25346"]',namespaces=ns)
        assert color.xpath('./a:alpha/@val',namespaces=ns)==['60000']
        assert len(color.getparent().getparent().xpath('./a:custGeom/a:pathLst/a:path/a:close',namespaces=ns))==2
        color.set('val','5496A0')
        assert E.tostring(left,method='c14n')==E.tostring(right,method='c14n')
    assert src.read_bytes()==raw


@requires_geometry
@pytest.mark.parametrize('tail',[' M20 20',' m120 -8'])
def test_last_moveto_without_drawing_is_not_a_solid_fill_ring(tail):
    # Editor-exported compound geometry may end with a new current point only.
    bare=leaf(import_svg(doc(A+' '+HOLE,'fill-rule="evenodd"')))
    final=leaf(import_svg(doc(A+' '+HOLE+tail,'fill-rule="evenodd"')))
    assert final['geometry']==bare['geometry']
    rb=bare['metadata']['svg_compound_fill'];rf=final['metadata']['svg_compound_fill']
    assert rf=={**rb,'unpainted_terminal_moveto':True} and rf['holes']==1 and rf['source_rings']==2


@requires_geometry
@pytest.mark.parametrize('end',[' M24 40 L24 40',' M24 40 Z',' M24 40 L42 40'])
def test_a_real_or_closed_degenerate_subpath_is_not_a_move_only_tail(end):
    with pytest.raises(ValueError):import_svg(doc(A+end,'fill-rule="evenodd"'))
