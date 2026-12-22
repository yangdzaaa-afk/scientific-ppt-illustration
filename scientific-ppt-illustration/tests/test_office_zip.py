# SPDX-License-Identifier: MIT
"""Regression tests for patching large media decks and selected slide lookups."""

import sys
from io import BytesIO
from pathlib import Path
from random import Random
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo

import pytest
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import edit_native
from office_text import edit_text
from office_zip import rewrite


def image(seed):
    stream = BytesIO()
    Image.frombytes("RGB", (224, 224), Random(seed).randbytes(224 * 224 * 3)).save(
        stream, "PNG"
    )
    return stream.getvalue()


def member_stream(archive, name):
    with archive.open(name) as member:
        start = member._orig_compress_start
    archive.fp.seek(start)
    return archive.fp.read(archive.getinfo(name).compress_size)


@pytest.mark.parametrize("compression", [ZIP_STORED, ZIP_DEFLATED])
def test_unchanged_compressed_streams_and_fallbacks(compression):
    source, output = BytesIO(), BytesIO()
    a = image(1)
    with ZipFile(source, "w", compression=compression, compresslevel=1) as z:
        z.comment = b"Original archive"
        z.writestr("old.xml", b"old")
        z.writestr("pictures/\u539f\u56fe.png", a)
        z.writestr("ppt/media/image1.png", a)
        z.writestr("ppt/slides/slide1.xml", b"0123456789" * 17000)
        extra = ZipInfo("extra.bin")
        extra.comment = b"extra comment"
        extra.extra = b"\x01\xff\x02\x00zz"
        z.writestr(extra, a)
        z.writestr("tail.txt", b"intact")
    changes = {
        "old.xml": b"replacement",
        "ppt/media/image1.png": image(3),
        "new.txt": b"added",
    }
    with ZipFile(source) as src:
        offsets = [i.header_offset for i in src.infolist()]
        rewrite(src, output, changes)
        assert offsets == [i.header_offset for i in src.infolist()]
        with ZipFile(output) as dst:
            assert dst.comment == src.comment
            assert dst.namelist() == src.namelist() + ["new.txt"]
            assert not dst.testzip()
            for key in src.namelist():
                if key in changes:
                    assert dst.read(key) == changes[key]
                else:
                    assert src.read(key) == dst.read(key)
                    assert src.getinfo(key).extra == dst.getinfo(key).extra
                    assert src.getinfo(key).comment == dst.getinfo(key).comment
                    assert member_stream(src, key) == member_stream(dst, key)
            assert dst.read("new.txt") == b"added"
            assert dst.getinfo("ppt/media/image1.png").compress_type == ZIP_STORED


def test_unusual_headers_use_standard_writer():
    class Unseekable(BytesIO):
        def seek(self, *args):
            raise OSError

    data = Unseekable()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("image.png", image(2))
    changed = BytesIO()
    with ZipFile(BytesIO(data.getvalue())) as src:
        assert src.infolist()[0].flag_bits & 8
        rewrite(src, changed, {})
    with ZipFile(changed) as check:
        assert not check.testzip() and check.read("image.png") == image(2)


def test_crc_and_duplicate_guards():
    raw = BytesIO()
    picture = image(8)
    with ZipFile(raw, "w") as z:
        z.writestr("big.png", picture)
    corrupt = raw.getvalue().replace(picture, b"z" + picture[1:])
    with ZipFile(BytesIO(corrupt)) as src, pytest.raises(BadZipFile):
        rewrite(src, BytesIO(), {})
    raw = BytesIO()
    with ZipFile(raw, "w") as z:
        z.writestr("a", b"A")
        with pytest.warns(UserWarning, match="Duplicate"):
            z.writestr("a", b"B")
    with ZipFile(raw) as src, pytest.raises(ValueError, match="Duplicate"):
        rewrite(src, BytesIO(), {})


def sample(folder):
    deck = Presentation()
    deck.core_properties.author = "Sample"
    for i in range(2):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_picture(BytesIO(image(i)), Pt(25), Pt(25), Pt(60), Pt(60))
        for j in range(12):
            shape = slide.shapes.add_shape(
                MSO_SHAPE.OVAL, Pt(j * 28), Pt(90), Pt(16), Pt(16)
            )
            shape.name = f"Site {j}"
            shape.line.color.rgb = RGBColor(75, 24, 12)
            shape.line.width = Pt(1)
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor(180, 107, 60)
            shape.text = f"Atom {j}"
            edit_native.set_semantic_metadata(
                shape, {"id": f"site-{i}-{j}", "role": "adsorbate"}
            )
    src = folder / "model.pptx"
    deck.save(src)
    return src


def test_inventory_reads_no_unselected_slides_or_media(tmp_path, monkeypatch):
    source = sample(tmp_path)
    read = ZipFile.read
    seen = []

    def record(z, name, *args, **kw):
        seen.append(name)
        return read(z, name, *args, **kw)

    monkeypatch.setattr(ZipFile, "read", record)
    result = edit_native.read_inventory(source, slide=2, metadata={"role": "adsorbate"})
    assert len(result["slides"][0]["shapes"]) == 12
    assert seen == [
        "ppt/presentation.xml",
        "ppt/_rels/presentation.xml.rels",
        "ppt/slides/slide2.xml",
    ]


def test_targets_are_indexed_once_but_live_style_is_not_cached(tmp_path, monkeypatch):
    src = sample(tmp_path)
    dest = tmp_path / "revised.pptx"
    original = edit_native._entries
    calls = []

    def tracked(root):
        calls.append(root)
        return original(root)

    monkeypatch.setattr(edit_native, "_entries", tracked)
    operations = [
        {"slide": 1, "name": f"Site {n}", "fill_rgb": "234D69"} for n in range(12)
    ]
    operations += [
        {"slide": 1, "semantic_id": "site-0-3", "style": {"fill_rgb": "AA5555"}},
        {"slide": 1, "metadata": {"id": "site-0-3"}, "text": "Selected"},
        {"slide": 1, "text_equals": "Selected", "rename": "Copper"},
        {"slide": 1, "name": "Copper", "text": "Cu"},
        {"slide": 1, "text_contains": "Cu", "line_pt": 1.5},
    ]
    report = edit_native.patch_pptx(src, dest, operations)
    assert report["changes"][12]["previous"]["fill_rgb"] == ["234D69"]
    assert len(calls) == 2
    rows = edit_native.read_inventory(dest, slide=1)["slides"][0]["shapes"]
    item = next(r for r in rows if r["name"] == "Copper")
    assert item["text"] == "Cu"
    assert item["fill"]["rgb"] == "AA5555"
    with ZipFile(src) as before, ZipFile(dest) as after:
        assert not after.testzip()
        assert member_stream(before, "ppt/media/image1.png") == member_stream(
            after, "ppt/media/image1.png"
        )
        assert after.read("ppt/slides/slide2.xml") == before.read(
            "ppt/slides/slide2.xml"
        )


def test_ambiguous_renamed_target_never_publishes(tmp_path):
    src = sample(tmp_path)
    dest = tmp_path / "revised.pptx"
    with pytest.raises(ValueError):
        edit_native.patch_pptx(
            src,
            dest,
            [
                {"slide": 1, "name": "Site 0", "rename": "Site 1"},
                {"slide": 1, "name": "Site 1", "fill_rgb": "123456"},
            ],
        )
    assert not dest.exists()


def test_race_during_picture_or_text_edit_stops_publication(tmp_path, monkeypatch):
    src = sample(tmp_path)
    dest = tmp_path / "edited.pptx"
    import office_zip

    def raced(*args, **kw):
        rewrite(*args, **kw)
        with src.open("ab") as stream:
            stream.write(b"test concurrent change")

    monkeypatch.setattr(office_zip, "rewrite", raced)
    with pytest.raises(ValueError, match="source changed"):
        edit_text(src, [{"find": "Atom 3", "replace": "Ag"}], dest)
    assert src.read_bytes().endswith(b"test concurrent change") and not dest.exists()


def test_label_filter_skips_other_styles_and_tracks_changed_labels(
    tmp_path, monkeypatch
):
    src = sample(tmp_path)
    output = tmp_path / "relabel.pptx"
    original = edit_native._shape_row
    calls = []

    def record(node, parents):
        calls.append(node)
        return original(node, parents)

    monkeypatch.setattr(edit_native, "_shape_row", record)
    edits = [
        {"slide": 1, "text_equals": f"Atom {i}", "text": f"Cu-{i}"} for i in range(12)
    ]
    edits.append({"slide": 1, "text_contains": "Cu-11", "line_rgb": "1B7481"})
    edit_native.patch_pptx(src, output, edits)
    assert len(calls) == len(edits)
    rows = edit_native.read_inventory(output, slide=1)["slides"][0]["shapes"]
    assert rows[-1]["line"]["rgb"] == "1B7481"
    with pytest.raises(ValueError, match="found 0"):
        edit_native.patch_pptx(src, tmp_path / "stale.pptx", edits + [edits[0]])
