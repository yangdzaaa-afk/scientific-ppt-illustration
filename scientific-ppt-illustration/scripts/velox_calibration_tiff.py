# SPDX-License-Identifier: MIT
"""Corroborate the stored-pixel pitch of one binned camera frame with its FEI TIFF.

The imported image is always from the EMD. TIFF display DPI, names, thumbnails
and contrast-adjusted pictures are never a physical ruler or frame identity.
"""
import configparser
from datetime import datetime, timezone
from decimal import Decimal
import io
import math
from pathlib import Path
import re
from xml.etree import ElementTree as ET

HELP = ("A full-camera ImageSize mismatch needs the same single frame exported as an original "
        "FEI-calibrated TIFF (native 16-bit pixels, both Scan pixel sizes, acquisition time and detector). "
        "Attach the original EMD and that TIFF; no scale is inferred from binning or display DPI.")


def _tag(im,num):
    data=im.tag_v2.get(num)
    if isinstance(data,bytes) and len(data)<=1_048_576:data=data.rstrip(b'\0').decode('utf-8-sig')
    if not isinstance(data,str) or not 0<len(data)<=1_048_576:raise ValueError(HELP)
    return data.rstrip('\0')


def _unique(node,key):
    found=[c for c in node if c.tag.split('}')[-1].casefold()==key.casefold()]
    if len(found)!=1:raise ValueError("Missing or duplicated FEI-TIFF acquisition identity field")
    return found[0]


def _instant(value):
    """Fractional Unix seconds or a timezone-qualified ISO timestamp, never local time."""
    s=str(value).strip()
    if re.fullmatch(r'[0-9]{1,11}(?:\.[0-9]{1,9})?',s):
        return Decimal(s)
    try:t=datetime.fromisoformat(s.replace('Z','+00:00'))
    except ValueError:return None
    if t.tzinfo is None:return None
    delta=t.astimezone(timezone.utc)-datetime(1970,1,1,tzinfo=timezone.utc)
    return Decimal(delta.days*86400+delta.seconds)+Decimal(delta.microseconds)/1000000


def _identity(xml,emd):
    if '<!DOCTYPE' in xml.upper() or '<!ENTITY' in xml.upper():raise ValueError("Unsupported FEI TIFF metadata declaration")
    try:root=ET.fromstring(xml)
    except ET.ParseError as e:raise ValueError("Unreadable FEI TIFF metadata XML") from e
    nodes=[n for n in root.iter() if n.tag.split('}')[-1].casefold()=='metadata']
    if len(nodes)!=1:raise ValueError("FEI TIFF needs one instrument metadata record")
    br=_unique(nodes[0],'BinaryResult');acq=_unique(nodes[0],'Acquisition')
    if (_unique(br,'Detector').text!=emd['BinaryResult']['Detector'] or
        str(_unique(br,'DetectorIndex').text)!=str(emd['BinaryResult']['DetectorIndex'])):
        raise ValueError("FEI TIFF detector differs from the selected EMD frame")
    ed=emd['Acquisition']['AcquisitionStartDatetime']['DateTime']
    ref=_instant(ed)
    for name in ('AcquisitionStartDateTime','AcquisitionDateTime'):
        candidates=[c for c in acq if c.tag.split('}')[-1].casefold()==name.casefold()]
        if len(candidates)>1:raise ValueError("Ambiguous FEI TIFF acquisition time")
        if candidates:
            c=candidates[0]
            t=_instant(_unique(c,'DateTime').text if len(c) else c.text)
            if t is None:continue
            if ref is None or abs(t-ref)>=Decimal('0.001'):break
            return
    raise ValueError("Absolute acquisition time does not bind TIFF to this EMD frame")


def _pitch(ini):
    cfg=configparser.ConfigParser(interpolation=None,strict=True,delimiters=('=',))
    try:cfg.read_file(io.StringIO(ini.lstrip('\ufeff')))
    except configparser.Error as e:raise ValueError("Ambiguous or unreadable FEI TIFF metadata") from e
    if cfg.defaults():raise ValueError("Inherited TIFF pitches are not calibration evidence")
    scan=cfg['Scan']
    pair=[float(scan[k]) for k in ('PixelWidth','PixelHeight')]
    if not all(math.isfinite(v) and v>0 for v in pair):raise ValueError("Invalid FEI TIFF physical pixel size")
    return pair


def verify(path,arr,emd,nominal_nm):
    import numpy as np
    from PIL import Image
    from workflow_engine import _digest
    p=Path(path)
    if p.suffix.lower() not in ('.tif','.tiff') or not 0<p.stat().st_size<=160*1024**2:raise ValueError(HELP)
    before=_digest(p)
    with Image.open(p) as im:
        if (im.format!='TIFF' or im.size!=(arr.shape[1],arr.shape[0]) or im.n_frames!=1 or
            im.tag_v2.get(274,1)!=1 or im.tag_v2.get(277,1)!=1 or im.tag_v2.get(262)!=1 or
            im.tag_v2.get(258)!=(16,)):
            raise ValueError("TIFF must be one unrotated 16-bit monochrome original at the exact stored raster dimensions")
        actual=_pitch(_tag(im,34682))
        _identity(_tag(im,34683),emd)
        if not all(math.isclose(v,w*1e-9,rel_tol=1e-5,abs_tol=0) for v,w in zip(actual,nominal_nm,strict=True)):
            raise ValueError("Independent FEI Scan.PixelWidth/PixelHeight disagree with EMD stored-pixel calibration")
        ti=np.asarray(im);sample=im.tag_v2.get(339,(1,))
        if sample not in ((1,),(2,)) or ti.dtype.kind not in 'ui' or ti.dtype.itemsize>4:raise ValueError(HELP)
        if arr.min()==arr.max():raise ValueError("A constant TIFF frame cannot establish image correspondence")
        if np.array_equal(ti,arr):mapping="identical integer samples"
        elif sample==(1,) and np.array_equal(ti,arr.astype(np.int32)+32768):
            mapping="signed int16 to uint16 (+32768), all samples"
        else:raise ValueError("TIFF pixels do not match this EMD frame; no transpose, contrast fit, crop or registration guessed")
        if arr.shape[0]==arr.shape[1] and not math.isclose(actual[0],actual[1],rel_tol=1e-5):
            if any(np.array_equal(arr,v) for v in (arr.T,arr.T[::-1,::-1],np.rot90(arr),np.rot90(arr,-1))):
                raise ValueError("An anisotropic square field symmetric under axis exchange cannot bind the axis assignment")
    if before!=_digest(p):raise ValueError("Calibration TIFF changed during verification")
    return {"sha256":before,"source_fields":"FEI 34682 Scan.PixelWidth / Scan.PixelHeight (m)",
            "stored_pixel_nm_xy":[v*1e9 for v in actual],"frame_match":mapping,
            "identity":"FEI 34683 detector name/index and absolute acquisition time; exact upright frame pixels",
            "boundary":"independent vendor export consistency, not independent instrument metrology"}
