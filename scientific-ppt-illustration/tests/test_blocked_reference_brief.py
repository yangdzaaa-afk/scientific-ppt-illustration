# SPDX-License-Identifier: MIT
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageDraw
from pptx import Presentation
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from scientific_ppt import main
from reference_handoff_brief import compact


def jpeg(folder):
    p = folder / "diagram.jpg"
    im = Image.new("RGB", (180, 110), "white")
    dr = ImageDraw.Draw(im)
    dr.rectangle((12, 14, 55, 44), fill="#345678")
    dr.line((23, 76, 149, 76), fill="#527384", width=3)
    im.save(p)
    return p


def call(args, capsys, *, code=0):
    if code:
        with pytest.raises(SystemExit) as e:
            main(args)
        assert e.value.code == code
    else:
        main(args)
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("request_text,emphasis", [
    ("按这张参考图原样重建为可编辑原生PPT", None),
    ("把这张朴素参考图复原为可逐个选中、编辑的原生 PPT 形状，忠于原图，不增加高光或 3D 效果，指出不能确定的地方。", None),
    ("照这个图把有机合成路线重画，电子箭头和分子要能编辑", "chemistry"),
    ("按参考图重建为支持跨环境球体改色的原生PPTX", "portable"),
    ("按这张参考图重建原生 PPT 分子轨道图", "signed"),
    ("把参考图重绘成可编辑 PPT，把金属球改成更强的高光", "enhance"),
])
def test_blocked_cli_expands_to_exact_packet_without_build(tmp_path,capsys,request_text,emphasis):
    src = jpeg(tmp_path)
    original = src.read_bytes()
    args = ["--request", request_text, "--source", str(src)]
    dest = tmp_path / "unwritten"
    result = call(["--brief", "--execute", *args, "--output",str(dest)],capsys,code=2)
    assert result["status"] == "needs_input" and result["result"] is None and not result["deliverable_ready"]
    assert result["route"] == "reference_figure_reconstruction"
    brief = result["reference_inspection"]
    assert brief["schema"] == "scientific-reference-handoff-brief-v1"
    detailed = call(["--brief", *args],capsys)["reference_inspection"]
    raw = call(["--execute", *args, "--output",str(dest)],capsys,code=2)["reference_inspection"]
    assert detailed == raw and "capability_handoffs" in raw and "capability_handoffs" not in brief
    assert not dest.exists() and src.read_bytes() == original
    assert brief["sha256"] == hashlib.sha256(original).hexdigest() and brief["source"] == src.name
    assert brief["stage"] == raw["stage"] and "agent" in brief["next_action"].lower()
    for k in ("next_action","automatic_limit","rendered_only_allowed","supported_delivery_modes",
              "style_policy","style_instruction","limitations","automatic_reconstruction"):
        assert brief[k] == raw[k]
    # No route is selected by a partial-pixel count; pending inspection retains
    # its true detector status, caution about occlusion and source coordinates.
    obs = brief["observation_summary"]; full = detailed["scene_candidates"]
    assert obs["mark_detection"] == full["mark_detection"] and not obs["mark_detection"]["counts_are_an_object_inventory"]
    assert obs["circular_arc_hints"]["status"] == full["circular_arc_hints"]["status"]
    assert "candidates" not in obs["circular_arc_hints"] and "blocks" not in obs
    assert obs["candidate_row_counts_not_objects"]["blocks"] == len(full["blocks"])
    assert obs["truncated"] == full["truncated"]
    assert brief["available_guides_not_detections"] == list(dict.fromkeys(g["doc"]for g in detailed["capability_handoffs"] if "doc" in g))
    choices=brief["reviewed_plan_starters"]
    for key,variant in choices["variants"].items():
        assert choices["common"] | variant == raw[key]
    if emphasis == "chemistry":
        c=brief["chemistry_handoff"];assert c==raw["chemistry_handoff"] and "not a bond graph" in c["boundary"] and c["require_split_native"]
    if emphasis == "signed":
        assert any("phase_display_anchors" in g["review_in_scene_metadata"] for g in brief["request_specific_guides"])
    else:
        assert "request_specific_guides" not in brief
    if emphasis == "portable":
        assert "portable_spheres:true" in brief["portable_sphere_request"]
    if emphasis == "enhance":
        assert brief["review_enhancement_request"] == raw["review_enhancement_request"]


def test_agent_can_use_returned_starter_without_second_discovery_or_human_json(tmp_path, capsys):
    src=jpeg(tmp_path); before=src.read_bytes()
    args=["--brief","--execute","--request","把这张参考图原样重绘为可编辑原生 PPT","--source",str(src)]
    out=tmp_path/"fig"
    blocked=call([*args,"--output",str(out)],capsys,code=2)
    p=blocked["reference_inspection"]["reviewed_plan_starters"]
    spec=p["common"]|p["variants"]["plan_template"]
    # Explicitly authored visible marks, not inferred chemistry or a visual pass.
    spec["objects"]=[{"id":"box","kind":"rect","box_px":[12,14,44,31],"fill":"345678"},
                     {"id":"rule","kind":"path","path_px":[["M",23,76],["L",149,76]],"stroke":"527384","width_pt":2}]
    plan=tmp_path/"reviewed.json";plan.write_text(json.dumps(spec))
    good=call([*args,"--source",str(plan),"--output",str(out)],capsys)
    assert good["status"]=="succeeded" and "reference_inspection" not in good and not good["deliverable_ready"]
    ppt=Path(good["result"]["path"]); assert {s.name for s in Presentation(ppt).slides[0].shapes}=={"box","rule"}
    with ZipFile(ppt)as pkg:assert not any(p.startswith("ppt/media/")for p in pkg.namelist())
    assert src.read_bytes()==before


def test_unknown_warnings_and_skip_reasons_survive_without_mutating_full_state():
    raw={"scene_candidates":{"review_regions":{str(i):[i,0,1,1] for i in range(9)},
            "circular_arc_hints":{"status":"skipped","exhaustive":False,"reason":"unsafe to enumerate","candidates":[]},
            "future_warning":{"message":"needs manual evidence"}},"future_binding":{"sha256":"separate"},
         "capability_handoffs":[{"doc":"plain"},{"doc":"plain"},{"doc":"surface"}],
         "optional_for_changed_style_or_separate_data":["optics"]}
    original=deepcopy(raw); b=compact(raw);assert raw==original
    s=b["observation_summary"];assert s["review_regions_count"]==9 and len(s["first_review_regions_px"])==3
    assert s["circular_arc_hints"]["reason"]=="unsafe to enumerate" and s["future_warning"]==raw["scene_candidates"]["future_warning"]
    assert b["future_binding"]==raw["future_binding"] and b["available_guides_not_detections"]==["plain","surface"]
    assert b["deferred_for_changed_style_or_separate_data"]==1 and "optics" not in str(b)


def test_reference_measurements_saved_once_without_deck_or_second_inspection(tmp_path,capsys):
    src = jpeg(tmp_path)
    args = ["--brief", "--request", "按这张参考图复原原生 PPT", "--source", str(src)]
    raw = call(args, capsys)["reference_inspection"]
    dest = tmp_path / "evidence.json"
    result = call([*args, "--reference-json", str(dest)], capsys)
    assert json.loads(dest.read_bytes()) == raw
    assert result["reference_json"]["sha256"] == hashlib.sha256(dest.read_bytes()).hexdigest()
    assert result["reference_inspection"]["schema"] == "scientific-reference-handoff-brief-v1"
    assert "--request" not in result["reference_inspection"]["full_handoff"]
    assert not list(tmp_path.glob("*.pptx"))
    with pytest.raises(SystemExit):
        main([*args, "--reference-json", str(dest)])
    assert json.loads(dest.read_bytes()) == raw
    for extra in (["--execute"], ["--allow-host"], ["--source", str(src)]):
        with pytest.raises(SystemExit):
            main([*args, "--reference-json", str(tmp_path/"bad.json"), *extra])
        assert not (tmp_path/"bad.json").exists()


def test_reference_inspection_does_not_import_pptx_writer(tmp_path):
    import subprocess

    code = """
import sys
sys.path.insert(0, sys.argv[1])
from scientific_ppt import main
main(['--brief','--request','按参考图复原成原生可编辑 PPT','--source',sys.argv[2]])
assert 'pptx' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(SCRIPTS), str(jpeg(tmp_path))],
                            capture_output=True, check=True)
    assert json.loads(result.stdout)["route"] == "reference_figure_reconstruction"


def test_brief_transitions_only_after_source_and_scene_validation(tmp_path, capsys):
    image=jpeg(tmp_path);config=tmp_path/"reviewed.json"
    q=["--request","按这张参考图原样重建为可编辑原生PPT","--source",str(image)]
    spec={"source":image.name,"sha256":hashlib.sha256(image.read_bytes()).hexdigest(),"delivery_mode":"Native",
          "scene_ir":{"schema_version":1,"page":{"width":180,"height":110},
                      "objects":[{"id":"Face","type":"rect","geometry":{"x":12,"y":14,"width":43,"height":30},
                                  "style":{"fill":"345678"}}]}}
    config.write_text(json.dumps(spec));args=q+["--source",str(config)]
    unchanged=call(args,capsys)["reference_inspection"]
    assert unchanged["stage"]=="inspect_then_agent_plan" and unchanged["capability_handoffs"]
    out=call(args+["--brief"],capsys);state=out["reference_inspection"]
    assert out["source_binding"]["state"]=="bound_not_executed" and state["stage"]=="reviewed_plan_bound"
    assert state["plan_kind"]=="scene_ir" and state["object_count_including_groups"]==1
    assert state["sha256"]==spec["sha256"] and state["plan_sha256"]==hashlib.sha256(config.read_bytes()).hexdigest()
    assert "--execute --output" in state["next_action"] and "capability_handoffs" not in state
    # Wrong source bytes, renamed attachment, empty scene, unknown generator,
    # or registered primitive with missing geometry must NOT suppress guidance.
    for op in ("hash","source","empty","unknown","geometry"):
        bad=deepcopy(spec);node=bad["scene_ir"]["objects"][0]
        if op=="hash":bad["sha256"]="0"*64
        if op=="source":bad["source"]="different.jpg"
        if op=="empty":bad["scene_ir"]["objects"]=[]
        if op=="unknown":node["type"]="unregistered_fixture"
        if op=="geometry":node["geometry"]={}
        config.write_text(json.dumps(bad));err=call(args+["--brief"],capsys)
        assert err["source_binding"]["state"]=="invalid_supplied_input" and err["source_binding"]["input_issue"]
        assert err["reference_inspection"]["stage"]=="inspect_then_agent_plan"
    bare=call(q+["--brief"],capsys)
    assert bare["reference_inspection"]["stage"]=="inspect_then_agent_plan"
    config.write_text(json.dumps(spec));prior=image.read_bytes()
    Image.new("RGB",(180,110),"#112233").save(image)
    changed=call(args+["--brief"],capsys)
    assert changed["source_binding"]["state"]=="invalid_supplied_input"
    assert changed["reference_inspection"]["sha256"] != spec["sha256"]
    image.write_bytes(prior);config.unlink()
    with pytest.raises(SystemExit) as missing:main(args+["--brief"])
    assert missing.value.code==2 and "Missing supplied source or reviewed plan" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.pptx"))
