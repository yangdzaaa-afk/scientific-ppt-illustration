# SPDX-License-Identifier: MIT
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import Workbook
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from office_output import CORE, DC, EXT, metadata, notes, package, save, username, xml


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
