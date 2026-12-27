# SPDX-License-Identifier: MIT
"""Source-bound photographic micrographs with native, independently verified annotations.

No chemistry or particle detection is inferred from a SEM/TEM image. Print DPI
and nominal instrument magnification are never native pixel calibrations.
"""
from __future__ import annotations

from hashlib import sha256
import json,math,os,re
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image

SUFFIXES={'.png','.jpg','.jpeg','.tif','.tiff'}
UNITS={'pm':.001,'nm':1.,'um':1000.,'µm':1000.,'μm':1000.,'mm':1e6,'Å':.1}
NUM=r'(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?'
UNIT=r'(?:nm|pm|[µμu]m|mm|Å)'
MICRO=r'(?:显微|电镜|(?<![A-Za-z])(?:SEM|HRTEM|STEM|TEM)(?![A-Za-z])|micrograph|microscopy)'
BAR=r'(?:比例尺|标尺|scale\s*bar)'


def _nm(v,u):
    if type(v) not in (int,float) or not math.isfinite(v) or v<=0 or u not in UNITS:
        raise ValueError('Use a finite positive calibrated length and an explicit physical unit')
    n=v*UNITS[u]
    if not math.isfinite(n) or not 1e-7<=n<=1e10:raise ValueError('Physical length outside supported microscopy range')
    return n


def _zeiss(im):
    raw=getattr(im,'tag_v2',{}).get(34118)
    if raw is None:return None
    if not isinstance(raw,(str,bytes)) or len(raw)>256*1024:raise ValueError('Unreadable ZEISS CZ_SEM calibration block')
    if isinstance(raw,bytes):raw=raw.decode('latin1')
    lines=[v.strip().strip('\x00') for v in raw.splitlines()]
    def field(key,label):
        ix=[i for i,x in enumerate(lines) if x==key]
        if len(ix)!=1 or ix[0]+1>=len(lines):raise ValueError('Missing or duplicate ZEISS calibration key '+key)
        m=re.fullmatch(re.escape(label)+r'\s*=\s*(.+)',lines[ix[0]+1],re.I)
        if not m:raise ValueError('Malformed ZEISS '+key)
        return m[1].strip()
    state=field('DP_PIXEL_SIZE','Pix Size state')
    if state.lower()!='calibrated':raise ValueError('ZEISS pixel size is not marked calibrated')
    stored=field('DP_IMAGE_STORE','Store resolution')
    m=re.fullmatch(r'(\d+)\s*[*x×]\s*(\d+)',stored,re.I)
    if not m or tuple(map(int,m.groups()))!=im.size:raise ValueError('Stored instrument dimensions do not match raster; do not reuse calibration on a resized/cropped image')
    def length(key,label):
        val=field(key,label);a=re.fullmatch('('+NUM+r')\s*('+UNIT+')',val,re.I)
        if not a:raise ValueError('Unsupported ZEISS physical measurement '+key)
        return _nm(float(a[1]),a[2])
    step=length('AP_PIXEL_SIZE','Pixel Size');width=length('AP_WIDTH','Width');height=length('AP_HEIGHT','Height')
    if not all(math.isclose(step*n,f,rel_tol=.005) for n,f in zip(im.size,(width,height))):
        raise ValueError('Instrument pixel size disagrees with field width/height; physical scale requires review')
    return {'kind':'ZEISS_CZ_SEM','tiff_tag':34118,'pixel_field':'AP_PIXEL_SIZE','state':state,'step_nm':step,
            'source_size_px':list(im.size),'field_xy_nm':[width,height],'axis':'isotropic confirmed against both field dimensions'}


def raw_intent(request,src):
    suffix=Path(src).suffix.lower()
    if suffix not in SUFFIXES:return False
    physical_bar=bool(re.search(BAR,request,re.I) and
                      (suffix in ('.tif','.tiff') or re.search(NUM+r'\s*'+UNIT,request,re.I)))
    return bool((physical_bar or re.search(MICRO,request,re.I)) and
                re.search(BAR+r'|(?<![A-Za-z])ROI(?![A-Za-z])|区域框|局部放大',request,re.I))


def _same_pitch(cal,other):
    n=cal['step_nm']
    if cal['kind']=='OME_XML_2016_06':return abs(n-other)<=8*max(math.ulp(n),math.ulp(other))
    return math.isclose(n,other,rel_tol=.005)  # retained legacy calibration contract


_ROI_TAG = r'(?:(?<![A-Za-z])ROI(?![A-Za-z])|区域框)'
_XYWH = r'[\[(（［]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[\])）］]'
_PIXEL = r'(?:px|pixels?|像素)'
_DIM = rf'(宽|高)(?:度)?\s*(?:为|=|:|：)?\s*(-?\d+)\s*({_PIXEL})?'
_ROI_START=re.compile(_ROI_TAG+r'\s*[:：=]?\s*(?=[\[(（［]|(?:原图像素|左上角|右下角|x\s*=))',re.I)


def _source_roi(request,dim):
    """Read exactly one source-pixel rectangle, never infer distance, scale or opposite corner."""
    matches=list(_ROI_START.finditer(request))
    if not matches:return None
    if len(matches)!=1:raise ValueError('Multiple raw regions need a reviewed multi-panel plan')
    tail=request[matches[0].end():]
    canonical=re.match(_XYWH,tail)
    if canonical:
        rect=list(map(int,canonical.groups()))
    else:
        named=re.match(r'(原图像素)?\s*左上角\s*[:：=]?\s*[(（]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[)）]\s*'
                       rf'({_PIXEL})?\s*[,，、;；]\s*'+_DIM+r'\s*[,，、;；]\s*'+_DIM,tail,re.I)
        if not named:
            raise ValueError('Specify one ROI [left,top,width,height] or its source-pixel top-left, width and height')
        common,x,y,xy_unit,k1,v1,u1,k2,v2,u2=named.groups()
        if ((not common and not all((xy_unit,u1,u2))) or k1==k2
                or re.match(r'[.\d]|\s*(?:nm|[µμu]m|mm|cm)|\s*[,，、;；]\s*(?:宽|高)(?:度)?\s*(?:为|=|:|：)?\s*[-+]?\d',tail[named.end():],re.I)
                or re.search(r'(?i)1[- ]based|one[- ]based|从\s*[1一]\s*开始|(?:右下角|左下角)(?:为|作为)?原点',request)):
            raise ValueError('Each named ROI length must use original pixels; supply width and height once each')
        dims={k1:int(v1),k2:int(v2)}
        rect=[int(x),int(y),dims['宽'],dims['高']]
    x,y,w,h=rect
    if min(x,y)<0 or min(w,h)<1 or x+w>dim[0] or y+h>dim[1] or w*h>=dim[0]*dim[1]:
        raise ValueError('ROI [left,top,width,height] must be inside the actual source and smaller than it')
    return rect


def raw_plan(request,src,sidecar=None):
    if not raw_intent(request,src):return None
    if re.search(r'(?:只|仅)(?:检查|核对|查看|清点)|只读|read.only',request,re.I):
        return {'missing':'This raw renderer requires an explicit creation request, not a read-only inspection'}
    allow=(re.search(r'保留(?:这张)?(?:原始|原有)显微(?:图像?|照片)(?:为|作为)(?:图片|位图|底图)|保留.{0,8}(?:原图|真实图像|原始图像)|原图.{0,10}(?:保留|作为图片|作为底图|不变|不动)|\bhybrid\b|preserve.{0,15}(?:original|micrograph)',request,re.I)
           and not re.search(r'(?:不要|不许|禁止|无需|不接受|别)\s*(?:保留|使用)(?:这张)?(?:原始|原有)显微(?:图像?|照片)|(?:不要|不许|禁止|不接受|不保留|without|no)\s*(?:保留|使用)?(?:图片|原图|位图|hybrid)|全部.{0,5}原生形状|纯原生|native.only',request,re.I))
    if not allow:return {'missing':'Keep the authentic micrograph as a raster with editable native overlays (Hybrid) only when requested; an experimental image cannot be reconstructed as native particle shapes'}
    analysis=r'粒径分布|自动.{0,5}分割|(?:统计|计数|count).{0,7}(?:颗粒|particles)|(?:测量|计算).{0,6}晶格|\bFFT\b|\bSAED\b'
    affirmed=[c for c in re.split(r'[，,。;；]',request) if not re.search(r'(?:不要|不做|不进行|无需|禁止|不统计|do not|without).{0,12}(?:统计|分割|粒径|颗粒|晶格|count|FFT|SAED)',c,re.I)]
    if any(re.search(analysis,c,re.I) for c in affirmed):
        return {'missing':'Counting, diffraction or segmentation requires a reviewed analysis job/mask; this path makes native annotations only'}
    wants=bool(re.search(BAR,request,re.I)) and not re.search(r'(?:不加|不要|无需|without|no)\s*'+BAR,request,re.I)
    cfg={}
    if sidecar:
        if Path(sidecar).stat().st_size>65536:raise ValueError('Calibration sidecar exceeds 64 KiB')
        cfg=json.loads(Path(sidecar).read_text('utf-8-sig'))
        if not isinstance(cfg,dict) or set(cfg)-{'source_sha256','pixel_size','unit','calibration_source','attribution'}:
            raise ValueError('Raw micrograph sidecar accepts only source_sha256, pixel_size, unit, calibration_source and attribution')
    src=Path(src)
    if src.stat().st_size>128*1024**2:raise ValueError('Raw display bridge is limited to a 128 MiB source')
    digest=sha256(src.read_bytes()).hexdigest()
    if sidecar and cfg.get('source_sha256')!=digest:raise ValueError('Micrograph sidecar source hash mismatch')
    pitch=[]
    pitch_patterns=('('+NUM+r')\s*('+UNIT+r')\s*(?:/|per\s+)(?:px|pixels?|像素)',
                   r'(?:每像素(?:尺寸)?|像素尺寸|1\s*(?:px|pixel|像素))\s*(?:为|=|:|：|等于)?\s*('+NUM+r')\s*('+UNIT+')')
    for pattern in pitch_patterns:
        pitch.extend(_nm(float(a[1]),a[2]) for a in re.finditer(pattern,request,re.I))
    with Image.open(src) as im:
        if im.format not in ('PNG','JPEG','TIFF') or min(im.size)<2 or im.width*im.height>40_000_000 or getattr(im,'n_frames',1)!=1 or im.getexif().get(274,1)!=1:
            raise ValueError('Use a bounded upright single-frame micrograph')
        if im.info.get('icc_profile'):raise ValueError('A colour-managed source needs a reviewed display transform; do not silently discard its ICC profile')
        if im.mode not in ('L','P','RGB') or 'transparency' in im.info:raise ValueError('Raw bridge supports opaque 8-bit display-ready L/palette/RGB; give a reviewed display window for quantitative high-dynamic-range images')
        dim=im.size;calibration_warning=None
        try:
            from ome_pixel_size import read_pitch
            ome=read_pitch(im);cal=_zeiss(im)
            if ome:
                if cal:
                    if not _same_pitch(ome,cal['step_nm']):raise ValueError('OME-TIFF and ZEISS pixel pitches conflict; review original calibration')
                    ome['corroborated_by']={'kind':cal['kind'],'step_nm':cal['step_nm'],'field_xy_nm':cal['field_xy_nm']}
                cal=ome
        except ValueError as err:
            if wants or pitch or any(k in cfg for k in ('pixel_size','calibration_source')):raise
            cal=None;calibration_warning=str(err)
    if set(cfg)&{'pixel_size','unit','calibration_source'}:
        if not isinstance(cfg.get('calibration_source'),str) or not 1<=len(cfg['calibration_source'].strip())<=400:
            raise ValueError('User calibration must name its source and supply isotropic pixel_size/unit')
        entered=_nm(cfg.get('pixel_size'),cfg.get('unit'))
        if cal and not _same_pitch(cal,entered):
            raise ValueError('Sidecar and instrument pixel calibration disagree')
        if not cal:cal={'kind':'explicit_source_bound','step_nm':entered,'source_size_px':list(dim),'axis':'explicit isotropic pitch','source':cfg['calibration_source']}
    # A numeric bar length is not a pixel pitch. Accept only explicit
    # physical length per source pixel, and refuse contradictory evidence.
    if pitch:
        if len(set(pitch))!=1 or (cal and not _same_pitch(cal,pitch[0])):
            raise ValueError('Declared source pixel pitch(es) conflict with one another or the bound calibration')
        if re.search(r'(估计|猜测|猜|假设|assum|guess).{0,22}(?:像素|pixel|/px)',request,re.I):
            raise ValueError('Estimated pixel pitch is not a calibration; supply a reviewed value')
        if not cal:
            cal={'kind':'explicit_request','step_nm':pitch[0],'source_size_px':list(dim),
                 'axis':'user-declared isotropic source-pixel calibration, not independently measured'}
    credit=cfg.get('attribution')
    if credit is not None and (not isinstance(credit,str) or not 1<=len(credit.strip())<=240 or any(ord(c)<32 for c in credit)):
        raise ValueError('Attribution must be short one-line text')
    roi=_source_roi(request,dim)
    if roi is None and re.search(r'(?<![A-Za-z])ROI(?![A-Za-z])|区域框|局部放大|圈出|标注颗粒',request,re.I):
        return {'missing':'Supply the observed region as ROI [left,top,width,height] in source pixels; do not guess a particle location'}
    lengths=[];units=[]
    length_patterns=('('+NUM+r')\s*('+UNIT+r')\s*(?:(?:的|长|原生|可编辑|native|editable)\s*){0,4}'+BAR,
                     BAR+r'\s*(?:长度)?\s*(?:为|改为|设为|取|=|:|：)?\s*('+NUM+r')\s*('+UNIT+r')')
    for pat in length_patterns:
        for match in re.finditer(pat,request,re.I):
            lengths.append(_nm(float(match[1]),match[2]));units.append('µm' if match[2] in ('um','μm','µm') else match[2])
    if wants:
        unused=request
        for pat in (*pitch_patterns,*length_patterns):unused=re.sub(pat,' ',unused,flags=re.I)
        if re.search(NUM+r'\s*'+UNIT,unused,re.I):
            return {'missing':'An additional physical length is not clearly assigned. Give the overview scale length as e.g. 500 nm 比例尺, separately from nm/px calibration'}
    if len(set(lengths))>1:return {'missing':'Give one overview scale-bar length; the detail uses a separately calibrated fitting length'}
    if wants and not cal:return {'missing':'Physical scale needs instrument calibration or a source-hash-bound reviewed pixel_size/unit/calibration_source; DPI, magnification and image dimensions alone are insufficient'}
    if not (roi or wants):return {'missing':'Specify an editable physical scale bar or a reviewed source-pixel ROI'}
    return {'source_sha256':digest,'size_px':list(dim),'calibration':cal,'calibration_warning':calibration_warning,'bar_requested':wants,'bar_nm':lengths[0] if wants and lengths else None,'bar_unit':units[0] if wants and units else None,'roi_px':roi,'attribution':credit}


def bind_group(group,panel,bar):
    from edit_native import set_semantic_metadata
    b=panel['raw_micrograph'];part=b['panel'];stem='micro:'+part+':'
    meta={'raw_sha256':b['source_sha256'],'display_sha256':b['display_sha256'],'panel':part,'visible_px':b['visible_px'],
          'step_nm':b['step_nm']}
    set_semantic_metadata(group,{'id':'micro:'+part,'role':'micrograph_panel'})
    for sh in group.shapes:
        role={'Calibrated bar':'bar','Calibration':'label','Zoom area':'roi','Caption':'caption'}.get(sh.name,'image' if sh.name==panel['name'] else None)
        if role:set_semantic_metadata(sh,{'id':stem+role,'role':'micrograph_'+role,**meta,**({'bar_nm':_nm(bar,panel['unit']),'display_unit':panel['unit']} if role in ('bar','label') else {})})


def checks(deck):
    from edit_native import read_inventory
    from micrograph_scale import run
    rows=read_inventory(deck,slide=1)['slides'][0]['shapes'];parts=[]
    for part in ('overview','detail'):
        bid='micro:'+part+':bar';bars=[x for x in rows if x.get('semantic_id')==bid]
        if not bars:continue
        if len(bars)!=1:raise ValueError('Ambiguous bound micrograph bar')
        m=bars[0]['metadata'];stem='micro:'+part+':'
        cond={'slide':1,'id':stem+'calibration','image':{'semantic_id':stem+'image'},'sha256':m['display_sha256'],
              'step':m['step_nm']/UNITS[m.get('display_unit','nm')],'unit':m.get('display_unit','nm'),'bar':m['bar_nm']/UNITS[m.get('display_unit','nm')],'existing':{'bar':{'semantic_id':bid},'label':{'semantic_id':stem+'label'}}}
        if part=='detail':
            cond['overview']={'semantic_id':'micro:overview:image'};cond['existing']['frame']={'semantic_id':'micro:overview:roi'}
        parts.append(cond)
    if not parts:return {'panels':[]}
    result=run(deck,parts)
    if result.get('review') or any(p.get('errors') for p in result['panels']):raise ValueError('Native scale/ROI calibration validation failed: '+str(result.get('review') or result['panels']))
    return result


def check_photographic_boundary(deck,display_sha,roi,bar_requested):
    from zipfile import ZipFile
    from edit_native import read_inventory
    from micrograph_scale import run
    expected=2 if roi is not None else 1
    inventory=read_inventory(deck,slide=1)['slides'][0]['shapes']
    photos=run(deck)
    if photos['review'] or len(photos['panels'])!=expected or any(
            p['sha256']!=display_sha or p['stretched'] for p in photos['panels']):
        raise ValueError('Photographic boundary must be the exact undistorted source display and its native crop')
    required=['micro:overview:caption','micro:overview:image']
    if roi is not None:
        required+=['micro:overview:roi','micro:detail:image','micro:detail:caption']
        ids=[r['shape_id'] for r in inventory if r.get('semantic_id')=='micro:detail:image']
        matches=[p for p in photos['panels'] if p['shape_id'] in ids]
        if len(ids)!=1 or len(matches)!=1:raise ValueError('Missing or ambiguous native detail picture')
        actual=matches[0]['roi_px'];w,h=matches[0]['size_px']
        # Each DrawingML crop edge is rounded to 1/100000 of that source axis.
        tolerances=(w/200000,h/200000,w/100000,h/100000)
        if any(abs(a-b)>t+1e-8 for a,b,t in zip(actual,roi,tolerances,strict=True)):
            raise ValueError('Inset source crop differs from reviewed ROI')
    if bar_requested:
        for name in ('overview','detail')[:expected]:required+=['micro:'+name+':bar','micro:'+name+':label']
    for k in required:
        selected=[r for r in inventory if r.get('semantic_id')==k]
        if len(selected)!=1 or selected[0]['type']!=('pic' if k.endswith(':image') else 'sp'):
            raise ValueError('Missing or ambiguous native micrograph component '+k)
    with ZipFile(deck) as z:
        media=[n for n in z.namelist() if n.startswith('ppt/media/')]
        if len(media)!=1 or sha256(z.read(media[0])).hexdigest()!=display_sha:
            raise ValueError('Only the one authentic source image may be embedded')
    return {'visible_pictures':expected,'distinct_embedded_rasters':1,'editable_native_components':required,
            'region_px_as_stored':[p['roi_px'] for p in photos['panels']]}


def build(src,dst,plan):
    from visual_micro import draw
    from audit_pptx import validate_delivery_mode
    from cli_runtime import publish_new_directory
    src,dst=Path(src),Path(dst)
    if dst.exists() or dst.is_symlink():raise FileExistsError(dst)
    if sha256(src.read_bytes()).hexdigest()!=plan['source_sha256']:raise ValueError('Source micrograph changed')
    cal=plan['calibration'];step=cal['step_nm'] if cal else None;roi=plan['roi_px'];w,h=plan['size_px']
    dst.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as td:
        stage=Path(td)/'result';stage.mkdir()
        preview=stage/'source-display.png'
        with Image.open(src) as im:
            rgb=im.convert('RGB');Image.frombytes('RGB',rgb.size,rgb.tobytes()).save(preview)
        disp=sha256(preview.read_bytes()).hexdigest();panels=[]
        for part,crop in [('overview',[0,0,w,h])]+([('detail',roi)] if roi else []):
            b={'panel':part,'source_sha256':plan['source_sha256'],'display_sha256':disp,'visible_px':crop,'step_nm':step,'attribution':plan['attribution']}
            obj={'name':('SEM overview' if cal and cal['kind']=='ZEISS_CZ_SEM' else 'Image overview') if part=='overview' else 'ROI detail','file':preview,'raw_micrograph':b}
            if part=='overview' and roi:obj['roi']=roi
            if part=='detail':obj['crop']=crop
            if plan['bar_requested']:
                unit=plan.get('bar_unit') if part=='overview' else None
                unit=unit or ('µm' if step*crop[2]/4>=1000 else ('pm' if step*crop[2]/4<1 else 'nm'))
                obj.update(step=step/UNITS[unit],unit=unit)
                if part=='overview' and plan['bar_nm'] is not None:obj['bar']=plan['bar_nm']/UNITS[unit]
            panels.append(obj)
        deck=stage/'microscopy.pptx';draw(panels,deck)
        gate=validate_delivery_mode(deck,'Hybrid')
        if gate['errors']:raise ValueError('Expected genuine raster with editable native overlays: '+str(gate['errors']))
        boundary=check_photographic_boundary(deck,disp,roi,plan['bar_requested'])
        measurement=checks(deck)
        if plan['bar_requested'] and plan['bar_nm'] is not None:
            overview=next(v for v in measurement['panels'] if v['id']=='micro:overview:calibration')
            actual_nm=overview['observed_length']*UNITS[overview['label'].split()[-1]]
            if not math.isclose(actual_nm,plan['bar_nm'],rel_tol=1e-4,abs_tol=1e-6):
                raise ValueError('Written overview scale differs from requested physical length')
        report={'mode':'source_bound_micrograph','delivery_mode':'Hybrid','source_name':src.name,**plan,
                'display_sha256':disp,'display_mapping':'lossless 8-bit palette/L/RGB to RGB PNG at original dimensions; original instrument metadata not embedded',
                'photographic_boundary':boundary,'scale_checks':measurement['panels'],'segmentation':'not_run','particle_count':None,
                'calibration_boundary':('OME file-declared XY pitch; checked against this TIFF raster, not an independent instrument measurement'
                    if cal and cal['kind']=='OME_XML_2016_06' else 'instrument-declared or explicitly supplied image-plane calibration; no independent metrological certification'),
                'raw_retained':'input left unchanged; use source_sha256 to identify the original','host_validation':'not_run'}
        (stage/'measurements.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        if sha256(src.read_bytes()).hexdigest()!=plan['source_sha256']:raise ValueError('Source changed during assembly')
        publish_new_directory(stage,dst)
    return report


def revision_request(text):
    m=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)?(?:显微图?|SEM\s*图?|TEM\s*图?)?\s*(总览|原图|局部放大图|局部图|放大图|overview|detail)\s*(?:的)?\s*'+BAR+
                   r'\s*(?:长度)?\s*(?:改为|改成|设为|设置为|换成)\s*('+NUM+r')\s*('+UNIT+r')\s*[。.]?\s*',text,re.I)
    if m:
        return {'panel':'overview' if m[1].lower() in ('总览','原图','overview') else 'detail','bar_nm':_nm(float(m[2]),m[3]),'unit':'µm' if m[3] in ('um','µm','μm') else m[3]}
    # An explicit old value is a constraint on the selected saved bar, not
    # another length to render. Only a preservation clause for the other panel is accepted.
    panels=r'(总览|局部放大图|局部图|放大图)'
    size='('+NUM+r')\s*('+UNIT+')'
    m=re.fullmatch(r'\s*(?:(?:上次存好|已保存)的显微图\s*PPT\s*)?(?:请)?只改'+panels+r'的'+BAR+
                   r'[：:]\s*(?:把|将)\s*'+size+r'\s*(?:改为|改成|换成)\s*'+size+
                   r'(?:[。；;]\s*'+panels+r'的比例尺(?:、裁切和原图)?都?不要动)?(?:[，,。]\s*另存一份)?[。.]?\s*',text)
    if not m or (m[6] and (m[1]=='总览')==(m[6]=='总览')):return None
    return {'panel':'overview' if m[1]=='总览' else 'detail','expected_nm':_nm(float(m[2]),m[3]),
            'bar_nm':_nm(float(m[4]),m[5]),'unit':'µm' if m[5] in ('um','µm','μm') else m[5]}


def revise_bar(source,destination,edit,expected_sha256):
    from io import BytesIO
    from zipfile import ZipFile
    from lxml import etree as E
    from edit_native import _load,_shapes,set_semantic_metadata,N
    from office_zip import rewrite
    from pptx_primitives import U
    source,destination=Path(source),Path(destination)
    if destination.suffix.lower()!='.pptx' or destination.exists() or destination.is_symlink():raise ValueError('Use a new .pptx for a scale revision')
    data,_,members,_,slides=_load(source)
    if sha256(data).hexdigest()!=expected_sha256:raise ValueError('Microscopy source deck changed')
    if len(slides)!=1 or any(k.lower().startswith('_xmlsignatures/') for k in members):raise ValueError('Only unsigned single-slide source-bound microscopy panels can be revised')
    page,part,root=slides[0];rows=list(_shapes(root));scope='micro:'+edit['panel']+':'
    def one(key):
        matches=[(r,n) for r,n in rows if r.get('semantic_id')==key]
        if len(matches)!=1:raise ValueError('No unique source-bound microscopy component '+key)
        return matches[0]
    (bar,b),(label,l),(pic,_)=map(lambda name:one(scope+name),('bar','label','image'))
    bm=bar['metadata'];lm=label['metadata'];im=pic['metadata']
    if any(bm[k]!=m.get(k) for k in ('raw_sha256','display_sha256','step_nm','visible_px') for m in (lm,im)):
        raise ValueError('Inconsistent raw calibration bindings on the selected image/bar/label')
    if bm.get('bar_nm')!=lm.get('bar_nm'):raise ValueError('Existing bar and label records no longer match')
    if 'expected_nm' in edit and not math.isclose(edit['expected_nm'],bm['bar_nm'],rel_tol=1e-12):
        raise ValueError('The stated previous physical length differs from this saved panel; no scale edit applied')
    if bar['type']!='sp' or label['type']!='sp' or pic['type']!='pic':raise ValueError('Invalid native overlay types')
    before=checks(source)['panels']
    check=next(p for p in before if p['id']==scope+'calibration')
    detail=next((r['metadata']['visible_px'] for r,n in rows if r.get('semantic_id')=='micro:detail:image'),None)
    check_photographic_boundary(source,bm['display_sha256'],detail,True)
    new=edit['bar_nm'];_nm(new,'nm')
    width=round(check['image']['box_emu'][2]*new/(check['image']['roi_px'][2]*bm['step_nm']))
    if not 1<=width<=min(check['image']['box_emu'][2],220*U):raise ValueError('Requested bar does not fit the source-bound panel')
    from figure_geometry import _editable
    _editable(b);_editable(l)
    bx=b.find('p:spPr/a:xfrm/a:ext',N);lx=l.find('p:spPr/a:xfrm/a:off',N)
    if bx is None or lx is None:raise ValueError('Existing overlay has no native transform')
    delta=width-int(bx.get('cx'));bx.set('cx',str(width));lx.set('x',str(int(lx.get('x'))+delta))
    ts=l.findall('p:txBody/a:p/a:r/a:t',N)
    if len(ts)!=1:raise ValueError('Scale label was independently restructured; review rather than replacing its runs')
    unit=edit['unit'];ts[0].text=f'{new/UNITS[unit]:.12g} {unit}'
    for row,node in ((bar,b),(label,l)):set_semantic_metadata(node,{**row['metadata'],'bar_nm':new,'display_unit':unit})
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as td:
        out=Path(td)/'candidate.pptx'
        with ZipFile(BytesIO(data)) as z:rewrite(z,out,{part:E.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)})
        after=checks(out)['panels'];check_photographic_boundary(out,bm['display_sha256'],detail,True)
        if sha256(source.read_bytes()).hexdigest()!=expected_sha256:raise ValueError('Source deck changed while editing')
        os.link(out,destination)
    return {'mode':'bound_micrograph_scale_revision','delivery_mode':'Hybrid','panel':edit['panel'],'before_nm':bm['bar_nm'],
            'after_nm':new,'raw_sha256':bm['raw_sha256'],'source_sha256':expected_sha256,'scale_checks':after,
            'changed_components':[scope+'bar',scope+'label'],'host_validation':'not_run'}
