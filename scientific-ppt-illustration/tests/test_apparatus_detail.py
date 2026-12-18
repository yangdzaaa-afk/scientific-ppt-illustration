# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from pptx import Presentation

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "scripts"), str(root / "examples")]
from apparatus_detail import evidence_arrow, liquid_glass, quartz_furnace, titanium_mesh
from apparatus_detail_demo import example
from pptx_primitives import Canvas


def test_structure(tmp_path):
    out = tmp_path / "parts.pptx"
    example().save(out)
    with ZipFile(out) as z:
        assert not any(n.startswith("ppt/media/") for n in z.namelist())
    slide = Presentation(out).slides[0]
    assert len(slide._element.xpath(".//p:grpSp")) == 3
    assert len(slide._element.xpath(".//a:tailEnd")) == 3
    assert len(slide._element.xpath(".//a:prstDash")) == 2
    assert "experiment · E1" in slide._element.xml
    assert len(slide.shapes[2].shapes) == 9
    assert len(slide.shapes[2].shapes[6]._element.xpath(".//a:moveTo")) == 96


def test_inputs():
    c = Canvas()
    with pytest.raises(ValueError):
        titanium_mesh(c, "net", 1, 1, rows=45, columns=45)
    with pytest.raises(ValueError):
        quartz_furnace(c, "tube", 0, 0, 10, 100)
    with pytest.raises(ValueError):
        liquid_glass(c, "cup", 0, 0, 100, 110, level=1.1)
    with pytest.raises(ValueError):
        evidence_arrow(c, "a", [(1, 2), (4, 5)], kind="experiment")
    assert len(c.slide.shapes) == 0
    v = liquid_glass(c, "cup", 10, 20, 100, 200, level=0.6)
    assert v.point("surface") == pytest.approx((60, 100))
