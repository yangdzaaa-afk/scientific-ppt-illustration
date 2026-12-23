# SPDX-License-Identifier: MIT

import csv
import json
import sys
from pathlib import Path
from struct import unpack_from
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from semantic_palette import export_palette, main, plan_semantic_palette, simulate_color


def palette(n=4):
    names = ["Ag", "Cu", "Cu&Ag", "TiO₂/Ti", "对照", "样品", "Cu-Ag"]
    names.extend(f"Zn-{i}" for i in range(len(names), n))
    colors = dict(zip(names[:n], ["#607A9C", "#C77E29", "#00585B", "#BFC6CF"]))
    return plan_semantic_palette(
        {"entities": [{"id": name} for name in names[:n]], "existing": colors}
    )


def test_interchange_formats_round_trip_and_share_one_order(tmp_path):
    result = palette(7)
    export_palette(
        result,
        tmp_path,
        formats=["csv", "ase", "pal", "style", "css"],
        publication_style="nature",
        publication_column="single",
    )
    style = json.loads((tmp_path / "figure-style.json").read_bytes())
    assert style["origin_request"]["series_colors"] == result["colors"]
    assert style["defaults"]["request"]["width"] == 89
    names = style["legend_order"]
    assert len(set(style["css_variables"].values())) == len(names)
    css = (tmp_path / "palette.css").read_text()
    with (tmp_path / "palette.csv").open(encoding="utf-8") as f:
        assert [row["entity_id"] for row in csv.DictReader(f)] == names
    pal = (tmp_path / "palette.pal").read_bytes()
    assert unpack_from("<4sI8sIHH", pal) == (
        b"RIFF",
        len(pal) - 8,
        b"PAL data",
        len(pal) - 20,
        0x300,
        len(names),
    )
    ase = (tmp_path / "palette.ase").read_bytes()
    assert unpack_from(">4sHHI", ase) == (b"ASEF", 1, 0, len(names))
    cursor = 12
    for i, name in enumerate(names):
        color = result["colors"][name]
        assert f"{style['css_variables'][name]}: {color};" in css
        assert pal[24 + 4 * i : 28 + 4 * i] == bytes.fromhex(color[1:] + "00")
        kind, length, units = unpack_from(">HIH", ase, cursor)
        assert kind == 1
        tail = cursor + 8 + units * 2
        assert ase[cursor + 8 : tail].decode("utf-16-be") == name + "\0"
        mode, r, g, b, spot = unpack_from(">4sfffH", ase, tail)
        assert (mode, spot) == (b"RGB ", 2)
        assert bytes(round(c * 255) for c in (r, g, b)) == bytes.fromhex(color[1:])
        cursor += length + 6
    assert cursor == len(ase)


def test_pptx_six_theme_slots_overflow_and_native_scripts(tmp_path):
    from lxml import etree
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR

    result = palette(10)
    (path,) = export_palette(result, tmp_path, formats="pptx")
    doc = Presentation(path)
    assert len(doc.slides) == 2
    shapes = {s.name: s for page in doc.slides for s in page.shapes}
    with ZipFile(path) as z:
        assert z.testzip() is None
        scheme = etree.fromstring(z.read("ppt/theme/theme1.xml")).find(
            ".//{*}clrScheme"
        )
        assert not any(key.startswith("ppt/media/") for key in z.namelist())
    for i, row in enumerate(result["entities"], 1):
        key = row["id"]
        color = result["colors"][key][1:]
        swatch = shapes["swatch-" + key].fill.fore_color
        if i <= 6:
            assert swatch.theme_color == MSO_THEME_COLOR[f"ACCENT_{i}"]
            assert scheme.find(f"{{*}}accent{i}/{{*}}srgbClr").get("val") == color
        else:
            assert str(swatch.rgb) == color
    label = shapes["entity-TiO₂/Ti"]
    assert label.text == "TiO2/Ti"
    assert label._element.xpath('.//a:rPr[@baseline="-25000"]')
    assert all(
        0 <= s.left
        and s.left + s.width <= doc.slide_width
        and 0 <= s.top
        and s.top + s.height <= doc.slide_height
        for s in shapes.values()
    )


def test_complete_cli_export_color_screens_and_pagination(tmp_path):
    pdf = pytest.importorskip("pymupdf")
    from PIL import Image

    result = palette(13)
    source = tmp_path / "reviewed.json"
    source.write_text(json.dumps(result), encoding="utf-8")
    folder = tmp_path / "proof"
    main(
        [
            str(source),
            str(folder / "palette.json"),
            "--export-dir",
            str(folder),
            "--formats",
            "all",
        ]
    )
    assert len(list(folder.iterdir())) == 9
    assert json.loads((folder / "palette.json").read_bytes()) == result
    with pdf.open(folder / "palette-preview.pdf") as doc:
        assert len(doc) == 2
        text = "".join(page.get_text() for page in doc)
        assert "TiO₂/Ti" in text and "样品" in text and "1.72 : 1" in text
        assert all(not page.get_images() for page in doc)
        with Image.open(folder / "palette.png") as img:
            assert img.height == sum(page.rect.height for page in doc) * 2
            color = result["colors"][result["entities"][0]["id"]]
            for j, mode in enumerate(["normal", "gray", "protan", "deutan", "tritan"]):
                target = bytes.fromhex(simulate_color(color, mode)[1:])
                assert img.getpixel((460 + 188 * j, 245)) == pytest.approx(
                    tuple(target), abs=1
                )


def test_no_overwrites_or_partial_bundles(tmp_path, monkeypatch):
    result = palette()
    original = tmp_path / "palette.css"
    original.write_bytes(b"manual")
    with pytest.raises(FileExistsError):
        export_palette(result, tmp_path, formats="all")
    assert original.read_bytes() == b"manual"
    with pytest.raises(ValueError, match="conflicts"):
        export_palette(
            result, tmp_path, formats=["csv"], output=tmp_path / "palette.csv"
        )
    old_open = Path.open

    def fail_csv(path, *args, **kwargs):
        if path.name == "palette.csv":
            raise OSError("storage full")
        return old_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_csv)
    with pytest.raises(OSError, match="storage full"):
        export_palette(result, tmp_path, formats=["json", "csv"])
    assert list(tmp_path.iterdir()) == [original]
