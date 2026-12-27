# SPDX-License-Identifier: MIT
"""Explicit, bounded distance-based *display contacts* for a periodic cell.

Never infer chemical bond orders, valences, adsorbates or topology. A rendered
rod depicts only the selected geometric rule. Original coordinates are immutable.
"""
from __future__ import annotations

from itertools import product
from math import ceil, floor, fsum, hypot, prod, ulp
import re

_ZERO=(0,0,0)
_NUM=r'(?:\d+(?:\.\d*)?|\.\d+)'
_PAIR=re.compile(r'(?<![A-Za-z])([A-Z][a-z]?)\s*[-–—·]\s*([A-Z][a-z]?)\s*(?:示意连接|连接距离|距离|范围|[=:：])?\s*('+_NUM+r')\s*(?:[-–—~～]|到|至)\s*('+_NUM+r')\s*(Å|Å|埃|angstroms?|nm)(?![A-Za-z])')
_RADII=re.compile(r'(?:按|用|采用|使用)\s*(?:元素)?共价半径(?:之和|和|(?=的|近邻|自动连|连线|连接))(?:\s*(?:的|[x×*])?\s*('+_NUM+r')\s*倍?)?')
_HELP='For illustrative rods choose one rule: e.g. “Na–Cl 2.6–3.0 Å” or “按共价半径之和的 1.1 倍画示意连接”; choose “包含跨晶胞近邻” or “仅晶胞内”. Manual chemical assignments remain separate.'

def coordinate_source(path):
    from pathlib import Path
    path=Path(path)
    return path.name.upper() in {"POSCAR","CONTCAR"} or path.suffix.lower() in {".poscar",".vasp",".cif",".mcif"}

def wants_contacts(text):
    q=re.sub(r'(?:不用|不要|禁止|无需|不画|不做|别)\s*(?:再)?(?:画|绘制|生成|制作)?\s*(?:球棍(?:图|模型)?|ball.and.stick)', '',text,flags=re.I)
    q=re.sub(r"(?:no|without|not|do not (?:draw|make|create))\s+(?:an?\s+)?ball.and.stick",'',q,flags=re.I)
    return bool(re.search(r'球棍|ball.and.stick',q,re.I))

def _appearance(text):
    """Palette-only and display-index paint declarations, not a general style parser."""
    appearance = {}
    for part in re.split(r'[，,；;。!！?？]|(?<!\d)\.(?!\d)', text):
        clause = part.strip()
        if not re.search(r'配色|调色板|元素色|颜色|基色|着色|上色|改色|[红橙黄绿青蓝紫棕灰白黑铜粉银金]色|'
                         r'#[0-9a-f]{3,8}\b|\bRGB\s*\(|palette|colou?r|'
                         r'(?:Jmol|CPK|(?:不要|不用|禁止|别|without|not)\s*VESTA)\s*(?:风格|样式|style)',clause,re.I):
            continue
        palette = re.fullmatch(r'(?:请)?(?:使用|采用|用|按)\s*(Jmol|CPK|VESTA)\s*(?:元素)?配色'
                               r'|(?:use|using)\s+(Jmol|CPK|VESTA)\s+(?:element\s+)?palette', clause, re.I)
        if palette:
            key, value = 'element_palette', (palette[1] or palette[2]).lower()
        elif clause in ('保持默认配色', '不要改颜色', '不要改变原子颜色'):
            key, value = 'keep_default', True
        elif clause in ('保留按显示编号单独改原子基色', '支持按显示编号单独改原子基色'):
            key, value = 'portable_display_atom_paint', True
        else:
            raise ValueError('Specify one affirmative element palette in a separate clause, e.g. 使用 Jmol 元素配色 '
                             '(Jmol, CPK or VESTA; base colors only). For later edits say 保留按显示编号单独改原子基色; '
                             'a CIF site number is not a displayed atom number.')
        if key in appearance:
            raise ValueError('Duplicate or conflicting crystal contact appearance declarations')
        appearance[key] = value
    if appearance and re.search(r'是否|要不要|还是|或者|若|如果|除非|不确定|备选|[?？]|\b(?:if|unless|whether|either)\b', text, re.I):
        raise ValueError('An alternative, question or condition is not an affirmative palette/edit choice')
    if appearance.pop('keep_default', False) and 'element_palette' in appearance:
        raise ValueError('Default colors and a named replacement palette conflict')
    return appearance

def request_policy(text):
    # Projected native contacts cannot fulfill a request for an actual raster, live 3-D or bond analysis.
    # An explicitly named plane *normal* is a camera direction, not an extra plane to draw.
    from periodic_site_labels import requested as site_callouts_requested
    if site_callouts_requested(text):raise ValueError("Site-label callouts apply to periodic point-glyph diagrams, not occluded 3D sphere labels")
    from crystal_scene import split_indexed_view
    text,_=split_indexed_view(text)
    # An explicitly refused rendering mode is not a request for that mode.
    if re.search(r"只读|(?:仅|只)(?:检查|核对|分析|查看)|不要(?:生成|新建|创建|写入)(?:新的?)?(?:PPT|图稿)|read[- ]only|inspect only|do not (?:draw|create|generate|write)",text,re.I):
        raise ValueError("Read-only inspection is not permission to create a native ball-and-stick deck.")
    render=r'(?:PNG|位图|栅格图|Rendered|Hybrid|混合交付|可(?:自由)?旋转|交互式三维)'
    positive=re.sub(r'(?:不要|不用|禁止|无需|不需要|不做)\s*(?:渲染(?:成|为)?|输出|生成|导出)?\s*'+render,'',text,flags=re.I)
    if re.search(render,positive,re.I) or re.search(r'(?:不要|不用|禁止|无需)\s*(?:原生|native)',text,re.I):
        raise ValueError('Native display contacts are fixed-view editable shapes, not a rendered PNG, Hybrid panel or rotatable model; choose the intended delivery separately.')
    positive=re.sub(r'(?:不要|不用|禁止|无需|不必|不)\s*(?:标出|标注|测量|分析|确定|推断)\s*(?:全部|所有|实际|真实)?(?:键角|键长|配位数|键级)','',positive)
    if re.search(r'(?:标出|标注|测量|分析|确定|推断)\s*(?:全部|所有|实际|真实)?(?:键角|键长|配位数|键级)',positive):
        raise ValueError('Display contacts do not perform or label a bond-length, angle, valence or coordination analysis.')
    # A negated rule is never permission to create those contacts.
    if re.search(r'(?:不要|禁止|不用|不按|不使用)[^，。；,;]{0,18}(?:共价半径|[A-Z][a-z]?\s*[-–—·]\s*[A-Z][a-z]?)',text):
        raise ValueError('A distance rule is negated; specify only the affirmative display rule and bounds.')
    pairs={}
    for m in _PAIR.finditer(text):
        key=tuple(sorted(m.group(1,2)));scale=10 if m[5]=='nm' else 1.
        if key in pairs: raise ValueError('Repeated element-pair rule; '+_HELP)
        low,high=float(m[3])*scale,float(m[4])*scale
        if not (0<=low<high<=20):raise ValueError('Require 0 <= min < max <= 20 angstrom')
        pairs[key]=(low,high)
    # Never silently drop a second pair with a missing unit/range or silently
    # apply an all-element radii rule where a specific pair was requested.
    for m in re.finditer(r'(?<![A-Za-z])([A-Z][a-z]?)\s*[-–—·]\s*([A-Z][a-z]?)(?![A-Za-z])',text):
        pair=tuple(sorted(m.group(1,2)))
        if pair not in pairs or (_PAIR.match(text,m.start()) is None and re.match(r'\s*[:=：]?\s*[+.\d-]',text[m.end():])):
            raise ValueError('Each named element pair needs its own explicit distance range and angstrom/nm unit. '+_HELP)
    radii=list(_RADII.finditer(text))
    if len(radii)>1 or (pairs and radii):raise ValueError('Choose either pair ranges or one covalent-radius rule, not both.')
    if not (pairs or radii):return None
    if radii:
        if radii[0][1] is None and re.match(r'\s*(?:的|×|\*|x)\s*[^，。；,;]',text[radii[0].end():]):
            raise ValueError('Give an explicit numeric covalent radius multiplier, e.g. 1.1.')
        factor=float(radii[0][1] or 1)
        if not .2<=factor<=2:raise ValueError('Illustrative covalent-radius factor must be between 0.2 and 2.')
    else: factor=None
    if re.search(r'(?:判定|确定|计算|识别|推断|给出)(?:真实|所有|全部)?(?:化学键级|键序|价态|氧化态)',re.sub(r'(?:不要|不|无需|禁止)(?:判定|确定|计算|识别|推断|给出)', '', text)):
        raise ValueError('Geometric contacts cannot establish bond order, valence or oxidation state.')
    if re.search(r'仅沿.{0,8}(?:轴|方向)|不沿.{0,8}(?:轴|方向)',text):
        raise ValueError('Choose all periodic image directions or within-cell only; restricted-axis selection is not supported here.')
    outside=bool(re.search(r'包含跨晶胞|补齐跨晶胞|含跨界邻居|include periodic images',text,re.I))
    inside=bool(re.search(r'仅晶胞内|只画晶胞内|不跨晶胞|within cell only',text,re.I))
    if inside and outside: raise ValueError('Conflicting inside-only / periodic-image boundary choices')
    if re.search(r'(?<!不)(?:超胞|[2-9]\s*[×x]\s*\d\s*[×x]\s*\d)|miller|晶面|晶轴|晶胞(?:线框|边框|棱线)|配位多面体|透明',text,re.I):
        raise ValueError('Contact adapter draws one cell of atoms and rods; supercells/cell outlines/axes/Miller planes/polyhedra/transparency need a separate explicit scene.')
    return {'pairs':[[*p,*ranges] for p,ranges in sorted(pairs.items())], 'factor':factor,
            'boundary':'include_endpoints' if outside else 'within_cell',
            'boundary_source':'stated' if outside or inside else 'default: no image outside the displayed cell',
            **_appearance(text)}

def _contact_length(left, right, shift, vectors):
    """Use a relative vector, not the difference of absolute world positions.

    Summing the three fractional terms together makes the reversed translated
    contact the exact sign reversal. No coordinates in the source are changed.
    """
    f = tuple(fsum((b, -a, k)) for a, b, k in zip(left, right, shift))
    return hypot(*(fsum(v[axis] * x for v, x in zip(vectors, f)) for axis in range(3)))


def _in_distance_band(length, lo, hi):
    # Both endpoints are inclusive. Allow only local machine round-off (8 ULPs
    # at each respective boundary), NOT a modelling/measurement tolerance.
    return ((length >= lo or lo - length <= 8 * max(ulp(lo), ulp(length))) and
            (length <= hi or length - hi <= 8 * max(ulp(hi), ulp(length))))


def finite_contacts(structure,policy):
    """Complete spherical search in skew cells, not a fixed 3x3x3 image box.

    For a Cartesian vector d of norm <= r, its fractional component k is
    bounded by r * norm(reciprocal[k]) with reciprocal defined without 2*pi.
    """
    from structure_data import parse_xyz
    from structure_styles import _ase_elements
    structure.validate()
    sites=structure.sites;lat=structure.lattice_geometry
    if len(sites)>128:raise ValueError('At most 128 source sites; select a smaller explicit cell')
    if any(s.occupancy!=1. for s in sites):raise ValueError('Partial occupancy/disorder requires an explicitly resolved model')
    frac=[tuple(x-floor(x) for x in s.fractional) for s in sites]
    base_positions=[lat.world(f) for f in frac]
    factors=tuple(hypot(*v) for v in lat.reciprocal(two_pi=False))
    symbols={s.element for s in sites}
    if policy['factor'] is not None:
        table=_ase_elements()
        if any(e not in table or table[e]['atomic_number']>96 for e in symbols):
            raise ValueError('Covalent-radius estimate is missing for this element; specify pair distances instead of using an ASE placeholder.')
        radii={e:table[e]['covalent_radius'] for e in symbols}
        rules={tuple(sorted([a,b])):(0.,policy['factor']*(radii[a]+radii[b])) for a in symbols for b in symbols}
    else:
        radii={}
        if any(a not in symbols or b not in symbols for a,b,lo,hi in policy['pairs']):
            raise ValueError('A requested element pair is not in this structure')
        rules={(a,b):(lo,hi) for a,b,lo,hi in policy['pairs']}
    positions={(i,_ZERO):p for i,p in enumerate(base_positions)}
    edges={}; visits=0; missing_crossing=0
    for i,a in enumerate(sites):
        for j,b in enumerate(sites):
            r=rules.get(tuple(sorted([a.element,b.element])))
            if not r: continue
            lo,hi=r;delta=[y-x for x,y in zip(frac[i],frac[j])]
            eps=1e-10
            bounds=[range(ceil(-d-hi*f-eps),floor(-d+hi*f+eps)+1) for d,f in zip(delta,factors)]
            visits+=prod(len(v) for v in bounds)
            if visits>250_000:raise ValueError('Periodic image-search budget exceeded; reduce cutoff or use a smaller cell')
            for shift in product(*bounds):
                if i==j and shift==_ZERO:continue
                length=_contact_length(frac[i],frac[j],shift,structure.lattice)
                if length < 1.e-6: raise ValueError('Coincident sites/images: resolve the structure before drawing')
                if not _in_distance_band(length,lo,hi):continue
                if length<.1:raise ValueError('Sub-0.1 angstrom contact: review split sites or raise the minimum cutoff')
                if shift!=_ZERO and policy['boundary']=='within_cell':
                    missing_crossing+=1;continue
                a_ref=(i,_ZERO);b_ref=(j,shift);key=tuple(sorted([a_ref,b_ref]))
                if key in edges:continue
                if len(edges)>=256 or (b_ref not in positions and len(positions)>=128):raise ValueError('Native contact atom/rod budget exceeded')
                positions[b_ref]=lat.world(tuple(v+k for v,k in zip(frac[j],shift)));edges[key]=length
    if not edges:
        if missing_crossing:raise ValueError('All matching contacts cross the cell boundary; explicitly choose 包含跨晶胞近邻 to draw them.')
        raise ValueError('No distances match the declared display rule; no rods or PPTX written.')
    keys=list(positions);lookup={k:i+1 for i,k in enumerate(keys)}
    rows=[str(len(keys)),'Geometric display contacts only; source '+structure.source_sha256]
    for k in keys:
        rows.append(sites[k[0]].element+' '+' '.join(format(x,'.17g') for x in positions[k]))
    table=[{'a':lookup[a],'b':lookup[b],'order':1} for a,b in sorted(edges)]
    md={'source_sha256':structure.source_sha256,'source_file':structure.source_name.rsplit('/',1)[-1],
        'coordinate_unit':'angstrom','lattice_vectors':structure.lattice,'lattice_origin':structure.origin,
        'image_reference':'integer shifts relative to each source site wrapped into [0,1); original fractions retained',
        'source_sites':[[s.identity,s.element,list(s.fractional),list(frac[i])] for i,s in enumerate(sites)],
        'policy':policy, 'covalent_radii_angstrom':radii,
        'distance_comparison':'Inclusive endpoints, 8 local floating-point ULPs for rounding only; reported distances are not clamped.',
        'radius_source':'ASE 3.30.0 bundled covalent radii (H–Cm only)' if radii else None,
        'counts':{'source_sites':len(sites),'display_atoms':len(keys),'display_rods':len(table),'excluded_directed_boundary_hits':missing_crossing},
        'distance_rules_angstrom':[[*k,*r] for k,r in sorted(rules.items())],
        'cell_image_map':[[lookup[k],sites[k[0]].identity,list(k[1])] for k in keys],
        'contacts_angstrom':[[edge['a'],edge['b'],edges[k]] for edge,k in zip(table,sorted(edges))],
        'meaning':'Distance-selected display contacts, NOT assigned chemical bonds, coordination valence or bond orders. One strand per contact; neither a measured radius nor a connectivity proof.'}
    model=parse_xyz('\n'.join(rows)+'\n',bonds={'schema':'structure-bonds-v1','index_base':1,'bonds':table},length_unit='angstrom',
                    provenance=('Distance-selected illustrative contacts only; no chemical bond assignment.',structure.source_sha256))
    return model,md

def build_scene(structure,policy,*,camera=None):
    from ball_stick_scene import BallStickCamera
    from structure_styles import atom_displays
    model,md=finite_contacts(structure,policy)
    if policy.get('portable_display_atom_paint') is True:
        from sphere_portable import MAX_SPHERES
        if len(model.atoms)>MAX_SPHERES:
            raise ValueError(f'Portable paint supports at most {MAX_SPHERES} display atoms, including periodic images.')
    displays=atom_displays(model,'vesta')
    from crystal_scene import unpack_indexed_camera
    camera,indexed_view=unpack_indexed_camera(structure,camera)
    if indexed_view: md['indexed_view']=indexed_view
    if camera: az,el=camera['azimuth'],camera['elevation']
    else: az,el=35.,25.  # the established crystal_scene default; not fitted to chemical meaning
    if indexed_view:
        # Keep the signed lattice view's in-plane basis as well as its depth.
        from spatial_geometry import Camera
        view=BallStickCamera.from_spatial_camera(Camera(azimuth=az,elevation=el,scale=1))
    else:
        view=BallStickCamera(az,el,(0,0),1)
    xy=[view.project(a.position)[:2] for a in model.atoms]
    xmin=min(p[0]-d.radius for d,p in zip(displays,xy)); xmax=max(p[0]+d.radius for d,p in zip(displays,xy))
    ymin=min(p[1]-d.radius for d,p in zip(displays,xy)); ymax=max(p[1]+d.radius for d,p in zip(displays,xy))
    scale=min(648/(xmax-xmin),428/(ymax-ymin))
    c={'azimuth':az,'elevation':el,'scale':scale,'origin':[360-(xmax+xmin)*scale/2,250-(ymax+ymin)*scale/2]}
    if indexed_view:c['screen_y_sign']=view.screen_y_sign
    md['camera']=c;md['camera_source']='explicit' if camera else 'default fixed crystal view (35,25); source coordinates unmodified'
    scene={'schema_version':1,'page':{'width':720,'height':500},'metadata':{'display_contact_plan':md},
           'objects':[{'id':'distance-contacts','type':'ball_stick','geometry':{'structure':model.record(),'style':'vesta','chemistry':'none','camera':c},
                       'metadata':{k:v for k,v in md.items() if k not in ('contacts_angstrom','distance_rules_angstrom','source_sites')}}]}
    if 'element_palette' in policy:
        # Retain the established VESTA display envelope, rod settings and light.
        # Do not call atom_displays(model, requested_palette): it would resize the atoms.
        from dataclasses import asdict
        from structure_styles import atom_color, _ase_elements
        palette=policy['element_palette']
        elements=sorted({a.element for a in model.atoms})
        if palette not in ('jmol','cpk','vesta'):
            raise ValueError('Unknown contact palette')
        if palette != 'vesta' and not set(elements)<=_ase_elements().keys():
            raise ValueError('Selected element palette does not cover this structure; no implicit color fallback.')
        colors={e:atom_color(e,palette) for e in elements}
        scene['objects'][0]['geometry']['displays']=[{**asdict(d),'color':colors[a.element]}
                                                    for a,d in zip(model.atoms,displays)]
        md['element_base_rgb']=colors
    if structure.source_format.startswith("cif"):
        # The XYZ passed to the display adapter is deliberately finite. Keep the
        # unreduced CIF, symmetry operations, expanded sites and alias provenance
        # in the source scene record, not just that derived XYZ.
        scene["metadata"]["periodic_source"]=structure.record()
        provenance={"periodic_record_sha256":structure.sha256,"source_format":structure.source_format,
                    "source_symmetry":structure.symmetry}
        md.update(provenance);scene["objects"][0]["metadata"].update(provenance)
    return scene,md
