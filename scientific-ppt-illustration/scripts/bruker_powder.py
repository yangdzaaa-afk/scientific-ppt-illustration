# SPDX-License-Identifier: MIT
"""Read one source-declared 2θ intensity scan, not an exported sidecar."""
from hashlib import sha256
import math
from pathlib import Path
import re
import struct

HELP = ('请附一份明确的 Bruker RAW 单扫描，例：“把这份 Bruker RAW 的 XRD 原始扫描画成原生可编辑 PPT。”'
        '不读取同名 XY 代替原件，不猜扫描轴、强度单位、物相或峰。')
MAX_BYTES = 16 * 1024 * 1024
MODES = {0:'Locked Coupled',1:'Unlocked Coupled',2:'Detector Scan'}

def _scope(request):
    q=re.sub(r'\s+','',request.casefold()).strip('。.！!')
    src=r'(?:(?:这份|这个|附件中的?|一份|当前)(?:的)?)?(?:bruker)?(?:xrd)?raw(?:文件)?(?:的)?(?:xrd)?(?:原始)?(?:单扫描|扫描|衍射图|衍射谱|衍射曲线|数据)?'
    target=r'(?:(?:原生可编辑|原生|可编辑)(?:的)?)?(?:pptx?|powerpoint)(?:图表|曲线图|折线图|单页)?'
    return bool(re.fullmatch(r'(?:请)?(?:把|将|用)?'+src+r'(?:画成|绘制成|绘制为|绘成|生成|做成|转为|输出为)'+target+r'(?:[，,]?(?:不标峰|保留采集顺序))?',q)
                or re.fullmatch(r'(?:please)?(?:plot|draw|render)(?:this|the|my)?brukerraw(?:diffraction|xrd)(?:pattern|scan)(?:as|in|to)(?:an?)?(?:editable|native|nativeeditable)?(?:pptx?|powerpoint)(?:chart|slide)?',q))

def _u(b,offset):
    return struct.unpack_from('<I',b,offset)[0]

def _d(b,offset):
    return struct.unpack_from('<d',b,offset)[0]

def _span(b,at,end):
    if end-at<8:raise ValueError('Truncated RAW section header.')
    kind,size=struct.unpack_from('<II',b,at)
    if size<8 or at+size>end:raise ValueError('RAW section size does not match its declared parent extent.')
    return kind,size

def _label(b,offset):
    return b[offset:offset+24].partition(b'\x00')[0].decode('ascii').strip()

def _v3(b):
    r=712
    if len(b)<r+304 or (_u(b,8),_u(b,12))!=(1,1):
        raise ValueError('RAW1.01 requires one completed measurement range.')
    if _u(b,r)!=304 or _u(b,r+168)not in (0,1) or _u(b,r+196)not in MODES:
        raise ValueError('Unsupported RAW1.01 range header, scan mode or scan axis.')
    if _u(b,r+248)!=0 or _u(b,r+252)!=4:
        raise ValueError('Only the fixed four-byte RAW1.01 intensity record without varying parameters is supported.')
    p=r+304;end=p+_u(b,r+256)
    if end>len(b):raise ValueError('RAW1.01 extra record length exceeds the file.')
    segments=0
    while p<end:
        kind,size=_span(b,p,end);segments+=1
        if segments>512 or (kind,size)!=(110,40):raise ValueError('Unsupported RAW1.01 supplementary record.')
        p+=size
    return (r,p,_u(b,r+4),4,_d(b,r+16),_d(b,r+176),MODES[_u(b,r+196)],
            dict(version='RAW1.01',axis_evidence='declared scan type and range two_theta_start / increment_1',
                 start_byte_offset=r+16,step_byte_offset=r+176,extra_header_bytes=end-(r+304)))

def _v4(b):
    p=61;seen=0
    while p+4<=len(b) and _u(b,p)not in (0,160):
        kind,size=_span(b,p,len(b));seen+=1
        if kind not in (10,30,60) or size<{10:36,30:120,60:76}[kind] or seen>512:
            raise ValueError('Unsupported RAW4.00 global record or record budget.')
        p+=size
    r=p
    if r+160>len(b):raise ValueError('Missing complete RAW4.00 range header.')
    mode=_label(b,r+32)
    if mode not in ('Locked Coupled','Unlocked Coupled'):
        raise ValueError('RAW4.00 needs an explicitly coupled angle scan, not a rocking curve, another axis or a map.')
    n,step,start,stride=_u(b,r+88),_d(b,r+80),_d(b,r+72),_u(b,r+136)
    if stride not in (4,8):raise ValueError('RAW4.00 needs a recognized leading float32 intensity record.')
    p=r+160;end=p+_u(b,r+140)
    if end>len(b):raise ValueError('Truncated RAW4.00 range sections.')
    angles=[];seen=0;discriminator={}
    while p<end:
        kind,size=_span(b,p,end);seen+=1
        if seen>512:raise ValueError('RAW4.00 range record budget exceeded.')
        if kind==10:
            # A range text record is not necessarily inert: OPTICS_V5, for
            # example, is different. Recognize one evidenced acquisition field.
            if (discriminator or not 36<size<=100 or b[p+8:p+36]!=b'\0'*4+b'PSD_DISCRIM'.ljust(24,b'\0')):
                raise ValueError('Unsupported or repeated RAW4.00 range text field; no spectrum emitted.')
            value=b[p+36:p+size];number=rb'(?:0|[1-9][0-9]*)\.[0-9]+'
            if not re.fullmatch(number+b';'+number,value):
                raise ValueError('Unsupported PSD_DISCRIM decimal pair.')
            low,high=map(float,value.split(b';'))
            if not (math.isfinite(low) and math.isfinite(high) and low<high):
                raise ValueError('PSD_DISCRIM must be a finite ascending pair.')
            discriminator={'range_psd_discriminator':{
                'byte_offset':p,'byte_count':size,
                'use':'acquisition setting, not an axis, ordinate, scale factor or post-acquisition correction'}}
        elif kind not in (40,50,110):
            raise ValueError(f'Unsupported RAW4.00 range record type {kind} ({size} bytes).')
        if kind==50:
            if size<64:raise ValueError('Truncated RAW4.00 drive.')
            if _label(b,p+12)=='2Theta':angles.append((p+56,_d(b,p+56)))
        p+=size
    if not angles or not all(math.isfinite(v) and abs(v-start)<=1e-6 for _,v in angles):
        raise ValueError('RAW4.00 needs a declared 2Theta drive consistent with the scan start.')
    return (r,p,n,stride,start,step,mode,
            dict(version='RAW4.00',axis_evidence='coupled scan and corroborating 2Theta drive positions',
                 start_byte_offset=r+72,step_byte_offset=r+80,two_theta_drive_offsets=[i for i,_ in angles],
                 extra_header_bytes=end-(r+160),**discriminator))

def read(path):
    path=Path(path)
    if path.suffix.lower()!='.raw':raise ValueError(HELP)
    with path.open('rb') as f:b=f.read(MAX_BYTES+1)
    if len(b)>MAX_BYTES or b[:8]not in (b'RAW1.01\0',b'RAW4.00\0'):
        raise ValueError('Expected a bounded Bruker RAW1.01 or RAW4.00 binary, not a renamed table or another RAW format.')
    r,p,n,stride,start,step,mode,ver=(_v3 if b.startswith(b'RAW1') else _v4)(b)
    if not 2<=n<=50_000 or p+n*stride!=len(b):
        raise ValueError('Need exactly one complete range (2–50,000 points); missing, trailing or other range data refused.')
    if not math.isfinite(step) or step==0 or not math.isfinite(start):
        raise ValueError('Invalid RAW range coordinate declaration.')
    ys=[struct.unpack_from('<f',b,p+i*stride)[0] for i in range(n)]
    xs=[start+i*step for i in range(n)]
    if not all(map(math.isfinite,ys)) or not all(map(math.isfinite,xs)) or len(set(xs))!=n:
        raise ValueError('Nonfinite intensity or ambiguous linear grid; no automatic repair.')
    info=dict(mode='bruker_raw_pattern',file=path.name,source_sha256=sha256(b).hexdigest(),
              **ver,scan_mode=mode,range_byte_offset=r,primary_byte_offset=p,primary_byte_count=n*stride,
              data_range_sha256=sha256(memoryview(b)[p:p+n*stride]).hexdigest(),
              record_bytes=stride,uninterpreted_bytes_per_record=stride-4,points=n,x_first=start,x_last=xs[-1],
              x_step=step,x_label='2θ (°)',y_label='Intensity (source units unspecified)',
              source_order='descending' if step<0 else 'ascending',
              x_mapping='source range start and step: x[i] = start + i * step, degrees; not independently measured x per point',
              y_mapping='source range data: leading little-endian float32 at primary_byte_offset + i * record_bytes, zero-based',
              intensity_unit='not established by this reader; no counts/s conversion or normalization',
              transformations='none; no peak selection, phase identification, sorting or companion-file read')
    return info,list(zip(xs,ys))

def inspect(request,paths):
    if len(paths)!=1 or not _scope(request):return {},HELP
    try:return read(paths[0])[0],None
    except (OSError,ValueError,struct.error) as e:return {},str(e)

def build(request,frozen,dest,expected):
    if not _scope(request) or len(frozen)!=1 or dest.suffix.lower()!='.pptx':raise ValueError(HELP)
    path,digest=next(iter(frozen.items()));info,rows=read(path)
    if info!=expected or info['source_sha256']!=digest:raise ValueError('Frozen RAW input changed.')
    from tabular_slide import build_sampled_line
    return build_sampled_line(path,digest,dest,info,rows,title='Diffraction pattern',
                              chart_name='Bruker RAW scan',mode='native_bruker_raw_chart')
