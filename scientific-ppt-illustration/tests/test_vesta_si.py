# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import vesta_si as v

SLAB = b"test\n1\n10 0 0\n0 10 0\n0 0 20\nCu Ag\n1 1\nDirect\n.98 .2 .3\n.02 .2 .5\n"


def test_display_wrap():
    xyz, flip = v.display_xyz(SLAB, ["Cu", "Ag"], "Cu")
    a, b = [list(map(float, row.split()[1:])) for row in xyz.splitlines()[2:]]
    assert b[0] - a[0] == pytest.approx(0.4)
    assert [a[2], b[2]] == [6, 10] and flip == 180
    with pytest.raises(ValueError):
        v.display_xyz(SLAB, ["N"])


def test_trim(tmp_path):
    file = tmp_path / "view.png"
    im = Image.new("RGB", (100, 100), "white")
    im.paste("blue", (20, 20, 80, 65))
    im.save(file)
    assert v._trim(file, True)[1] == (20, 20, 80, 65)
    im.paste("black", (5, 90, 8, 94))
    im.save(file)
    with pytest.raises(ValueError, match="axis key"):
        v._trim(file, True)
    im.paste("black", (0, 0, 8, 8))
    im.save(file)
    with pytest.raises(ValueError, match="clipped"):
        v._trim(file, False)


def test_si_batch(tmp_path, monkeypatch):
    doc = Document()
    doc.add_paragraph("Existing text")
    doc.add_paragraph("Tables")
    doc.save(tmp_path / "input.docx")
    old = (tmp_path / "input.docx").read_bytes()
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[6]).name = "original"
    prs.save(tmp_path / "input.pptx")
    (tmp_path / "VESTA.exe").touch()
    with ZipFile(tmp_path / "input.zip", "w") as z:
        z.writestr("data/POSCAR", SLAB)
    pages = [
        {
            "figure": f"S{i}",
            "caption": "Cu_{1}",
            "panels": [{"file": "data/POSCAR", "label": "NO_{3}*"} for _ in range(n)],
        }
        for i, n in enumerate([8, 8, 5, 5], 31)
    ]
    cfg = {
        "vesta": "VESTA.exe",
        "source": "input.zip",
        "pages": pages,
        "si": "input.docx",
        "pptx": "input.pptx",
        "before": "Tables",
        "width_angstrom": 35,
    }
    job = tmp_path / "test.json"
    job.write_text(json.dumps(cfg))

    def host(exe, folder, commands, last):
        assert commands.count("-open") == 26
        for xyz in folder.glob("*.xyz"):
            xyz.with_suffix(".vesta").write_text("#VESTA_FORMAT")
            im = Image.new("RGB", (100, 100), "white")
            im.paste("blue", (10, 20, 90, 67))
            im.save(xyz.with_suffix(".png"))

    def export(path, folder, width, slides):
        assert slides == [2, 3, 4, 5]
        for i in slides:
            Image.new("RGB", (200, 200), "white").save(folder / f"page-{i}.png")

    monkeypatch.setattr(v, "_host", host)
    monkeypatch.setattr("figure_panels._windows_export", export)
    out = tmp_path / "out"
    result = v.build(job, out)
    assert result["models"] == 26
    assert result["timing_ms"]["total"] >= 0
    assert set(result["timing_ms"]) == {"validate", "render", "layout", "export", "si", "publish", "total"}
    deck = Presentation(out / "SI_Figures.pptx")
    assert deck.slides[0].name == "original"
    assert [len(s.shapes) for s in deck.slides] == [0, 24, 24, 15, 15]
    tail = deck.slides[-1].shapes[-3]
    assert abs(tail.left * 2 + tail.width - deck.slide_width) < 3
    assert 'baseline="-25000"' in deck.slides[-1].shapes[-1]._element.xml
    result = Document(out / "SI.docx")
    assert len(result.inline_shapes) == 4
    assert result.paragraphs[-1].text == "Tables"
    assert result.paragraphs[-2].text == "Figure S34. Cu1"
    assert result.paragraphs[-2].runs[-1].font.subscript
    assert (tmp_path / "input.docx").read_bytes() == old
    with pytest.raises(FileExistsError):
        v.build(job, out)
    with pytest.raises(ValueError, match="Duplicate SI"):
        v.insert_si(pages, out, out / "SI.docx")
    with pytest.raises(ValueError, match="unique"):
        v.insert_si(pages, out, tmp_path / "input.docx", "missing")

    model_pages = json.loads((out / "layout.json").read_text(encoding="utf8"))
    other = v.layout(model_pages, out, tmp_path / "input.pptx", after_slide=0)
    slides = Presentation(other).slides
    assert slides[0].name == "Figure S31"
    assert slides[-1].name == "original"
    assert [p["slide"] for p in model_pages] == [1, 2, 3, 4]


def test_reuse_invalidates_changed_artifacts_on_direct_plates(tmp_path, monkeypatch):
    import pymupdf

    (tmp_path / "VESTA.exe").touch()
    source = tmp_path / "inputs"
    source.mkdir()
    names = ["A.vasp", "B.vasp", "C.vasp"]
    for i, name in enumerate(names, 1):
        (source / name).write_bytes(SLAB.replace(b".98", f"0.{i}".encode()))
    job = tmp_path / "config.json"
    cfg = {
        "vesta": "VESTA.exe",
        "source": "inputs",
        "width_angstrom": 35,
        "align": "bottom",
        "pages": [
            {
                "figure": "S3",
                "caption": "A",
                "panels": [
                    {"file": names[0], "label": "NO_{3}*"},
                    {"file": names[1], "label": "H*"},
                ],
            },
            {
                "figure": "S4",
                "caption": "B",
                "panels": [{"file": names[2], "label": "CO*"}],
            },
        ],
    }
    launches = []

    def host(exe, folder, commands, last):
        launches.append(commands.count("-open"))
        for xyz in folder.glob("*.xyz"):
            xyz.with_suffix(".vesta").write_text("#VESTA_FORMAT")
            im = Image.new("RGB", (140, 100), "white")
            index = int(xyz.stem[-1])
            im.paste((10 * index, 10, 20), (12, 20 + index, 120, 75))
            im.save(xyz.with_suffix(".png"))

    monkeypatch.setattr(v, "_host", host)

    def no_ppt(*args, **kw):
        raise AssertionError("direct export must not launch Office")

    monkeypatch.setattr("figure_panels._windows_export", no_ppt)

    def generate(name, old=None):
        job.write_text(json.dumps(cfg))
        result = v.build(
            job,
            tmp_path / name,
            reuse=(tmp_path / old if old else None),
            renderer="direct",
            width_px=700,
        )
        return result["reused_models"], result["reused_pages"]

    assert generate("first") == (0, 0)
    old = tmp_path / "first"
    with pymupdf.open(old / "page-1.pdf") as doc:
        assert len(doc[0].get_images()) == 2
        assert "NO" in doc[0].get_text()
    first = json.loads((old / "layout.json").read_text())
    a, b = [p["boxes_mm"]["model"] for p in first[0]["panels"]]
    assert a[1] + a[3] == pytest.approx(b[1] + b[3])
    cfg["pages"][0]["caption"] = "New caption"
    assert generate("caption", "first") == (3, 2)
    assert launches == [3]
    cfg["pages"][0]["panels"][0]["label"] = "X*"
    assert generate("label", "caption") == (3, 1)
    cfg["pages"][1]["panels"][0]["rotate_zx"] = [10, -30]
    assert generate("rotated", "label") == (2, 2)
    assert launches == [3, 1]
    (tmp_path / "rotated" / "vsi_001.png").write_bytes(b"invalid")
    (tmp_path / "rotated" / "vsi_002.vesta").write_bytes(b"invalid")
    (tmp_path / "rotated" / "page-1.pdf").write_bytes(b"invalid")
    assert generate("fixed", "rotated") == (1, 1)
    assert launches == [3, 1, 2]
    cfg["scale"] = 2
    assert generate("scale", "fixed")[0] == 0
    assert launches[-1] == 3
