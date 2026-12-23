# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json
import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.util import Mm, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx, read_inventory, N
from figure_styles import plan
from figure_revision import revise
from office_text import edit_text


def make(path):
    prs = Presentation()
    img = path.parent / "old.png"
    Image.new("RGB", (160, 80), "green").save(img)
    for index in range(2):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        for name, x, y, w, h in [
            ("wall", 5, 10, 60, 60),
            ("fixed", 90, 10, 10, 10),
            ("hole", 20, 20, 20, 15),
            ("anode", 120, 25, 20, 10),
        ]:
            shape = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Mm(x), Mm(y), Mm(w), Mm(h)
            )
            shape.name = name
            shape.line.width = Pt(1)
            shape.line.color.rgb = RGBColor.from_string("304050")
        cx = slide.shapes.add_connector(
            MSO_CONNECTOR.STRAIGHT, Mm(15), Mm(25), Mm(80), Mm(25)
        )
        cx.name = "flow"
        label = slide.shapes.add_textbox(Mm(10), Mm(75), Mm(60), Mm(8))
        label.name = "gas_label"
        for t in ["O", "2"]:
            run = label.text_frame.paragraphs[0].add_run()
            run.text = t
            run.font.name = "Arial"
            run.font.size = Pt(12 + index)
            run.font.color.rgb = RGBColor.from_string("123456")
            if t == "2":
                run._r.get_or_add_rPr().set("baseline", "-25000")
        if not index:
            slide.shapes.add_picture(
                str(img), Mm(10), Mm(95), Mm(80), Mm(40)
            ).name = "overview"
    prs.save(path)
    return path


def test_style_plan_and_stack(tmp_path):
    src = make(tmp_path / "base.pptx")
    cfg = {
        "print_width_mm": 80,
        "roles": [
            {
                "role": "gas",
                "select": {"suffix": "_label"},
                "expected": 2,
                "learn": {"slide": 1, "name": "gas_label", "fields": ["font_pt"]},
                "set": {"text_rgb": "336699"},
            },
            {
                "role": "trace",
                "select": {"names": ["wall", "hole"]},
                "except": {"names": ["hole"]},
                "set": {"line_rgb": "446655", "line_pt": 1.25, "fill_rgb": "FF0000"},
            },
        ],
    }
    report = plan(src, cfg)
    assert len(report["operations"]) == 4
    assert {r["reason"] for r in report["review"]} == {
        "inherited_or_protected",
        "small_print",
    }
    out = tmp_path / "out.pptx"
    patch_pptx(
        src,
        out,
        report["operations"]
        + [{"slide": 1, "stack": [{"name": "hole"}, {"name": "wall"}]}],
        report["source_sha256"],
    )
    assert plan(out, cfg)["operations"] == []
    assert [r["name"] for r in read_inventory(out)["slides"][0]["shapes"]][:3] == [
        "hole",
        "fixed",
        "wall",
    ]
    with ZipFile(out) as z:
        for page in [1, 2]:
            root = etree.fromstring(z.read(f"ppt/slides/slide{page}.xml"))
            assert root.xpath("//a:rPr[@baseline='-25000']/@sz", namespaces=N) == [
                "1200"
            ]
    cfg["roles"].append(
        {"role": "conflict", "select": {"suffix": "_label"}, "set": {"font_pt": 10}}
    )
    with pytest.raises(ValueError, match="Conflicting"):
        plan(src, cfg)


def test_semantic_palette_bindings_plan_native_ppt_recolor(tmp_path):
    src = make(tmp_path / "palette-source.pptx")
    palette = {
        "schema": "scientific-ppt-semantic-palette-v1",
        "colors": {"Cu": "#00585B"},
        "entities": [{"id": "Cu"}],
    }
    cfg = {
        "semantic_palette": palette,
        "palette_bindings": [
            {"entity": "Cu", "select": {"names": ["wall"]}, "field": "line_rgb", "expected": 2}
        ],
    }
    report = plan(src, cfg)
    assert len(report["operations"]) == 2
    assert report["operations"][0]["style"] == {"line_rgb": "00585B"}
    out = tmp_path / "palette-out.pptx"
    patch_pptx(src, out, report["operations"], report["source_sha256"])
    assert plan(out, cfg)["operations"] == []


def test_edit_geometry(tmp_path):
    src = make(tmp_path / "base.pptx")
    target = tmp_path / "geom.pptx"
    ops = [
        {
            "slide": 1,
            "name": "wall",
            "merge": {"with": {"name": "hole"}, "operation": "difference"},
        },
        {
            "slide": 1,
            "name": "wall",
            "path_point": {"path": 1, "point": 1, "from": [0, 0], "to": [100, 100]},
        },
        {
            "slide": 1,
            "name": "flow",
            "reconnect": {
                "start": {"name": "anode", "site": 1},
                "end": {"name": "fixed", "site": 3},
            },
        },
        {
            "slide": 1,
            "name": "overview",
            "inset": {
                "name": "detail",
                "roi": [0.25, 0, 0.5, 1],
                "box_mm": [110, 95, 40, 40],
            },
        },
    ]
    first = tmp_path / "first.pptx"
    patch_pptx(src, first, ops[:1])
    with ZipFile(first) as z:
        root = etree.fromstring(z.read("ppt/slides/slide1.xml"))
        point = root.xpath("//a:path/a:moveTo/a:pt", namespaces=N)[0]
        ops[1]["path_point"]["from"] = [int(point.get(c)) for c in "xy"]
    report = patch_pptx(src, target, ops)
    assert report["changes"][2]["endpoints_emu"] == [
        (Mm(120), Mm(30)),
        (Mm(100), Mm(15)),
    ]
    with ZipFile(target) as z:
        root = etree.fromstring(z.read("ppt/slides/slide1.xml"))
        assert root.xpath("//a:srcRect/@l", namespaces=N) == ["25000"]
        assert root.xpath("//a:stCxn/@idx", namespaces=N) == ["1"]
        assert len(root.xpath("//a:path/a:close", namespaces=N)) == 2
        assert root.xpath("//a:path/a:moveTo/a:pt/@x", namespaces=N)[0] == "100"
    with pytest.raises(ValueError, match="changed"):
        patch_pptx(target, tmp_path / "bad.pptx", [ops[1]])


def test_pinned_presentation_picture(tmp_path, monkeypatch):
    src = make(tmp_path / "base.pptx")

    def preview(source, dest, **kwargs):
        dest.mkdir()
        Image.new("RGB", (160, 160), "blue").save(dest / "page-1.png")
        return {"renderer": "test"}

    monkeypatch.setattr("figure_panels.preview", preview)
    pin = sha256((tmp_path / "old.png").read_bytes()).hexdigest()
    image = {"slide": 1, "name": "overview", "expected_sha256": pin, "fit": "contain"}
    cfg = {
        "base": src.name,
        "preview_slide": 1,
        "documents": {"talk.pptx": {"source": src.name, "image": image}},
    }
    request = tmp_path / "revision.json"
    request.write_text(json.dumps(cfg), "utf-8")
    dest = tmp_path / "out"
    revise(request, dest)
    after = dest / "talk.pptx"
    row = read_inventory(after)["slides"][0]["shapes"][-1]
    assert row["bounds_emu"] == list(map(Mm, [30, 95, 40, 40]))
    with ZipFile(after) as z, ZipFile(src) as old:
        assert z.read("ppt/media/image1.png") == (dest / "figure.png").read_bytes()
        assert z.read("ppt/slides/slide2.xml") == old.read("ppt/slides/slide2.xml")
    image["source"] = str(dest / "figure.png")
    with pytest.raises(ValueError, match="fingerprint"):
        edit_text(after, {"images": [image]}, tmp_path / "bad.pptx")
    del image["fit"]
    with pytest.raises(ValueError, match="aspect"):
        edit_text(src, {"images": [image]}, tmp_path / "bad.pptx")


def test_reflow_warns_about_fixed_legend(tmp_path):
    src = make(tmp_path / "base.pptx")
    result = patch_pptx(
        src,
        tmp_path / "out.pptx",
        [
            {
                "slide": 1,
                "reflow": {"panels": [{"name": "hole"}], "region_mm": [90, 10, 10, 10]},
            }
        ],
    )
    assert {"fixed": "fixed", "moved": "hole"} in result["changes"][0][
        "possible_overlaps"
    ]


@pytest.mark.parametrize(
    "op",
    [
        {"stack": [{"name": "hole"}, {"name": "hole"}]},
        {
            "name": "flow",
            "reconnect": {
                "start": {"name": "anode", "site": 80},
                "end": {"name": "fixed", "site": 3},
            },
        },
        {
            "name": "overview",
            "inset": {"name": "sample", "box_mm": [1, 2, 3, 4], "roi": [0, 0, 1.1, 1]},
        },
        {
            "name": "wall",
            "merge": {"with": {"name": "gas_label"}, "operation": "union"},
        },
    ],
)
def test_unsafe_operation_does_not_publish(tmp_path, op):
    src = make(tmp_path / "src.pptx")
    with pytest.raises(ValueError):
        patch_pptx(src, tmp_path / "err.pptx", [dict(op, slide=1)])
    assert not (tmp_path / "err.pptx").exists()


def test_recipe_checkout_preserves_atom_plan(tmp_path, monkeypatch):
    import material_compiler

    fixture = (
        Path(__file__).resolve().parents[1]
        / "docs/gallery/3d-structures/benzaldehyde-native.pptx"
    )
    recipe = tmp_path / "recipe.json"
    raw = material_compiler.RECIPE_PATH.read_bytes().replace(b"\r\n", b"\n")
    monkeypatch.setattr(material_compiler, "RECIPE_PATH", recipe)
    op = {
        "slide": 1,
        "within": "benzaldehyde-native",
        "metadata": {"kind": "ball_stick_atom", "identity": 5},
        "atom_rgb": "18777B",
    }
    for i, data in enumerate([raw, raw.replace(b"\n", b"\r\n")]):
        recipe.write_bytes(data)
        patch_pptx(fixture, tmp_path / f"result-{i}.pptx", [op])
    recipe.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="recipe"):
        patch_pptx(fixture, tmp_path / "bad.pptx", [op])


def test_follow_prior_panel_content_without_rebinding(tmp_path, monkeypatch):
    from manuscript_review import evaluate

    (tmp_path / "source.csv").write_text("source", "utf8")
    graphs = {"1/cold": {"contents_sha256": "old"}}
    monkeypatch.setattr("manuscript_review.scan", lambda path: graphs)
    cfg = {
        "sources": {"data": "source.csv"},
        "documents": {},
        "objects": {
            "scans": {
                "inputs": ["data"],
                "origin": {"deck": "deck.pptx", "panel": "1/cold"},
            }
        },
    }
    first = evaluate(cfg, root=tmp_path)
    graphs["2/renamed"] = graphs.pop("1/cold")
    missing = evaluate(cfg, root=tmp_path, previous=first)
    assert missing["objects"]["scans"]["requires_review"]
    assert missing["review"][0]["same_content_candidates"] == ["2/renamed"]
    graphs["1/cold"] = {"contents_sha256": "new"}
    changed = evaluate(cfg, root=tmp_path, previous=first)
    assert changed["review"][0]["changed_origin_content"] == "new"
    assert changed["review"][0]["same_content_candidates"] == ["2/renamed"]
    assert changed["objects"]["scans"]["origin"]["panel"] == "1/cold"


def test_named_reference_and_existing_master(tmp_path):
    from academic_talk import build
    from figure_styles import template_inventory

    source = make(tmp_path / "source.pptx")
    ref = tmp_path / "reference.pptx"
    patch_pptx(
        source, ref, [{"slide": 1, "name": "gas_label", "style": {"font_pt": 19}}]
    )
    cfg = {
        "roles": [
            {
                "role": "label",
                "select": {"suffix": "_label"},
                "learn": {"slide": 1, "name": "gas_label", "fields": ["font_pt"]},
            }
        ]
    }
    result = plan(source, cfg, reference=ref)
    assert [op["style"]["font_pt"] for op in result["operations"]] == [19, 19]
    master = template_inventory(ref)["masters"][0]
    assert (
        master["layouts"][6]["empty_content"] and master["fonts"] and master["colors"]
    )
    config = tmp_path / "template.json"
    config.write_text(
        json.dumps(
            {
                "slides": [{"title": "Results"}],
                "template": ref.name,
                "master": 0,
                "layout": 6,
            }
        ),
        "utf8",
    )
    assert build(config, tmp_path / "deck.pptx")["slides"] == 3


def test_nested_panel_slots(tmp_path):
    src = make(tmp_path / "src.pptx")
    panels = [{"name": "anode"}, {"nested": [{"name": "hole"}, {"name": "wall"}]}]
    report = patch_pptx(
        src,
        tmp_path / "nested.pptx",
        [
            {
                "slide": 1,
                "reflow": {
                    "panels": panels,
                    "column_weights": [1, 2],
                    "region_mm": [0, 0, 90, 80],
                },
            }
        ],
    )
    large, upper, lower = [
        item["members"][0]["after_emu"] for item in report["changes"][0]["panels"]
    ]
    assert large[0] + large[2] < min(upper[0], lower[0])
    assert upper[1] + upper[3] < lower[1]
    panels[1]["nested"].append({"name": "anode"})
    with pytest.raises(ValueError, match="more than once"):
        patch_pptx(
            src,
            tmp_path / "duplicate.pptx",
            [{"slide": 1, "reflow": {"panels": panels}}],
        )


def test_figure_output_name_is_reserved(tmp_path):
    request = tmp_path / "request.json"
    request.write_text(
        json.dumps({"base": "src.pptx", "documents": {"Figure.pptx": {}}}), "utf-8"
    )
    with pytest.raises(ValueError, match="distinct"):
        revise(request, tmp_path / "out")
