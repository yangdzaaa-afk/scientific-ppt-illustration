# SPDX-License-Identifier: MIT
"""A visible panel mark is not the logical key of the replacement or a shape name."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.shared import Mm as WordMm
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from paper_series import register
from scientific_ppt import main


def pin(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj), encoding="utf8")
    return path


def fixture(root, marks="ab", number=5):
    for name, heights in [("old", (17, 8, 21)), ("new", (6, 23, 13))]:
        img = Image.new("RGB", (96, 32), "white")
        draw = ImageDraw.Draw(img)
        for i, h in enumerate(heights):
            draw.rectangle((8+25*i, 30-h, 20+25*i, 30), fill="#24517b")
        img.save(root / f"{name}.png")
    ppt = Presentation()
    ppt.slide_width, ppt.slide_height = Mm(180), Mm(90)
    ppt.slides.add_slide(ppt.slide_layouts[6]).shapes.add_textbox(0, 0, Mm(100), Mm(10)).text = "Other slide"
    page = ppt.slides.add_slide(ppt.slide_layouts[6])
    panels = {}
    for i, key in enumerate(("drift", "pulse")):
        # Both occurrence bytes are identical; deliberately misleading object names.
        obj = page.shapes.add_picture(str(root/"old.png"), Mm(4+90*i), Mm(31), Mm(78), Mm(26))
        obj.name = f"slot-{'b' if i == 0 else 'a'}"
        label = page.shapes.add_textbox(Mm(4+90*i), Mm(8), Mm(70), Mm(10))
        label.text, label.name = f"({marks[i]}) profile", f"key-{i}"
        panels[key] = dict(name=obj.name, label=label.name)
    page.shapes.add_textbox(Mm(9), Mm(69), Mm(145), Mm(10)).text = "Keep this hand edit"
    ppt.save(root/"figure-source.pptx")
    Image.new("RGB", (180, 90), "#f6e6cf").save(root/"page-seed.png")
    docs = {}
    for role, cap in (("main", str(number)), ("si", "S8")):
        doc = Document()
        doc.add_paragraph("Unrelated note with an independent drawing:")
        doc.add_picture(str(root/"page-seed.png"), width=WordMm(45))._inline.docPr.set("name", "neighbor")
        doc.add_paragraph("Keep this paragraph")
        doc.add_picture(str(root/"page-seed.png"), width=WordMm(90), height=WordMm(45))._inline.docPr.set("name", "bound")
        doc.add_paragraph(f"Figure {cap}. Profiles from both channels.", style="Caption")
        doc.save(root/f"{role}.docx")
        docs[f"{role}.docx"] = dict(source=f"{role}.docx", role=role,
                                    image=dict(name="bound", isolate=True))
    return register(save(root/"recipe.json", dict(base="figure-source.pptx", slide=2, panels=panels,
        documents=docs)), root/"series.json")


def args(root, text, out):
    return ["--request", text, "--source", str(root/"series.json"), "--source", str(root/"changes.json"),
            "--brief", "--execute", "--allow-host", "--output", str(out)]


def request(label):
    return f"把 Figure {label} 替换成新的谱图，再更新正文与补充材料的图注和交叉引用"


def invoke(root, label, out, capsys):
    try:
        main(args(root, request(label), out))
    except SystemExit as exc:
        assert exc.code == 2
    return json.loads(capsys.readouterr().out)


def preview_stub(src, dest, *, slides, width, **kw):
    # Portable test double only. This thumbnail is not a native rendering or visual attestation.
    assert slides == [2]
    dest.mkdir()
    Image.new("RGB", (180, 90), "#236654").save(dest / "page-2.png")
    return {"renderer": "test thumbnail only"}


def parts(path):
    with ZipFile(path) as z:
        assert z.testzip() is None
        return {n: z.read(n) for n in z.namelist()}


def pictures(path):
    if path.suffix == ".pptx":
        return {s.name: s.image.blob for s in Presentation(path).slides[1].shapes if hasattr(s, "image")}
    doc = Document(path)
    return {s._inline.docPr.name: doc.part.related_parts[s._inline.graphic.graphicData.pic.blipFill.blip.embed].blob
            for s in doc.inline_shapes}


@pytest.mark.parametrize("marks,number,letter", [("ab", 5, "b"), ("ba", 13, "a")])
def test_visible_label_resolves_current_stable_panel_and_source(tmp_path, capsys, monkeypatch, marks, number, letter):
    base = fixture(tmp_path, marks, number)
    src = tmp_path/"new.png"
    save(tmp_path/"changes.json", {"artwork": {"pulse": {"image": src.name, "source_sha256": pin(src)}}})
    before = {p: pin(p) for p in tmp_path.iterdir() if p.is_file()}
    monkeypatch.setattr("figure_panels.preview", preview_stub)
    out = tmp_path/"candidate"
    result = invoke(tmp_path, f"{number}{letter}", out, capsys)
    assert result["status"] == "succeeded", result
    changes = json.loads((out/"changes.json").read_text())
    assert set(changes["panels"]) == {"pulse"}
    binding = changes["figure_identity"]["panel"]
    assert binding["key"] == "pulse" and binding["mark"] == letter
    assert (binding["slide_id"], binding["shape_id"], binding["label_shape_id"]) == (
        base["slide_id"], *base["panels"]["pulse"]["ids"])
    assert binding["source_kind"] == "image" and binding["source_sha256"] == pin(src)
    assert binding["updated_image_documents"] == ["main.docx", "si.docx"]
    assert binding["before_artwork_sha256"] == pin(tmp_path/"old.png")
    assert binding["after_artwork_sha256"] == pin(src)
    assert pictures(out/"figure.pptx") == {"slot-b": (tmp_path/"old.png").read_bytes(), "slot-a": src.read_bytes()}
    orig, revised = parts(tmp_path/"figure-source.pptx"), parts(out/"figure.pptx")
    assert all(revised[n] == blob for n, blob in orig.items() if n not in {
        "ppt/slides/slide2.xml", "ppt/slides/_rels/slide2.xml.rels", "docProps/core.xml", "[Content_Types].xml"})
    assert Presentation(out/"figure.pptx").slides[1].shapes[-1].text == "Keep this hand edit"
    for role in ("main","si"):
        name = f"{role}.docx"
        assert pictures(out/name) == {"neighbor": (tmp_path/"page-seed.png").read_bytes(), "bound": (out/"figure.png").read_bytes()}
        assert [p.text for p in Document(out/name).paragraphs] == [p.text for p in Document(tmp_path/name).paragraphs]
        receipt = changes["documents"][name]["figure_image"]
        assert receipt == {"selector":{"name":"bound"}, "before_sha256":pin(tmp_path/"page-seed.png"),
                           "after_sha256":pin(out/"figure.png")}
    assert all(pin(p) == digest for p, digest in before.items())


@pytest.mark.parametrize("label,change", [
    ("5b", {"artwork":{"drift":{"image":"new.png"}}}),
    ("5b", {"artwork":{"drift":{"image":"new.png"},"pulse":{"image":"new.png"}}}),
    ("5a", {"artwork":{"pulse":{"image":"new.png"}}}),
    ("5b", {"artwork":{"pulse":{"image":"new.png"}}, "order":["pulse","drift"]}),
    ("5b", {"artwork":{"pulse":{"image":"new.png"}}, "native_edits":[]}),
    ("5c", {"artwork":{"pulse":{"image":"new.png"}}}),
    ("5a–b", {"artwork":{"drift":{"image":"new.png"}}}),
])
def test_wrong_or_nonlocal_plan_refused_before_render(tmp_path, capsys, monkeypatch, label, change):
    fixture(tmp_path)
    save(tmp_path/"changes.json", change)
    before = {p: pin(p) for p in tmp_path.iterdir() if p.is_file()}
    called = []
    monkeypatch.setattr("figure_panels.preview", lambda *a, **k: called.append(1))
    out = tmp_path/"candidate"
    result = invoke(tmp_path, label, out, capsys)
    assert result["status"] != "succeeded" and not out.exists() and not called, result
    assert all(pin(p) == v for p,v in before.items())


def test_duplicate_visible_marks_cannot_be_registered(tmp_path):
    with pytest.raises(ValueError, match="distinct editable panel letters"):
        fixture(tmp_path, "aa")
    assert not (tmp_path/"series.json").exists()



@pytest.mark.parametrize("label", ["5(a)–(b)", "5(a) 与 5(b)", "5，子图 a、b", "5a 和 Figure 5b", "5ab"])
def test_compound_labels_do_not_collapse_to_whole_figure(label):
    from route_support import linked_figure_selection
    with pytest.raises(ValueError, match="Review required"):
        linked_figure_selection(request(label))


@pytest.mark.parametrize("label", ["5（Ｂ）","5 的 B 面板","5 的面板 B","5，子图 (B)"])
def test_explicit_current_mark_forms(label):
    from route_support import linked_figure_selection
    assert linked_figure_selection(request(label)) == ("5", "b")


def test_duplicate_logical_key_does_not_select_last_source(tmp_path, capsys):
    fixture(tmp_path)
    (tmp_path/"changes.json").write_text(
        '{"artwork":{"pulse":{"image":"old.png"},"pulse":{"image":"new.png"}}}')
    out = tmp_path/"candidate"
    result = invoke(tmp_path, "5b", out, capsys)
    assert not out.exists() and any("duplicate series JSON key" in err for err in result["errors"])


def test_native_group_source_revision_does_not_claim_a_raw_data_update(tmp_path, capsys, monkeypatch):
    fixture(tmp_path)
    recipe = json.loads((tmp_path/"recipe.json").read_text())
    deck = Presentation(tmp_path/"figure-source.pptx")
    page = deck.slides[1]
    group = page.shapes.add_group_shape()
    group.name = "registered-cycle"
    old_child = group.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(90), Mm(30), Mm(30), Mm(22))
    old_child.name, old_child.text = "interval", "16 units"
    deck.save(tmp_path/"group-base.pptx")
    recipe["base"] = "group-base.pptx"
    recipe["panels"]["pulse"]["name"] = group.name
    reg = tmp_path/"native.json"
    state = register(save(tmp_path/"native-recipe.json", recipe), reg)
    donor = Presentation()
    donor.slide_width, donor.slide_height = Mm(40), Mm(30)
    panel = donor.slides.add_slide(donor.slide_layouts[6])
    changed = panel.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(5), Mm(4), Mm(30), Mm(22))
    changed.name, changed.text = "interval", "29 units"
    donor.save(tmp_path/"revised.pptx")
    save(tmp_path/"changes.json", {"artwork":{"pulse":{"native":"revised.pptx", "source_slide":1}}})
    monkeypatch.setattr("figure_panels.preview", preview_stub)
    out = tmp_path/"candidate"
    a = args(tmp_path,request("5b"),out)
    a[a.index(str(tmp_path/"series.json"))] = str(reg)
    main(a)
    assert json.loads(capsys.readouterr().out)["status"] == "succeeded"
    reopened = Presentation(out/"figure.pptx").slides[1]
    new_group = next(s for s in reopened.shapes if s.name == group.name)
    assert new_group.shape_id == group.shape_id and new_group.shapes[0].shape_id == old_child.shape_id
    assert new_group.shapes[0].text == "29 units" and old_child.text == "16 units"
    identity = json.loads((out/"changes.json").read_text())["figure_identity"]["panel"]
    assert (identity["source_kind"], identity["source_slide"]) == ("native", 1)
    assert identity["shape_id"] == group.shape_id and identity["source_sha256"] == pin(tmp_path/"revised.pptx")
    assert identity["before_artwork_sha256"] == state["panels"]["pulse"]["artwork_sha256"]
    after = json.loads((out/"series.json").read_text())["panels"]["pulse"]["artwork_sha256"]
    assert after == identity["after_artwork_sha256"] != identity["before_artwork_sha256"]


def test_saved_renumbering_requires_current_registration_not_old_letter(tmp_path, capsys, monkeypatch):
    baseline = fixture(tmp_path)
    p = tmp_path/"figure-source.pptx"
    deck = Presentation(p)
    for s in deck.slides[1].shapes:
        if s.name in ("key-0","key-1"):
            s.text = "(b) profile" if s.name == "key-0" else "(a) profile"
    deck.save(p)
    doc = Document(tmp_path/"main.docx")
    doc.paragraphs[-1].text = "Figure 13. Profiles from both channels."
    doc.save(tmp_path/"main.docx")
    save(tmp_path/"changes.json", {"artwork":{"pulse":{"image":"new.png"}}})
    out = tmp_path/"candidate"
    assert invoke(tmp_path, "13a", out, capsys)["status"] == "failed" and not out.exists()
    current = register(tmp_path/"recipe.json", tmp_path/"current.json")
    assert baseline["slide_id"] == current["slide_id"]
    assert baseline["panels"]["pulse"]["ids"] == current["panels"]["pulse"]["ids"]
    monkeypatch.setattr("figure_panels.preview", preview_stub)
    for label, expected in (("13b","failed"), ("13a","succeeded")):
        a = args(tmp_path,request(label),out)
        a[a.index(str(tmp_path/"series.json"))] = str(tmp_path/"current.json")
        try:
            main(a)
        except SystemExit as exc:
            assert exc.code == 2
        assert json.loads(capsys.readouterr().out)["status"] == expected
        assert out.exists() == (expected == "succeeded")
    assert pictures(out/"figure.pptx")["slot-a"] == (tmp_path/"new.png").read_bytes()

def test_stale_si_drawing_binding_requires_fresh_registration(tmp_path, capsys):
    fixture(tmp_path)
    src = tmp_path/"si.docx"
    doc = Document(src)
    # Same media bytes in two occurrences; a stale drawing name is not a trustworthy binding.
    for inline in doc.inline_shapes:
        node = inline._inline.docPr
        node.name = "bound" if node.name == "neighbor" else "neighbor"
    doc.save(src)
    save(tmp_path/"changes.json", {"artwork":{"pulse":{"image":"new.png"}}})
    out = tmp_path/"candidate"
    result = invoke(tmp_path,"5b",out,capsys)
    assert not out.exists() and any("dependent document changed" in e for e in result["errors"])


def test_main_only_request_cannot_publish_registered_si(tmp_path, capsys, monkeypatch):
    fixture(tmp_path)
    save(tmp_path/"changes.json", {"artwork":{"pulse":{"image":"new.png"}}})
    called = []
    monkeypatch.setattr("figure_panels.preview", lambda *a, **k: called.append(1))
    out = tmp_path/"candidate"
    with pytest.raises(SystemExit):
        main(args(tmp_path, "修改 Figure 5b 后同步正文", out))
    r = json.loads(capsys.readouterr().out)
    assert not out.exists() and not called and any("outside" in e for e in r["errors"])


@pytest.mark.parametrize("text", [
    "替换 Figure 5b 并同步正文，只更新正文，SI 保持不变",
    "修改 Figure 5b 后同步正文，SI 保持不变",
    "修改 Figure 5b 后同步正文，leave SI untouched",
    "把 Figure 5b 替换成新的谱图，再更新正文 (do not edit SI)",
    "修改 Figure 5b 后同步正文，‘同步 SI’只是示例",
    "修改 Figure 5b 后同步正文和 SI，但不要更新 SI",
])
def test_passive_or_protected_role_is_not_authorization(tmp_path, capsys, monkeypatch, text):
    fixture(tmp_path)
    save(tmp_path/"changes.json", {"artwork":{"pulse":{"image":"new.png"}}})
    before = {p:pin(p) for p in tmp_path.iterdir() if p.is_file()}
    calls = []
    monkeypatch.setattr("figure_panels.preview", lambda *a,**kw: calls.append(1))
    out = tmp_path/"candidate"
    with pytest.raises((SystemExit, ValueError)):
        main(args(tmp_path, text, out))
    assert not out.exists() and not calls
    assert all(pin(p)==v for p,v in before.items())


def test_positive_main_only_with_untouched_unregistered_si(tmp_path, capsys, monkeypatch):
    fixture(tmp_path)
    config=json.loads((tmp_path/"recipe.json").read_bytes())
    del config["documents"]["si.docx"]
    reg=tmp_path/"main-only.json"
    register(save(tmp_path/"one.json",config),reg)
    save(tmp_path/"changes.json", {"artwork":{"pulse":{"image":"new.png"}}})
    untouched=pin(tmp_path/"si.docx")
    out=tmp_path/"candidate"
    a=args(tmp_path, "修改 Figure 5b 后同步正文，leave SI untouched",out)
    a[a.index(str(tmp_path/"series.json"))]=str(reg)
    monkeypatch.setattr("figure_panels.preview",preview_stub)
    main(a)
    assert json.loads(capsys.readouterr().out)["status"]=="succeeded"
    assert not (out/"si.docx").exists() and pin(tmp_path/"si.docx")==untouched
    assert pictures(out/"main.docx")["bound"]==(out/"figure.png").read_bytes()
    assert json.loads((out/"changes.json").read_text())["figure_identity"]["panel"]["updated_image_documents"]==["main.docx"]
