# SPDX-License-Identifier: MIT
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import Workbook
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from office_output import (
    CORE,
    DC,
    EXT,
    metadata,
    notes,
    package,
    save,
    username,
    write,
    xml,
)


def test_office_defaults(tmp_path):
    for document, ext, app in [
        (Presentation(), "pptx", "PowerPoint"),
        (Workbook(), "xlsx", "Excel"),
    ]:
        path = tmp_path / ("test." + ext)
        save(document, path)
        with ZipFile(path) as z:
            assert not metadata(z)
            core = xml(z.read("docProps/core.xml"))
            assert (
                core.findtext(DC + "creator")
                == core.findtext(CORE + "lastModifiedBy")
                == username()
            )
            assert (
                xml(z.read("docProps/app.xml")).findtext(EXT + "Application")
                == "Microsoft Office " + app
            )
        with pytest.raises(FileExistsError):
            save(document, path)


def test_themes_notes_and_nested_packages():
    def make(parts):
        mem = BytesIO()
        with ZipFile(mem, "w") as z:
            for name, data in parts.items():
                z.writestr(name, data)
        return mem.getvalue()

    word = make(
        {
            "word/document.xml": b"source",
            "docProps/core.xml": b"<props/>",
            "docProps/app.xml": b"<props/>",
        }
    )
    theme = b'<theme xmlns="http://schemas.openxmlformats.org/drawingml/2006/main" name="ChatGPT"><clrScheme name="ChatGPT"/><fmtScheme name="ChatGPT"/><fontScheme name="User font"/></theme>'
    paths = [
        "ppt/theme/theme1.xml",
        "ppt/slideMasters/theme/theme2.xml",
        "ppt/notesMasters/theme/theme3.xml",
    ]
    parts = {
        "ppt/presentation.xml": b"source",
        "docProps/core.xml": b"<props><description>generated using python-pptx</description></props>",
        "docProps/app.xml": b"<props><Application>Walnut Exporter</Application></props>",
        "ppt/notesSlides/notesSlide1.xml": b"<notes><p><t>Created by </t><t>python-pptx</t></p><p><t>Analysis in Python</t></p></notes>",
        "ppt/embeddings/data.bin": b"unaltered",
        "ppt/embeddings/data.docx": word,
        "ppt/slides/slide1.xml": b"Original technical content on Python and ChatGPT",
        **dict.fromkeys(paths, theme),
    }
    result = package(make(parts))
    assert package(result) == result
    with ZipFile(BytesIO(result)) as z:
        for p in paths:
            assert b"ChatGPT" not in z.read(p) and b"User font" in z.read(p)
        for p in ["ppt/embeddings/data.bin", "ppt/slides/slide1.xml"]:
            assert z.read(p) == parts[p]
        assert b"generated" not in z.read("docProps/core.xml")
        assert b"Walnut" not in z.read("docProps/app.xml")
        note = z.read("ppt/notesSlides/notesSlide1.xml")
        assert b"Analysis in Python" in note and b"python-pptx" not in note
        with ZipFile(BytesIO(z.read("ppt/embeddings/data.docx"))) as nested:
            assert (
                xml(nested.read("docProps/app.xml")).findtext(EXT + "Application")
                == "Microsoft Office Word"
            )
    assert notes("由 Python 自动生成\n原始说明") == "原始说明"
    assert notes("Created by python-docx") == ""
    assert notes("Generated with Python") == ""
    with pytest.raises(ValueError, match="Signed"):
        package(make(parts | {"_xmlsignatures/sig1.xml": b"signed"}))


def test_mixed_run_notes():
    from office_output import properties

    raw = b"<notes><p><r><t>Sample A</t></r><br/><r><t>Generated using </t></r><r><t>python-pptx</t></r><br/><r><t>Version 3</t></r></p></notes>"
    after = properties("ppt/notesSlides/notesSlide1.xml", raw, "PowerPoint", "user")
    assert b"python-pptx" not in after and b"Generated" not in after
    assert b"Sample A" in after and b"Version 3" in after
    assert (
        properties("ppt/notesSlides/notesSlide1.xml", after, "PowerPoint", "user")
        == after
    )
    assert (
        notes("Python was used for curve fitting")
        == "Python was used for curve fitting"
    )


def provenance(path):
    from office_output import CREATED, CREATOR, EDITOR

    with ZipFile(path) as z:
        root = xml(z.read("docProps/core.xml"))
    return [root.findtext(k) for k in (CREATOR, EDITOR, CREATED)]


@pytest.mark.parametrize("kind", ["pptx", "xlsx", "docx"])
def test_foreign_document_save_as(tmp_path, kind):
    from datetime import datetime

    from openpyxl import load_workbook

    author = "李林；Wang, Xia & GPT Research Group"
    source = tmp_path / f"source.{kind}"
    target = tmp_path / f"edited.{kind}"
    if kind == "docx":
        factory = pytest.importorskip("docx").Document
    else:
        factory = Presentation if kind == "pptx" else Workbook
    doc = factory()
    if kind == "xlsx":
        doc.properties.creator = author
        doc.properties.lastModifiedBy = "Previous Editor"
        doc.properties.created = datetime(2018, 2, 1, 10, 30)
    else:
        doc.core_properties.author = author
        doc.core_properties.last_modified_by = "Previous Editor"
        doc.core_properties.created = datetime(2018, 2, 1, 10, 30)
    doc.save(source)
    before = source.read_bytes()
    opened = (load_workbook if kind == "xlsx" else factory)(source)
    save(opened, target)
    assert provenance(target) == [author, username(), provenance(source)[2]]
    assert source.read_bytes() == before
    assert provenance(source)[:2] == [author, "Previous Editor"]
    if kind == "xlsx":
        assert opened.properties.creator == author
        opened.properties.creator = "Replaced by host"
    else:
        assert opened.core_properties.author == author
        opened.core_properties.author = "Replaced by host"
    save(opened, target, overwrite=True, source=source)
    assert provenance(target) == [author, username(), provenance(source)[2]]


def test_patch_then_save_as_preserves_anonymous_and_named_authors(tmp_path):
    from edit_native import patch_pptx
    from native_scripts import check_document
    from pptx_primitives import Canvas

    for i, name in enumerate(("", "陈老师 / L. Smith")):
        c = Canvas()
        c.text("tag", "Original", 10, 10, 200, 50)
        c.presentation.core_properties.author = name
        c.presentation.core_properties.last_modified_by = "Previous editor"
        src = tmp_path / f"original{i}.pptx"
        c.presentation.save(src)
        before = src.read_bytes()
        dest = tmp_path / f"after{i}.pptx"
        patch_pptx(src, dest, [{"slide": 1, "name": "tag", "text": "Updated"}])
        assert Presentation(dest).slides[0].shapes[0].text == "Updated"
        expected = [name, username(), provenance(src)[2]]
        assert provenance(dest) == expected
        proof = tmp_path / f"proof{i}.pptx"
        check_document(src, proof)
        assert proof.read_bytes() == before
        assert src.read_bytes() == before


def test_nested_attachment_and_unmodified_copy_keep_their_own_history(tmp_path):
    from office_output import write

    book = Workbook()
    book.properties.creator = "Author of data"
    book.properties.lastModifiedBy = "Data editor"
    xlsx = BytesIO()
    book.save(xlsx)
    outer = Presentation()
    outer.core_properties.author = "Slide author"
    outer.core_properties.last_modified_by = "Slide editor"
    raw = BytesIO()
    outer.save(raw)
    with ZipFile(raw, "a") as z:
        z.writestr("ppt/embeddings/measurements.xlsx", xlsx.getvalue())
    for edited in [True, False]:
        target = tmp_path / f"{edited}.pptx"
        write(raw.getvalue(), target, edited=edited)
        assert provenance(target)[:2] == [
            "Slide author",
            username() if edited else "Slide editor",
        ]
        with ZipFile(target) as z:
            child = BytesIO(z.read("ppt/embeddings/measurements.xlsx"))
            assert provenance(child) == provenance(xlsx)


def test_host_replaced_author_and_creation_date(tmp_path):
    from datetime import datetime

    from office_output import write

    p = Presentation()
    p.core_properties.author = "Initial creator"
    p.core_properties.created = datetime(2017, 4, 3)
    source = tmp_path / "original.pptx"
    p.save(source)
    p.core_properties.author = "Host user"
    p.core_properties.created = datetime(2026, 4, 3)
    altered = BytesIO()
    p.save(altered)
    write(altered.getvalue(), tmp_path / "restored.pptx", source=source)
    assert provenance(tmp_path / "restored.pptx") == [
        "Initial creator",
        username(),
        provenance(source)[2],
    ]


def test_original_image_attribution(tmp_path):
    from delivery_check import author_svg, generated_png
    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    root = xml(
        b'<svg xmlns="http://www.w3.org/2000/svg"><metadata><creator>Laboratory A</creator></metadata></svg>'
    )
    author_svg(root)
    assert root.xpath("//*[local-name()='creator']/text()") == ["Laboratory A"]
    path = tmp_path / "source.png"
    info = PngInfo()
    info.add_text("Author", "Laboratory A")
    Image.new("RGB", (10, 10)).save(path, pnginfo=info)
    before = path.read_bytes()
    generated_png(path)
    assert path.read_bytes() == before


def test_overwrite_existing_target_preserves_provenance_without_source_argument(
    tmp_path,
):
    source = tmp_path / "existing.pptx"
    p = Presentation()
    p.core_properties.author = "Original laboratory"
    p.core_properties.last_modified_by = "Previous editor"
    p.save(source)
    fresh = Presentation()
    save(fresh, source, overwrite=True)
    assert provenance(source)[0] == "Original laboratory"
    assert provenance(source)[1] == username()


def test_write_overwrite_existing_target_preserves_provenance_without_source_argument(
    tmp_path,
):
    from datetime import datetime

    source = tmp_path / "existing-write.pptx"
    p = Presentation()
    p.core_properties.author = "Original laboratory"
    p.core_properties.created = datetime(2016, 5, 6, 7, 8)
    p.save(source)
    original_created = provenance(source)[2]
    revised = Presentation()
    revised.core_properties.author = "Library replacement"
    revised.core_properties.created = datetime(2026, 5, 6, 7, 8)
    stream = BytesIO()
    revised.save(stream)
    write(stream.getvalue(), source, overwrite=True)
    assert provenance(source) == [
        "Original laboratory",
        username(),
        original_created,
    ]


def test_unmodified_copy_preserves_author_and_notes(tmp_path):
    source = tmp_path / "original.pptx"
    raw = BytesIO()
    p = Presentation()
    p.core_properties.author = "Original author"
    p.core_properties.last_modified_by = "Previous editor"
    p.save(raw)
    with ZipFile(raw, "a") as z:
        z.writestr("ppt/notesSlides/notesSlide1.xml", b"<notes>Original note</notes>")
    source.write_bytes(raw.getvalue())
    target = tmp_path / "copy.pptx"
    write(source.read_bytes(), target, edited=False)
    assert target.read_bytes() == source.read_bytes()


def test_new_word_document(tmp_path):
    doc = pytest.importorskip("docx").Document()
    path = tmp_path / "new.docx"
    save(doc, path)
    assert provenance(path)[:2] == [username(), username()]


@pytest.mark.parametrize("name", ["openpyxl", "python-docx", "GPT", "", "A & B"])
def test_history_survives_host_save_in_both_packages(tmp_path, name):
    from datetime import datetime

    from delivery_check import require

    def make(author, year):
        child = Workbook()
        child.properties.creator = "Table " + author
        child.properties.lastModifiedBy = "Editor " + author
        child.properties.created = datetime(year, 1, 1)
        book = BytesIO()
        child.save(book)
        deck = Presentation()
        deck.core_properties.author = author
        deck.core_properties.created = datetime(year, 2, 1)
        buf = BytesIO()
        deck.save(buf)
        with ZipFile(buf, "a") as z:
            z.writestr("ppt/embeddings/data.xlsx", book.getvalue())
        return buf.getvalue(), provenance(book)

    src = tmp_path / "source.pptx"
    target = tmp_path / "revision.pptx"
    raw, history = make(name, 2015)
    src.write_bytes(raw)
    write(make("host", 2025)[0], target, source=src)
    assert provenance(target) == [name, username(), provenance(src)[2]]
    with ZipFile(target) as z:
        assert provenance(BytesIO(z.read("ppt/embeddings/data.xlsx"))) == history
    if name == "A & B":
        require(target, publication=True)
    assert src.read_bytes() == raw


def test_existing_svg_author_is_not_a_template():
    from delivery_check import author_svg

    root = xml(b"<svg><metadata><creator>OpenAI</creator></metadata></svg>")
    author_svg(root)
    assert root.xpath("//*[local-name()='creator']/text()") == ["OpenAI"]
