# SPDX-License-Identifier: MIT
"""Bounded reader for calibrated real-space /Data/Image planes in Velox EMD.

A picture remains a picture. Only an explicitly selected frame and its own
metadata column are read; every overlay is separate from the embedded pixels.
"""
from __future__ import annotations

import io
import json
import math
import re
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

HELP = ("One original Velox .emd; select dataset /Data/Image/<id>/Data and frame N "
        "(one-based) when ambiguous; original same-frame calibrated FEI TIFF only for a binned ImageSize conflict. New output directory.")
BOUNDARY = ("Real-space image, not an elemental map or spectrum. Independent XY pitches from the selected frame. "
            "Embedded raster with editable horizontal bar and label; no intensity adjustment unless requested. No host.")
UNITS = {"m": 1e9, "mm": 1e6, "µm": 1e3, "μm": 1e3, "um": 1e3, "nm": 1., "pm": .001, "Å": .1}
PATH = r"/Data/Image/([\w.:-]+)/Data(?![\w/])"
BAR = r"(?:比例尺|标尺|scale\s*bar)"
NUM = r"(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
UNIT = r"(?:mm|[µμu]m|nm|pm|Å|m)(?![a-zA-Z])"


def request(text, *, attached=False):
    """Claim a microscopy scale-bar creation, never incidental EMD in a title."""
    if not (attached or re.search(r"(?<![a-zA-Z])(?:EMD|Velox)(?![a-zA-Z])", text, re.I)):
        return None
    if not re.search(BAR,text,re.I) or not re.search(r"制作|生成|绘制|添加|加上|加|放[进入]|做成|做一|导出|出图|\b(?:make|embed|add|create|place|insert|export|put|build)\b",text,re.I):
        return None
    if re.search(r"题注|图注|标题|图例|配色|\b(?:title|legend|caption|word|docx)\b|正文|手稿",text,re.I):
        return None
    witness=r"(?:使用|用|以)?(?:同一?帧|同次采集)的?(?:原厂|FEI)?\s*标定?\s*TIFF?\s*(?:核对|校验|验证|校准)(?:像距|标定)?|(?:verify|check)\s+(?:calibration\s+)?(?:with|against)\s+(?:the\s+)?(?:same[- ]frame|matching)\s+(?:calibrated\s+)?(?:FEI\s+)?TIFF?\b"
    requires_tiff=bool(re.search(witness,text,re.I))
    base = re.sub(PATH, " ", re.sub(witness," ",text,flags=re.I))
    paths = re.findall(PATH,text)
    # Bind only named full dataset paths, never an informal group number silently.
    frames = re.findall(r"(?:\bframe\s*[:=#]?\s*(-?\d+)\b|第\s*(-?\d+)\s*帧)",base,re.I)
    window = re.findall(r"(?:显示窗(?:口)?|display\s+window)\s*[:=：]?\s*\[\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*\]",base,re.I)
    patterns = [r"(?<![0-9A-Za-z.+-])("+NUM+r")\s*("+UNIT+r")\s*(?:(?:可编辑的?|原生的?|水平的?|的|editable|horizontal|native)\s*){0,4}"+BAR,
                BAR+r"\s*(?:长度|length)?\s*(?:为|设为|取|of|=|:|：)?\s*("+NUM+r")\s*("+UNIT+r")"]
    found=[]; rest=base
    for pat in patterns:
        found.extend((m[1],m[2]) for m in re.finditer(pat,rest,re.I));rest=re.sub(pat,' ',rest,flags=re.I)
    for regex in [r"\bframe\s*[:=#]?\s*-?\d+\b|第\s*-?\d+\s*帧",
                  r"(?:显示窗(?:口)?|display\s+window)\s*[:=：]?\s*\[\s*-?\d+\s*[,，]\s*-?\d+\s*\]"]:
        rest=re.sub(regex,' ',rest,flags=re.I)
    # Consume only the modifiers this one operation can actually honor. An
    # unrelated operation, a negation, a second input, or an unbound number
    # remains visible instead of being silently dropped during export.
    if ('数据集' in base or re.search(r"\bdataset\b",base,re.I)) and not paths:
        return {"issue":HELP}
    rest=re.sub(BAR,' ',rest,flags=re.I)
    english=(r"\b(?:please|a|an|the|this|that|one|my|original|source|calibrated|physical|"
             r"native|editable|horizontal|bar|length|embed|add|create|place|insert|export|put|make|build|preserve|"
             r"keep|use|with|as|in|to|into|from|of|on|for|and|file|attached|image|picture|micrograph|"
             r"microscopy|dataset|raster|plane|pptx?|powerpoint|slide|emd|velox|sem|tem|stem|hrtem)\b")
    han=(r"原始显微图像|原始显微图|可编辑的?|原生的?|水平的?|比例尺|标尺|显微照片|显微图像?|"
         r"显微镜|显微|原图|原始|原件|保留|图片|图像|位图|图中|图|文件|数据集|附件|按标定|校准|真实|"
         r"请|帮助|帮我|帮忙|把|将|这[份张个]|这个|此|本|在|其中|里|中|上|给|从|作为|为|的|"
         r"放进|放入|导入|添加|加上|加|绘制|制作|做成|生成|导出|输出|另存|到|和|并|再|用|保持")
    rest=re.sub(english,' ',rest,flags=re.I)
    # Chinese and English tokens often touch (e.g. “加入PPT中”); ASCII-only
    # boundaries suffice for these unambiguous domain words.
    rest=re.sub(r"(?i)(?<![a-z])(?:EMD|Velox|PPTX?|PowerPoint|STEM|HRTEM|TEM|SEM)(?![a-z])",' ',rest)
    rest=re.sub(han,' ',rest)
    if (len(paths)>1 or len(frames)>1 or len(found)>1 or len(window)>1 or
        not re.fullmatch(r"[\s,.!?:;，。：；、！()（）“”]*",rest)):
        return {"issue": "Only one selected raster frame and a horizontal bar are supported. "+HELP}
    unit = found[0][1] if found else None
    if unit not in UNITS and found: return {"issue":"Use a supported explicit length unit"}
    return {**({"requires_tiff":True} if requires_tiff else {}),"group":paths[0] if paths else None,"frame":int(next(filter(None,frames[0]))) if frames else None,
            "bar":float(found[0][0]) if found else None,"unit":unit,"window":list(map(int,window[0])) if window else None}


def _reader():
    try:
        import h5py
    except (ImportError,OSError) as e:
        raise ValueError("Optional h5py is required for Velox EMD. Install h5py in this Python and retry; no conversion was run.") from e
    return h5py


def _local(parent,name,kind,h):
    if not isinstance(parent.get(name,getlink=True),h.HardLink):
        raise ValueError("Missing local HDF5 object; external and symbolic links are not image sources")
    obj=parent[name]
    if not isinstance(obj,kind): raise ValueError("Unexpected Velox HDF5 layout")
    if isinstance(obj,h.Dataset):
        if obj.is_virtual or obj.external: raise ValueError("Virtual or external-storage image data are unsupported")
        pl=obj.id.get_create_plist()
        if any(pl.get_filter(i)[0] not in (1,2,3,32000) for i in range(pl.get_nfilters())):
            raise ValueError("Unsupported HDF5 data filter; use an explicitly reviewed source")
        if obj.chunks and math.prod(obj.chunks)*obj.dtype.itemsize>128*1024**2:
            raise ValueError("Encoded HDF5 chunk exceeds bounded reader size")
    return obj


def _json(raw):
    def unique(pairs):
        obj={}
        for k,v in pairs:
            if k in obj:raise ValueError("Duplicate frame metadata field")
            obj[k]=v
        return obj
    if not isinstance(raw,bytes) or len(raw)>1024**2:raise ValueError("Unrecognized Velox JSON metadata storage")
    value=json.loads(raw.rstrip(b'\0').decode("utf-8"),object_pairs_hook=unique)
    if not isinstance(value,dict):raise ValueError("Expected a JSON object")
    return value


def _measure(value,unit):
    if isinstance(value,bool) or not isinstance(value,(int,float,str)) or unit not in UNITS:
        raise ValueError("PixelSize requires positive values with explicit physical PixelUnitX and PixelUnitY")
    v=float(value);nm=v*UNITS[unit]
    if not math.isfinite(nm) or not 1e-8<=nm<=1e10:raise ValueError("Nonpositive or unsupported calibrated pixel size")
    return nm


def _raw_image_origin(f, g, b, h, mixed):
    """Bind the selected group to an actual acquisition, not a derived map."""
    unit=b.get("AcquisitionUnit","")
    if unit not in ("", "Image", "CameraImage", "StemImage", "STEMImage") or b.get("CompositionType","") not in ("",None):
        raise ValueError("Derived or non-image acquisition; refusing original-image export")
    if "Operations" not in f:
        if mixed or unit not in ("Image","CameraImage","StemImage","STEMImage"):
            raise ValueError("No unambiguous real-space raw acquisition identity for this image")
        return "BinaryResult.AcquisitionUnit: "+unit
    ops=_local(f,"Operations",h.Group,h)
    hits=[]
    for typ in ("CameraInputOperation","StemInputOperation"):
        if typ not in ops:continue
        entries=_local(ops,typ,h.Group,h)
        if len(entries)>128:raise ValueError("Too many operation entries for bounded acquisition lookup")
        for key in entries:
            record=_local(entries,key,h.Dataset,h)
            if record.shape!=(1,) or record.dtype.kind not in "SO":raise ValueError("Unrecognized acquisition operation storage")
            if _json(record[0]).get("dataPath")==g.name:hits.append(record.name)
    if len(hits)!=1:raise ValueError("Selected dataset is not uniquely bound to a camera/STEM input operation")
    return hits[0]


def _integer(value, *, zero=False):
    if type(value) not in (int,str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,8})",str(value)):
        raise ValueError("Invalid integer in camera ImageSize/readout")
    n=int(value)
    if not zero and n==0:raise ValueError("Invalid zero camera ImageSize/binning")
    return n


def _extent(data, metadata, origin):
    """Never infer pitch from ImageSize; corroborate a full binned camera frame."""
    b=metadata["BinaryResult"]
    if "ImageSize" not in b:return {}
    size=b["ImageSize"]
    if not isinstance(size,dict):raise ValueError("Invalid declared ImageSize")
    full=tuple(_integer(size.get(k)) for k in ("width","height"))
    stored=(data.shape[1],data.shape[0])  # Velox HDF5: y, x, frame; never transpose.
    if full==stored:return {}
    issue=("Declared ImageSize differs from the stored raster, without complete full-camera readout evidence. "
           "Verify the same frame in a calibrated native export; do not infer a binning multiplier.")
    if (not origin.startswith("/Operations/CameraInputOperation/") and origin!="BinaryResult.AcquisitionUnit: CameraImage") or (
        b.get("AcquisitionUnit") not in ("Image","CameraImage") or data.dtype.kind!="i" or data.dtype.itemsize!=2
        or not re.fullmatch(r"(?:BM[-_ ])?Ceta(?:[-_ ]?\d+[A-Za-z]?)?",b["Detector"],re.I)
        or b.get("PixelUnitX")!="m" or b.get("PixelUnitY")!="m"):
        raise ValueError(issue)
    # Both the name and the index must resolve to the very same detector.
    index=_integer(b.get("DetectorIndex"),zero=True)
    detectors=metadata.get("Detectors")
    key="Detector-"+str(index)
    if not isinstance(detectors,dict) or len(detectors)>96:raise ValueError(issue)
    matches=[k for k,d in detectors.items() if isinstance(d,dict) and d.get("DetectorName")==b["Detector"]]
    if matches!=[key]:raise ValueError(issue)
    if origin.startswith("/Operations/"):
        op=_json(data.file[origin][0])
        camera_name=re.sub(r"^BM[-_ ]","",b["Detector"],flags=re.I)
        if not isinstance(op.get("cameraName"),str) or op["cameraName"].casefold()!=camera_name.casefold():
            raise ValueError(issue)
    d=detectors[key];area=d.get("ReadOutArea");binning=d.get("Binning")
    if d.get("DetectorType")!="ImagingDetector" or not isinstance(area,dict) or not isinstance(binning,dict):
        raise ValueError(issue)
    rectangle=tuple(_integer(area.get(k),zero=True) for k in ("left","top","right","bottom"))
    bx,by=(_integer(binning.get(k)) for k in ("width","height"))
    if (rectangle!=(0,0,*stored) or bx!=by or not 2<=bx<=16
            or full!=(stored[0]*bx,stored[1]*by)):
        raise ValueError(issue)
    # A software crop, transposition, or borrowed detector calibration can also
    # yield integer size ratios. Only accept the unrotated full readout and the
    # centered physical field declared by this frame (never compute pitch from it).
    for i,expected in enumerate(({"","y","row","rows"},{"","x","column","columns"},{"","frame","frames","time"})):
        if data.dims[i].label.strip().casefold() not in expected:raise ValueError(issue)
    for obj in (b,d):
        for k in ("Rotation","ImageRotation","Rotate","FlipX","FlipY","Transpose"):
            if k in obj and str(obj[k]).casefold() not in ("0","0.0","false"):raise ValueError(issue)
    offsets=b.get("Offset")
    if not isinstance(offsets,dict):raise ValueError(issue)
    for dim,axis,n in zip(("width","height"),("x","y"),stored,strict=True):
        off=offsets.get(axis);step=b["PixelSize"].get(dim)
        if type(off) not in (str,int,float) or type(step) not in (str,int,float):raise ValueError(issue)
        try:w=-2*float(off);expected=n*float(step)
        except (ValueError,OverflowError):raise ValueError(issue) from None
        if not (0<w<math.inf and 0<expected<math.inf and math.isclose(w,expected,rel_tol=1e-5,abs_tol=0)):
            raise ValueError(issue)
    return {"full_camera_readout":{"declared_image_size_xy":list(full),"readout_ltrb":list(rectangle),
            "binning_xy":[bx,by],"detector_definition":"Detectors/"+key,"physical_extent_check":
            "centered full field agrees with stored width/height times BinaryResult.PixelSize; not used to derive pitch",
            "pitch_basis":"BinaryResult.PixelSize per stored pixel; no binning multiplier, transpose or resampling"}}


def _choose(f,spec,h):
    v=_local(f,"Version",h.Dataset,h)
    if v.shape!=(1,) or v.dtype.kind not in "SO" or _json(v[0]).get("format")!="Velox":
        raise ValueError("Only FEI/Thermo Fisher Velox EMD images are supported; NCEM and unknown HDF5 are not")
    data_root=_local(f,"Data",h.Group,h)
    group=_local(data_root,"Image",h.Group,h)
    if len(data_root)>64:raise ValueError("Unrecognized data hierarchy")
    mixed=bool(set(data_root.keys())-{"Image","Text"})
    if not 0<len(group)<=96:raise ValueError("No bounded Velox image collection")
    keys=sorted(group.keys())
    if any(not re.fullmatch(r"[\w.:-]{1,128}",key) for key in keys):raise ValueError("Unsupported image group identifier")
    key=spec["group"]
    if key is None:
        if len(keys)!=1 or mixed:raise ValueError("Choose one image dataset: "+", ".join("/Data/Image/"+k+"/Data" for k in keys))
        key=keys[0]
    if key not in keys:raise ValueError("Chosen image dataset is absent")
    g=_local(group,key,h.Group,h);data=_local(g,"Data",h.Dataset,h);md=_local(g,"Metadata",h.Dataset,h)
    if data.ndim!=3 or min(data.shape[:2])<2 or not 0<data.shape[2] or math.prod(data.shape[:2])>24_000_000:
        raise ValueError("Expected a bounded (row, column, frame) real-space image dataset")
    if (data.dtype.kind,data.dtype.itemsize) not in (("u",1),("i",2),("u",2)):
        raise ValueError("Only uint8, int16 and uint16 real-space frames are supported")
    fr=spec["frame"]
    if fr is None and data.shape[2]!=1:raise ValueError(f"Choose one frame 1–{data.shape[2]} (one-based); frames are not averaged")
    fr=fr if fr is not None else 1
    if not 1<=fr<=data.shape[2]:raise ValueError("Selected frame is out of range (one-based)")
    if md.ndim!=2 or not 0<md.shape[0]<=1024**2 or md.shape[1]!=data.shape[2] or md.dtype.str[-2:] not in ("u1","i1"):
        raise ValueError("Expected one bounded byte metadata column for each image frame; cannot borrow calibration")
    raw=md[:,fr-1].tobytes()
    metadata=_json(raw);b=metadata.get("BinaryResult")
    if not isinstance(b,dict) or not isinstance(b.get("PixelSize"),dict):raise ValueError("Missing BinaryResult/PixelSize")
    # /Data/Image alone can also host processed maps. Positive imaging-detector
    # identity required; an unknown or spectral detector is never relabelled SEM/TEM.
    det=b.get("Detector","")
    if (not isinstance(det,str) or len(det)>96 or not re.fullmatch(
        r"(?:(?:BM|STEM|TEM)[-_ ])?(?:[HLM]?AADF|ADF|[BH]?DF|BF|HAABF|ABF|Ceta|Falcon|Gatan\s+OneView)(?:[-_ ]?\d+[A-Za-z]?)?",det,re.I)):
        raise ValueError("No supported real-space imaging detector in this frame; spectra, derived maps and unknown detectors are not imported")
    origin=_raw_image_origin(f,g,b,h,mixed)
    if any(re.search("diffraction|spectrum|element|fourier|reciprocal",str(v),re.I) for v in
           [b.get("SignalType",""),b.get("ImageType",""),(metadata.get("Optics") or {}).get("ProjectorMode","")]):
        raise ValueError("Declared non-real-space image mode is unsupported")
    dx=_measure(b["PixelSize"].get("width"),b.get("PixelUnitX"));dy=_measure(b["PixelSize"].get("height"),b.get("PixelUnitY"))
    rows,cols,nf=data.shape;nx=cols*dx;ny=rows*dy
    unit=spec["unit"] or ("µm" if nx/4>=1000 else "nm" if nx/4>=1 else "pm")
    n=spec["bar"]
    if n is None:
        q=nx/4/UNITS[unit];order=10**math.floor(math.log10(q));n=max(k*order for k in (1,2,5) if k*order<=q*(1+1e-12))
    nm=n*UNITS[unit]
    if not math.isfinite(nm) or not nx*1e-4<=nm<=nx:raise ValueError("Horizontal bar length must fit the physical width and be representable")
    if max(nx/ny,ny/nx)>64:raise ValueError("Extreme physical aspect ratio needs a reviewed layout")
    window=spec["window"]
    import numpy as np
    lim=np.iinfo(data.dtype)
    if window and not lim.min<=window[0]<window[1]<=lim.max:raise ValueError("Display window must increase within the source dtype range")
    return data,metadata,{**_extent(data,metadata,origin),"acquisition_evidence":origin,"detector":det,"dataset_path":data.name,"dataset_shape_yxf":list(data.shape),"source_dtype":data.dtype.str,
        "frame_one_based":fr,"frame_index_zero_based":fr-1,"metadata_path":md.name,"metadata_column_zero_based":fr-1,
        "metadata_json_sha256":sha256(raw.rstrip(b'\0')).hexdigest(),"calibration_fields":"BinaryResult.PixelSize.width/height; BinaryResult.PixelUnitX/Y",
        "source_pixel_size_xy":[b["PixelSize"]["width"],b["PixelSize"]["height"]],"source_pixel_unit_xy":[b["PixelUnitX"],b["PixelUnitY"]],
        "pixel_nm_xy":[dx,dy],"field_nm_xy":[nx,ny],"bar_nm":nm,"bar_label":f"{n:.12g} {unit}","display_window":window}


def inspect(src,spec,pixels=False,*,companion=None):
    h=_reader()
    try:
        if spec.get("requires_tiff") and companion is None:
            from velox_calibration_tiff import HELP as tiff_help
            raise ValueError(tiff_help)
        if Path(src).suffix.lower()!=".emd":raise ValueError(HELP)
        with h.File(src,'r') as f:
            d,md,plan=_choose(f,spec,h)
            binned="full_camera_readout" in plan
            if not binned and companion is not None:raise ValueError("A second TIFF is only used for a full-camera ImageSize conflict; no extra source ignored")
            if binned:
                from velox_calibration_tiff import HELP as tiff_help, verify
                if companion is None:raise ValueError(tiff_help)
                if str(_json(f['Version'][0]).get("version")) not in ("6","7","8","9","10","11"):
                    raise ValueError("Unsupported Velox version for a binned acquisition")
                if d.shape[2]!=1:raise ValueError("The calibrated TIFF path requires a single acquisition frame, not an image stack")
            arr=d[:,:,plan["frame_index_zero_based"]] if pixels or binned else None
            if binned:
                plan["calibration_tiff"]=verify(companion,arr,md,plan["pixel_nm_xy"])
            return plan,(arr if pixels else None)
    except (OSError,UnicodeError,KeyError,TypeError,RuntimeError,RecursionError,OverflowError,AttributeError) as e:
        raise ValueError("Cannot verify local Velox image, frame and metadata: "+str(e)) from e


def _raster(arr,plan):
    import numpy as np
    from PIL import Image
    if window:=plan["display_window"]:
        a,b=window; signed=arr.astype(np.int64)
        encoded=((np.clip(signed,a,b)-a)*255+(b-a)//2)//(b-a)
        result=encoded.astype(np.uint8);desc=f"Explicit display window [{a}, {b}] → 8-bit"
        clipped=[int((signed<a).sum()),int((signed>b).sum())]
    else:
        bias=32768 if arr.dtype.kind=='i' else 0
        result=((arr.astype(np.int32)+bias).astype(np.uint16) if bias else arr.astype(arr.dtype.newbyteorder('='),copy=False))
        desc="Int16 → PNG16 (+32768; reversible)" if bias else "Original unsigned pixel values"
        clipped=[0,0]
    buf=io.BytesIO();Image.fromarray(result).save(buf,format='PNG')
    with Image.open(io.BytesIO(buf.getvalue())) as im:
        if not np.array_equal(np.asarray(im),result):raise ValueError("Display encoding changed the expected pixels")
    return buf.getvalue(),desc,clipped


def build(src,dst,spec,plan,expected_sha,*,companion=None,companion_sha=None):
    from cli_runtime import publish_new_directory
    from pptx_primitives import Canvas,U
    from pptx import Presentation
    from workflow_engine import _digest
    from audit_pptx import validate_delivery_mode

    src,dst=Path(src),Path(dst)
    if dst.exists() or dst.is_symlink() or _digest(src)!=expected_sha:raise ValueError("Input changed or destination already exists")
    if companion is not None and (companion_sha!=plan.get("calibration_tiff",{}).get("sha256") or _digest(Path(companion))!=companion_sha):
        raise ValueError("Calibration TIFF binding changed")
    current,arr=inspect(src,spec,True,companion=companion)
    if current!=plan:raise ValueError("Selected image or calibration changed")
    png,desc,clips=_raster(arr,plan)
    nx,ny=plan["field_nm_xy"];factor=min(704/nx,452/ny);w,h=nx*factor,ny*factor
    dst.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as td:
        stage=Path(td)/"result";stage.mkdir()
        c=Canvas(800,575,portable=True);left=(800-w)/2;top=15+(452-h)/2
        pic=c.slide.shapes.add_picture(io.BytesIO(png),round(left*U),round(top*U),round(w*U),round(h*U))
        pic.name="EMD image plane"
        width=plan["bar_nm"]/nx*pic.width/U
        bar=c.rect("EMD horizontal scale bar",left,486,width,4,"182B37")
        c.text("EMD scale label",plan["bar_label"],left,498,max(170,w),31,16,"182B37")
        c.text("EMD display mapping",desc,22,542,756,26,11,"475460",literal_text=True)
        deck=stage/"microscopy.pptx";c.save(deck)
        p,b,l,_=Presentation(deck).slides[0].shapes
        if (p.image.blob!=png or l.text!=plan["bar_label"] or abs(b.width-p.width*plan["bar_nm"]/nx)>1 or
            abs(p.height-p.width*ny/nx)>max(1.,ny/nx) or validate_delivery_mode(deck,"Hybrid")["errors"]):
            raise ValueError("Embedded image or editable calibrated geometry did not survive PPT round trip")
        report={**plan,"source_sha256":expected_sha,"frame_bytes_sha256_c_order":sha256(arr.tobytes(order="C")).hexdigest(),
                "display_png_sha256":sha256(png).hexdigest(),"display_mapping":desc,"pixels_clipped_low_high":clips,
                "picture_width_height_emu":[p.width,p.height],"bar_width_emu":bar.width,"host_validation":"not_run","delivery_mode":"Hybrid"}
        (stage/"measurements.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf8")
        if _digest(src)!=expected_sha or (companion is not None and _digest(Path(companion))!=companion_sha):raise ValueError("EMD source or calibration TIFF changed during output")
        publish_new_directory(stage,dst)
    return report
