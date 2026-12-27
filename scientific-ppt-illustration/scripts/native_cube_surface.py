# SPDX-License-Identifier: MIT
"""Connect an original scalar Cube to bounded, fixed-view native PowerPoint faces.

No data resampling or implicit choice of a scientific isovalue. This adapter
only binds the existing Cube reader, tetrahedron extractor and mesh compiler.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

_NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
_LEVEL = re.compile(r'(?:等值面阈值|等值面值|等值面|等值|阈值|iso(?:surface)?[ _-]?level|isovalue|level|threshold)\s*(?:分别为|设为|设置为|取值|取|为|at|of|[=:：])?\s*(±|\+/-|正负)?\s*(' + _NUMBER + r')(?![A-Za-z0-9_.])', re.I)
_SIGNED = re.compile(r'(?:±|\+/-|正负)\s*(' + _NUMBER + r')(?![A-Za-z0-9_.])')
_NATIVE = r'(?:原生|native|逐面(?:编辑|修改)|可编辑(?:的)?(?:面片|三角形))'
_VOLUME = r'(?:\bcube\b|gaussian\s*cube|\.cub\b|等值面|isosurface)'
_NEG = r'(?:不要|不用|无需|不要用|禁止|别|不做|不生成|不使用|不需要|without|not|no)\s*'
_RENDER = r'(?:rendered|hybrid|混合(?:模式|交付|图)|栅格(?:化|图)|渲染(?:成|为)?(?:一张)?(?:PNG|图像|位图)|只要\s*PNG)'

def native_request(request):
    """Only select this bridge for affirmative native field geometry."""
    q = request.casefold().replace('−','-')
    if re.search(r'只(?:看|分析|检查|解释)|仅(?:看|分析|检查|解释)|read.only|inspect only|do not (?:create|render|generate)|不要(?:出图|绘图|创建)',q):
        return False
    return bool(re.search(_VOLUME, q, re.I) and re.search(_NATIVE, q, re.I)
                and not re.search(_NEG + _NATIVE, q, re.I)
                and not re.search(_RENDER, re.sub(_NEG + _RENDER, '', q, flags=re.I), re.I)
                and not re.search(r'参考图|截图|只读|仅检查|不要(?:生成|绘制|画)|do not (?:build|draw)', q, re.I))

_SCALAR_UNIT = r'(?:a\.u\.|e(?:lectron(?:s)?)?\s*/\s*(?:Å|angstrom|bohr)(?:\^?3|³)|(?:Å|angstrom|bohr)(?:\^?-3|⁻³))(?![A-Za-z0-9/])'
_MORE = r'\s*(?:'+_SCALAR_UNIT+r'\s*)?(、|[,，]|and\b|以及|和|与|及|&|至|到|to\b|[~～–/])\s*'
_NEXT_LEVEL = re.compile(_MORE+r'('+_NUMBER+r')(?![A-Za-z0-9_.])',re.I)
_NUMERIC_TAIL = re.compile(_MORE+r'(?=[+-]?(?:\d|[.]\d)|±)',re.I)


def _levels(request):
    """Only opposite explicitly signed numbers with exactly equal magnitude define one pair."""
    from decimal import Decimal
    request=request.replace('−','-')
    matches=list(_LEVEL.finditer(request))
    positive_text=re.sub(_NEG+r'(?:正负(?:双)?等值面|positive and negative isosurfaces)','',request,flags=re.I)
    symmetric=bool(re.search(r'正负(?:双)?等值面|(?:正、负|正负两(?:个|种))等值面|positive and negative isosurfaces',positive_text,re.I))
    hits=set();ends=[]
    for m in matches:
        ends.append(m.end())
        pair=_NEXT_LEVEL.match(request,m.end())
        if pair:
            left,right=m[2],pair[2]
            if re.search(r'(?:只(?:画|取|保留)|不(?:画|取|保留)|only|omit|exclude)\s*(?:正(?:面|值|等值面)|负(?:面|值|等值面)|positive|negative)',request,re.I):
                raise ValueError('A two-level pair conflicts with a one-sign selection')
            if (pair[1].casefold() not in ('、',',','，','and','以及','和','与','及','&') or m[1] or {left[:1],right[:1]}!={'+','-'}
                    or Decimal(left).is_zero() or Decimal(left).copy_abs()!=Decimal(right).copy_abs()
                    or _NUMERIC_TAIL.match(request,pair.end())):
                raise ValueError('List/range of levels is not a single level or one symmetric magnitude')
            hits.add(('magnitude',abs(float(left))));ends.append(pair.end())
        else:
            if '分别为' in m[0] or _NUMERIC_TAIL.match(request,m.end()):
                raise ValueError('Give a complete pair of symmetric signed levels, not an unresolved list')
            hits.add(('magnitude' if m[1] or symmetric else 'level',float(m[2])))
    for m in _SIGNED.finditer(request):
        hits.add(('magnitude',float(m[1])));ends.append(m.end())
    if len(hits)>1:raise ValueError('Conflicting or multiple isovalues: supply one level or one symmetric +/- magnitude')
    return dict(hits),ends


def request_level(request):
    return _levels(request)[0]


def request_options(request):
    """Presentation choices and declared units; never derive scalar units from a filename."""
    cfg,ends = _levels(request)
    q = request.replace('−','-')
    for key, term in (('azimuth',r'方位角|azimuth'),('elevation',r'仰角|俯仰角|elevation'),
                      ('max_faces',r'最大面数|面片预算|max_faces')):
        matches = re.findall(r'(?:'+term+r')\s*(?:为|是|[=:：])?\s*('+_NUMBER+r')(?![A-Za-z0-9_.])',q,re.I)
        if matches:
            values={float(v) for v in matches}
            if len(values)!=1: raise ValueError('Conflicting '+key)
            val=values.pop()
            cfg[key]=int(val) if key=='max_faces' and val.is_integer() else val
    for key, term in (('length_unit',r'长度单位|坐标单位|length_unit'),('scalar_unit',r'标量单位|scalar_unit')):
        vals = re.findall(r'(?:'+term+r')\s*(?:为|是|[=:：])?\s*[“"]?([^\s,，;；。”"]+)',q,re.I)
        if len(set(vals))>1: raise ValueError('Conflicting '+key)
        if vals:
            val=vals[0]
            if key=='length_unit': val={'å':'angstrom','埃':'angstrom','ångström':'angstrom'}.get(val.casefold(),val.casefold())
            cfg[key]=val
    # An adjoining explicit numerical unit is a label on the unchanged
    # source values, never permission to rescale density or reinterpret phase.
    units=set()
    for end in ends:
        u=re.match(r'\s*('+_SCALAR_UNIT+r')',q[end:],re.I)
        if u: units.add(u[1])
    if units:
        if 'scalar_unit' in cfg: units.add(cfg['scalar_unit'])
        if len(units)>1: raise ValueError('Conflicting scalar units; specify a single unconverted source label')
        cfg['scalar_unit']=units.pop()
    return cfg

def _number(value, name):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError(name + ' must be a finite number')
    return float(value)

def source_options(request, options, expected_sha256):
    """Merge source-bound options without reading or extracting the scalar field."""
    opts = {} if options is None else options
    allowed = {'source_sha256','level','magnitude','length_unit','scalar_unit','max_faces','azimuth','elevation','colors','inside'}
    if not isinstance(opts,dict) or set(opts)-allowed:
        raise ValueError('Unknown or malformed native Cube options')
    if options is not None and opts.get('source_sha256') != expected_sha256:
        raise ValueError('Native Cube options must bind the exact SHA-256 of the supplied Cube')
    parsed = request_options(request)
    if (set(parsed)&set(opts) and any(opts[k]!=v for k,v in parsed.items() if k in opts)):
        raise ValueError('Requested level, units or display choices and supplied options disagree')
    cfg = {**opts,**parsed}
    if ('level' in cfg) == ('magnitude' in cfg):
        raise ValueError('Supply exactly one explicit level, or magnitude for symmetric +/− levels, in original scalar units')
    signed = 'magnitude' in cfg
    key = 'magnitude' if signed else 'level'
    level = _number(cfg[key],key)
    if signed and (level<=0 or 'inside' in cfg):
        raise ValueError('Signed surfaces need positive magnitude and use high/low inside, respectively')
    inside = cfg.get('inside','low' if level < 0 else 'high')
    if inside not in ('high','low'):
        raise ValueError('inside must be high or low')
    ceiling = cfg.get('max_faces',4000)
    if type(ceiling) is not int or not 1<=ceiling<=10000:
        raise ValueError('max_faces must be in [1,10000]; visible native paths also have a separate 5000-shape ceiling')
    colors = cfg.get('colors',['BB6B51','527D9A'] if signed else ['527D9A'])
    if not isinstance(colors,list) or len(colors)!=(2 if signed else 1) or not all(
            isinstance(c,str) and re.fullmatch('[0-9a-fA-F]{6}',c) for c in colors):
        raise ValueError('Specify one opaque RGB per requested surface (positive then negative if signed)')
    return {**cfg, key:level, "inside":inside, "max_faces":ceiling, "colors":colors}


def build(source, destination, request, *, expected_sha256, options=None):
    from cube_data import read_cube
    from volume_geometry import extract_isosurface, extract_signed_isosurfaces
    from spatial_geometry import Camera
    from scene_delivery import compile_scene_ir

    source, destination = Path(source), Path(destination)
    if source.suffix.lower() not in {'.cube','.cub'}:
        raise ValueError('Native volume reconstruction requires the actual .cube/.cub file, not a picture or rendered-scene JSON')
    if destination.suffix and destination.suffix.lower() != '.pptx':
        raise ValueError('Supply a new .pptx file or an output directory')
    cfg = source_options(request, options, expected_sha256)
    signed = 'magnitude' in cfg
    key = 'magnitude' if signed else 'level'
    level, inside, ceiling, colors = cfg[key], cfg['inside'], cfg['max_faces'], cfg['colors']
    cam = Camera(azimuth=_number(cfg.get('azimuth',35),'azimuth'),elevation=_number(cfg.get('elevation',25),'elevation'))
    cube = read_cube(source,scalar_unit=cfg.get('scalar_unit'),length_unit=cfg.get('length_unit'))
    if cube.source_sha256 != expected_sha256:
        raise ValueError('Cube changed after freezing its source')
    if signed:
        pair = extract_signed_isosurfaces(cube,level,max_faces=ceiling,max_vertices=3*ceiling)
        named = [('positive',pair.positive),('negative',pair.negative)]
    else:
        named = [('level',extract_isosurface(cube,level,high_inside=inside=='high',max_faces=ceiling,max_vertices=3*ceiling))]
    layers, surfaces = [],[]
    for (name,mesh), color in zip(named,colors):
        layers.append({'name':name,'fill':color,'vertices':[list(v) for v in mesh.vertices], 'faces':[list(f) for f in mesh.faces]})
        surfaces.append({k:mesh.metadata[k] for k in ('level','inside','boundary_status','boundary_edges','method')} |
                        {'name':name,'color':color,'faces':len(mesh.faces),'vertices':len(mesh.vertices)})
    # Orthographic fit changes display coordinates only; never move scientific vertices.
    views = [[cam.coordinates(v) for v in mesh.vertices] for _,mesh in named]
    xy = [v[:2] for layer in views for v in layer]
    xmin,ymin = map(min,zip(*xy)); xmax,ymax = map(max,zip(*xy))
    if xmax<=xmin or ymax<=ymin:
        raise ValueError('Isosurface is edge-on in the requested view; select another camera')
    w,h = 720,500
    scale = min((w-64)/(xmax-xmin),(h-64)/(ymax-ymin))
    camera = {'projection':'orthographic','azimuth':cam.azimuth,'elevation':cam.elevation,'scale':scale,
              'origin':[w/2-.5*(xmin+xmax)*scale,h/2-.5*(ymin+ymax)*scale]}
    md = {'source_file':source.name, 'source_sha256':cube.source_sha256,'source_units':cube.source_units,
          'unit_interpretation':cube.unit_interpretation, 'world_length_unit':'angstrom','scalar_unit':cube.scalar_unit,
          'scalar_conversion':'none','dataset_ids':list(cube.dataset_ids),'counts':list(cube.counts),
          'grid_vectors_angstrom':cube.grid_vectors,'origin_angstrom':cube.origin,'scalar_range':[min(cube.values),max(cube.values)],
          'surfaces':surfaces,'max_faces':ceiling,'projection':camera,'delivery_mode':'Native',
          'boundary':'Fixed-view projected editable faces, not an interactive 3D solid. Face ordering uses shared mean depth; no transparency or intersection solver. Scalar sign alone does not identify charge or orbital phase.'}
    scene = {'schema_version':1,'page':{'width':w,'height':h},'objects':[
        {'type':'mesh_scene','id':'cube-surface','geometry':{'layers':layers,'camera':camera,'seam_width':0.32},
         'metadata':md}]}
    if any(m.metadata['boundary_status']=='truncated_at_volume_boundary' for _,m in named):
        # A sampling-window cut is an open sheet, not a closed envelope. Its
        # back can be in full view. Do not cap it or let the two signs mask each
        # other by centroid. Reuse the bounded depth proof, keeping original faces.
        from mesh_visibility import VisibilityBudget
        cap = VisibilityBudget().max_faces
        if sum(len(m.faces) for _,m in named) > cap:
            raise ValueError(f'Open native Cube sheets exceed the {cap}-input-face depth-verification budget; '
                             'no geometry was removed and no file was written')
        g = scene['objects'][0]['geometry']
        g.update(cull_backfaces=False, seam_width=0, depth_order='whole_face_overlap')
        md.update(depth_order='whole_face_overlap', depth_verification_face_limit=cap, boundary=(
            'Opaque two-sided fixed-view source faces; positive-area overlaps ordered by affine depth. '
            'No caps, transparency or interactive solid. Crossing/cyclic/uncertain order or budget overflow '
            'is refused rather than flattened. Scalar sign alone has no assigned physical meaning.'))
    elif signed:
        # Separation on a screen axis, or strict separation along camera depth,
        # makes a reversed *cross-sign* overlap impossible in face interiors.
        # This cheap sufficient test certifies neither same-layer shading nor seams.
        boxes = [[(min(col),max(col)) for col in zip(*layer)] for layer in views]
        separated = any(hi_a < lo_b or hi_b < lo_a
                        for (lo_a,hi_a),(lo_b,hi_b) in zip(*boxes))
        if separated:
            md['cross_sign_depth'] = 'separate_camera_extents'
        else:
            from mesh_visibility import VisibilityBudget
            cap = VisibilityBudget().max_faces
            reason = None
            if sum(len(m.faces) for _,m in named) > cap:
                reason = f'more than {cap} input faces'
            else:
                try:
                    from shapely import set_precision, union_all  # bounded visibility backend
                except ImportError:
                    reason = 'optional Shapely 2 geometry backend unavailable'
            if reason:
                # Preserve the existing native draft for large/optional-backend
                # workflows, but do not pass it off as depth-checked in --brief.
                warning = f'Closed signed layer extents overlap; {reason}. Mean face depth can show the wrong sign. 正负面的遮挡顺序未经验证；请对照原始 Cube 后再使用。'
                md.update(cross_sign_depth='unverified', visual_validation='depth_not_verified',
                          review_required=[warning], boundary=md['boundary']+' '+warning)
            else:
                scene['objects'][0]['geometry'].update(depth_order='culled_whole_face_overlap',cull_backfaces=True)
                md.update(cross_sign_depth='bounded_whole_face_order',depth_verification_face_limit=cap,
                          boundary='Closed signed native faces: rear faces culled, overlapping face interiors ordered by affine depth within the visibility kernel tolerances at this fixed view. Original same-color face seams retained; not pixel or host validation. Inconclusive, crossing or cyclic order is refused. Scalar sign alone has no assigned physical meaning.')
    target,report = compile_scene_ir(scene,destination)
    report["scene_sha256"] = report["source_sha256"]
    report.update(md)
    return target,report
