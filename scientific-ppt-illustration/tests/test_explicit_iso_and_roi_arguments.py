# SPDX-License-Identifier: MIT
"""Existing geometry contracts can consume equivalent author-supplied numeric representations."""
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from native_cube_surface import request_options
from raw_micrograph import _source_roi

@pytest.mark.parametrize("q",["阈值 +.263 和 −0.263","等值面分别为 -2.63e-1、+0.2630","threshold -0.263 AND +.263", "等值面 +0.263 a.u. 与 -0.263 a.u."])
def test_equal_two_explicit_signs_are_one_magnitude(q):
 opts=request_options(q)
 assert opts.pop("magnitude")==.263
 assert opts==({"scalar_unit":"a.u."} if 'a.u.' in q else {})
@pytest.mark.parametrize("q",["阈值 +.263 到 -.263", "阈值 ±0.2 和 -0.2","等值面分别为 0.2",
    "threshold +0.20 and +0.20", "阈值 +0 和 −0", "阈值 -0.2 和 0.2","阈值 +0.263 和 -0.264",
    "threshold +0.1 and -0.1 and +0.2","threshold +0.1 and -0.1 and 0.2foo","阈值 +0.2 和 −0.3foo",
    "阈值 +0.26300000000000001 和 −0.26300000000000002",
    "阈值 +0.2 e/Å³ 和 -0.2 e/bohr³","阈值 +0.2 及 -0.19","阈值 +0.2/-0.2","阈值 +0.2 和 -0.2，只画正面"])
def test_no_symmetric_guess_or_unannounced_conversion(q):
 with pytest.raises(ValueError):request_options(q)

@pytest.mark.parametrize("q",["ROI 左上角 (48,32) px，宽 90 px、高 60 px",
    "区域框：左上角（48，32）像素，高度：60像素、宽度：90像素",
    "ROI 原图像素 左上角 (48,32)，宽 90、高 60"])
def test_named_roi_matches_same_existing_source_rectangle(q):
 assert _source_roi(q,(240,168))==_source_roi("ROI [48,32,90,60]",(240,168))==[48,32,90,60]
@pytest.mark.parametrize("q",["ROI 左上角 (48,32) px，宽90 px、高60 nm","ROI 左上角 (48,32)，宽90 px、高60 px",
    "ROI 左上角 (48,32) px，宽90 px、宽60 px", "ROI 右下角 (48,32) px，宽90 px、高60 px",
    "ROI 左上角 (-1,32) px，宽90 px、高60 px","ROI 左上角 (239,32) px，宽90 px、高60 px",
    "ROI 左上角 (48,32) px，宽90 px、高60 px，宽100 px","ROI [1,1,4,4] 和 ROI 左上角 (48,32) px，宽90 px、高60 px",
    "ROI 左上角 (48,32) px，宽90 px、高60 px；1-based","ROI 原图像素 左上角 (48,32)，宽90、高60.5"])
def test_invalid_or_unbound_named_roi_never_chooses_partial_geometry(q):
 with pytest.raises(ValueError):_source_roi(q,(240,168))
