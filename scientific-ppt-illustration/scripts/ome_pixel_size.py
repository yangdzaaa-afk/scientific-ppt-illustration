# SPDX-License-Identifier: MIT
"""A bounded OME 2016-06 physical pitch for *this* local, upright, single TIFF raster.
Never select the first measurement from a stack, another image, file or level.
"""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import re

NS='http://www.openmicroscopy.org/Schemas/OME/2016-06'
Q='{'+NS+'}';MAX_XML=256*1024
FACTORS={'m':10**9,'cm':10**7,'mm':10**6,'µm':1000,'nm':1,'pm':Fraction(1,1000),'Å':Fraction(1,10)}
SIGNED_DECIMAL=re.compile(r'\+?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,2})?\Z')
ORDERS={'XYZCT','XYZTC','XYCZT','XYCTZ','XYTCZ','XYTZC'}


def error(s):
    raise ValueError('OME-TIFF: '+s)


def nat(el,key,default=None):
    v=el.get(key,default)
    if not isinstance(v,str) or not re.fullmatch(r'\d{1,10}',v):error('missing or invalid integer '+key)
    return int(v)


def unique(el,tag):
    rows=el.findall(Q+tag)
    if len(rows)!=1:error('need exactly one direct '+tag+'; no first-image or channel guess')
    return rows[0]


def read_pitch(im):
    if im.format!='TIFF':return None
    tags=im.tag_v2;desc=tags.get(270)
    if not isinstance(desc,(str,bytes)):return None
    # Pillow reads TIFF ASCII tags as Latin-1 (byte-preserving). OME defines UTF-8.
    # Recover the stored bytes before interpreting a micro sign or XML character reference.
    probe=desc[:MAX_XML] if isinstance(desc,str) else desc[:MAX_XML].decode('latin-1')
    if not (re.search(r'<(?:[\w.-]+:)?OME(?=[\s/>])',probe) or 'openmicroscopy.org/Schemas/OME/' in probe):
        if len(desc)>MAX_XML and (str(getattr(im,'filename','')).lower().endswith(('.ome.tif','.ome.tiff')) or probe.lstrip().startswith('<?xml')):
            error('ImageDescription exceeds bounded OME read')
        return None
    if len(desc)>MAX_XML or tags.tagtype.get(270)!=2:error('unsupported ImageDescription size or TIFF tag type')
    raw=desc.encode('latin-1') if isinstance(desc,str) else desc
    try:raw.decode('utf-8-sig')
    except UnicodeError:error('ImageDescription is not UTF-8')
    enc=re.match(br'(?:\xef\xbb\xbf)?\s*<\?xml\s+[^?]*\bencoding\s*=\s*["\']([^"\']+)',raw,re.I)
    if enc and enc[1].lower() not in (b'utf-8',b'utf8'):error('unsupported XML encoding declaration')
    from lxml import etree as E
    try:
        r=E.fromstring(raw,E.XMLParser(resolve_entities=False,load_dtd=False,no_network=True,huge_tree=False))
    except E.XMLSyntaxError:error('malformed ImageDescription')
    if r.getroottree().docinfo.doctype or r.tag!=Q+'OME' or sum(1 for _ in r.iter())>4096:
        error('only bounded OME 2016-06 metadata without external declarations is supported')
    if (r.find(Q+'BinaryOnly') is not None or tags.get(330) is not None or int(tags.get(254,0))!=0 or int(tags.get(255,1))!=1):
        error('external metadata, reduced/masked image or pyramid/SubIFD is not one verified full-resolution display field')
    image=unique(r,'Image');p=unique(image,'Pixels')
    for el in (image,p):
        if not el.get('ID') or len(el.get('ID'))>256:error('missing or overlong Image/Pixels ID')
    w,h,sc=(nat(p,k) for k in ('SizeX','SizeY','SizeC'))
    if ((w,h)!=im.size or nat(p,'SizeZ')!=1 or nat(p,'SizeT')!=1 or p.get('DimensionOrder') not in ORDERS
            or p.get('Type')!='uint8' or not 1<=nat(p,'SignificantBits','8')<=8
            or im.n_frames!=1 or im.tell()!=0):error('size/type/plane does not identify this single 8-bit display raster')
    spp=int(tags.get(277,1));bits=tags.get(258,(8,));bits=(bits,) if type(bits) is int else tuple(bits)
    fmt=tags.get(339,(1,)*spp);fmt=(fmt,) if type(fmt) is int else tuple(fmt)
    photo=int(tags.get(262,-1))
    if (spp!=sc or (im.mode,spp,photo) not in {('L',1,0),('L',1,1),('P',1,3),('RGB',3,2)}
            or bits!=(8,)*spp or fmt!=(1,)*spp):
        error('TIFF samples or bits disagree with declared channels')
    channels=p.findall(Q+'Channel')
    if len(channels)>1 or (channels and nat(channels[0],'SamplesPerPixel','1')!=spp) or (spp>1 and not channels):
        error('only one scalar or one packed RGB channel is supported')
    if p.get('Interleaved') is not None:
        value=p.get('Interleaved')
        if value not in ('true','false','1','0') or (spp>1 and (value in ('true','1'))!=(int(tags.get(284,1))==1)):
            error('interleaving disagrees with the local TIFF sample layout')
    if p.find(Q+'BinData') is not None or p.find(Q+'MetadataOnly') is not None:error('pixel storage is not the local TIFF plane')
    t=unique(p,'TiffData')
    if set(t.attrib)-{'IFD','FirstZ','FirstC','FirstT','PlaneCount'} or any(nat(t,k,'0') for k in ('IFD','FirstZ','FirstC','FirstT')) or nat(t,'PlaneCount','1')!=1:
        error('TiffData does not bind the only local IFD and Z/C/T plane')
    children=[e for e in t if isinstance(e.tag,str)]
    if children:
        u=children[0];ident=(u.text or '').strip()
        if (len(children)!=1 or u.tag!=Q+'UUID' or len(u) or set(u.attrib)-{'FileName'} or
                not re.fullmatch(r'urn:uuid:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',ident) or
                (r.get('UUID') or '').lower()!=ident.lower() or
                ('FileName' in u.attrib and u.get('FileName')!=Path(im.filename).name)):
            error('TiffData UUID or filename does not identify this local source')
    planes=p.findall(Q+'Plane')
    if len(planes)>1 or any(nat(e,k)!=0 for e in planes for k in ('TheZ','TheC','TheT')):error('unexpected Z/C/T Plane index')
    if not any(k in p.attrib for k in ('PhysicalSizeX','PhysicalSizeY','PhysicalSizeXUnit','PhysicalSizeYUnit')):return None
    values=[];axes={}
    for axis in 'XY':
        k='PhysicalSize'+axis;v=p.get(k);u=p.get(k+'Unit','µm')
        if not isinstance(v,str) or len(v)>64 or not SIGNED_DECIMAL.fullmatch(v) or u not in FACTORS:error('both physical XY sizes need finite numbers and supported OME length units')
        n=Fraction(v)*FACTORS[u]
        if not Fraction(1,10**7)<=n<=10**10:error('nonpositive or out-of-range physical pixel size')
        values.append(n);axes[axis]={'value':v,'unit':u,'unit_source':'explicit' if k+'Unit' in p.attrib else 'OME 2016-06 default'}
    if values[0]!=values[1]:error('anisotropic physical XY pixels: do not average or borrow one axis for this isotropic figure')
    return {'kind':'OME_XML_2016_06','step_nm':float(values[0]),'source_size_px':[w,h],'tiff_tag':270,
            'image_id':image.get('ID'),'pixels_id':p.get('ID'),'ifd':0,'samples_per_pixel':spp,
            'description_sha256':sha256(raw).hexdigest(),'physical_xy':axes,
            'axis':'file-declared isotropic X/Y pitch; local raster checked, physical calibration not independently measured'}
