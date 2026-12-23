# SPDX-License-Identifier: MIT
"""Incremental panel replacement, native identity, isolation and cache safety."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Mm, Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx
from figure_revision import revise
from origin_package import A, digest
from panel_refresh import inventory
from paper_series import register, step


def _config(path, **value):
    path.write_text(json.dumps(value), encoding="utf8")
    return path


def _diagram(container, text):
    a, b = [
        container.add_shape(MSO_SHAPE.OVAL, Mm(x), Mm(6), Mm(12), Mm(12))
        for x in (6, 42)
    ]
    a.name, b.name = "feed", "site"
    b.text = text
    b.text_frame.paragraphs[0].font.size = Pt(8)
    arrow = container.add_connector(
        MSO_CONNECTOR.STRAIGHT, Mm(18), Mm(12), Mm(42), Mm(12)
    )
    arrow.name = "transfer"
    arrow.begin_connect(a, 3)
    arrow.end_connect(b, 1)


@pytest.fixture
def plate(tmp_path):
    for name, color in (("old", "#587A95"), ("new", "#B47841")):
        Image.new("RGB", (120, 96), color).save(tmp_path / f"{name}.png")
    donor = Presentation()
    donor.slide_width, donor.slide_height = Mm(60), Mm(28)
    slide = donor.slides.add_slide(donor.slide_layouts[6])
    _diagram(slide.shapes, "Ag")
    donor.save(tmp_path / "donor.pptx")
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i, key in enumerate(("first", "second")):
        pic = slide.shapes.add_picture(
            str(tmp_path / "old.png"), Mm(5 + 65 * i), Mm(20), Mm(60)
        )
        pic.name = key
    group = slide.shapes.add_group_shape()
    group.name = "mechanism"
    _diagram(group.shapes, "Cu")
    group.left, group.top = Mm(5), Mm(90)
    panels = {}
    for i, key in enumerate(("first", "second", "mechanism")):
        label = slide.shapes.add_textbox(Mm(5 + 65 * i), Mm(11), Mm(60), Mm(6))
        label.name = "caption-" + key
        label.text = "abc"[i] + " " + key
        panels["K" + str(i)] = {"name": key, "label": label.name}
    extra = deck.slides.add_slide(deck.slide_layouts[6])
    extra.shapes.add_picture(
        str(tmp_path / "old.png"), Mm(5), Mm(30), Mm(55)
    ).name = "second"
    deck.save(tmp_path / "original.pptx")
    original = tmp_path / "original.pptx"
    manifest = tmp_path / "baseline.json"
    register(
        _config(
            tmp_path / "series.json",
            base=original.name,
            slide=1,
            panels=panels,
            documents={},
        ),
        manifest,
    )
    return original, manifest


@pytest.fixture
def exports(monkeypatch):
    calls = []

    def render(src, folder, **options):
        calls.append(options["slides"])
        folder.mkdir()
        Image.new("RGB", (250, 150), (len(calls), 0, 0)).save(folder / "page-1.png")
        return {"renderer": "fixture"}

    monkeypatch.setattr("figure_panels.preview", render)
    return calls


def _pins(path, page=1):
    return {
        item["name"]: item["expected_sha256"] for item in inventory(path, page).values()
    }


def _shapes(path):
    return {s.name: s for s in Presentation(path).slides[0].shapes}


def test_shared_image_then_native_edit_and_replay(plate, exports, tmp_path):
    src, manifest = plate
    first = tmp_path / "one"
    photo = _config(tmp_path / "update.json", artwork={"K1": {"image": "new.png"}})
    first_report = step(manifest, photo, first)
    assert list(first_report["panels"]) == ["K1"]
    fig = first / "figure.pptx"
    assert _pins(fig) == dict(
        _pins(src), second=digest((tmp_path / "new.png").read_bytes())
    )
    assert _pins(fig, 2) == _pins(src, 2)
    assert (
        _shapes(fig)["caption-second"]._element.xml
        == _shapes(src)["caption-second"]._element.xml
    )
    unchanged = tmp_path / "unchanged"
    assert step(first / "series.json", photo, unchanged)["reused_render"]
    assert (unchanged / "figure.pptx").read_bytes() == fig.read_bytes()
    second = tmp_path / "two"
    update = _config(tmp_path / "native.json", artwork={"K2": {"native": "donor.pptx"}})
    report = step(first / "series.json", update, second)
    assert list(report["panels"]) == ["K2"]
    dest = second / "figure.pptx"
    before, after = _shapes(fig), _shapes(dest)
    for name in before.keys() - {"mechanism"}:
        assert before[name]._element.xml == after[name]._element.xml
    g, h = before["mechanism"], after["mechanism"]
    assert (g.shape_id, g.left, g.top, g.width, g.height) == (
        h.shape_id,
        h.left,
        h.top,
        h.width,
        h.height,
    )
    assert h.shapes[1].text == "Ag"
    assert [s.shape_id for s in h.shapes] == [s.shape_id for s in g.shapes]
    assert {
        int(n.get("id"))
        for n in h._element.iter()
        if n.tag in (A + "stCxn", A + "endCxn")
    } == {h.shapes[i].shape_id for i in (0, 1)}
    with ZipFile(fig) as old, ZipFile(dest) as new:
        assert new.testzip() is None
        assert [
            name for name in old.namelist() if old.read(name) != new.read(name)
        ] == ["ppt/slides/slide1.xml"]
    assert step(second / "series.json", update, tmp_path / "replay")["reused_render"]
    assert exports == [[1], [1]]


def test_author_edits_to_target_stop_overwrite_while_other_panel_can_change(
    plate, exports, tmp_path
):
    original, manifest = plate
    p = Presentation(original)
    group = next(s for s in p.slides[0].shapes if s.name == "mechanism")
    group.shapes[1].text = "manual edit"
    p.save(original)
    update = _config(tmp_path / "update.json", artwork={"K2": {"native": "donor.pptx"}})
    with pytest.raises(ValueError, match="panel content changed"):
        step(manifest, update, tmp_path / "bad")
    assert not exports and not (tmp_path / "bad").exists()
    step(
        manifest,
        _config(tmp_path / "ok.json", artwork={"K0": {"image": "new.png"}}),
        tmp_path / "ok",
    )
    assert (
        _shapes(tmp_path / "ok/figure.pptx")["mechanism"].shapes[1].text
        == "manual edit"
    )

    with pytest.raises(ValueError, match="panel content changed"):
        step(tmp_path / "ok/series.json", update, tmp_path / "again")
    assert not (tmp_path / "again").exists()


def test_guard_donor_and_forbid_ambiguous_requests(plate, tmp_path):
    source, _ = plate
    block = {"expected_sha256": _pins(source)["mechanism"], "native": "donor.pptx"}
    target = tmp_path / "out"

    def request(change):
        return _config(
            tmp_path / "req.json", base=source.name, artwork={"1/mechanism": change}
        )

    with pytest.raises(ValueError, match="donor fingerprint"):
        revise(request(dict(block, source_sha256="f" * 64)), target)
    with pytest.raises(ValueError, match="changed since registration"):
        revise(request(dict(block, expected_sha256="0" * 64)), target)
    with pytest.raises(ValueError, match="self-contained native"):
        revise(request(dict(block, native=source.name)), target)
    with pytest.raises(ValueError, match="expected|Expected"):
        revise(request(dict(block, image="old.png")), target)
    assert not target.exists()


def test_only_private_slide_picture_and_verified_donor_can_be_used(plate, tmp_path):
    src, _ = plate
    old = _pins(src)["second"]
    req = _config(
        tmp_path / "req.json",
        base=src.name,
        artwork={"1/second": {"image": "new.png", "expected_sha256": old}},
    )
    output = tmp_path / "result"
    result = revise(req, output)
    assert result["artwork"]["1/second"]["before"] == old
    assert _pins(output / "figure.pptx", 2) == _pins(src, 2)
    assert _pins(output / "figure.pptx")["first"] == old
    with pytest.raises(ValueError, match="fingerprint changed"):
        revise(
            _config(
                tmp_path / "bad.json",
                base=src.name,
                artwork={"1/second": {"image": "new.png", "expected_sha256": "1" * 64}},
            ),
            tmp_path / "no",
        )
    assert not (tmp_path / "no").exists()


def test_native_guard_rejects_attached_external_arrow(plate, tmp_path):
    source, _ = plate
    deck = Presentation(source)
    shapes = deck.slides[0].shapes
    group = next(s for s in shapes if s.name == "mechanism")
    arrow = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, Mm(30), Mm(35))
    arrow.end_connect(group.shapes[1], 2)
    deck.save(source)
    spec = {
        "native": str(tmp_path / "donor.pptx"),
        "source_sha256": digest((tmp_path / "donor.pptx").read_bytes()),
        "expected_sha256": _pins(source)["mechanism"],
    }
    with pytest.raises(ValueError, match="connector crosses"):
        patch_pptx(
            source,
            tmp_path / "out.pptx",
            [{"slide": 1, "name": "mechanism", "replace_panel": spec}],
        )


def test_evidence_keys_survive_renames_and_order_is_authoritative(
    plate, exports, tmp_path
):
    _, manifest = plate
    layout = {
        "flow": "publication",
        "evidence_layout": {
            "panels": [
                {"id": "K0", "role": "structure", "paired_with": "K1"},
                {"id": "K1", "role": "control"},
                {"id": "K2", "role": "mechanism"},
            ]
        },
    }
    cfg = _config(tmp_path / "one.json", rename={"K1": "replicate"}, layout=layout)
    step(manifest, cfg, tmp_path / "one")
    state = json.loads((tmp_path / "one/series.json").read_text("utf8"))
    assert state["order"] == ["K2", "K0", "K1"]
    assert state["panels"]["K1"]["name"] == "replicate"
    order = ["K1", "K0", "K2"]
    step(
        tmp_path / "one/series.json",
        _config(tmp_path / "two.json", order=order),
        tmp_path / "two",
    )
    assert (
        json.loads((tmp_path / "two/series.json").read_text("utf8"))["order"] == order
    )
    assert exports == [[1], [1]]


@pytest.mark.parametrize("kind", ["series", "revision"])
@pytest.mark.parametrize("error", [None, "export", "cleanup"])
def test_quick_receipt_only_after_revision_publication(
    plate, tmp_path, monkeypatch, capsys, kind, error
):
    from contextlib import contextmanager
    import figure_panels

    original, manifest = plate
    output = tmp_path / "quick"
    receipt = output / "cleanup.json"
    app = object()
    closed = []

    @contextmanager
    def session():
        try:
            yield app
        finally:
            closed.append(True)
            if error != "export":
                line = capsys.readouterr().out
                assert line.startswith("READY ")
                status = json.loads(line[6:])
                assert Path(status["report"]).is_file()
                assert Path(status["cleanup_file"]) == receipt
                assert (output / "figure.png").is_file() and (
                    output / "figure.pptx"
                ).is_file()
                assert receipt.read_bytes() == b""
                if error == "cleanup":
                    raise RuntimeError("cleanup")

    def export(source, out, width, save, *, app, slides):
        assert slides == (1,) and not save
        if error == "export":
            raise RuntimeError("export")
        Image.new("RGB", (500, 320), "navy").save(out / "page-1.png")
        return {"renderer": "fixture", "pages": ["page-1.png"]}

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("office_session.powerpoint_session", session)
    monkeypatch.setattr(figure_panels, "_windows_export", export)
    if kind == "series":
        changes = _config(
            tmp_path / "changes.json", artwork={"K1": {"image": "new.png"}}
        )
        args = (manifest, output, {"_series": str(changes)})
    else:
        update = _config(
            tmp_path / "revision.json",
            base=original.name,
            preview_slide=1,
            artwork={
                "1/second": {
                    "image": "new.png",
                    "expected_sha256": _pins(original)["second"],
                }
            },
        )
        args = (update, output, {"_revision": True})
    if error:
        with pytest.raises(RuntimeError, match=error):
            figure_panels._review_worker(*args)
    else:
        figure_panels._review_worker(*args)
    assert closed == [True]
    if error == "export":
        assert not output.exists() and not capsys.readouterr().out
    else:
        assert json.loads(receipt.read_text())["cleanup"] == (
            "failed" if error else "complete"
        )
