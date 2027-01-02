# SPDX-License-Identifier: MIT
"""Exercise the real save/edit path and isolate simulated readings from render checks."""
from pathlib import Path
import sys
import json
import shutil

import pytest
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import figure_readback as rb
from scientific_ppt import main


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def make_case(tmp):
    doc = Presentation()
    page = doc.slides.add_slide(doc.slide_layouts[6])
    for size, rgb in ((1, "A80000"), (2, "FFFFFF")):
        shape = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(5-size/2), Inches(3.75-size/2),
                                      Inches(size), Inches(size))
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(rgb)
        shape.line.fill.background()
    page.notes_slide.notes_text_frame.text = "PRIVATE_NOTES"
    deck = tmp / "private-name.pptx"
    doc.save(deck)
    plan = dict(mode="create", checks=[
        dict(question="中心能看到色块吗？", choices=["有", "无"], expected="有",
             basis="PRIVATE_SECTION: center under reveal window", targets=[shape.shape_id]),
        dict(question="色块在什么位置？", choices=["中心", "角落"], expected="中心",
             basis="PRIVATE_DESIGN: centered", targets=[])])
    edit = write(tmp / "fix.json", [dict(slide=1, shape_id=shape.shape_id, opacity=15)])
    return deck, write(tmp / "plan.json", plan), edit, tmp / "one", tmp / "two"


def reply(folder, a="无", b="中心", name="observed.json"):
    q = read(folder / "reader/questions.json")
    return write(folder.parent / (folder.name + name), dict(
        review_id=q["review_id"], image_sha256=q["image_sha256"],
        answers=[dict(id=i, answer=v, cue="观察中心与四周的颜色差") for i, v in enumerate([a,b], 1)]))


@pytest.fixture
def case(tmp_path, monkeypatch):
    # Unit stub; the CLI integration below renders the actual native deck.
    def stub(deck, path, host):
        image = path.parent / "view.png"
        Image.new("RGB", (10, 10), "white" if deck.name != "draft.pptx" else "red").save(
            image, comment="PRIVATE_META")
        return image
    monkeypatch.setattr(rb, "_render", stub)
    return make_case(tmp_path)


def test_scoped_roundtrip_and_regression(case):
    deck, plan, edit, one, two = case
    original = deck.read_bytes()
    rb.run("prepare", [deck, plan], one)
    reader = one / "reader"
    assert sorted(p.name for p in reader.iterdir()) == ["figure.png", "questions.json"]
    q = read(reader / "questions.json")
    assert set(q["questions"][0]) == {"id", "question", "choices"}
    assert "PRIVATE" not in str(q) and deck.name not in str(q)
    with Image.open(reader / "figure.png") as image:
        assert not image.info
    sources = [deck, one, reply(one)]
    assert rb.run("assess", sources)["readings"][0]["status"] == "contradiction"
    rb.run("revise", [*sources, edit], two)
    for b in ("?", "角落", "中心"):
        result = rb.run("compare", [*sources, two, reply(two, "有", b)])
        assert (result["status"] == "prefer_candidate") == (b == "中心")
        assert not result["deliverable_ready"]
    assert deck.read_bytes() == original
    with pytest.raises(ValueError, match="another review"):
        rb.run("compare", [*sources, two, sources[2]])
    with pytest.raises(ValueError, match="new review"):
        rb.run("prepare", [deck, plan], one)
    cand = two / "candidate.pptx"
    doc = Presentation(cand)
    doc.slides[0].shapes[0].text = "changed later"
    doc.save(cand)
    with pytest.raises(ValueError, match="Drawing changed"):
        rb.run("compare", [*sources, two, reply(two)])


@pytest.mark.parametrize("mode,expected,answer,status", [
    ("preserve","有","无","preserve_and_report"), ("reconstruct",None,"无","verify_source"),
    ("create","有","有","consistent_with_checks")])
def test_dont_reinterpret_or_repair_without_grounding(case, mode, expected, answer, status):
    deck, plan, edit, one, two = case
    data = read(plan)
    data["mode"] = mode
    data["checks"][0]["expected"] = expected
    rb.run("prepare", [deck, write(plan,data)], one)
    sources = [deck, one, reply(one,answer)]
    assert rb.run("assess", sources)["status"] == status
    with pytest.raises(ValueError, match="Do not change"):
        rb.run("revise", [*sources,edit], two)
    assert not two.exists()


def test_private_drift_and_unrelated_changes(case):
    deck, plan, edit, one, two = case
    rb.run("prepare", [deck,plan], one)
    sources = [deck,one,reply(one,"?")]
    assert rb.run("assess", sources)["readings"][0]["status"] == "unclear"
    for forbidden in (dict(shape_id=2),dict(slide=2),dict(text="replacement"),
                      dict(move_mm=[1,2]),dict(z_order=1)):
        op = read(edit)[0]
        with pytest.raises(ValueError, match="Only scoped"):
            rb.run("revise", [*sources,write(plan,[{**op, **forbidden}])], two)
    for answer in ("?", "无"):
        obs = read(sources[2])
        obs["answers"][0].update(answer=answer, cue="")
        with pytest.raises(ValueError, match="invalid reading"):
            rb.run("assess", [deck,one,write(plan,obs)])
    file = one / "private.json"
    record = read(file)
    record["plan"]["checks"][0]["expected"] = "无"
    write(file,record)
    with pytest.raises(ValueError, match="Stale"):
        rb.run("assess", sources)
    assert not two.exists()


def test_native_conflict_overrides_reader(case):
    from scene_delivery import compile_scene_ir
    deck, plan, edit, one, two = case
    spec = dict(feature="detail", surface="inner", cover="casing", mode="translucent",
                locator="section A", at=[100, 100])
    detail = dict(id="detail", type="ellipse", geometry=dict(x=94,y=94,width=12,height=12),
                  metadata={"physical_surface":"outer"}, style=dict(fill="876523"))
    face = dict(id="casing",type="path",geometry=dict(commands=[
        ["M",60,20],["L",340,20],["L",330,168],["L",90,180],["Z"]]),
                style=dict(fill=["129ABD",35]))
    deck, report = compile_scene_ir(dict(schema_version=1,page=dict(width=400,height=200),
        metadata=dict(view_basis=[spec]),objects=[detail,face]), deck.parent / "scene.pptx")
    assert report["render_review"]["carry"] == ["view_basis"]
    data = read(plan)
    data["view_basis"] = [spec]
    data["checks"][0]["targets"] = []
    rb.run("prepare", [deck, write(plan,data)], one)
    sources = [deck,one,reply(one,"有")]
    result = rb.run("assess", sources)
    assert "surface_conflict" in result["native_issues"]["view"][0]["risks"]
    assert result["status"] == "review_native"
    with pytest.raises(ValueError, match="Do not change"):
        rb.run("revise", [*sources,edit], two)


def test_entry_rejects_conflicting_actions(case, capsys):
    deck,plan,edit,one,two = case
    for flags in ([], ["--execute","--assemble"], ["--execute","--operations",str(edit)]):
        with pytest.raises(SystemExit):
            main(["--request","示意图","--readback","prepare","--source",str(deck),
                  "--source",str(plan),"--output",str(one), *flags])
        assert not one.exists()
    rb.run("prepare", [deck,plan], one)
    with pytest.raises(SystemExit):
        main(["--request","必须原样还原参考图","--execute","--readback","revise",
              "--source",str(deck),"--source",str(one),"--source",str(reply(one)),
              "--source",str(edit),"--output",str(two)])
    assert not two.exists()


@pytest.mark.skipif(not ((shutil.which("libreoffice") or shutil.which("soffice")) and shutil.which("pdftoppm")),
                    reason="requires LibreOffice and pdftoppm")
def test_rendered_cli(tmp_path, capsys):
    deck, plan, edit, one, two = make_case(tmp_path)
    def invoke(action, *paths, output=None):
        args = ["--execute","--brief","--request","让中心的颜色更易辨别","--readback",action]
        for p in paths:
            args += ["--source",str(p)]
        main(args + (["--output",str(output)] if output else []))
        return json.loads(capsys.readouterr().out)
    invoke("prepare",deck,plan,output=one)
    before = reply(one)
    invoke("revise",deck,one,before,edit,output=two)
    for folder,visible in ((one,False),(two,True)):
        with Image.open(folder / "reader/figure.png") as im:
            r,g,b = im.getpixel((im.width//2,im.height//2))
            assert (r-g>80) == visible
    result = invoke("compare",deck,one,before,two,reply(two,"有"))
    assert result["status"] == "prefer_candidate"


def test_unmodified_pixels_never_win(case):
    deck, plan, edit, one, two = case
    def unchanged(deck, folder, host):
        path = folder.parent / "identical.png"
        Image.new("RGB", (10, 10), "white").save(path)
        return path
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(rb, "_render", unchanged)
        rb.run("prepare", [deck, plan], one)
        sources = [deck, one, reply(one)]
        rb.run("revise", [*sources, edit], two)
        result = rb.run("compare", [*sources, two, reply(two, "有")])
    assert result["status"] == "keep_original_for_review" and not result["visible_change"]


def test_review_entry_and_mode(capsys, case):
    deck, plan, edit, one, two = case
    main(["--brief", "--request", "单独画一个装置的剖面示意图"])
    assert json.loads(capsys.readouterr().out)["figure_review"]["render_review"]["mode"] == "create"
    with pytest.raises(ValueError, match="preserve mode"):
        rb.run("prepare", [deck,plan], one, preserve=True)
    assert not one.exists()
