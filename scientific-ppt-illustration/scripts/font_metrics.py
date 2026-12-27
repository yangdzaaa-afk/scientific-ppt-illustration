# SPDX-License-Identifier: MIT
"""Measured FreeType text extents, explicit font identity and native calibration.

Logical page px use Canvas's 10160 EMU unit (one px = .8 typographic pt).
Pillow metrics are NOT PowerPoint glyph measurements. No implicit font fallback,
line wrapping, bidi, script shaping, or installed-font substitution is inferred.
"""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from math import ceil, isfinite
from pathlib import Path
import struct
import os
import sys
import re
import unicodedata

if os.name == 'nt':
    DEFAULT_ROOTS = (str(Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'),
                     str(Path(os.environ.get('LOCALAPPDATA', Path.home()/'AppData/Local'))/'Microsoft/Windows/Fonts'))
elif sys.platform == "darwin":
    DEFAULT_ROOTS=('/System/Library/Fonts','/Library/Fonts',str(Path.home()/'Library/Fonts'))
else:
    DEFAULT_ROOTS=('/usr/share/fonts','/usr/local/share/fonts',str(Path.home()/'.fonts'),
                   str(Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))/'fonts'))


@dataclass(frozen=True)
class FontFace:
    path: str
    family: str
    style: str
    index: int = 0
    requested_family: str = ''
    fallback: bool = False


@dataclass(frozen=True)
class TextRun:
    text: str
    scale: float = 1.0
    baseline_shift: float = 0.0  # positive down, in nominal em units
    direction: str|None = None  # explicit when text needs bidi/script shaping
    language: str|None = None   # BCP-47 language tag for RAQM substitutions


@dataclass(frozen=True)
class MeasuredRun:
    text: str
    line: int
    origin: tuple
    size: float
    advance: float
    ink_bounds: tuple
    scale: float
    baseline_shift: float
    font: FontFace


@dataclass(frozen=True)
class TextMetrics:
    font: FontFace
    font_sha256: str
    font_files: tuple
    size: float
    units: str
    ascent: float
    descent: float
    line_height: float
    line_advances: tuple
    glyph_advances: tuple  # isolated character advances, not contextual summands
    ink_bounds: tuple
    text_bounds: tuple
    box_size: tuple
    padding: tuple
    runs: tuple
    source: str
    measurement_resolution: float
    layout_margin: float
    confidence: str


def _positive(value,name,low=0,high=2000):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value) or not low<value<=high:
        raise ValueError(f'{name} must be finite in ({low},{high}]')
    return float(value)


def _nonnegative(value,name,high=2000):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value) or not 0<=value<=high:
        raise ValueError(f'{name} must be finite in [0,{high}]')
    return float(value)


def _pillow():
    try:
        from PIL import ImageFont
        return ImageFont
    except ImportError as error:
        raise ImportError('font_metrics requires optional Pillow FreeType') from error


def font_face(path, *, index=0, requested_family='', fallback=False):
    path=Path(path).expanduser().resolve()
    if not path.is_file() or path.suffix.lower() not in ('.ttf','.ttc','.otf'):
        raise ValueError('font file must be an existing TTF/TTC/OTF')
    if path.stat().st_size>64*1024*1024:
        raise ValueError('font file exceeds 64 MiB font budget')
    if isinstance(index,bool) or not isinstance(index,int) or not 0<=index<256:
        raise ValueError('font face index must be in [0,255]')
    try:
        font=_pillow().truetype(str(path),16,index=index,layout_engine=_pillow().Layout.BASIC)
        family,style=font.getname()
    except (OSError,ValueError) as error:
        raise ValueError('font face cannot be loaded by FreeType') from error
    return FontFace(str(path),family,style,index,requested_family or family,bool(fallback))


def available_fonts(*,roots=DEFAULT_ROOTS,max_files=1000):
    """List usable individual faces, including styles grouped in TTC files.
    Enumeration stops with an error at the file budget, never silently truncates.
    """
    if isinstance(max_files,bool) or not isinstance(max_files,int) or not 1<=max_files<=5000:
        raise ValueError('max_files must be an integer in [1,5000]')
    faces=[];count=0
    for root in roots:
        directory=Path(root).expanduser()
        if not directory.is_dir():continue
        for path in sorted(directory.rglob('*')):
            if path.suffix.lower() not in ('.ttf','.ttc','.otf') or not path.is_file():continue
            count+=1
            if count>max_files:raise ValueError('font enumeration budget exceeded')
            total=1
            if path.suffix.lower()=='.ttc':
                try:
                    with path.open('rb') as stream:
                        header=stream.read(12)
                except OSError:continue
                if header[:4]==b'ttcf' and len(header)==12:
                    total=min(256,int.from_bytes(header[8:12],'big'))
            for index in range(total):
                try:faces.append(font_face(path,index=index))
                except (OSError,ValueError):continue
    return tuple(faces)


@lru_cache(maxsize=2)
def _installed_fonts(stamp):
    return available_fonts(max_files=5000)


class FontFamilyUnavailable(ValueError):
    """No exact requested family (or named fallback) matched the inventory."""


def resolve_font(family, *, fallback_families=(), roots=DEFAULT_ROOTS, style=None):
    """Exact family match; fallback requires an explicit ordered allowlist."""
    if not isinstance(family,str) or not family.strip():raise ValueError('font family must be nonempty text')
    if roots is DEFAULT_ROOTS:
        stamp=tuple(Path(r).stat().st_mtime_ns if Path(r).is_dir() else None for r in roots)
        faces=_installed_fonts(stamp)
    else:
        faces=available_fonts(roots=roots)
    for candidate in (family,*fallback_families):
        found=sorted((f for f in faces if f.family.casefold()==candidate.casefold()
                      and (style is None or f.style.casefold()==style.casefold())),
                     key=lambda f:(f.style.casefold() not in ('regular','w3','normal'),f.path))
        if found:
            f=found[0]
            return FontFace(f.path,f.family,f.style,f.index,family,candidate!=family)
    raise FontFamilyUnavailable('requested font family is unavailable; supply an explicit fallback family or font file')


@lru_cache(maxsize=12)
def _font_data(path,index,mtime_ns,size):
    """Read bounded SFNT directory/cmap (formats 4 and 12), without fontTools."""
    data=Path(path).read_bytes()
    def unpack(fmt,offset):
        try:return struct.unpack_from(fmt,data,offset)
        except struct.error as error:raise ValueError('malformed font table bounds') from error
    if data[:4]==b'ttcf':
        count=unpack('>I',8)[0]
        if index>=count:raise ValueError('TTC face index does not exist')
        offset=unpack('>I',12+4*index)[0]
    else:
        if index:raise ValueError('noncollection font has only face zero')
        offset=0
    count=unpack('>H',offset+4)[0]
    cmap=None
    for i in range(count):
        tag,_,position,length=unpack('>4sIII',offset+12+i*16)
        if position+length>len(data):raise ValueError('font table outside file')
        if tag==b'cmap':cmap=position
    if cmap is None:raise ValueError('font has no Unicode cmap')
    tables=[]
    for i in range(unpack('>H',cmap+2)[0]):
        platform,encoding,relative=unpack('>HHI',cmap+4+8*i)
        if platform not in (0,3) or (platform==3 and encoding not in (1,10)):continue
        pos=cmap+relative;kind=unpack('>H',pos)[0]
        if kind in (4,12):tables.append((kind,pos))
    if not tables:raise ValueError('font Unicode cmap format is unsupported')
    return data,tuple(tables),sha256(data).hexdigest()


def _has_glyph(data,tables,code):
    for kind,pos in tables:
        try:
            if kind==12:
                groups=struct.unpack_from('>I',data,pos+12)[0]
                lo,hi=0,groups
                while lo<hi:
                    mid=(lo+hi)//2
                    start,end,glyph=struct.unpack_from('>III',data,pos+16+12*mid)
                    if code<start:hi=mid
                    elif code>end:lo=mid+1
                    else:
                        if glyph+code-start:return True
                        break
            elif code<=65535:
                segments=struct.unpack_from('>H',data,pos+6)[0]//2
                end_pos=pos+14;start_pos=end_pos+2*segments+2
                delta_pos=start_pos+2*segments;range_pos=delta_pos+2*segments
                for i in range(segments):
                    end=struct.unpack_from('>H',data,end_pos+2*i)[0]
                    if code>end:continue
                    start=struct.unpack_from('>H',data,start_pos+2*i)[0]
                    if code<start:break
                    delta=struct.unpack_from('>h',data,delta_pos+2*i)[0]
                    r=struct.unpack_from('>H',data,range_pos+2*i)[0]
                    glyph=struct.unpack_from('>H',data,range_pos+2*i+r+2*(code-start))[0] if r else code
                    if glyph and (glyph+delta)&65535:return True
                    break
        except struct.error as error:raise ValueError('malformed font cmap') from error
    return False


def measure_text(text,face,*,fallback_faces=(),size=18,padding=(4,3,4,3),leading=1.15,
                 layout_margin=None,oversample=8,max_characters=2048,max_lines=32):
    """Measure horizontal glyph runs and explicitly shaped complex text.
    Explicit newline only; complex scripts require RAQM and per-run direction and
    language. Multi-font fallback inside one complex-script run, controls, emoji
    sequences and unsupported glyphs refuse instead of silently drawing tofu.
    TextRun em-scaled superscripts/subscripts are separate glyph runs. Cross-run
    kerning is not applied; advances are measured per complete run per line.
    """
    if not isinstance(face,FontFace):raise ValueError('face must be FontFace')
    size=_positive(size,'size (points)');size_px=size*1.25  # Canvas U=10160 EMU/logical px; 72 pt = 90 px
    leading=_positive(leading,'leading',.5,4)
    if oversample not in (4,8,16):raise ValueError('oversample must be 4,8,16')
    if not isinstance(padding,(tuple,list)) or len(padding)!=4:raise ValueError('padding requires left,top,right,bottom')
    padding=tuple(_nonnegative(v,'padding') for v in padding)
    margin=max(2,size_px*.12) if layout_margin is None else _positive(layout_margin,'layout_margin')
    runs=(TextRun(text),) if isinstance(text,str) else ((text,) if isinstance(text,TextRun) else tuple(text))
    if not runs or any(not isinstance(run,TextRun) or not isinstance(run.text,str) for run in runs):raise ValueError('text must be string or TextRuns')
    if not isinstance(max_characters,int) or not 1<=max_characters<=10000 or sum(len(r.text) for r in runs)>max_characters:
        raise ValueError('text character budget exceeded')
    raw=''.join(r.text for r in runs)
    if raw.count('\n')+1>max_lines or not 1<=max_lines<=128:raise ValueError('text line budget exceeded')
    for char in raw:
        code=ord(char)
        supported=(code<0x250 or 0x370<=code<=0x52f or 0x2000<=code<=0x206f or
                   0x2070<=code<=0x209f or
                   0x2100<=code<=0x22ff or 0x3000<=code<=0x30ff or 0x3400<=code<=0x9fff or
                   0xff00<=code<=0xffef or 0x590<=code<=0x8ff or 0x900<=code<=0x97f or 0xe00<=code<=0xe7f)
        if char=='\n':continue
        if not supported or unicodedata.category(char).startswith('C'):
            raise ValueError('unsupported script or control character')
    faces=(face,*tuple(fallback_faces))
    if any(not isinstance(item,FontFace) for item in faces):raise ValueError('fallback_faces must contain FontFace records')
    font_cache={};hashes={}
    for candidate in faces:
        path=Path(candidate.path);stat=path.stat()
        data,tables,digest=_font_data(candidate.path,candidate.index,stat.st_mtime_ns,stat.st_size)
        hashes[candidate.path]=digest
        font_cache[(candidate.path,candidate.index)]=(data,tables,{})
    def font_for(char):
        for candidate in faces:
            data,tables,has=font_cache[(candidate.path,candidate.index)]
            code=ord(char)
            if code not in has:has[code]=_has_glyph(data,tables,code)
            if has[code]:return candidate
        raise ValueError('no requested or explicit fallback font contains glyph '+repr(char))
    ImageFont=_pillow();nominal=ImageFont.truetype(face.path,size_px*oversample,index=face.index,layout_engine=ImageFont.Layout.BASIC)
    ascent,descent=(v/oversample for v in nominal.getmetrics());height=(ascent+descent)*leading
    line=0;x=0;measured=[];advances=[];glyphs=[];boxes=[]
    for run in runs:
        if run.direction not in (None,'ltr','rtl','ttb'):
            raise ValueError('text direction must be ltr, rtl, or ttb')
        if run.direction=='ttb':raise ValueError('vertical text metrics are unsupported')
        if run.language is not None and (not isinstance(run.language,str) or
                len(run.language)>35 or not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*',run.language)):
            raise ValueError('language must be a bounded BCP-47 string')
        complex_line=any(0x590<=ord(c)<=0x8ff or 0x900<=ord(c)<=0x97f or 0xe00<=ord(c)<=0xe7f or unicodedata.category(c).startswith('M') for c in run.text)
        use_raqm=complex_line or run.direction is not None or run.language is not None
        if use_raqm:
            from PIL import features
            if not features.check_feature('raqm'):
                raise ValueError('complex-script shaping requires Pillow built with RAQM')
            if complex_line and (run.direction is None or run.language is None):
                raise ValueError('complex-script TextRun requires explicit direction and BCP-47 language')
        scale=_positive(run.scale,'run scale',.1,4)
        if isinstance(run.baseline_shift,bool) or not isinstance(run.baseline_shift,(int,float)) or not isfinite(run.baseline_shift) or abs(run.baseline_shift)>2:
            raise ValueError('baseline_shift must be finite within two em')
        layout_engine=ImageFont.Layout.RAQM if use_raqm else ImageFont.Layout.BASIC
        chunks=run.text.split('\n')
        for i,chunk in enumerate(chunks):
            y=ascent+line*height+run.baseline_shift*size_px
            segments=[]
            for char in chunk:
                selected=font_for(char)
                if not segments or segments[-1][0]!=selected:segments.append((selected,char))
                else:segments[-1]=(selected,segments[-1][1]+char)
            if complex_line and len(segments)>1:
                raise ValueError('complex-script shaping across multiple fallback font files is unsupported')
            for selected,segment in segments:
                font=ImageFont.truetype(selected.path,size_px*scale*oversample,index=selected.index,layout_engine=layout_engine)
                kwargs={'direction':run.direction,'language':run.language} if use_raqm else {}
                advance=font.getlength(segment,**kwargs)/oversample
                box=tuple(v/oversample for v in font.getbbox(segment,anchor='ls',**kwargs))
                ink=(x+box[0],y+box[1],x+box[2],y+box[3])
                measured.append(MeasuredRun(segment,line,(x,y),size*scale,advance,ink,scale,run.baseline_shift,selected))
                if segment:boxes.append(ink)
                glyphs.extend((c,font.getlength(c)/oversample,selected.path) for c in segment)
                x+=advance
            if i<len(chunks)-1:advances.append(x);line+=1;x=0
    advances.append(x)
    ink=(min((b[0] for b in boxes),default=0),min((b[1] for b in boxes),default=0),
         max((b[2] for b in boxes),default=0),max((b[3] for b in boxes),default=0))
    bounds=(min(0,ink[0])-margin,min(0,ink[1])-margin,
            max(max(advances),ink[2])+margin,max(ascent+descent+line*height,ink[3])+margin)
    box_size=(ceil(bounds[2]-bounds[0]+padding[0]+padding[2]),ceil(bounds[3]-bounds[1]+padding[1]+padding[3]))
    font_files=tuple((candidate.path,hashes[candidate.path],candidate.family,candidate.style,
                      candidate.requested_family,candidate.fallback) for candidate in faces
                     if any(item.font.path==candidate.path for item in measured) or candidate==face)
    return TextMetrics(face,hashes[face.path],font_files,size,'Canvas logical px; 10160 EMU; .8 pt',ascent,descent,height,
                       tuple(advances),tuple(glyphs),ink,bounds,box_size,padding,tuple(measured),
                       'Pillow FreeType '+('RAQM '+str(tuple((r.direction,r.language) for r in runs)) if any(r.direction or r.language for r in runs) else 'BASIC')+'; explicit files/cmap; no PowerPoint calibration',
                       1/oversample,margin,'measured FreeType; layout margin is policy, not a PowerPoint confidence interval')
