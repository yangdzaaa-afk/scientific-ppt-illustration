# SPDX-License-Identifier: MIT
"""A page AABB is not ink; no source curve is ever replaced by its hull."""
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_import import import_svg
from svg_clip import ClipOptions

def svg(parts,opacity='.5',trans=''):
    alpha=f' opacity="{opacity}"' if opacity else ''
    return f'<svg width="420" height="305"><g id="glass"{alpha} transform="translate(125 124) {trans}">{parts}</g></svg>'

def leaf(x,y,r=33,shape='circle',**attr):
    geom=f'cx="{x}" cy="{y}" '+(f'r="{r}"' if shape=='circle' else f'rx="{r}" ry="{r*.70}"')
    return f'<{shape} {geom} '+''.join(f'{k}="{v}" ' for k,v in attr.items())+'/>'

def store(scene):
    return scene['objects'][0]['children'][0]

@pytest.mark.parametrize('rot',[27,-50,126])
@pytest.mark.parametrize('shape',['ellipse','cubic','quad','rounded-rectangle'])
def test_opaque_and_translucent_inks_do_not_need_boolean_if_the_full_shapes_are_apart(rot,shape,monkeypatch):
    import svg_clip
    def no_boolean(*a):raise AssertionError('do not flatten or boolean disjoint curves')
    monkeypatch.setattr(svg_clip.ClipEngine,'fill',no_boolean)
    def mark(y):
        if shape=='ellipse':return f'<ellipse cx="5" cy="{y}" rx="60" ry="7" fill-opacity=".8"/>'
        if shape=='cubic':return f'<path transform="translate(0 {y})" d="M-48 -8H48 C64 -8 64 7 48 7H-48C-64 7 -64 -8 -48 -8Z"/>'
        if shape=='quad':return f'<path transform="translate(0 {y})" d="M-48 -8H48 Q64 0 48 7H-48Q-64 0 -48 -8Z"/>'
        return f'<rect x="-60" y="{y-7}" width="120" height="14" rx="6"/>'
    ink=mark(-18)+mark(18);plain=store(import_svg(svg(ink,'',f'rotate({rot})')));con=store(import_svg(svg(ink,'.42',f'rotate({rot})')))
    assert con['metadata']['svg_isolated_group']['disjoint_curved_pairs_verified']==1
    for a,b in zip(plain['children'],con['children']):
        assert b['type']==a['type']=='svg_path' and a['geometry']==b['geometry']
        assert b['style']['fill'][1]==pytest.approx(33.6 if shape=='ellipse' else 42)
        assert b['metadata']['svg_isolated_paint']['opaque_members_in_front']==[]

def test_distinct_matrix_diagonal_disks_are_editable_not_aabb_blocked():
    c=store(import_svg(svg(leaf(-21,-23,27,id='one')+leaf(21,23,27,id='two'))))
    assert c['metadata']['svg_isolated_group']['disjoint_curved_pairs_verified']==1

@pytest.mark.parametrize('ink',[leaf(0,0,20)+leaf(25,22,20),leaf(0,0,20)+leaf(3,4,9),
    '<path d="M0 0Q90 155 180 0L180 -5H0Z"/><path fill-opacity=".5" d="M75 60h30v10H75Z"/>'])
def test_positive_area_intersection_or_containment_never_treated_as_empty_space(ink):
    with pytest.raises(ValueError,match='simple straight-sided'):import_svg(svg(ink))

def test_curve_envelope_is_neither_a_curve_intersection_solver_nor_an_svg_arc_oracle():
    # These semicircular arc paths are not original ellipse primitives. Their
    # source arcs are not certified from an approximate editable native cubic.
    def ring(x,y):return f'<path transform="translate({x} {y})" d="M22 0A22 22 0 1 1 -22 0A22 22 0 1 1 22 0Z"/>'
    with pytest.raises(ValueError,match='simple straight-sided'):import_svg(svg(ring(-14,-20)+ring(19,17)))
    # Near contact: the gap in a diagonal projection is below native safety.
    from math import sqrt
    pos=40.001/sqrt(2)
    with pytest.raises(ValueError,match='simple straight-sided'):import_svg(svg(leaf(0,0,20)+leaf(pos,pos,20)))

def test_certificates_obey_existing_cumulative_work_budget_and_leave_ordinary_art_alone():
    src=leaf(-21,-23,27,id='one')+leaf(21,23,27,id='two')
    with pytest.raises(ValueError,match='work_vertices budget'):
        import_svg(svg(src),clip_options=ClipOptions(max_work_vertices=8))
    flat=import_svg(svg(src,''))
    assert 'svg_opacity' not in flat['metadata'] and 'svg_isolated_group' not in store(flat)['metadata']
    with pytest.raises(ValueError,match='simple straight-sided'):
        import_svg(svg(src),clip_options=ClipOptions(min_feature=12))

def test_mixed_group_disjoint_curve_certificate_does_not_skip_a_real_polygon_occluder():
    # Rotated lower and upper strips have overlapping PAGE boxes but disjoint
    # fills in local y. A third, straight member DOES cover part of the upper.
    line1='<path id="lower" d="M-80 -18 H64 Q80 -10 64 -2 H-80 Q-95 -10 -80 -18Z"/>'
    line2='<rect id="middle" x="-80" y="20" width="155" height="20"/>'
    top='<rect id="top" x="-21" y="24" width="28" height="20"/>'
    grp=store(import_svg(svg(line1+line2+top,trans='rotate(35)')))
    x,y,z=grp['children'];assert x['type']=='svg_path' and y['type']=='path' and z['type']=='svg_path'
    assert y['metadata']['svg_isolated_paint']['opaque_members_in_front']==[z['id']]
    assert x['metadata']['svg_isolated_paint']['opaque_members_in_front']==[]
