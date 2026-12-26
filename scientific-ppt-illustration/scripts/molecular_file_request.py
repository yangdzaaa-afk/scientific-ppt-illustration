# SPDX-License-Identifier: MIT
"""Source-bound finite molecule files -> existing native ball_stick. Never infer topology or units."""
from pathlib import Path
from hashlib import sha256
from math import isfinite
import json,re,unicodedata

HELP=('示例：把附件中的分子结构画成原生可编辑的球棍图，坐标单位为 Å，使用 Jmol 样式。'
      '提供一份明确为 3D 的 V2000 .mol 或单记录 .sdf，或一份单帧 .xyz 和与其原始 SHA-256 一致的 structure-bonds-v1 键表。'
      '可另给方位角和仰角（两者均为度）；不推断键、键级、氢、单位或构象。')
BOUNDARY='Fixed-view native atoms and rods from supplied coordinates and explicit bonds; no inferred chemistry, conformer optimization, live 3D rotation or desktop Office verification.'
STYLES=('jmol','vesta','cpk','chem3d','licorice','spacefill','soft_light')
UNIT={'Å':'angstrom','å':'angstrom','ångström':'angstrom','埃':'angstrom','angstrom':'angstrom','angstroms':'angstrom','nm':'nm','纳米':'nm','bohr':'bohr','a0':'bohr'}
MAX=512_000
NUM=r'[+-]?(?:\d{1,3}(?:\.\d{1,6})?|\.\d{1,6})'

def names_file_format(t):
    return bool(re.search(r'(?<![a-z])(?:XYZ|V2000|SDF|SDfile|mol(?:file)?)(?![a-z])|分子结构文件|坐标文件',t,re.I))

def candidate(t):
    return (isinstance(t,str) and len(t)<1500 and not re.search(r'参考图|原图|照片|截图|示意图复刻|结构图片|\b(?:png|jpeg|svg|screenshot|photo|reference image)\b',t,re.I)
            and bool(re.search(r'球棍|ball[- ](?:and[- ])?stick',t,re.I))
            and bool(re.search(r'附件|分子结构文件|坐标文件|\.?(?:XYZ|V2000|SDF|SDfile|mol(?:file)?)(?![a-z])|attached (?:file|structure|molecule)',t,re.I))
            and bool(re.search(r'可编辑|原生|editable|native',t,re.I))
            and bool(re.search(r'画成|绘制|转为|转换|生成|做成|draw|convert|create|render',t,re.I)))

def parse(t):
    s=unicodedata.normalize('NFKC',t).replace('−','-').strip().rstrip('。.')
    if not candidate(s):raise ValueError(HELP)
    # Recognize explicit scientific camera semantics before splitting clauses.
    # Never reinterpret another convention, a free-form orientation or a new group name.
    conv=r'\(中心指向观察者,\s*方位从\s*\+X\s*向\s*\+Y、仰角从\s*XY\s*面向\s*\+Z\)'
    s=re.sub(conv,',XY方位从X向Y仰角向Z',s,flags=re.I)
    s=re.sub(r'采用方位角\s*('+NUM+r'\s*[°度])、仰角',r'方位角 \1,仰角',s)
    s=re.sub(r'按(?:给定|文件中的?)原子坐标、键表和键级(?=画成|绘制成)','',s)
    # Descriptive source type/caption is not a request to invent anything.
    s=re.sub(r'^(请)?(?:把|将)这份\s*(?:(?:示意位点|配位分子|分子结构)的\s*)?(?:3D|三维)\s*(SDF|MOL)\s*',r'把这份 \2 ',s,flags=re.I)
    mstyle=re.search(r'(?:画成|绘制成)一页原生可编辑的\s*(Jmol|VESTA|CPK)\s*哑光球棍图',s,re.I)
    if mstyle:s=s[:mstyle.start()]+'画成原生可编辑的球棍图,使用 '+mstyle[1]+' 样式'+s[mstyle.end():]
    clauses=[v.strip() for v in re.split('[,;；，]',s)]
    head=clauses.pop(0)
    zh=(r'(?:请)?(?:帮我)?(?:把|将)?(?:附件(?:里|中)?的?|这份|所给的?|给定的?)?\s*'
        r'(?:三维)?(?P<format>分子结构(?:文件)?|结构文件|XYZ(?:\s*坐标)?(?:文件)?(?:和(?:显式)?键表)?|(?:V2000\s*)?(?:MOL|SDF|SDfile)(?:\s*文件)?)\s*'
        r'(?:画成|绘制(?:成|为)|转为|转换为|生成|做成)(?:一份|一张|一个)?(?:可编辑(?:的)?(?:原生)?|原生(?:可编辑)?(?:的)?)'
        r'(?:PPT\s*)?(?:分子)?球棍(?:图|模型)(?:\s*PPT)?')
    en=(r'(?:please )?(?:draw|convert|render|create) (?:the |this |an? )?(?:attached )?'
        r'(?P<format>structure file|molecule|XYZ(?: file)?(?: and bond table)?|(?:V2000 )?(?:mol(?:file| file)?|SDF(?: file)?|SDfile)) '
        r'(?:as |into |to )?(?:an? )?(?:editable |native ){1,2}(?:PPT )?ball[- ](?:and[- ])?stick (?:diagram|model)(?: in PowerPoint)?')
    m=re.fullmatch(zh,head,re.I) or re.fullmatch(en,head,re.I)
    if not m:raise ValueError(HELP)
    fmt=m['format'].casefold();kind='xyz' if 'xyz' in fmt else ('sdf' if 'sdf' in fmt or 'sdfile' in fmt else 'mol' if fmt!='molecule' and 'mol' in fmt else None)
    stated={}
    for c in clauses:
        unit=re.fullmatch(r'(?:坐标|长度)?单位\s*(?:为|是|[:=])?\s*(\S+)|(?:coordinate )?units?\s*[:=]?\s*(\S+)',c,re.I)
        display=re.fullmatch(r'(?:用|使用|采用|按)\s*([a-z0-9_]+)\s*(?:配色|样式|风格)|(?:style\s*[:=]?\s*|using )([a-z0-9_]+)(?: style)?',c,re.I)
        angle=re.fullmatch(r'(方位角|仰角|azimuth|elevation)\s*(?:为|是|[:=])?\s*('+NUM+r')\s*(?:°|度|deg(?:rees?)?)',c,re.I)
        if c=='XY方位从X向Y仰角向Z':
            key='azimuth_frame';value='xy_from_x_toward_y'
        elif c in ('保留按源编号单独改原子基色','支持逐原子基色改色'):
            key='atom_paint_requested';value=True
        elif c in ('结构编入“Molecule”组','不补键','不优化结构','不补键、不优化结构'):
            continue
        elif unit:
            val=unit[1] or unit[2];key='unit';value=UNIT.get(val,UNIT.get(val.casefold()))
            if not value:raise ValueError(HELP)
        elif display:
            key='style';value=(display[1] or display[2]).casefold()
            if value not in STYLES:raise ValueError('Choose an existing finite ball-stick style: '+', '.join(STYLES))
        elif angle:
            key='azimuth' if angle[1].casefold() in ('azimuth','方位角') else 'elevation';value=float(angle[2])
            if abs(value)>(360 if key=='azimuth' else 90):raise ValueError('Camera degrees outside the supported range')
        else:raise ValueError(HELP+' 不合并其他作图或改结构要求。')
        if key in stated:raise ValueError('Duplicate or conflicting molecule option: '+key)
        stated[key]=value
    if (('unit' not in stated and kind!='sdf') or ('azimuth' in stated)!=('elevation' in stated) or
            ('azimuth_frame' in stated and 'azimuth' not in stated)):raise ValueError(HELP)
    return {'format':kind,'unit':stated.get('unit'),**{k:stated[k] for k in ('azimuth_frame','atom_paint_requested') if k in stated},'style':stated.get('style','jmol'),
            'style_source':'explicit' if 'style' in stated else 'display default: matte Jmol',
            'azimuth':stated.get('azimuth',30.),'elevation':stated.get('elevation',20.),
            'view_source':'explicit' if 'azimuth' in stated else 'fixed display default'}

def bind(paths,request,frozen):
    from structure_data import read_xyz,read_mol_v2000
    params=parse(request);paths=[Path(p).resolve() for p in paths]
    coords=[p for p in paths if p.suffix.lower() in ('.mol','.xyz','.sdf')];tables=[p for p in paths if p.suffix.lower()=='.json']
    if len(coords)!=1 or len(set(paths))!=len(paths) or len(coords)+len(tables)!=len(paths):raise ValueError(HELP)
    src=coords[0];kind=src.suffix.lower()[1:]
    if (params['format'] and params['format']!=kind) or len(tables)!=int(kind=='xyz'):raise ValueError(HELP)
    opts={'length_unit':params['unit'],'max_atoms':128,'max_bonds':256,'max_bytes':MAX}
    container={}
    if kind=='xyz':
        side=tables[0]
        with side.open('rb') as stream:raw=stream.read(MAX+1)
        if len(raw)>MAX:raise ValueError('Bond table exceeds molecule input budget')
        data=read_xyz(src,bonds_path=side,max_sidecar_bytes=MAX,**opts)
        # The old reader already rejects duplicate keys/invalid record semantics.
        # Verify the source declaration against exactly the validated sidecar bytes.
        if sha256(raw).hexdigest()!=data.sidecar_sha256 or data.sidecar_sha256!=frozen.get(side):
            raise ValueError('Bond table differs from the frozen source')
        declared=json.loads(raw.decode('utf-8-sig'))
        if type(declared.get('index_base')) is not int:raise ValueError('Explicit bond table needs an integer 1-based index convention')
        if declared.get('source_sha256')!=data.source_sha256:
            raise ValueError('Review the supplied bond table and bind its source_sha256 to the exact XYZ before rendering')
    elif kind=='sdf':
        from structure_data import read_single_sdf_v2000
        data,sdf=read_single_sdf_v2000(src,**opts);container={'single_sdfile':sdf}
    else:data=read_mol_v2000(src,**opts)
    if data.source_sha256!=frozen.get(src):raise ValueError('Molecule coordinates differ from the frozen source')
    if params.get('atom_paint_requested'):
        from sphere_portable import MAX_SPHERES
        if len(data.atoms)>MAX_SPHERES:raise ValueError('Explicit saved-file atom-paint issuance exceeds the native atom budget')
    receipt={**params,**container,'unit':data.source_unit,'format':kind,'source_sha256':data.source_sha256,'sidecar_sha256':data.sidecar_sha256,
             'atoms':len(data.atoms),'bonds':len(data.bonds),'bond_strands':sum(b.order for b in data.bonds),
             'net_formal_charge':sum(a.charge for a in data.atoms),'charged_atoms':sum(a.charge!=0 for a in data.atoms)}
    return src,data,receipt

def scene(data,r):
    from ball_stick_scene import BallStickCamera
    from structure_styles import atom_displays
    # Fit the declared opaque spheres (including their radii) in one orthographic view.
    # Moving a camera's 2D origin is not recentering the scientific coordinates.
    basis={'azimuth_frame':r['azimuth_frame'],'screen_y_sign':-1} if r.get('azimuth_frame')=='xy_from_x_toward_y' else {}
    cam=BallStickCamera(azimuth=r['azimuth'],elevation=r['elevation'],scale=1,**basis)
    pts=[(cam.project(a.position),d.radius) for a,d in zip(data.atoms,atom_displays(data,r['style']),strict=True)]
    lo=[min(p[i]-v for p,v in pts) for i in (0,1)];hi=[max(p[i]+v for p,v in pts) for i in (0,1)]
    w,h=900,600
    if not all(isfinite(v) for v in (*lo,*hi)) or any(a>=b for a,b in zip(lo,hi)):raise ValueError('Invalid projected molecule extent')
    scale=min(150.,(w-80)/(hi[0]-lo[0]),(h-80)/(hi[1]-lo[1]))
    if scale<.001:raise ValueError('Molecule cannot fit without collapsing the validated camera scale')
    origin=[size/2-scale*(lo[i]+(hi[i]-lo[i])/2) for i,size in enumerate((w,h))]
    view=dict(azimuth=r['azimuth'],elevation=r['elevation'],scale=scale,origin=origin,**basis)
    # Corroborate the fit rather than silently losing structure to cancellation on a distant origin.
    fit=BallStickCamera(**view)
    for a,d in zip(data.atoms,pts):
        center=fit.project(a.position)
        for i,size in enumerate((w,h)):
            expected=(d[0][i]-lo[i]-(hi[i]-lo[i])/2)*scale+size/2
            if abs(center[i]-expected)>.0001 or center[i]-d[1]*scale<39.9999 or center[i]+d[1]*scale>size-39.9999:
                raise ValueError('Projected molecule frame cannot be represented to the required native precision')
    info={**r,'source_name':Path(data.source_name or 'structure').name,'display_camera':view,
          'source_elements':[a.element for a in data.atoms],'source_charges':[a.charge for a in data.atoms],
          'explicit_bonds':[[b.a,b.b,b.order] for b in data.bonds]}
    return {'schema_version':1,'page':{'width':w,'height':h},'objects':[{'id':'Molecule','type':'ball_stick',
            'geometry':{'structure':data.record(),'camera':view,'style':r['style']},'metadata':{'authored_finite_molecule':info}}]}

def saved_counts(pptx,scene):
    """Inspect the private saved package before publishing. Hidden rods != lost source bonds."""
    from zipfile import ZipFile
    from lxml import etree as E
    from ball_stick_scene import BallStickCamera
    from edit_native import _metadata,_identity,N
    from structure_data import StructureData
    from structure_styles import atom_displays
    obj,=scene['objects'];g=obj['geometry'];source=g['structure'];info=obj['metadata']['authored_finite_molecule']
    camera=BallStickCamera(**g['camera']);atoms={a['index']:a for a in source['atoms']}
    sides={(b['index'],s):(b['a'],b['b']) for b in source['bonds'] for s in range(b['order'])}
    radii={a.identity:a.radius for a in atom_displays(StructureData.from_record(source),g['style'])}
    found=set();visible=set()
    with ZipFile(pptx) as z:
        if any(n.startswith(('ppt/media/','ppt/embeddings/')) for n in z.namelist()):raise ValueError('Finite molecule must be native-only')
        slide=E.fromstring(z.read('ppt/slides/slide1.xml'))
    group,=slide.findall('p:cSld/p:spTree/p:grpSp',N)
    if _metadata(_identity(group)).get('metadata')!=obj['metadata']:raise ValueError('Saved molecule source map differs')
    for parent in (group,*group.findall('p:grpSp',N)):
        x=parent.find('p:grpSpPr/a:xfrm',N)
        if (x is None or x.get('rot','0')!='0' or x.get('flipH','0') not in ('0','false') or
                x.get('flipV','0') not in (('1','true') if parent is not group and camera.screen_y_sign==-1 else ('0','false'))
                or x.find('a:off',N).attrib!=x.find('a:chOff',N).attrib or x.find('a:ext',N).attrib!=x.find('a:chExt',N).attrib):
            raise ValueError('Saved molecule group changes the authoring projection frame')
    for n in group.xpath('./p:grpSp|./p:sp',namespaces=N):
        m=_metadata(_identity(n))
        if m.get('source_sha256')!=info['source_sha256']:raise ValueError('Lost source identity in saved molecular group')
        if m.get('kind')=='cylinder_bond_atom':
            i=m['identity']
            if i not in atoms or i in found or tuple(atoms[i]['position'])!=tuple(m['world']):raise ValueError('Invalid saved atom identity or position')
            if m.get('display_radius_world')!=radii[i]:raise ValueError('Saved atom radius differs from the source display preset')
            found.add(i);p=camera.project(atoms[i]['position']);radius=radii[i]*camera.scale
            bases=n.xpath('./p:sp[p:nvSpPr/p:cNvPr[substring(@name,string-length(@name)-6)="base-00"]]/p:spPr[a:custGeom/a:pathLst/a:path]/a:xfrm',namespaces=N)
            if len(bases)!=1:raise ValueError('Saved molecular atom lost its native base geometry')
            off=bases[0].find('a:off',N);ext=bases[0].find('a:ext',N)
            box=[int(e.get(k)) for e,k in ((off,'x'),(off,'y'),(ext,'cx'),(ext,'cy'))]
            if any(abs(a-10160*b)>1 for a,b in zip(box,(p[0]-radius,p[1]-radius,2*radius,2*radius))):
                raise ValueError('Saved sphere geometry differs from the declared projection')
        elif m.get('kind')=='cylinder_bond_side':
            k=(m['bond_identity'],m['strand'])
            if k not in sides or k in visible or tuple(m['endpoints'])!=sides[k] or n.find('p:spPr/a:custGeom/a:pathLst/a:path',N) is None:
                raise ValueError('Invalid saved native rod or endpoint identity')
            visible.add(k)
        else:raise ValueError('Unexpected saved molecular component')
    if found!=atoms.keys():raise ValueError('Missing native source atom groups')
    omitted=sorted(sides.keys()-visible)
    return {'editable_atom_groups':len(found),'visible_native_rod_paths':len(visible),'unissued_source_strands':len(omitted),
            **({'first_unissued_bond_strands':[list(k) for k in omitted[:8]]} if omitted else {})}
