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
from office_pictures import locate
from test_vesta_native import MODEL
from vesta_revise import DECK, WORD, revise
from vesta_si import build


@pytest.fixture
def batch(tmp_path, monkeypatch):
    (tmp_path / "VESTA.exe").touch()
    (tmp_path / "test.vesta").write_bytes(MODEL)

    def host(exe, folder, commands, last):
        for p in folder.glob("*.vesta"):
            rgb = tuple(map(int, p.read_bytes().split(b"1.2800 ")[1].split()[:3]))
            im = Image.new("RGB", (100, 100), "white")
            im.paste(rgb, (20, 20, 75, 55))
            im.save(p.with_suffix(".png"))

    monkeypatch.setattr("vesta_si._host", host)
    pages = [
        {
            "figure": f"S{n}",
            "caption": f"Caption {n}",
            "panels": [
                {"file": "test.vesta", "label": f"Sample {i}"} for i in range(n, n + 2)
            ],
        }
        for n in (1, 2)
    ]
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps(
            {"vesta": "VESTA.exe", "source": ".", "width_angstrom": 38, "pages": pages}
        )
    )
    first = tmp_path / "first"
    build(path, first, renderer="direct", width_px=500)
    return first


def _run(source, name, request, renderer="auto"):
    job = source.parent / "edits.json"
    job.write_text(json.dumps(request))
    return revise(source, job, source.parent / name, renderer=renderer)


def test_rounds_and_links(batch, tmp_path):
    doc = Document(batch / WORD)
    doc.paragraphs[1].add_run(" Handwritten")
    doc.save(tmp_path / "author.docx")
    paper = Document()
    for label in ("Lead", "Other"):
        paper.add_picture(str(batch / "page-1.png"))._inline.docPr.set("name", label)
    paper.save(tmp_path / "draft.docx")
    req = {
        "vesta": "VESTA.exe",
        "si": "author.docx",
        "edits": {"S1.b": {"site_colors": {"Cu1": "#FF9900"}}},
        "links": {
            "paper.docx": {
                "source": "draft.docx",
                "images": [{"figure": "S1", "name": "Lead"}],
            }
        },
    }
    rep = _run(batch, "second", req)
    assert rep["renderer"] == "direct"
    assert (rep["reused_models"], rep["reused_pages"]) == (3, 1)
    second = tmp_path / "second"
    assert "Handwritten" in Document(second / WORD).paragraphs[1].text
    assert (second / "page-2.pdf").read_bytes() == (batch / "page-2.pdf").read_bytes()
    original = (batch / "vsi_002.png").read_bytes()
    changed = (second / "vsi_002.png").read_bytes()
    assert changed != original
    with ZipFile(second / DECK) as z:
        for panel in ("S1.a", "S1.b", "S2.a", "S2.b"):
            part = locate(z, {"name": panel + ".model", "slide": int(panel[1])})[3]
            assert z.read(part) == (changed if panel == "S1.b" else original)
    with ZipFile(second / "paper.docx") as z:
        for name, folder in (("Lead", second), ("Other", batch)):
            assert (
                z.read(locate(z, {"name": name})[3])
                == (folder / "page-1.png").read_bytes()
            )
    repeat = {
        "vesta": "VESTA.exe",
        "edits": {"S1.a": {"element_colors": {"Cu": "#112233"}}},
    }
    third = _run(second, "third", repeat)
    assert third["renderer"] == "direct"
    assert (tmp_path / "third/vsi_002.png").read_bytes() == changed
    assert (tmp_path / "third/vsi_001.vesta").read_bytes().count(
        b"17 34 51 17 34 51"
    ) == 3
    assert (batch / "vsi_001.vesta").read_bytes() == MODEL
    with pytest.raises(FileExistsError):
        _run(second, "third", repeat)


def test_author_slide_reordered_and_refresh_only(batch, tmp_path, monkeypatch):
    deck = Presentation(batch / DECK)
    deck.slides[0].shapes[2].text = "Handwritten"
    ids = deck.slides._sldIdLst
    ids.insert(0, ids[-1])
    deck.save(tmp_path / "manual.pptx")
    req = {"pptx": "manual.pptx", "refresh": ["S1"]}
    with pytest.raises(ValueError, match="requires PowerPoint"):
        _run(batch, "no", req, "direct")
    assert not (tmp_path / "no").exists()

    def ppt(source, folder, width, slides):
        assert slides == [2] and width == 500
        assert Presentation(source).slides[1].shapes[2].text == "Handwritten"
        with Image.open(batch / "page-1.png") as old:
            Image.new("RGB", old.size, "red").save(folder / "page-2.png")

    monkeypatch.setattr("figure_panels._windows_export", ppt)

    def no_host(*args, **kw):
        raise AssertionError("Slide refresh should not contact VESTA")

    monkeypatch.setattr("vesta_si._host", no_host)
    rep = _run(batch, "after", req)
    assert rep["renderer"] == "powerpoint"
    after = tmp_path / "after"
    assert rep["changed_parts"][DECK] == []
    assert (after / DECK).read_bytes() == (tmp_path / "manual.pptx").read_bytes()
    assert (after / "page-1.png").read_bytes() == (batch / "page-2.png").read_bytes()
    assert (after / "page-1.pdf").read_bytes() == (batch / "page-2.pdf").read_bytes()
    assert not (after / "page-2.pdf").exists()
    with ZipFile(after / WORD) as z:
        assert (
            z.read(locate(z, {"name": "Figure S1"})[3])
            == (after / "page-2.png").read_bytes()
        )


def test_stale_and_missing_targets_leave_no_partial_output(batch, tmp_path):
    req = {"vesta": "VESTA.exe", "edits": {"S1.z": {"site_colors": {"Cu1": "#051320"}}}}
    with pytest.raises(ValueError, match="Unknown"):
        _run(batch, "no", req)
    req["edits"] = {"S1.a": {"site_colors": {"Cu1": "#051320"}}}
    doc = Document()
    doc.add_picture(str(batch / "page-2.png"))._inline.docPr.set("name", "Figure S1")
    doc.save(tmp_path / "bad.docx")
    with pytest.raises(ValueError, match="fingerprint"):
        _run(batch, "no", dict(req, si="bad.docx"))
    (batch / "vsi_001.vesta").write_bytes(MODEL + b"\n")
    with pytest.raises(ValueError, match="project"):
        _run(batch, "no", req)
    assert not (tmp_path / "no").exists()
