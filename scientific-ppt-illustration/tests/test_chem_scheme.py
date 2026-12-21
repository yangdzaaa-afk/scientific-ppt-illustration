# SPDX-License-Identifier: MIT
import sys
from io import BytesIO
from pathlib import Path
from struct import pack

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_chemdraw import NATIVE, inspect_presentation, verify_expected
from chemdraw_measure import compare_scales, describe
from chemdraw_ole import SchemeScale, add_chemdraw
from chemdraw_storage import CDX_HEADER, drawing_storage

SCALE = SchemeScale(20, 9.3, 0.9)


def sample():
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for i, smiles in enumerate(["CCO", "C[C@H](O)C(=O)O", "OCC"]):
        add_chemdraw(slide, str(i), smiles, (160 * i, 30, 135, 110), scheme=SCALE)
    return prs, slide


def report(prs):
    out = BytesIO()
    prs.save(out)
    return inspect_presentation(out, metrics=True)


def test_repeated_structure_and_independent_verification():
    prs, slide = sample()
    before = report(prs)
    assert before["1/0"] == before["1/2"]
    for row in before.values():
        d = row["display"]
        assert [d["bond_pt"], d["label_pt"], d["line_pt"]] == pytest.approx(
            [20, 9.3, 0.9], abs=0.001
        )
    assert verify_expected(before, {"1/1": {"smiles": "C[C@H](O)C(=O)O"}}) == [
        "1/0",
        "1/2",
    ]
    with pytest.raises(ValueError, match="structure mismatch"):
        verify_expected(before, {"1/1": {"smiles": "C[C@@H](O)C(=O)O"}})
    assert not compare_scales({"main": before})["review"]
    slide.shapes[2].width *= 2
    after = report(prs)
    issues = compare_scales({"main": before, "si": after})["review"]
    assert "distortion" in issues["si/1/2"]
    assert "repeated structure" in issues["si/1/2"]


def test_reject_small_frame_without_mutation():
    _prs, slide = sample()
    before = slide._element.xml
    with pytest.raises(ValueError, match="needs at least"):
        add_chemdraw(slide, "tiny", "CCC", (0, 0, 8, 8), scheme=SCALE)
    assert before == slide._element.xml


def test_x64_label_and_other_ole():
    prs, slide = sample()
    slide.shapes[0]._element.xpath(".//p:oleObj")[0].set("progId", "Origin.Graph")
    ole = slide.shapes[1]._element.xpath(".//p:oleObj")[0]
    ole.set("progId", NATIVE)
    part = slide.part.rels[ole.get(qn("r:id"))].target_part
    text = b"\0\0NH4Cl"
    data = (
        CDX_HEADER
        + bytes(10)
        + b"".join(pack("<HI", k, i) for i, k in enumerate((0x8000, 0x8001, 0x8006)))
    )
    data += pack("<HH", 0x700, len(text)) + text + bytes(6)
    part.blob = drawing_storage(data)
    rows = report(prs)
    assert list(rows) == ["1/1", "1/2"]
    assert rows["1/1"]["kind"] == "label"
    assert rows["1/1"]["smiles"] is None
    assert verify_expected(rows, {"1/1": {"text": "NH4Cl"}}) == ["1/2"]
    assert "stale" in rows["1/1"]["display"]["source"]
    with pytest.raises(ValueError):
        describe(data[:-5])


def test_single_cdx_replacement(tmp_path):
    from chemdraw_update import transplant

    prs, _ = sample()
    source = tmp_path / "original.pptx"
    prs.save(source)
    donor = Presentation()
    slide = donor.slides.add_slide(donor.slide_layouts[6])
    add_chemdraw(slide, "Revised", "[13CH3]CO", (0, 0, 120, 100))
    add_chemdraw(slide, "Alternative", "CCO", (150, 0, 120, 100))
    target = tmp_path / "new.pptx"
    donor.save(target)
    buf = transplant(source, "1/1", target, {"smiles": "[13CH3]CO"})
    after = inspect_presentation(BytesIO(buf), edited=True)
    assert after["1/1"]["smiles"] == "[13CH3]CO"
    assert after["1/0"] == after["1/2"]
    with pytest.raises(ValueError, match="structure mismatch"):
        transplant(source, "1/1", target, {"smiles": "CCO"})

    import json
    from figure_revision import revise

    config = tmp_path / "revision.json"
    config.write_text(json.dumps({
        "base": source.name,
        "chemdraw": {"1/1": {"donor": target.name, "drawing": "1/Alternative",
                             "expected": {"smiles": "CCO"}}},
    }), encoding="utf-8")
    output = tmp_path / "revision"
    delivery = revise(config, output)
    assert delivery["chemdraw"]["1/1"]["after"] != delivery["chemdraw"]["1/1"]["before"]
    result = inspect_presentation(output / "figure.pptx", edited=True)
    assert result["1/1"]["smiles"] == "CCO"
    assert result["1/0"] == after["1/0"] and result["1/2"] == after["1/2"]
