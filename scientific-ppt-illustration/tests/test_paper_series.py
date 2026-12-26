# SPDX-License-Identifier: MIT
"""Portable regression cases for successive figure revisions."""

import json
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx, read_inventory
from manuscript_objects import apply, inspect
from native_scripts import W
from panel_mentions import update
from paper_series import audit, register, step
from scientific_entity_graph import build_graph


def save(path, data):
    path.write_text(json.dumps(data), "utf8")
    return path


def seed(folder):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    titles = ["Cold", "Warm"]
    panels = {}
    for i, key in enumerate(titles):
        left = Mm(15 + 90 * i)
        obj = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, Mm(30), Mm(60), Mm(40))
        obj.name = key
        label = slide.shapes.add_textbox(left, Mm(20), Mm(60), Mm(8))
        label.name = key + "_label"
        label.text_frame.text = "ab"[i] + " " + key
        panels[key] = {"name": key, "label": label.name}
    deck.save(folder / "fig.pptx")
    doc = Document()
    doc.add_paragraph("@caption")
    doc.add_paragraph("Other text. (a) Cold O2. (b) Warm O2.")
    doc.save(folder / "raw.docx")
    apply(
        folder / "raw.docx",
        {
            "objects": [
                {
                    "id": "fig",
                    "kind": "Figure",
                    "anchor": "@caption",
                    "caption": "(a) Cold O_{2}. (b) Warm O_{2}.",
                }
            ]
        },
        folder / "article.docx",
    )
    rule = {
        "bookmark": "fig",
        "reorder": True,
        "mentions": {"Cold": "({mark}) Cold O2.", "Warm": "({mark}) Warm O2."},
    }
    cfg = {
        "base": "fig.pptx",
        "slide": 1,
        "panels": panels,
        "layout": {"columns": 2},
        "documents": {"article.docx": {"source": "article.docx", "links": [rule]}},
    }
    manifest = folder / "manifest.json"
    register(save(folder / "cfg.json", cfg), manifest)
    return manifest


@pytest.fixture
def calls(monkeypatch):
    rendered = []

    def render(src, dest, **kwargs):
        rendered.append(src)
        dest.mkdir()
        Image.new("RGB", (80, 40), "white").save(dest / "page-1.png")
        return {"renderer": "test"}

    monkeypatch.setattr("figure_panels.preview", render)
    return rendered


def test_unified_linked_revision_needs_explicit_host_and_writes_candidates(tmp_path, calls):
    from scientific_ppt import run_request
    manifest = seed(tmp_path)
    request = save(tmp_path / "changes.json", {"order": ["Warm", "Cold"]})
    destination = tmp_path / "candidate"
    args = dict(sources=[manifest, request], destination=destination)
    text = "修改 Figure 1 后同步正文"
    assert run_request(text, **args)["status"] == "needs_input"
    incomplete = run_request(text + "和 SI", **args, allow_host=True)
    assert incomplete["status"] == "failed" and "si" in incomplete["nodes"][2]["error"]
    assert not calls and not destination.exists()
    state = run_request(text, **args, allow_host=True)
    assert state["status"] == "succeeded", state["nodes"]
    assert Path(state["artifacts"]["result_1"]["path"]) == destination / "series.json"
    assert inspect(destination / "article.docx")["objects"][0]["caption"].endswith(
        "(a) Warm O2. (b) Cold O2."
    )
    assert (destination / "figure.pptx").is_file() and calls


def linked_sources(root):
    seed(root)
    deck = Presentation(root / "fig.pptx")
    deck.slide_width = 2 * deck.slide_height
    deck.save(root / "fig.pptx")
    cfg = json.loads((root / "cfg.json").read_text("utf8"))
    cfg["documents"]["article.docx"]["links"].append({"mentions": {
        "Cold": "({mark}) Cold conditions", "Warm": "({mark}) Warm conditions",
    }})
    initial = root / "before.png"
    Image.new("RGB", (180, 90), "white").save(initial)
    original = (root / "article.docx").read_bytes()
    for filename, role in [("article.docx", "main"), ("SI.docx", "si")]:
        doc = Document(BytesIO(original))
        doc.paragraphs[1].text = "See (a) Cold conditions and (b) Warm conditions."
        picture = doc.add_picture(str(initial), width=Mm(90))
        picture._inline.docPr.set("name", "Linked Figure")
        doc.save(root / filename)
        cfg["documents"][filename] = dict(cfg["documents"]["article.docx"], role=role,
                                          source=filename, image={"name": "Linked Figure"})
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_picture(str(initial), Mm(10), Mm(10), Mm(180), Mm(90)).name = "Figure"
    slide.shapes.add_textbox(Mm(10), Mm(145), Mm(180), Mm(10)).text = "Untouched"
    deck.save(root / "talk.pptx")
    cfg["documents"]["talk.pptx"] = {"source": "talk.pptx", "role": "talk",
                                     "image": {"slide": 1, "name": "Figure"}}
    manifest = root / "linked.json"
    register(save(root / "linked-config.json", cfg), manifest)
    return manifest, save(root / "changes.json", {"order": ["Warm", "Cold"]})


def verify_linked(root):
    from hashlib import sha256
    from scientific_ppt import run_request
    sources = linked_sources(root)
    before = {p: sha256(p.read_bytes()).digest() for p in root.iterdir() if p.is_file()}
    out = root / "candidate"
    state = run_request("修改 Figure 1 后同步正文、SI 和汇报", sources=sources,
                        destination=out, allow_host=True)
    assert state["status"] == "succeeded", [n.get("error") for n in state["nodes"]]
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    assert not report["review"]
    assert set(report["documents"]) == {"article.docx", "SI.docx", "talk.pptx"}
    for name, detail in report["documents"].items():
        assert detail["changed_parts"] and detail["status"] == "updated"
        assert detail["source_sha256"] == before[root / name].hex()
        assert detail["sha256"] == sha256((out / name).read_bytes()).hexdigest()
        with ZipFile(out / name) as archive:
            assert any(archive.read(p) == (out / "figure.png").read_bytes()
                       for p in archive.namelist() if "/media/" in p)
        if name.endswith(".docx"):
            assert Document(out / name).paragraphs[1].text == "See (b) Cold conditions and (a) Warm conditions."
            assert inspect(out / name)["objects"][0]["caption"].endswith("(a) Warm O2. (b) Cold O2.")
    assert Presentation(out / "talk.pptx").slides[0].shapes[1].text == "Untouched"
    assert all(sha256(p.read_bytes()).digest() == digest for p, digest in before.items())
    return report


def test_three_linked_targets_share_one_render(tmp_path, calls):
    verify_linked(tmp_path)
    assert len(calls) == 1


def test_multiple_rounds(tmp_path, calls):
    manifest = seed(tmp_path)
    before = (tmp_path / "article.docx").read_bytes()
    first = tmp_path / "one"
    result = step(
        manifest,
        save(
            tmp_path / "1.json",
            {"rename": {"Cold": "Run 26"}, "order": ["Warm", "Cold"]},
        ),
        first,
    )
    assert result["review"] == []
    assert inspect(first / "article.docx")["objects"][0]["caption"].endswith(
        "(a) Warm O2. (b) Cold O2."
    )
    assert (
        Document(first / "article.docx").paragraphs[1].text
        == "Other text. (a) Cold O2. (b) Warm O2."
    )
    with ZipFile(first / "article.docx") as z:
        assert (
            len(list(ET.fromstring(z.read("word/document.xml")).iter(W + "vertAlign")))
            == 2
        )
    second = tmp_path / "two"
    step(
        first / "series.json",
        save(tmp_path / "2.json", {"order": ["Cold", "Warm"]}),
        second,
    )
    assert (
        inspect(second / "article.docx")["objects"]
        == inspect(tmp_path / "article.docx")["objects"]
    )
    assert (
        read_inventory(second / "figure.pptx")["slides"][0]["shapes"][0]["name"]
        == "Run 26"
    )
    assert (tmp_path / "article.docx").read_bytes() == before
    third = tmp_path / "three"
    report = step(
        second / "series.json",
        save(
            tmp_path / "3.json",
            {
                "documents": {
                    "article.docx": {
                        "manuscript_edits": {
                            "tracked_edits": [
                                {"anchor": "Other text", "replace": "New text"}
                            ]
                        }
                    }
                }
            },
        ),
        third,
    )
    assert report["reused_render"] and len(calls) == 2
    assert (second / "figure.pptx").read_bytes() == (third / "figure.pptx").read_bytes()
    assert len(inspect(third / "article.docx")["tracked_revisions"]) == 2
    (third / "figure.png").write_bytes(b"stale")
    step(third / "series.json", save(tmp_path / "4.json", {}), tmp_path / "four")
    assert len(calls) == 3


def test_series_registers_and_versions_semantic_palette(tmp_path, calls):
    seed(tmp_path)
    palette = {
        "schema": "scientific-ppt-semantic-palette-v1",
        "colors": {"Cold": "#00585B", "Warm": "#607A9C"},
        "encodings": {},
        "entities": [{"id": "Cold"}, {"id": "Warm"}],
    }
    (tmp_path / "palette.json").write_text(json.dumps(palette), encoding="utf8")
    cfg = json.loads((tmp_path / "cfg.json").read_text(encoding="utf8"))
    cfg["semantic_palette"] = "palette.json"
    manifest = tmp_path / "palette-series.json"
    register(save(tmp_path / "palette-cfg.json", cfg), manifest)
    state = json.loads(manifest.read_text(encoding="utf8"))
    assert state["semantic_palette"]["colors"]["Cold"] == "#00585B"
    update = {
        **palette,
        "colors": {"Cold": "#0072B2", "Warm": "#607A9C"},
    }
    report = step(
        manifest,
        save(tmp_path / "palette-change.json", {"semantic_palette": update}),
        tmp_path / "palette-round",
    )
    assert report["semantic_palette"]["applied"] == "manifest metadata only"
    assert json.loads((tmp_path / "palette-round" / "series.json").read_text())[
        "semantic_palette"
    ]["colors"]["Cold"] == "#0072B2"


def test_native_rounds_keep_aliases_and_manual_overrides(tmp_path, calls):
    from pptx.dml.color import RGBColor

    seed(tmp_path)
    deck = Presentation(tmp_path / "fig.pptx")
    for shape, name in zip(list(deck.slides[0].shapes)[::2], ["Batch A", "Ag foil"]):
        shape.text = name
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string("AABBCC")
    deck.save(tmp_path / "fig.pptx")
    doc = Document(tmp_path / "article.docx")
    doc.add_paragraph("We tested Cu&Ag–TiO₂/Ti, Ag foil and Cu foil.")
    doc.save(tmp_path / "article.docx")
    manifest = tmp_path / "with-samples.json"
    register(tmp_path / "cfg.json", manifest)
    explicit = [{"entity": "Cu foil", "select": {"names": ["Warm"]},
                 "fields": ["fill_rgb"], "expected": 1}]
    changes = {"auto_bind_manuscript": True, "sample_aliases": {"Cu&Ag-TiO2/Ti": ["Batch A"]},
               "palette_bindings": explicit}
    first = tmp_path / "one"
    report = step(manifest, save(tmp_path / "auto.json", changes), first)
    assert report["manuscript_bindings"]["palette_bindings"][0]["entity"] == "Cu&Ag-TiO2/Ti"
    colors = report["semantic_palette"]["after"]["colors"]
    assert set(colors) == {"Cu foil", "Cu&Ag-TiO2/Ti"}
    second = tmp_path / "two"
    r2 = step(first / "series.json", save(tmp_path / "again.json", {"auto_bind_manuscript": True}), second)
    assert not r2["semantic_palette"]["operations"]
    assert r2["semantic_palette"]["after"]["colors"] == colors
    state = json.loads((second / "series.json").read_text("utf8"))
    assert state["sample_aliases"] == changes["sample_aliases"]
    assert state["explicit_palette_bindings"] == explicit
    deck = Presentation(second / state["base"])
    assert "#" + str(deck.slides[0].shapes[2].fill.fore_color.rgb) == colors["Cu foil"]


def test_manual_rename_and_changed_reference(tmp_path, calls):
    manifest = seed(tmp_path)
    patch_pptx(
        tmp_path / "fig.pptx",
        tmp_path / "working.pptx",
        [{"slide": 1, "name": "Warm", "rename": "Edited manually"}],
    )
    (tmp_path / "fig.pptx").write_bytes((tmp_path / "working.pptx").read_bytes())
    doc = Document(tmp_path / "article.docx")
    doc.paragraphs[0].add_run(" (a) Cold O2.")
    doc.save(tmp_path / "article.docx")
    dest = tmp_path / "result"
    r = step(manifest, save(tmp_path / "step.json", {"order": ["Warm", "Cold"]}), dest)
    assert any(f["field"] == "name" for f in r["detected"])
    assert r["review"][0]["reason"] == "missing_or_ambiguous_mention"
    assert (dest / "article.docx").read_bytes() == (
        tmp_path / "article.docx"
    ).read_bytes()
    assert (
        json.loads((dest / "series.json").read_text("utf8"))["documents"][
            "article.docx"
        ]["marks"][0]["Cold"]
        == "a"
    )


def test_caption_does_not_swallow_author_text(tmp_path):
    seed(tmp_path)
    src = tmp_path / "article.docx"
    doc = Document(src)
    doc.paragraphs[0].runs[2].text += "Important. "
    doc.save(src)
    rule = {
        "bookmark": "fig",
        "reorder": True,
        "mentions": {"Cold": "({mark}) Cold O2.", "Warm": "({mark}) Warm O2."},
    }
    report = update(
        src,
        tmp_path / "out.docx",
        rule,
        {"Cold": "a", "Warm": "b"},
        {"Cold": "b", "Warm": "a"},
        ["Warm", "Cold"],
    )
    assert report["review"]
    assert src.read_bytes() == (tmp_path / "out.docx").read_bytes()


@pytest.mark.parametrize(
    "request_data",
    [
        {"order": ["Cold", "Cold"]},
        {"order": ["Cold"]},
        {"rename": {"bad": "Name"}},
        {"documents": {"../outside.docx": {}}},
    ],
)
def test_invalid_step_does_not_publish(tmp_path, calls, request_data):
    manifest = seed(tmp_path)
    with pytest.raises(ValueError):
        step(manifest, save(tmp_path / "step.json", request_data), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_talk_letter_changes_only(tmp_path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    box = slide.shapes.add_textbox(1, 1, 100, 100)
    p = box.text_frame.paragraphs[0]
    p.add_run().text = "Figure 3"
    p.add_run().text = "b (Run 26)"
    slide.notes_slide.notes_text_frame.text = "Figure 3b (Run 26)"
    src = tmp_path / "old.pptx"
    dest = tmp_path / "new.pptx"
    deck.save(src)
    report = update(
        src,
        dest,
        {"mentions": {"cold": "Figure 3{mark} (Run 26)"}},
        {"cold": "b"},
        {"cold": "d"},
        ["cold"],
    )
    assert not report["review"]
    new = Presentation(dest).slides[0]
    assert new.shapes[0].text == "Figure 3d (Run 26)"
    assert new.notes_slide.notes_text_frame.text == "Figure 3b (Run 26)"


def test_audit_resolves_each_round_and_detects_stale_text(tmp_path, calls):
    seed_path = seed(tmp_path)
    step(
        seed_path,
        save(tmp_path / "swap.json", {"order": ["Warm", "Cold"]}),
        tmp_path / "new",
    )
    binding = save(
        tmp_path / "binding.json",
        {
            "sources": {"experiment": "cfg.json"},
            "objects": {
                "cold": {
                    "inputs": ["experiment"],
                    "word": {"document": "main", "bookmark": "fig"},
                }
            },
            "documents": {"main": {"source": "article.docx"}},
        },
    )
    before = audit(seed_path, binding)
    path = tmp_path / "new" / "series.json"
    after = audit(path, binding, save(tmp_path / "before.json", before))
    assert not after["review"] and after["round"] == 1
    dest = tmp_path / "new" / "article.docx"
    orig = (tmp_path / "article.docx").read_bytes()
    dest.write_bytes(orig)
    stale = audit(path, binding)
    assert stale["review"][0]["reason"] == "missing_or_ambiguous_mention"
    assert dest.read_bytes() == orig


def test_unconfirmed_changes_persist_until_reviewed(tmp_path, calls):
    path = seed(tmp_path)
    state = json.loads(path.read_text())
    state["pending"] = {"1-1": {"panel": "Cold", "reason": "check"}}
    save(path, state)
    report = step(path, save(tmp_path / "empty.json", {}), tmp_path / "first")
    assert report["pending"] == state["pending"]
    current = tmp_path / "first" / "series.json"
    with pytest.raises(ValueError, match="explicit author"):
        step(
            current,
            save(tmp_path / "bad.json", {"resolved": {"1-1": " "}}),
            tmp_path / "fail",
        )
    notes = {"1-1": "Checked with author"}
    report = step(
        current, save(tmp_path / "ok.json", {"resolved": notes}), tmp_path / "next"
    )
    assert not report["pending"] and report["resolved"] == notes


def test_existing_origin_data_revision_pins_sources_and_lists_word_claims(
    tmp_path, calls, monkeypatch
):
    from io import BytesIO
    from origin_package import scan

    def write_deck(path, cold):
        original = Presentation()
        slide = original.slides.add_slide(original.slide_layouts[6])
        for i, (name, payload) in enumerate((("Cold", cold), ("Warm", b"warm"))):
            icon = tmp_path / f"icon-{i}.png"
            Image.new("RGB", (80, 40), ("red", "blue")[i]).save(icon)
            shape = slide.shapes.add_ole_object(
                BytesIO(payload),
                "Origin95.Graph",
                Mm(10 + 75 * i),
                Mm(20),
                width=Mm(60),
                height=Mm(30),
                icon_file=str(icon),
            )
            shape.name = name
            label = slide.shapes.add_textbox(Mm(10 + 75 * i), Mm(10), Mm(60), Mm(9))
            label.name = name + "_label"
            label.text_frame.text = "ab"[i] + " " + name
        raw = BytesIO()
        original.save(raw)
        with ZipFile(raw) as source, ZipFile(path, "w") as result:
            for key in source.namelist():
                data = source.read(key)
                if key.startswith("ppt/media/image") and key.endswith(".png"):
                    key = key.replace(".png", ".emf")
                    data = bytes(40) + b" EMF" + data[:16]
                elif key == "ppt/slides/_rels/slide1.xml.rels":
                    data = data.replace(b".png", b".emf")
                elif key == "[Content_Types].xml":
                    data = data.replace(b'"png"', b'"emf"').replace(
                        b"image/png", b"image/x-emf"
                    )
                result.writestr(key, data)

    monkeypatch.setattr("origin_package.contents", bytes)
    original = tmp_path / "base.pptx"
    write_deck(original, b"old")
    for name, sentence in (
        ("main.docx", "Current in Figure 3a is 2 mA."),
        ("SI.docx", "Current is 2000 uA."),
    ):
        doc = Document()
        doc.add_paragraph(sentence.replace("uA", "µA"))
        doc.save(tmp_path / name)
    manifest = tmp_path / "series.json"
    register(
        save(
            tmp_path / "register.json",
            {
                "base": original.name,
                "slide": 1,
                "panels": {
                    k: {"name": k, "label": k + "_label"} for k in ("Cold", "Warm")
                },
                "documents": {
                    name: {"source": name} for name in ("main.docx", "SI.docx")
                },
            },
        ),
        manifest,
    )
    project, data = tmp_path / "source.opju", tmp_path / "measurements.csv"
    project.write_bytes(b"original")
    data.write_text("x,y\n1,3\n2,5\n", encoding="utf8")
    origins = {
        "Cold": {
            "project": project.name,
            "data": data.name,
            "graph": "Graph1",
            "book": "Book1",
            "sheet": "Sheet1",
            "x": "A",
            "y": "B",
            "dataset": "Book1_B",
            "claims": [
                {
                    "id": "current",
                    "row": 1,
                    "unit": "mA",
                    "observations": [
                        {
                            "document": "main.docx",
                            "prefix": "Current in Figure 3{mark:Cold} is ",
                        },
                        {"document": "SI.docx", "prefix": "Current is "},
                    ],
                }
            ],
        },
    }
    request = save(tmp_path / "changes.json", {"origin_data": origins})

    def stage(deck, page, panels, updates, work):
        assert deck == original and page == 1 and list(updates) == ["Cold"]
        work.mkdir()
        changed = work / "panel-1.opju"
        changed.write_bytes(b"revised project")
        donor = work / "donor.pptx"
        write_deck(donor, b"revised panel")
        sample = dict(updates["Cold"]["claims"][0], x=1, before=2, after=3)
        return (
            donor,
            {"1/Cold": "1/Cold"},
            {
                "Cold": {
                    "project": changed,
                    "dataset": "Book1_B",
                    "panel": "1/Cold",
                    "points": 2,
                    "changed_points": 1,
                    "claims": [sample],
                }
            },
        )

    monkeypatch.setattr("origin_panel_data.stage_updates", stage)
    output = tmp_path / "new"
    result = step(manifest, request, output)
    assert scan(output / "figure.pptx")["1/Warm"] == scan(original)["1/Warm"]
    assert (
        scan(output / "figure.pptx")["1/Cold"]["box_mm"]
        == scan(original)["1/Cold"]["box_mm"]
    )
    assert project.read_bytes() == b"original"
    assert (output / "origin-projects/panel-1.opju").read_bytes() == b"revised project"
    assert str(data) in result["inputs"]
    [check] = result["quantity_checks"]
    assert check["status"] == "review"
    assert {obs["status"] for obs in check["observations"]} == {"different"}
    assert all(
        obs["difference"] == "-1" or float(obs["difference"]) == -1
        for obs in check["observations"]
    )
    assert any(item.get("claim") == "current" for item in result["pending"].values())
    for name in ("main.docx", "SI.docx"):
        assert (output / name).read_bytes() == (tmp_path / name).read_bytes()
    saved = json.loads((output / "revision.json").read_text(encoding="utf8"))
    assert (
        str(project) in saved["source_sha256"] and str(data) in saved["source_sha256"]
    )

    def changed_input(*args):
        result = stage(*args)
        data.write_text("x,y\n1,4\n2,5\n", encoding="utf8")
        return result

    monkeypatch.setattr("origin_panel_data.stage_updates", changed_input)
    with pytest.raises(ValueError, match="source changed"):
        step(manifest, request, tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


def test_do_not_rewrite_hidden_text(tmp_path):
    doc = Document()
    doc.add_paragraph().add_run("Figure 1b").font.hidden = True
    src = tmp_path / "hidden.docx"
    doc.save(src)
    dest = tmp_path / "new.docx"
    result = update(
        src,
        dest,
        {"mentions": {"cold": "Figure 1{mark}"}},
        {"cold": "b"},
        {"cold": "d"},
        ["cold"],
    )
    assert result["review"] and dest.read_bytes() == src.read_bytes()


def test_origin_data_refuses_reordered_coordinates_before_editing(tmp_path):
    import numpy as np
    from origin_panel_data import _prepare

    data = tmp_path / "reordered.csv"
    data.write_text("x,y\n2,5\n1,3\n", encoding="utf8")
    prior = {"Book1_B": (np.array([1, 2]), np.array([2, 4]))}
    with pytest.raises(ValueError, match="same X values and row order"):
        _prepare(
            None, {"data": data, "dataset": "Book1_B"}, tmp_path / "out.opju", prior, ""
        )
    assert not (tmp_path / "out.opju").exists()


def _bound_series(folder):
    from pptx.dml.color import RGBColor

    seed(folder)
    cfg = json.loads((folder / "cfg.json").read_text())
    deck = Presentation(folder / "fig.pptx")
    second = deck.slides.add_slide(deck.slide_layouts[6])
    other = second.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Mm(20), Mm(20))
    other.name = "Cold"
    for obj in (deck.slides[0].shapes[0], other):
        obj.fill.solid()
        obj.fill.fore_color.rgb = RGBColor.from_string("112233")
    deck.save(folder / "fig.pptx")
    Image.new("RGB", (80, 40), "red").save(folder / "old.png")
    for name in ("article.docx", "SI.docx"):
        doc = Document(folder / "article.docx") if name == "article.docx" else Document()
        pic = doc.add_picture(str(folder / "old.png"))
        pic._inline.docPr.set("name", "Fig. 2")
        doc.save(folder / name)
        cfg["documents"][name] = {"source": name, "image": {"name": "Fig. 2"}}
    cfg["semantic_palette"] = {
        "schema": "scientific-ppt-semantic-palette-v1", "colors": {"Cu": "#C77E29"}
    }
    cfg["palette_bindings"] = [
        {"entity": "Cu", "select": {"names": ["Cold"]}, "expected": 1}
    ]
    manifest = folder / "bound.json"
    register(save(folder / "bound-cfg.json", cfg), manifest)
    return manifest


def test_series_updates_only_registered_slide_and_both_word_pictures(tmp_path, calls):
    manifest = _bound_series(tmp_path)
    dest = tmp_path / "r1"
    report = step(manifest, save(tmp_path / "a.json", {}), dest)
    assert len(report["semantic_palette"]["operations"]) == 1
    deck = Presentation(dest / "figure.pptx")
    assert [str(s.shapes[0].fill.fore_color.rgb) for s in deck.slides] == ["C77E29", "112233"]
    for name in ("article.docx", "SI.docx"):
        with ZipFile(dest / name) as doc:
            assert doc.read("word/media/image1.png") == (dest / "figure.png").read_bytes()
    r2 = step(dest / "series.json", save(tmp_path / "b.json", {}), tmp_path / "r2")
    assert r2["reused_render"] and len(calls) == 1


def test_one_execution_formats_word_and_si_and_refreshes_figure(tmp_path, calls):
    from scientific_ppt import run_request

    _bound_series(tmp_path)
    path = tmp_path / "bound-cfg.json"
    config = json.loads(path.read_text())
    config["documents"]["SI.docx"]["role"] = "si"
    doc = Document(tmp_path / "SI.docx")
    doc.add_paragraph("Supplementary text.")
    doc.save(tmp_path / "SI.docx")
    manifest = tmp_path / "linked.json"
    register(save(tmp_path / "registered.json", config), manifest)
    dest = tmp_path / "bundle"
    request = "全文配色、Word 与 SI 格式一起修改"
    changes = save(tmp_path / "revision.json", {"word_styles": {
        "article.docx": "jacs_article", "SI.docx": "sci_manuscript"}})
    state = run_request(request, sources=[manifest, changes], destination=dest, allow_host=True)
    assert state["status"] == "succeeded", state["nodes"]
    report = json.loads((dest / "changes.json").read_text())
    assert len(report["semantic_palette"]["operations"]) == 1
    for name in ("article.docx", "SI.docx"):
        assert report["documents"][name]["formatting"]["reversal_verified"]
        assert "lint" in report["documents"][name]
        with ZipFile(dest / name) as z:
            assert z.read("word/media/image1.png") == (dest / "figure.png").read_bytes()
    failed = tmp_path / "failed"
    bad = save(tmp_path / "bad-spec.json", {"roles": {"body": {"line_spacing": -1}}})
    save(changes, {"word_styles": {"article.docx": "jacs_article", "SI.docx": bad.name}})
    state = run_request(request, sources=[manifest, changes], destination=failed, allow_host=True)
    assert state["status"] == "failed" and not failed.exists()


def test_auto_palette_binding_applies_unique_matches_and_reports_unbound_objects(tmp_path):
    from paper_series import _palette_plan
    from pptx.dml.color import RGBColor

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    matched = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(10), Mm(10), Mm(20), Mm(20))
    matched.name = "Cu catalyst"
    matched.fill.solid()
    matched.fill.fore_color.rgb = RGBColor(20, 30, 40)
    unmatched = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(40), Mm(10), Mm(20), Mm(20))
    unmatched.name = "separator"
    path = tmp_path / "auto.pptx"
    deck.save(path)
    palette = {
        "schema": "scientific-ppt-semantic-palette-v1",
        "colors": {"Cu": "#C77E29"},
        "entities": [{"id": "Cu"}],
    }

    result = _palette_plan(path, 1, palette, [], auto_bind=True)

    assert len(result["operations"]) == 1
    assert result["auto_bindings"]["bindings"][0]["entity"] == "Cu"
    assert any(row["reason"] == "no_entity_alias_match" for row in result["review"])


def test_paper_print_once_and_word_batch(tmp_path, calls, monkeypatch):
    import pymupdf
    from contextlib import contextmanager
    from types import SimpleNamespace

    def export_page(source, dest, slides, width_mm):
        assert slides == [1] and width_mm == 89
        dest.mkdir()
        with pymupdf.open() as pdf:
            pdf.new_page(width=200, height=100).insert_text((15, 20), "Cu")
            pdf.save(dest / "page-1.pdf")
        return {"page_count": 1}

    hosts = []

    @contextmanager
    def session():
        hosts.append(True)

        def open_doc(source, **kw):
            assert kw["ReadOnly"] and Path(source).exists()

            def export(output, fmt):
                assert fmt == 17
                with pymupdf.open() as doc:
                    doc.new_page()
                    doc.save(output)

            return SimpleNamespace(ExportAsFixedFormat=export, Close=lambda **kw: None)
        yield SimpleNamespace(Documents=SimpleNamespace(Open=open_doc))

    monkeypatch.setattr("figure_print.print_figures", export_page)
    monkeypatch.setattr("office_session.word_session", session)
    request = {"print_figure": {"width_mm": 89}, "word_pdfs": ["article.docx", "SI.docx"]}
    result = step(_bound_series(tmp_path), save(tmp_path / "p.json", request), tmp_path / "out")
    assert not calls and len(hosts) == 1
    assert set(result["word_pdfs"]) == set(request["word_pdfs"])
    assert result["print_figure"]["page_count"] == 1


def test_invalid_series_palette_does_not_publish(tmp_path, calls):
    manifest = _bound_series(tmp_path)
    binding = {"entity": "Cu", "select": {"names": ["Cold"]}, "field": "line_pt"}
    with pytest.raises(ValueError, match="fields"):
        step(manifest, save(tmp_path / "bad.json", {"palette_bindings": [binding]}), tmp_path / "bad")
    assert not calls and not (tmp_path / "bad").exists()


def test_entity_graph_is_pinned_to_series_and_blocks_stale_provenance(tmp_path, calls):
    seed(tmp_path)
    graph_path = tmp_path / "entities.json"
    build_graph(
        {
            "entities": [{"id": "Cu-1", "aliases": ["Cu1"], "role": "catalyst"}],
            "sources": [{
                "entity": "Cu-1",
                "path": str(tmp_path / "raw.docx"),
                "object": {"paragraph": 1},
                "method": "manual",
            }],
        }
    ).save(graph_path, verify=True)
    config = json.loads((tmp_path / "cfg.json").read_text(encoding="utf-8"))
    config["entity_graph"] = "entities.json"
    manifest = tmp_path / "with-entities.json"
    register(save(tmp_path / "entity-cfg.json", config), manifest)
    state = json.loads(manifest.read_text(encoding="utf-8"))
    assert state["entity_graph"]["entity_count"] == 1
    graph_path.write_text(graph_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Registered entity graph changed"):
        step(manifest, save(tmp_path / "entity-change.json", {}), tmp_path / "entity-out")
    assert not (tmp_path / "entity-out").exists()


def test_caption_link_route_rejects_missing_and_additional_registered_targets(tmp_path, calls):
    from scientific_ppt import run_request
    manifest, changes = linked_sources(tmp_path)
    cfg = json.loads((tmp_path / "linked-config.json").read_text())
    request = "请先调整图 1 的面板顺序，然后同步主文及补充信息的题注"
    sources = [manifest, changes]
    dest = tmp_path / "candidate"
    def execute():
        return run_request(request, sources=sources, destination=dest, allow_host=True)
    # A shared series that also updates a talk must not silently change it.
    state = execute()
    assert state["status"] == "failed" and "outside" in state["nodes"][2]["error"]
    assert not dest.exists() and not calls
    del cfg["documents"]["talk.pptx"]
    main = cfg["documents"].pop("article.docx")
    sources[0] = tmp_path / "si-only.json"
    register(save(tmp_path / "si-config.json", cfg), sources[0])
    state = execute()
    assert state["status"] == "failed" and "main" in state["nodes"][2]["error"]
    assert not dest.exists() and not calls
    cfg["documents"]["article.docx"] = main
    sources[0] = tmp_path / "both-manuscripts.json"
    register(save(tmp_path / "both-config.json", cfg), sources[0])
    assert run_request(request, sources=sources, destination=dest)["status"] == "needs_input"
    assert not dest.exists() and not calls
    state = execute()
    assert state["status"] == "succeeded", state["nodes"]
    assert len(calls) == 1
    report = json.loads((dest / "changes.json").read_text())
    assert not report["review"] and set(report["documents"]) == {"article.docx", "SI.docx"}
    for name in report["documents"]:
        assert inspect(dest / name)["objects"][0]["caption"].endswith("(a) Warm O2. (b) Cold O2.")
        assert Document(dest / name).paragraphs[1].text == "See (b) Cold conditions and (a) Warm conditions."
