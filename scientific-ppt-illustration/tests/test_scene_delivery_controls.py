# SPDX-License-Identifier: MIT
"""File-level regression controls for the unified crystal, path and material routes."""
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from scientific_ppt import run_request
from crystal_scene import load_structure, options_from_request
from pptx_primitives import U

NACL = ROOT / "examples/data/r12-cod1000041-original.cif"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _nodes(deck):
    with ZipFile(deck) as z:
        return etree.fromstring(z.read("ppt/slides/slide1.xml"))


def _scene(folder,name,objects):
    src=folder/(name+".json")
    src.write_text(json.dumps({"schema_version":1,"page":{"width":500,"height":400},"objects":objects}))
    out=folder/(name+".pptx")
    return run_request("用场景 JSON 编译出可编辑 PPTX",sources=[src],destination=out),out


def test_crystal_delivery_refuses_existing_companion_and_no_orphan(tmp_path,monkeypatch):
    from workflow_actions import _compile_scene_ir
    from crystal_scene import build_scene
    import os
    out=tmp_path/"salt.pptx"
    side=out.with_suffix(".sidecar.json")
    side.write_bytes(b"user notes")
    state=run_request("用 VESTA 风格显示周期晶胞",sources=[NACL],destination=out)
    assert state["status"]=="failed" and side.read_bytes()==b"user notes" and not out.exists()
    side.unlink()
    link=os.link
    def fail_deck(src,dst,*args,**kw):
        if dst==out: raise FileExistsError("simulated concurrent target")
        return link(src,dst,*args,**kw)
    monkeypatch.setattr(os,"link",fail_deck)
    with pytest.raises(FileExistsError):
        _compile_scene_ir(build_scene(load_structure(NACL)),out)
    assert not out.exists() and not side.exists()


@pytest.mark.parametrize("counts, sites", [("2×2×2",64),("12x1x1",96)])
def test_crystal_full_supercell_and_all_shapes_fit(tmp_path,counts,sites):
    out=tmp_path/"salt.pptx"
    state=run_request("根据这个 CIF 绘制 "+counts+" 超胞，标出 (111) 晶面",sources=[NACL],destination=out)
    assert state["status"]=="succeeded"
    deck=Presentation(out)
    group=next(iter(deck.slides[0].shapes))
    assert sum("atom_point " in s.name for s in group.shapes)==sites
    assert group.left>=0 and group.top>=0
    assert group.left+group.width<=deck.slide_width and group.top+group.height<=deck.slide_height
    assert out.with_suffix(".sidecar.json").exists()


def _hcp_poscar(tmp_path):
    p=tmp_path/"POSCAR"
    p.write_text("Ti hcp\n1.0\n2.95 0 0\n-1.475 2.55477 0\n0 0 4.68\nTi\n2\nDirect\n0 0 0\n0.66667 0.33333 0.5\n")
    return p


def test_hex_plane_signed_indices_and_negation(tmp_path):
    src=_hcp_poscar(tmp_path)
    out=tmp_path/"cell.pptx"
    req="用 VESTA 风格显示周期晶胞，不要画 (001)，标出 (10−10) 晶面"
    r=run_request(req,sources=[src],destination=out)
    assert r["status"]=="succeeded"
    pp=r["artifacts"]["result_1"]["metadata"]["report"]["request_options"]["planes"]
    assert pp==[{"hkl":[1,0,0],"label":"(1 0 -1 0)","offset":.5}]
    assert sum("miller_section" in s.name for s in Presentation(out).slides[0].shapes[0].shapes)==1
    assert options_from_request("(100) 晶面不要画")=={}
    a=options_from_request("画 (-100) 晶面")["planes"][0]
    assert a["hkl"]==[-1,0,0] and a["offset"]<0
    assert options_from_request("画 (12,0,-1) 晶面")["planes"][0]["hkl"]==[12,0,-1]
    for text,structure in [("画(10-20)",load_structure(src)),("画(10-10)",load_structure(NACL)),("画(00)",None)]:
        with pytest.raises(ValueError): options_from_request(text,structure=structure)


def test_smooth_and_ribbon_use_local_transform_once(tmp_path):
    cmds=[["M",10,20],["L",20,30],["L",30,40]]
    shapes=[]
    for name,extra in [("plain",{}),("smooth",{"smooth":{"tolerance":.1}}),("ribbon",{"ribbon":{"width":4,"tip_width":4}})]:
        obj={"id":"curve","type":"path","geometry":{"commands":cmds,**extra},
             "transform":{"translate":[40,20],"scale":2},"style":{"stroke":"101010"}}
        state,out=_scene(tmp_path,name,[obj]); assert state["status"]=="succeeded"
        s=Presentation(out).slides[0].shapes[0]
        shapes.append([s.left/U,s.top/U,(s.left+s.width)/U,(s.top+s.height)/U])
    assert shapes[0]==shapes[1]==[60,60,100,100]
    assert shapes[2]==pytest.approx([60-8**.5,60-8**.5,100+8**.5,100+8**.5],abs=.002)


def test_radial_radius_is_encoded_and_unsupported_transforms_refuse(tmp_path):
    def run(name,world):
        obj={"id":"body","type":"ellipse","geometry":{"x":20,"y":20,"width":100,"height":80},
             "style":{"fill":{"world":{"center":[.5,.5],**world},"stops":[[0,"000000",100],[100,"FFFFFF",100]]}}}
        return _scene(tmp_path,name,[obj])
    for name,radius,x in [("wide",1,"100000"),("narrow",.2,"20000")]:
        state,out=run(name,{"radius":radius});assert state["status"]=="succeeded"
        gs=list(_nodes(out).iter(A+"gs")); assert [s.get("pos") for s in gs]==["0",x]
    for name,options in [("rotate",{"rotation":60}),("stretch",{"scale":[2,.5]}),("beyond",{"radius":2})]:
        state,out=run(name,options);assert state["status"]=="failed" and not out.exists()


def test_native_metal_opacity_encoded_on_body(tmp_path):
    for opacity in (25,100):
        node={"id":"sphere","type":"sphere_material",
              "geometry":{"frame":{"center":[120,100],"radius":32},
                          "material":{"material":"metal","base_rgb":"B88763","opacity":opacity},
                          "appearance":{"kind":"native_metal","shadow":True}}}
        state,out=_scene(tmp_path,str(opacity),[node]);assert state["status"]=="succeeded"
        children=Presentation(out).slides[0].shapes[0].shapes
        assert len(children)==2
        body=next(s for s in children if s.name.endswith("3D body"))
        alpha=body._element.xpath(".//a:solidFill/a:srgbClr/a:alpha")
        assert [a.get("val") for a in alpha]==(["25000"] if opacity==25 else [])


def test_path_text_shoulder_colour_and_report(tmp_path):
    from path_text import build
    geometries=[]
    for head in (6,60):
        src=tmp_path/f"{head}.json"
        src.write_text(json.dumps({"page":[500,400],"labels":[{"id":"band","color":"FF6622",
             "points":[[45,80],[205,80]],"ribbon":{"width":12,"tip_width":2,"head_width":head}}]}))
        out=tmp_path/f"{head}.pptx";r=build(src,out)
        s=Presentation(out).slides[0].shapes[0];geometries.append(s.height/U)
        assert r["ribbons"]==r["labels"]==1 and str(s.fill.fore_color.rgb)=="FF6622"
    assert geometries==[12,60]


def test_explicit_registry_family_is_not_silently_substituted(tmp_path):
    from scene_registry import default_sans_faces
    font=default_sans_faces()
    if font:
        assert default_sans_faces(font["sans"].family)["sans"].fallback is False
    with pytest.raises(ValueError):
        default_sans_faces("nonexistent exact family SceneRegression38291")
    scene={"schema_version":1,"page":{"width":500,"height":400},
           "metadata":{"registry_sans_family":"nonexistent exact family SceneRegression38291"},
           "objects":[{"id":"a","type":"rect","geometry":{"x":5,"y":5,"width":10,"height":10}}]}
    src=tmp_path/"scene.json"
    src.write_text(json.dumps(scene))
    out=tmp_path/"exact.pptx"
    assert run_request("用场景 JSON 编译出可编辑 PPTX",sources=[src],destination=out)["status"]=="failed"
    assert not out.exists()
