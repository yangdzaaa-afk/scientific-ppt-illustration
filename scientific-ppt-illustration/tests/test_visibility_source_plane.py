# SPDX-License-Identifier: MIT
"""A world-axis half-space witness may disprove, not hide, an off-domain grid crossing."""
from dataclasses import replace
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from mesh_visibility import (prepare_opaque_scene,SourcePlaneDepthEvidence,VisibilityAmbiguity,
    VisibilityBudget,VisibilityTolerance,VisibilityIndexBudget,_Execution,_Counter,_project,_source_plane_order)
from spatial_geometry import Camera,Mesh,MeshLayer
from porous_shell import porous_shell,shell_layers

pytest.importorskip('shapely')


def sleeve(rows,start,sweep,n):
    return shell_layers(porous_shell(rows,start_deg=start,sweep_deg=sweep,segments=n),
                        outer='9AA5AB',inner='457780',section='C58A56')


def root_case():
    return sleeve([(0,.7,1.2),(1.3,.9,1.6),(2.6,.9,1.3)],130,260,12),Camera(
        azimuth=18,elevation=28,origin=(220,220),scale=70)


def run(ls,c,**kw):return prepare_opaque_scene(ls,c,edge_mode='none',**kw)


@pytest.mark.parametrize('variant',['three-station','cylindrical','tapered'])
def test_supporting_plane_reproducible_and_auditable(variant):
    ls,c=root_case()
    if variant=='cylindrical':ls=sleeve([(0,1,1.5),(2,1,1.5)],140,240,16);c=replace(c,azimuth=20,elevation=24)
    if variant=='tapered':ls=sleeve([(0,1,1.6),(1,.75,1.35),(2.6,.6,1)],-85,270,15);c=replace(c,azimuth=15,elevation=30,scale=62)
    a=run(ls,c);b=run(ls,c,execution_mode='brute_force')
    assert a.visible_regions==b.visible_regions and a.depth_evidence==b.depth_evidence
    cert=[v for v in a.depth_evidence if isinstance(v,SourcePlaneDepthEvidence)]
    assert cert
    byname={x.name:x for x in ls}
    for d in cert:
        assert d.b_minus_a_range[0]<-d.tolerance<d.tolerance<d.b_minus_a_range[1]
        assert d.source_overlap_area_px2>1 and d.contrary_vertex_distances_px
        assert all(0<v<=VisibilityTolerance().overlay_grid_px for v in d.contrary_vertex_distances_px)
        for w in d.supporting_planes:
            front=d.a if d.relation=='a_front_source_plane' else d.b
            assert front==w.front_source and w.axis=='y'
            l,i=w.plane_source;jj=byname[l].mesh
            assert all(jj.vertices[j][1]==w.coordinate for j in jj.faces[i])
            other=d.b if d.a==w.plane_source else d.a
            lm=byname[other[0]].mesh;ys=[lm.vertices[j][1]for j in lm.faces[other[1]]]
            assert tuple(sorted({1 if y>w.coordinate else -1 if y<w.coordinate else 0 for y in ys}))==w.other_vertex_sides
        lo,hi=d.source_b_minus_a_range
        assert hi<=d.tolerance and lo < -d.tolerance if d.relation=='a_front_source_plane' else lo>=-d.tolerance and hi>d.tolerance
    assert all(r.native_polygons for r in a.visible_regions)
    assert all('supporting_planes' in x for x in a.record()['depth_evidence'] if 'source_plane' in x['relation'])


def test_no_witness_without_exact_model_plane_or_with_out_of_bound_grid_point():
    from shapely import intersection
    ls,c=root_case();t=VisibilityTolerance();cost=_Counter(VisibilityBudget(),_Execution('brute_force',VisibilityIndexBudget()))
    fs,_,_,_=_project(ls,c,(-1,1,2),.5,None,t,cost);lookup={r.source:(r,poly)for r,poly in fs}
    a,pa=lookup['section',1];b,pb=lookup['lumen',3]
    pts=list(intersection(pa,pb,grid_size=t.overlay_grid_px).exterior.coords)[:-1]
    ds=[b.depth_at(x,y)-a.depth_at(x,y)for x,y in pts];assert min(ds)<-t.depth and max(ds)>t.depth
    verts={l.name:l.mesh.vertices for l in ls}
    assert _source_plane_order(a,b,pts,ds,t,cost,verts)[0]==a.source
    assert _source_plane_order(a,b,pts,ds,t,cost,None) is None
    assert _source_plane_order(replace(a,clipped=True),b,pts,ds,t,cost,verts) is None
    assert _source_plane_order(a,b,pts,ds,replace(t,overlay_grid_px=t.overlay_grid_px/10),cost,verts) is None
    # A genuinely nonplanar perturbation cannot qualify just because it is tiny.
    altered={**verts,a.source[0]:list(verts[a.source[0]])};i=a.vertex_indices[0]
    x,y,z=altered[a.source[0]][i];altered[a.source[0]][i]=(x,y+1e-12,z)
    assert _source_plane_order(a,b,pts,ds,t,cost,altered) is None


def plate(name,vertices):
    return MeshLayer(name,Mesh(tuple(vertices),(tuple(range(len(vertices))),)),'447788')


def test_real_depth_exchange_still_splits_and_coplanar_conflict_refuses():
    base=plate('fixed',[(-2,-1,0),(2,-1,0),(2,1,0),(-2,1,0)])
    other=plate('tilt',[(-1,-.6,-.2),(1,-.6,.2),(1,.6,.2),(-1,.6,-.2)])
    c=Camera(azimuth=0,elevation=0,scale=50)
    r=run([base,other],c)
    assert len(r.depth_evidence)==1 and r.depth_evidence[0].relation=='crossing_depth_equality_split'
    assert not isinstance(r.depth_evidence[0],SourcePlaneDepthEvidence)
    almost=plate('parallel',[(x,y,5e-10) for x,y,z in base.mesh.vertices])
    with pytest.raises(VisibilityAmbiguity,match='coplanar'):run([base,almost],c)


def test_real_short_corner_and_real_narrow_region_do_not_get_repaired():
    d=.000003;c=Camera(azimuth=0,elevation=0,scale=50)
    bevel=plate('edge',[(-1,-1,0),(1-d,-1,0),(1,-1+d,0),(1,1,0),(-1,1,0)])
    with pytest.raises(ValueError,match='vertices collapse at native precision'):run([bevel],c)
    visible=run([bevel],replace(c,scale=1000))
    assert visible.visible_regions[0].native_polygons and not visible.depth_evidence
    a=plate('far',[(-1,-1,0),(1,-1,0),(1,1,0),(-1,1,0)])
    b=plate('near',[(-1,-1,1),(1-.00002,-1,1),(1-.00002,1,1),(-1,1,1)])
    with pytest.raises(ValueError,match='smaller than Canvas'):run([a,b],c)
