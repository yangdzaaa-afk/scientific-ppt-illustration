# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_pptx import audit, validate_delivery_mode  # noqa: E402
from figure_reconstruction import describe  # noqa: E402
from query_capabilities import route_task  # noqa: E402
from reference_reconstruction import assess, build, inspect_reference, plan  # noqa: E402


def test_strong_reference_requests_use_dedicated_route():
    result = route_task("用 pptskill 按参考图做一个可拆分编辑的 PPT")
    assert result["route"] == "reference_figure_reconstruction"
    assert result["entry"].endswith("reference_reconstruction.py")
    assert result["forbid_full_slide_picture"] is True
    assert result["review_required"] is True


def test_generic_image_placement_keeps_rendered_route():
    assert route_task("把图片放到 PPT")['route'] == 'image_placement'


def test_reference_workflow_builds_explicit_native_report(tmp_path):
    image = tmp_path / "reference.png"
    Image.new("RGB", (160, 100), "white").save(image)
    request = tmp_path / "request.json"
    spec = {
        "source": image.name,
        "sha256": describe(image.read_bytes())["sha256"],
        "width_mm": 80,
        "delivery_mode": "Native",
        "visual_review": False,
        "objects": [
            {"id": "frame", "kind": "rect", "box_px": [0, 0, 160, 100], "stroke": "333333"},
            {"id": "label", "kind": "label", "box_px": [20, 20, 80, 20], "text": "CO_{2}", "size_pt": 10},
        ],
    }
    request.write_text(json.dumps(spec), "utf-8")
    inspected = inspect_reference(image)
    assert inspected["requires_explicit_objects"] is True
    assert plan(request)["object_count"] == 2
    report = build(request, tmp_path / "output")
    assert report["workflow"] == "reference_figure_reconstruction"
    assert report["delivery_mode"] == "Native"
    assert report["reference_image_used"] is False
    assert report["quality_gate"]["reference_visual_comparison"] == "not_run"
    assert (tmp_path / "output/figure.pptx").is_file()


def test_native_mode_rejects_picture_delivery(tmp_path):
    path = tmp_path / "picture.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "red").save(image)
    slide.shapes.add_picture(str(image), 0, 0, prs.slide_width, prs.slide_height)
    prs.save(path)
    report = validate_delivery_mode(path, "Native", require_split=True)
    assert report["top_level_picture_count"] == 1
    assert report["full_slide_pictures"]
    assert report["rendered_only_candidate"] is True
    assert report["errors"]
    assert any("Split-editable" in error for error in report["errors"])


def test_hybrid_report_records_picture_boundary(tmp_path):
    path = tmp_path / "hybrid.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "red").save(image)
    slide.shapes.add_picture(str(image), Inches(1), Inches(1), Inches(2), Inches(2))
    prs.save(path)
    assert audit(path, require_split=True)["errors"]
    assert audit(path)["delivery_mode"] == "Rendered"
    for i in range(2):
        slide.shapes.add_textbox(Inches(4), Inches(i+1), Inches(1), Inches(1)).text = str(i)
    prs.save(path)
    report = validate_delivery_mode(path, "Hybrid", require_split=True)
    assert report["delivery_mode"] == "Hybrid"
    assert report["top_level_picture_count"] == 1
    assert not report["errors"]


def test_rotated_picture_is_unknown_and_cannot_pass_split_gate(tmp_path):
    path = tmp_path / "rotated.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "red").save(image)
    picture = slide.shapes.add_picture(str(image), 0, 0, prs.slide_width, prs.slide_height)
    picture.rotation = 10
    prs.save(path)
    report = validate_delivery_mode(path, "Hybrid", require_split=True)
    assert report["top_level_picture_count"] == 1
    assert report["picture_coverage_unknown"]
    assert any("could not be verified" in error for error in report["errors"])


def test_assess_separates_structural_pass_from_visual_fidelity(tmp_path):
    image = tmp_path / "reference.png"
    Image.new("RGB", (80, 60), "white").save(image)
    pptx = tmp_path / "old.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Inches(1), Inches(1)).text = "legacy"
    prs.save(pptx)
    (tmp_path / "reconstruction.json").write_text(json.dumps({
        "objects": [{"annotation": {"kind": "ellipse"}}],
        "powerpoint_validation": "not_run",
    }), "utf-8")
    result = assess(pptx)
    assert result["structural_errors"] == []
    assert result["visual_fidelity"] == "unverified"
    assert any("Native/Hybrid/Rendered" in item for item in result["quality_findings"])
    assert any("primitive-only" in item for item in result["quality_findings"])


def surface_request(folder, host=False):
    # Blank coordinate fixture, not a reference resemblance benchmark.
    src = folder / "bounds.png"
    Image.new("RGB", (500, 300), "white").save(src)
    spec = dict(
        source=src.name, sha256=describe(src.read_bytes())["sha256"], width_mm=100,
        style_policy={"mode":"enhance","requested_change":"Add projected material shading in this blank-coordinate construction fixture"},
        visual_review=host, review_regions={"patch": [20, 80, 450, 210]},
        objects=[
            dict(kind="surface", id="patch", corners_px=[[155, 90], [445, 124], [328, 258], [36, 196]],
                 diameters_px=[32, 39], colors=[["397B96"] * 10 for _ in range(7)]),
            dict(kind="path", id="fade", path_px=[["M", 40, 60], ["L", 105, 63],
                 ["L", 105, 37], ["Z"]], fill=dict(stops=[[0, "E38747", 0], [100, "E38747", 95]])),
            dict(kind="sphere", id="marker", box_px=[87, 31, 38, 38], fill="E38747"),
            dict(kind="path", id="arrow", path_px=[["M", 130, 50], ["Q", 186, 10, 242, 58]],
                 arrow=True, stroke="293B4D", dash="dash"),
            dict(kind="label", role="equation", id="variable", box_px=[249, 32, 64, 38],
                 text="E_c", size_pt=14, italic=True),
            dict(kind="label", id="index", box_px=[20, 104, 42, 26], text="A", size_pt=10, rotation=-90),
        ])
    config = folder / "spec.json"
    config.write_text(json.dumps(spec), "utf8")
    return config


def test_native_projected_surface_and_equation(tmp_path):
    config = surface_request(tmp_path)
    assert plan(config)["expanded_object_count"] == 75
    report = build(config, tmp_path / "out")
    assert report["delivery_status"] == "draft_pending_visual_review"
    deck = Presentation(tmp_path / "out/figure.pptx")
    shapes = deck.slides[0].shapes
    assert len(shapes) == 75
    assert shapes[0].name == "patch/0/0" and shapes[69].name == "patch/6/9"
    assert shapes[69].width > shapes[0].width
    assert shapes[0]._element.xpath("count(.//a:gradFill)") == 1
    assert shapes[0]._element.xpath(".//a:outerShdw")
    assert shapes[70]._element.xpath(".//a:alpha[@val='0']")
    assert shapes[72]._element.xpath(".//a:prstDash[@val='dash']")
    assert shapes[73].text == "Ec"
    assert shapes[73]._element.xpath(".//a:rPr[@baseline='-25000']")
    assert shapes[74].rotation == 270
    assert report["delivery_boundary"]["native_objects"] == 75
    assert not report["quality_gate"]["visual_risks"]


def test_hybrid_requires_real_independent_asset(tmp_path):
    config = surface_request(tmp_path)
    spec = json.loads(config.read_text())
    spec.update(delivery_mode="Hybrid")
    config.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="actual local"):
        build(config, tmp_path / "out")
    img = tmp_path / "detail.png"
    Image.new("RGB", (30, 30), "blue").save(img)
    spec["objects"].append(dict(id="detail", kind="image", asset=img.name,
                                sha256=describe(img.read_bytes())["sha256"], box_px=[425, 10, 30, 30]))
    config.write_text(json.dumps(spec))
    report = build(config, tmp_path / "out")
    assert report["delivery_mode"] == "Hybrid"
    assert report["rendered_components"] == ["detail"]
    assert report["reference_slide"] is None
    assert report["delivery_boundary"]["native_objects"] == 75


def test_visual_risks_and_region_localization(tmp_path):
    from figure_reconstruction import visual_risks, compare_regions
    items = [
        dict(id="foo_plane", kind="path", path_px=[["M", 0, 0], ["L", 60, 0], ["L", 0, 60], ["Z"]]),
        dict(id="foo_ball_1", kind="ellipse", box_px=[36, 36, 8, 8]),
        dict(id="foo_ball_2", kind="ellipse", box_px=[6, 6, 8, 8]),
        dict(id="foo_free", kind="ellipse", box_px=[36, 36, 8, 8]),
        dict(id="label", kind="label", text="t_c"),
    ]
    risks = visual_risks(items)
    assert risks[0]["risk"] == "literal_script_marker"
    assert risks[1]["examples"] == ["foo_ball_1"]
    original = Image.new("RGB", (80, 40), "white")
    original.save(tmp_path / "export.png")
    original.paste("black", (45, 0, 62, 40))
    original.save(tmp_path / "reference.png")
    rows = compare_regions(tmp_path / "reference.png", tmp_path / "export.png", [0, 0, 80, 40],
                           {"left": [0, 0, 40, 40], "right": [40, 0, 40, 40]})
    assert rows[0]["region"] == "right" and rows[0]["possible_detail_loss"]
    assert rows[1]["mean_abs_rgb_0_255"] == 0


def test_original_prompt_resolves_without_hijacking_other_pptskill_requests():
    from query_capabilities import query, read_catalog
    rows = read_catalog()
    assert query(rows, text="用pptskill做一个这个图")[0]["id"] == "C128"
    assert route_task("用pptskill改第三页单个原子颜色")["route"] != "reference_figure_reconstruction"
    assert route_task("用pptskill把图片放到 PPT")["route"] == "image_placement"


def test_shared_particle_pattern_is_reviewed_without_rewriting():
    from figure_reconstruction import visual_risks
    items = [dict(id=f"{prefix}_label_{i}", kind="label", text=label,
                  box_px=[offset + 5*i, i*10, 5, 10])
             for prefix, offset in (("A", 10), ("B", 120))
             for i, label in enumerate(["A", "B", "C", "D"])]
    assert visual_risks(items)[0]["risk"] == "repeated_label_layout"
    items[-1]["text"] = "different"
    assert not visual_risks(items)


def test_split_without_mode_rejects_overlays_and_near_full_picture(tmp_path):
    path = tmp_path / "overlay.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "red").save(image)
    slide.shapes.add_picture(str(image), 0, 0, int(.99*prs.slide_width), prs.slide_height)
    for i in range(2):
        slide.shapes.add_textbox(Inches(4), Inches(i+1), Inches(1), Inches(1)).text = str(i)
    prs.save(path)
    assert audit(path)["delivery_mode"] == "Hybrid"
    assert any("near-full" in e for e in audit(path, require_split=True)["errors"])
    assert validate_delivery_mode(path, "Native")["errors"]


def test_scene_candidates_keep_shared_band_and_panel_coordinates(tmp_path):
    image = Image.new("RGB", (400, 240), "white")
    for box in ((199, 0, 201, 210), (20, 12, 156, 195), (230, 12, 380, 195),
                (5, 210, 395, 212), (30, 218, 370, 225)):
        image.paste("black", box)
    image.save(tmp_path/"ref.png")
    candidates = inspect_reference(tmp_path/"ref.png")["scene_candidates"]
    assert candidates["review_regions"] == {"panel-1-1": [0, 0, 200, 210],
                                            "panel-1-2": [200, 0, 200, 210],
                                            "shared-band-candidate": [0, 210, 400, 30]}
    assert candidates["blocks"] and candidates["requires_review"]


def transfer_request(folder):
    src = folder/"ref.png"
    Image.new("RGB", (800, 360), "white").save(src)
    spec = dict(source=src.name, sha256=describe(src.read_bytes())["sha256"], width_mm=160,
                style_policy={"mode":"enhance","requested_change":"Add material-specific lighting to the illustrative donor and acceptor"},
                visual_review=False, objects=[
                    dict(id="a", kind="sphere", box_px=[72, 148, 84, 84], role="metal",
                         fill="C77945", appearance="auto"),
                    dict(id="b", kind="sphere", box_px=[644, 148, 84, 84], role="oxide",
                         fill="C77945", appearance="auto"),
                    dict(id="wall", kind="rect", box_px=[360, 134, 80, 114], fill="8090AA"),
                    dict(id="fixed", kind="label", anchor_id="a", text="Donor", size_pt=10,
                         box_px=[55, 92, 120, 40]),
                    dict(id="moving", kind="label", anchor_id="flow", text="e⁻", size_pt=12)],
                relations=[dict(id="flow", type="electron_transfer", source="a", target="b",
                                condition="schematic")])
    path = folder/"request.json"
    path.write_text(json.dumps(spec))
    return path


def test_scene_composes_native_geometry_persists_links_and_pins(tmp_path):
    from edit_native import read_inventory
    path = transfer_request(tmp_path)
    scene = plan(path)["scene"]
    assert scene["label_boxes"]["fixed"] == [55, 92, 120, 40]
    assert [m["appearance"] for m in scene["materials"]] == ["polished_surface", "satin_surface"]
    assert scene["relations"][0]["path_px"][1][0] == "Q"
    _, y, _, h = scene["label_boxes"]["moving"]
    # Either side can be shorter. Require clearance from the actual curve and wall.
    midpoint_y = (190 + scene["relations"][0]["path_px"][1][2])/2
    assert (y+h < midpoint_y < 134) or (y > midpoint_y > 248)
    assert build(path, tmp_path/"out")["scene"] == scene
    pptx = tmp_path/"out/figure.pptx"
    shapes = Presentation(pptx).slides[0].shapes
    assert len(shapes) == 6 and shapes[5]._element.xpath(".//a:tailEnd")
    assert shapes[0]._element.xpath(".//a:gs/a:srgbClr/@val")[0] != shapes[1]._element.xpath(
        ".//a:gs/a:srgbClr/@val")[0]
    rows = read_inventory(pptx, slide=1)["slides"][0]["shapes"]
    assert rows[4]["metadata"]["anchor_id"] == "flow"
    assert rows[5]["metadata"]["relation"] == dict(type="electron_transfer", source="a",
                                                  target="b", condition="schematic")


@pytest.mark.parametrize("change", [dict(source="missing"), dict(target="a"), dict(id="a"),
                                    dict(type="guessed"), dict(width_pt=-1)])
def test_invalid_relations_leave_no_partial_deck(tmp_path, change):
    path = transfer_request(tmp_path)
    spec = json.loads(path.read_text())
    spec["relations"][0].update(change)
    path.write_text(json.dumps(spec))
    with pytest.raises(ValueError):
        build(path, tmp_path/"out")
    assert not (tmp_path/"out").exists()


def test_direction_warning_preserves_author_decision(tmp_path):
    path = transfer_request(tmp_path)
    spec = json.loads(path.read_text())
    spec["objects"][0].update(role="electron_acceptor", appearance="atom")
    path.write_text(json.dumps(spec))
    scene = plan(path)["scene"]
    assert scene["risks"][0]["risk"] == "check_transfer_direction"
    assert scene["relations"][0]["source"] == "a"
    assert len(scene["materials"]) == 1


def test_composition_detects_displacement_and_label_risks():
    from reference_scene import compare_composition, label_risks
    a = Image.new("RGB", (100, 60), "white")
    a.paste("black", (5, 10, 36, 50))
    b = a.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    assert not compare_composition(a, a)["review"]
    assert "check displaced visual weight" in compare_composition(a, b)["review"]
    labels = [dict(id=str(i), box_px=[10+i, 20, 30, 30], kind="label", color="BBBBBB")
              for i in range(2)]
    assert {r["risk"] for r in label_risks(labels)} == {"possible_label_overlap", "check_label_on_white"}


def test_reciprocal_transfers_use_separate_lanes(tmp_path):
    path = transfer_request(tmp_path)
    spec = json.loads(path.read_text())
    spec["objects"] = spec["objects"][:2]
    spec["relations"].append(dict(spec["relations"][0], id="reverse", source="b", target="a"))
    path.write_text(json.dumps(spec))
    scene = plan(path)["scene"]
    assert scene["risks"][0]["risk"] == "confirm_reverse_process"
    forward, reverse = (edge["path_px"] for edge in scene["relations"])
    assert forward[0][2] != reverse[0][2]
    assert forward[0][1] < forward[-1][1] and reverse[0][1] > reverse[-1][1]


def test_reference_swatch_identity_is_only_a_candidate(tmp_path):
    from PIL import ImageDraw
    image = Image.new("RGB", (400, 240), "white")
    paint = ImageDraw.Draw(image)
    paint.line((3, 204, 397, 204), fill="black", width=2)
    for x, y, color in ((50, 70, "red"), (55, 210, "red"), (190, 210, "blue"), (315, 210, "orange")):
        paint.ellipse((x, y, x+22, y+22), fill=color)
    image.save(tmp_path/"ref.png")
    scene = inspect_reference(tmp_path/"ref.png")["scene_candidates"]
    assert len(scene["swatch_candidates"]) == 3
    assert scene["round_candidates"][0]["swatch_index"] == 0
    assert scene["round_candidates"][0]["delta_e00"] == 0
    assert scene["requires_review"]


def test_particle_fields_exclude_labels_and_routes_and_reproduce(tmp_path):
    from shapely.geometry import Point, LineString, box
    from reference_scene import prepare_scene
    path = transfer_request(tmp_path)
    spec = json.loads(path.read_text())
    spec["objects"].pop(2)  # unobstructed shaft
    spec["light_from"] = [1, -1]
    spec["particle_fields"] = [dict(id=key, count=20, seed=42, diameters_px=[12, 24],
                                    gap_px=5, schematic=True, fill="31A799", appearance="water_drop",
                                    box_px=[0, 0, 800, 360], density=direction)
                               for key, direction in (("feed", "left"), ("filtrate", "right"))]
    args = (spec, tmp_path/"ref.png", (800, 360))
    items, scene = prepare_scene(*args)
    assert prepare_scene(*args) == (items, scene)
    particles = items[-40:]
    assert len({o["id"] for o in particles}) == 40
    route = LineString([cmd[1:] for cmd in scene["relations"][0]["path_px"]])
    obstacles = [route]
    for x, y, w, h in scene["label_boxes"].values():
        obstacles.append(box(x, y, x+w, y+h))
    for item in particles:
        x, y, d, _ = item["box_px"]
        center = Point(x+d/2, y+d/2)
        assert all(center.distance(g) >= d/2+5 for g in obstacles)
        obstacles.append(center.buffer(d/2))
    assert sum(o["box_px"][0] for o in particles[:20]) < sum(o["box_px"][0] for o in particles[20:])
    path.write_text(json.dumps(spec))
    build(path, tmp_path/"out")
    shapes = Presentation(tmp_path/"out/figure.pptx").slides[0].shapes
    from edit_native import read_inventory
    meta = read_inventory(tmp_path/"out/figure.pptx", slide=1)["slides"][0]["shapes"][-1]["metadata"]
    assert meta["schematic"] is True and meta["particle_field"] == "filtrate"
    droplet = shapes[-1]._element
    assert int(droplet.xpath(".//a:fillToRect/@l")[0]) > 50000
    assert int(droplet.xpath(".//a:outerShdw/@dir")[0]) == 135*60000
    assert droplet.xpath(".//a:gradFill//a:alpha[@val='32000']")


@pytest.mark.parametrize("updates", [{"schematic": False}, {"count": -1}, {"box_px": [0, 0, 20, 20]}])
def test_particles_cannot_be_implied_or_silently_dropped(tmp_path, updates):
    path = transfer_request(tmp_path)
    spec = json.loads(path.read_text())
    field = dict(id="gas", count=5, diameters_px=[20, 20], box_px=[0, 0, 400, 300],
                 fill="008080", schematic=True)
    field.update(updates)
    spec["particle_fields"] = [field]
    path.write_text(json.dumps(spec))
    with pytest.raises(ValueError):
        build(path, tmp_path/"out")
    assert not (tmp_path/"out").exists()


@pytest.mark.parametrize("changed_elsewhere", [False, True])
def test_preview_patch_accepts_only_visible_local_improvement(tmp_path, monkeypatch, changed_elsewhere):
    from contextlib import nullcontext
    import office_session
    import powerpoint_visual_review as host
    from hashlib import sha256

    calls = []
    sessions = []
    def session():
        sessions.append(1)
        return nullcontext(None)

    def render(app, source, saved, folder, result):
        shapes = Presentation(source).slides[0].shapes
        rgb = shapes[1]._element.xpath(".//a:rPr/a:solidFill/a:srgbClr/@val")[0]
        assert shapes[2]._element.xpath(".//a:rPr/a:solidFill/a:srgbClr/@val")[0] == "273545"
        calls.append(rgb)
        img = Image.new("RGB", (400, 180), "#102D3D")
        img.paste("#"+rgb, (35, 32, 65, 42))
        if len(calls) > 1 and changed_elsewhere:
            img.putpixel((399, 170), (255, 255, 255))
        img.save(folder/"page-1.png")
        result.update(powerpoint_reopen="pass", visual_export="pass", pdf_export="pass", slides_after=[3])

    monkeypatch.setattr(office_session, "powerpoint_session", session)
    monkeypatch.setattr(host, "_roundtrip", render)
    path = transfer_request(tmp_path)
    spec = json.loads(path.read_text())
    spec.pop("relations")
    spec.update(region_px=[100, 50, 400, 180], visual_review=True, objects=[
        dict(kind="rect", id="bg", fill="102D3D", box_px=[100, 50, 400, 180]),
        dict(kind="label", id="auto", text="CO₂", size_pt=9, box_px=[120, 70, 100, 40]),
        dict(kind="label", id="fixed", text="Cu", size_pt=9, box_px=[330, 70, 100, 40], color="273545")])
    path.write_text(json.dumps(spec))
    report = build(path, tmp_path/"out")
    assert calls == ["203946", "FFFFFF"] and len(sessions) == 1
    target = tmp_path/"out/figure.pptx"
    assert report["figure_sha256"] == sha256(target.read_bytes()).hexdigest()
    feedback = report["quality_gate"]["label_feedback"]
    assert feedback["status"] == ("retained_original" if changed_elsewhere else "applied")
    expected = "203946" if changed_elsewhere else "FFFFFF"
    shape = Presentation(target).slides[0].shapes[1]
    assert set(shape._element.xpath(".//a:rPr/a:solidFill/a:srgbClr/@val")) == {expected}
    assert shape._element.xpath(".//a:rPr[@baseline='-25000']")
    assert not (tmp_path/"out/review/refined.pptx").exists()
    risks = assess(target)["visual_risks"]
    assert {r["id"] for r in risks if r["risk"] == "low_local_contrast"} == (
        {"fixed", "auto"} if changed_elsewhere else {"fixed"})


def test_unified_reference_dispatch_uses_same_advanced_composition(tmp_path):
    from scientific_ppt import run_request
    image = tmp_path / 'reference.png'
    Image.new('RGB', (800, 360), 'white').save(image)
    recipe = tmp_path / 'annotated.json'
    spec = {'source': image.name, 'sha256': describe(image.read_bytes())['sha256'],
            'width_mm': 160, 'delivery_mode': 'Native', 'visual_review': False,
            'objects': [
                {'id': 'a', 'kind': 'sphere', 'box_px': [72, 148, 84, 84], 'role': 'metal',
                 'fill': 'C77945', 'appearance': 'auto'},
                {'id': 'b', 'kind': 'sphere', 'box_px': [644, 148, 84, 84], 'role': 'oxide',
                 'fill': '168080', 'appearance': 'auto'},
                {'id': 'e', 'kind': 'label', 'anchor_id': 'transfer', 'text': 'e⁻', 'size_pt': 13}],
            'relations': [{'id': 'transfer', 'type': 'electron_transfer', 'source': 'a', 'target': 'b', 'condition': 'schematic'}]}
    recipe.write_text(json.dumps(spec), encoding='utf-8')
    before = image.read_bytes(), recipe.read_bytes()
    direct = build(recipe, tmp_path / 'direct')
    for sources, dirname in [([recipe], 'unified'), ([image, recipe], 'unified-with-reference')]:
        state = run_request('用 pptskill 按参考图做一个可拆分编辑的 PPT', sources=sources, destination=tmp_path / dirname)
        assert state['status'] == 'succeeded'
        report = state['artifacts']['result_1']['metadata']['report']
        assert report['scene']['relations'] == direct['scene']['relations']
        assert report['scene']['materials'] == direct['scene']['materials']
        assert report['scene']['anchors'] == direct['scene']['anchors']
        assert report['delivery_mode'] == 'Native'
        from edit_native import read_inventory
        rows = read_inventory(tmp_path / dirname / 'figure.pptx')['slides'][0]['shapes']
        assert any('transfer' in r['name'] for r in rows)
        assert len(rows) >= 4
    assert (image.read_bytes(), recipe.read_bytes()) == before


def test_complex_reference_inspection_returns_agent_handoff_not_flat_or_fake_deck(tmp_path, capsys):
    from scientific_ppt import main, run_request, plan_request
    from PIL import ImageDraw
    img = tmp_path / 'complex.png'
    image = Image.new('RGB', (180, 100), 'white')
    draw = ImageDraw.Draw(image)
    for x in range(30, 150):
        draw.line((x, 20, x, 79), fill=(x, 100, 160))
    image.save(img)
    raw = img.read_bytes()
    request = '照着这个图复原成可编辑PPT'
    plan = plan_request(request, sources=[img])
    assert plan['route']['route'] == 'reference_figure_reconstruction'
    assert plan['reference_inspection']['source'] == img.name
    assert plan['reference_inspection']['sha256'] == describe(raw)['sha256']
    assert any('sphere_material' in h['parameters'] for h in plan['reference_inspection']['capability_handoffs'])
    out = tmp_path / 'out'
    state = run_request(request, sources=[img], destination=out)
    assert state['status'] == 'needs_input' and not out.exists() and img.read_bytes() == raw
    assert state['reference_inspection']['stage'] == 'inspect_then_agent_plan'
    assert state['reference_inspection']['plan_template']['objects'] == []
    assert state['reference_inspection']['automatic_limit']
    main(['--brief', '--request', request, '--source', str(img)])
    brief = json.loads(capsys.readouterr().out)
    assert brief['reference_inspection']['reference_path'] == str(img)
    # The same compact discovery must not turn explicit raster placement into reconstruction.
    assert plan_request('把这张图片放到 PPT', sources=[img])['route']['route'] != 'reference_figure_reconstruction'


def test_reviewed_reference_plan_must_bind_supplied_image(tmp_path):
    from scientific_ppt import run_request
    a, b = tmp_path/'a.png', tmp_path/'b.png'
    Image.new('RGB', (160, 100), 'white').save(a)
    Image.new('RGB', (160, 100), 'black').save(b)
    recipe = tmp_path/'r.json'
    recipe.write_text(json.dumps({'source': a.name, 'sha256': describe(a.read_bytes())['sha256'],
                                  'width_mm': 90, 'visual_review': False, 'objects': [
                                      {'id':'a', 'kind':'rect', 'box_px':[10,10,30,30], 'fill':'000000'}]}))
    out = tmp_path/'out'
    result = run_request('按参考图重绘可编辑 PPT', sources=[b, recipe], destination=out)
    assert result['status'] == 'failed' and not out.exists()
    assert any('exact supplied reference' in (n.get('error') or '') for n in result['nodes'])


def test_flat_reference_exact_components_still_recover_editable(tmp_path):
    from PIL import ImageDraw
    from scientific_ppt import run_request
    img = tmp_path/'flat.png'
    image = Image.new('RGB', (180,100), 'white'); d = ImageDraw.Draw(image)
    d.rectangle((10,10,80,40), fill='red'); d.ellipse((100,20,140,60), fill='blue'); image.save(img)
    out = tmp_path/'out'
    state = run_request('用pptskill做一个这个图', sources=[img], destination=out)
    assert state['status'] == 'succeeded'
    assert len(Presentation(out/'figure.pptx').slides[0].shapes) == 2


def _advanced_reference_fixture(folder):
    image=folder/'reference.png';original=Image.new('RGB',(400,200),'white')
    # A material-matching fixture needs an actual locally shaded object, not
    # an empty sheet that implicitly authorizes glossy lighting.
    for yy in range(52,109):
        for xx in range(82,139):
            if (xx-110)**2+(yy-80)**2<=28**2:
                from math import exp, sqrt
                u,v=(xx-110)/28,(yy-80)/28
                z=sqrt(max(0,1-u*u-v*v))
                shade=.56+.44*max(0,-.44*u-.55*v+.72*z)
                highlight=90*exp(-((u+.35)**2+(v+.4)**2)/.024)
                original.putpixel((xx,yy),tuple(min(255,round(c*shade+highlight)) for c in (190,152,123)))
    original.save(image)
    scene={'schema_version':1,'page':{'width':400,'height':200},'objects':[
        {'id':'bead','type':'sphere_material','geometry':{'frame':{'center':[110,80],'radius':28},
         'material':{'material':'metal','base_rgb':'B88763','opacity':60},
         'appearance':{'kind':'native_metal','shadow':True}}},
        {'id':'dot','type':'ellipse','geometry':{'x':220,'y':65,'width':50,'height':50},
         'style':{'fill':'DDE6EC'},'metadata':{'role':'schematic_site'}},
        {'id':'support','type':'rect','geometry':{'x':50,'y':140,'width':300,'height':20},'style':{'fill':'334455'}}]}
    config=folder/'reviewed-scene.json';spec={'source':image.name,'sha256':describe(image.read_bytes())['sha256'],
        'delivery_mode':'Native','visual_review':False,'scene_ir':scene}
    config.write_text(json.dumps(spec));return image,config,spec


def test_reference_build_is_independent_of_unified_dispatch(monkeypatch, tmp_path):
    # A direct build must not import the high-level dispatcher or implicitly
    # reach unrelated handlers. Both entry points publish via scene_delivery.
    from reference_reconstruction import build
    from edit_native import read_inventory

    image, config, _ = _advanced_reference_fixture(tmp_path)
    before = image.read_bytes()
    monkeypatch.setitem(sys.modules, 'workflow_actions', None)
    out = tmp_path / 'direct-native'
    report = build(config, out)
    assert report['backend'] == 'scene_ir' and report['reference_image_used'] is False
    assert (out/'scene.record.json').is_file()
    assert all(s['type'] != 'pic' for s in read_inventory(out/'figure.pptx')['slides'][0]['shapes'])
    assert image.read_bytes() == before


def test_reference_scene_bridge_advanced_output_and_actual_next_edit(tmp_path):
    from scientific_ppt import run_request
    from edit_native import patch_pptx, read_inventory
    image,config,spec=_advanced_reference_fixture(tmp_path)
    before=image.read_bytes(),config.read_bytes()
    planned=plan(config);assert planned['backend']=='scene_ir' and 'sphere_material' in planned['selected_generator_kinds']
    out=tmp_path/'reference-build';state=run_request('按参考图重建可编辑PPT',sources=[image,config],destination=out)
    assert state['status']=='succeeded'
    report=state['artifacts']['result_1']['metadata']['report']
    assert report['backend']=='scene_ir' and report['reference_image_used'] is False
    assert report['delivery_status']=='draft_pending_visual_review'
    assert 'sphere_material' in report['selected_generator_kinds'] and report['native_editability']['semantic_scene_objects']==3
    assert json.loads((out/'scene.source.json').read_text())==spec['scene_ir']
    assert (out/'scene.record.json').is_file() and (out/'figure.pptx').is_file()
    rows=read_inventory(out/'figure.pptx')['slides'][0]['shapes'];assert all(x['type']!='pic' for x in rows)
    edited=tmp_path/'renative.pptx';patch_pptx(out/'figure.pptx',edited,[{'slide':1,'semantic_id':'dot','fill_rgb':'CC3311'}])
    after=read_inventory(edited)['slides'][0]['shapes'];assert next(x for x in after if x.get('semantic_id')=='dot')['fill']['rgb']=='CC3311'
    updated=tmp_path/'update';s=run_request('把 dot 的填充改成浅蓝',sources=[out/'scene.source.json'],destination=updated)
    assert s['status']=='succeeded'
    assert str(next(sh for sh in Presentation(updated/'updated.pptx').slides[0].shapes if sh.name=='dot').fill.fore_color.rgb)=='A8D5E8'
    # In a second round, edit an actual already-modified file, not a freshly
    # rendered substitute. Preserve the unrelated prior native fill and group.
    manual=tmp_path/'manual.pptx'
    patch_pptx(out/'figure.pptx',manual,[{'slide':1,'semantic_id':'support','fill_rgb':'84A090'}])
    saved_before=manual.read_bytes()
    continued=tmp_path/'continued'
    result=run_request('把 dot 的填充改成浅蓝',sources=[out/'scene.source.json',out/'figure.pptx',manual],destination=continued)
    assert result['status']=='succeeded',result.get('errors')
    saved=Presentation(continued/'updated.pptx')
    actual={shape.name:shape for shape in saved.slides[0].shapes}
    assert str(actual['dot'].fill.fore_color.rgb)=='A8D5E8'
    assert str(actual['support'].fill.fore_color.rgb)=='84A090'
    original={shape.name:shape for shape in Presentation(manual).slides[0].shapes}
    assert actual['bead']._element.xml==original['bead']._element.xml
    assert manual.read_bytes()==saved_before
    assert before==(image.read_bytes(),config.read_bytes())


@pytest.mark.parametrize('defect',['mixture','aspect','hash','rendered_native'])
def test_reference_scene_invalid_plan_rejects_before_output(tmp_path,defect):
    image,config,spec=_advanced_reference_fixture(tmp_path)
    if defect=='mixture':spec['objects']=[{'id':'legacy'}]
    elif defect=='aspect':spec['scene_ir']['page']['height']=350
    elif defect=='hash':spec['sha256']='0'*64
    else:spec['scene_ir']['objects'][0]['type']='rendered_scientific_3d'
    config.write_text(json.dumps(spec))
    out=tmp_path/'must-not-write'
    with pytest.raises(ValueError):build(config,out)
    assert not out.exists()


def test_reference_bridge_discovers_projected_gloss_and_keeps_it_editable(tmp_path):
    from reference_reconstruction import reconstruction_handoff
    from scientific_ppt import run_request
    from edit_native import patch_pptx, read_inventory

    image, config, spec = _advanced_reference_fixture(tmp_path)
    handoff = reconstruction_handoff(image)
    assert any('appearance.kind=projected_gloss' in item.get('parameters', [])
               for item in handoff['capability_handoffs'])
    spec['scene_ir']['objects'][0]['geometry']['appearance'] = {
        'kind': 'projected_gloss', 'aspect_y': .8, 'light_from': [-1, -1],
        'rim_light_from': [1, -.4], 'rim_fraction': .02,
    }
    config.write_text(json.dumps(spec))
    out = tmp_path/'gloss-draft'
    state = run_request('按参考图重建可编辑 PPT', sources=[image,config], destination=out)
    assert state['status'] == 'succeeded'
    original = Presentation(out/'figure.pptx')
    group = original.slides[0].shapes[0]
    assert len(group.shapes) == 3
    assert set(x['semantic_role'] for x in read_inventory(out/'figure.pptx')['slides'][0]['shapes']
               if x.get('semantic_role') in ('body','reflection','rim_reflection')) == {
               'body','reflection','rim_reflection'}
    patched = tmp_path/'local-gloss-edit.pptx'
    patch_pptx(out/'figure.pptx', patched, [{'slide':1,'within_semantic_id':'bead',
               'role':'rim_reflection','gradient_stops':[{'index':1,'rgb':'F1AA33'}]}])
    assert patched.is_file() and patched.read_bytes() != (out/'figure.pptx').read_bytes()
    update = tmp_path/'clean-scene-edit'
    state = run_request('把 dot 的填充改成浅蓝', sources=[out/'scene.source.json'], destination=update)
    assert state['status']=='succeeded', state.get('errors')
    after = Presentation(update/'updated.pptx')
    assert group._element.xml == after.slides[0].shapes[0]._element.xml
    assert str(after.slides[0].shapes[1].fill.fore_color.rgb) == 'A8D5E8'
