# SPDX-License-Identifier: MIT
"""Open the generated vector, CDXML, native PPTX, CDX storage and EMF preview."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import pack
import sys
from zipfile import ZipFile

from lxml import etree as ET
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compile_svg import main as compile_svg
from vector_palette import apply, recolor

PALETTE = {
    "schema": "scientific-ppt-semantic-palette-v1",
    "colors": {"Cu": "#C77E29", "Ag": "#607A9C"},
}
SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="300" height="160">
<!--manual layout--><g fill="#123456" stroke="rgba(0,0,0,.4)">
<rect id="site" x="30" y="30" width="60" height="24" style="fill:black;stroke-width:2;fill:blue"/>
<rect id="other" x="110" y="30" width="60" height="24"/>
</g><text x="40" y="95">Ag<tspan id="label" font-weight="bold">Cu</tspan></text>
</svg>"""
CDXML = b"""<?xml version="1.0"?>
<!DOCTYPE CDXML SYSTEM "https://static.chemistry.revvitycloud.com/cdxml/CDXML.dtd">
<CDXML><colortable><color r="1" g="1" b="1"/><color r="0" g="0" b="0"/>
<color r="0.5" g="0.25" b="0.125"/></colortable>
<page><fragment id="1">
<n id="2" p="30 50" Element="8" Charge="-1" color="4"><t id="8"><s font="3" color="4">O</s></t></n>
<n id="3" p="45 50" color="4"/>
<b id="4" B="2" E="3" Order="1" Display="WedgeBegin" color="4"/>
</fragment></page></CDXML>"""


def config(*bindings):
    return {"semantic_palette": PALETTE, "palette_bindings": list(bindings)}


def test_svg_paint_cascade_and_native_compilation(tmp_path):
    source = tmp_path / "figure.svg"
    source.write_bytes(SVG)
    bindings = config(
        dict(id="site", entity="Cu"),
        dict(id="site", entity="Ag", field="stroke"),
        dict(id="label", entity="Cu"),
    )
    bindings["semantic_palette"] = "palette.json"
    (tmp_path / "palette.json").write_text(json.dumps(PALETTE))
    request = tmp_path / "bind.json"
    request.write_text(json.dumps(bindings))
    out = tmp_path / "revised.svg"
    report = apply(source, request, out)
    assert source.read_bytes() == SVG
    tree = ET.parse(out)
    assert tree.xpath('//*[@id="site"]/@style') == [
        "fill:black;stroke-width:2;fill:#C77E29"
    ]
    assert tree.xpath('//*[@id="site"]/@stroke') == ["rgba(96,122,156,0.4)"]
    assert tree.xpath('//*[@id="label"]/@fill') == ["#C77E29"]
    assert ET.tostring(tree.xpath('//*[@id="other"]')[0]) == ET.tostring(
        ET.fromstring(SVG).xpath('//*[@id="other"]')[0]
    )
    assert tree.xpath("//comment()")[0].text == "manual layout"
    target = tmp_path / "result.pptx"
    compile_svg(
        [
            "--svg",
            str(source),
            "--output",
            str(target),
            "--palette-bindings",
            str(request),
        ]
    )
    info = json.loads(target.with_suffix(".scene.json").read_text(encoding="utf-8"))
    metadata = info["source_scene"]["metadata"]
    assert metadata["source_sha256"] == sha256(SVG).hexdigest()
    assert metadata["palette_revision"] == report
    with ZipFile(target) as package:
        page = ET.fromstring(package.read("ppt/slides/slide1.xml"))
        assert not any(n.startswith("ppt/media/") for n in package.namelist())
    assert page.xpath(
        '//*[local-name()="srgbClr" and @val="607A9C"]/*[local-name()="alpha"]/@val'
    ) == ["40000"]
    assert page.xpath('//*[local-name()="srgbClr" and @val="C77E29"]')
    assert page.xpath('//*[local-name()="srgbClr" and @val="123456"]')
    assert page.xpath('//*[local-name()="t" and text()="Cu"]')


@pytest.mark.parametrize(
    "binding,match",
    [
        (dict(id="missing", entity="Cu"), "Unknown object"),
        (dict(id="site", entity="unknown"), "Unknown palette"),
        (dict(id="label", entity="Cu", field="stroke"), "text fill"),
        (dict(id="site", entity="Ag", field="opacity"), "field"),
    ],
)
def test_failure_never_changes_user_files(tmp_path, binding, match):
    source, output = tmp_path / "orig.svg", tmp_path / "new.svg"
    source.write_bytes(SVG)
    with pytest.raises(ValueError, match=match):
        apply(source, config(binding), output)
    assert not output.exists()
    output.write_bytes(b"manual")
    with pytest.raises(FileExistsError):
        apply(source, config(binding), output)
    assert source.read_bytes() == SVG and output.read_bytes() == b"manual"


def test_reject_ambiguous_or_invisible_edits():
    site = dict(id="site", entity="Cu")
    with pytest.raises(ValueError, match="Repeated"):
        recolor(SVG, config(site, site), "svg")
    with pytest.raises(ValueError, match="shared"):
        recolor(
            SVG.replace(b"</svg>", b'<use href="#site"/></svg>'), config(site), "svg"
        )
    with pytest.raises(ValueError, match="absent"):
        recolor(SVG.replace(b"fill:blue", b"fill:none"), config(site), "svg")
    with pytest.raises(ValueError, match="Duplicate"):
        recolor(SVG.replace(b"other", b"site"), config(site), "svg")
    with pytest.raises(ValueError, match="Overlapping"):
        recolor(
            CDXML, config(dict(id="2", entity="Cu"), dict(id="8", entity="Ag")), "cdxml"
        )


def test_cdxml_adds_colors_preserving_indices_stereo_and_label_runs():
    bindings = config(dict(id="2", entity="Cu"), dict(id="4", entity="Ag"))
    result, report = recolor(CDXML, bindings, "cdxml")
    tree = ET.fromstring(result)
    assert tree.getroottree().docinfo.doctype.startswith("<!DOCTYPE CDXML SYSTEM")
    assert report["output_sha256"] == sha256(result).hexdigest()
    assert tree.xpath('//*[@id="2"]/descendant-or-self::*/@color') == ["5"] * 3
    assert tree.xpath('//*[@id="2"]/@Charge') == ["-1"]
    assert tree.find(".//s").attrib["font"] == "3"
    assert tree.find(".//b").attrib == dict(
        id="4", B="2", E="3", Order="1", Display="WedgeBegin", color="6"
    )
    assert tree.xpath('//*[@id="3"]/@color') == ["4"]
    assert tree.xpath("colortable/color/@r")[:3] == ["1", "0", "0.5"]
    assert len(tree.xpath("colortable/color")) == 5
    assert recolor(result, bindings, "cdxml")[0] == result


def test_rdkit_stereochemical_roundtrip_without_color_table():
    chem = pytest.importorskip("rdkit.Chem")
    if not getattr(chem, "HasChemDrawCDXSupport", lambda: False)():
        pytest.skip("needs CDXML writer")
    mol = chem.MolFromSmiles("F[C@H](Cl)O")
    raw = chem.MolToCDXMLBlock(mol).encode()
    node = ET.fromstring(raw).find(".//n")
    result, _ = recolor(raw, config(dict(id=node.get("id"), entity="Cu")), "cdxml")
    (edited,) = chem.MolsFromCDXML(result)
    assert chem.MolToSmiles(edited) == chem.MolToSmiles(mol)


def test_organic_palette_matches_native_cdx_and_emf(tmp_path, monkeypatch):
    chem = pytest.importorskip("rdkit.Chem")
    if not getattr(chem, "HasChemDrawCDXSupport", lambda: False)():
        pytest.skip("needs CDX writer")
    olefile = pytest.importorskip("olefile")
    from chemdraw_measure import records
    from origin_figures import main

    (tmp_path / "palette.json").write_text(json.dumps(PALETTE))
    request, output = tmp_path / "organic.json", tmp_path / "scope.pptx"
    entries = [
        dict(id=e, smiles="CCO", highlight=[1, 2], highlight_entity=e)
        for e in PALETTE["colors"]
    ]
    request.write_text(
        json.dumps(
            dict(
                semantic_palette="palette.json",
                pages=[
                    dict(kind="scope", title="Alcohol", entries=entries),
                ],
            )
        )
    )
    monkeypatch.setattr(
        sys, "argv", ["origin_figures.py", "organic", str(request), str(output)]
    )
    main()
    with ZipFile(output) as package:
        storage = [
            package.read(k)
            for k in package.namelist()
            if k.startswith("ppt/embeddings/")
        ]
        previews = [package.read(k) for k in package.namelist() if k.endswith(".emf")]
    assert len(storage) == len(previews) == 2
    table_colors = set()
    for data in storage:
        with olefile.OleFileIO(BytesIO(data)) as ole:
            cdx = ole.openstream("CONTENTS").read()
        (molecule,) = chem.MolsFromCDXML(cdx)
        assert chem.MolToSmiles(molecule) == "CCO"
        rec = [(tag, value) for _, tag, value in records(cdx)]
        assert rec.count((0x301, b"\x04\x00")) == 3
        table_colors.add(next(v[-6:] for tag, v in rec if tag == 0x300))
    for color in PALETTE["colors"].values():
        rgb = bytes.fromhex(color[1:])
        assert pack("<3H", *(v * 257 for v in rgb)) in table_colors
        assert (
            sum(pack("<4I", 39, 24, 1, 0) + rgb in preview for preview in previews) == 1
        )
