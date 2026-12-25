# SPDX-License-Identifier: MIT
"""Authors' editable flat schemes: source identity, contour fidelity and safe scope."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest
from pptx import Presentation

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from edit_native import patch_pptx,read_inventory
from scientific_ppt import plan_request,run_request
from svg_import import import_svg


def file(tmp):
    # A schematic shared arrow is an author-defined reusable visual, not a structure.
    raw = '''<svg xmlns="http://www.w3.org/2000/svg" width="300" height="120">
    <defs><path id="arrow" d="M0 4 H22 V0 L32 6 L22 12 V8 H0 Z" fill="#162635"/></defs>
    <g id="reactant" transform="translate(30 40)"><use href="#arrow"/></g>
    <g id="product" transform="translate(160 40)"><use href="#arrow"/></g></svg>'''
    p=tmp/"scheme.svg";p.write_text(raw);return p


def test_unified_conversion_and_scoped_edit_by_source_id(tmp_path):
    source=file(tmp_path);before=source.read_bytes()
    out=tmp_path/"slide.pptx";req="把这张化学机理 SVG 原样转成可编辑原生 PPT"
    plan=plan_request(req,sources=[source])
    assert plan["route"]["route"]=="scene_compile" and plan["route"]["source_context"]=="provided_vector_svg"
    assert plan_request("按参考图重建可编辑PPT",sources=[source])["route"]["source_context"]=="provided_vector_svg"
    state=run_request(req,sources=[source],destination=out)
    assert state["status"]=="succeeded",state["nodes"]
    assert state["artifacts"]["result_1"]["metadata"]["report"]["source_svg_sha256"]==sha256(before).hexdigest()
    rows=read_inventory(out)["slides"][0]["shapes"]
    assert sum("svg:arrow" in r.get("semantic_ids",[]) for r in rows)==2
    edited=tmp_path/"scoped.pptx"
    with pytest.raises(ValueError):
        patch_pptx(out,edited,[{"slide":1,"semantic_id":"svg:arrow","fill_rgb":"B05111"}])
    assert not edited.exists()
    patch_pptx(out,edited,[{"slide":1,"semantic_id":"svg:arrow","within_semantic_id":"svg:product","fill_rgb":"B05111"}])
    matches=[r for r in read_inventory(edited)["slides"][0]["shapes"] if "svg:arrow" in r.get("semantic_ids",[])]
    assert [r["fill"]["rgb"] for r in matches]==["162635","B05111"]
    assert source.read_bytes()==before and not any(s.shape_type==13 for s in Presentation(edited).slides[0].shapes)


@pytest.mark.parametrize("request_text",["不要把这张化学机理SVG转换为可编辑PPT",
                 "把这张化学机理SVG转换为可编辑PPT，然后修改反应结构",
                 "把这张化学机理SVG转换为可编辑PPT并补全缺失中间体"])
def test_no_silent_conversion_of_negated_or_composite_work(tmp_path,request_text):
    s=file(tmp_path)
    assert plan_request(request_text,sources=[s])["route"].get("source_context")!="provided_vector_svg"


def test_explicit_solid_and_coincident_filled_contour_only():
    def svg(path,extra=''):
        return ('<svg xmlns="http://www.w3.org/2000/svg" width="240" height="160">'
          '<defs><clipPath id="c"><rect width="230" height="150"/></clipPath></defs>'
          f'<path d="{path}" style="fill:blue;stroke:none;stroke-dasharray:none;{extra}" clip-path="url(#c)"/></svg>')
    a=import_svg(svg("M5 5 L15 5 L15 15 L5 5"))
    b=import_svg(svg("M5 5 L15 5 L15 15 L5 5 Z"))
    assert a["objects"]==b["objects"]
    with pytest.raises(ValueError,match="closed"):import_svg(svg("M5 5 L15 5 L15 15"))
    with pytest.raises(ValueError,match="dasharray"):import_svg(svg("M5 5 L15 5 L15 15 Z","stroke-dasharray:2 2"))
    with pytest.raises(ValueError,match="DOCTYPE"):import_svg('<!DOCTYPE svg>'+svg("M5 5 L15 5 L15 15 Z"))


def test_source_import_original_guards_and_no_unqualified_claims(tmp_path):
    s=file(tmp_path);s.write_text('<svg width="200" height="150"><image href="x.png"/></svg>')
    dest=tmp_path/"candidate.pptx"
    state=run_request("Convert this SVG to editable native PowerPoint",sources=[s],destination=dest)
    assert state["status"]=="failed" and not dest.exists()
