# SPDX-License-Identifier: MIT
"""One reviewed logical label offset in an existing flat native reference bundle."""
import json
import math
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile,BadZipFile



class MissingInputs(ValueError):pass


def requested(text):
    # The suffix is deliberate. Neither an ordinary saved-PPT patch nor a
    # request to follow a physical connector authorizes changing a sidecar.
    tail=r'\s*[，,]\s*(?:保留|保持)(?:原源图关系[（(]逻辑锚点[）)]|(?:原图|源图|原有|原)?(?:的)?逻辑锚点(?:关系)?)\s*[。.]?\s*'
    m=re.fullmatch(r'(.+?)'+tail,text)
    if not m:return None
    q=re.sub(r'^\s*(?:请)?在第([1-9]\d{0,3})页(?:把|将)',r'把第\1页',m[1])
    from named_label_edit import requested_edit
    ed=requested_edit(q)
    return ed if ed and 'move_mm' in ed and not ed.get('follow_leader') else None


def _roles(paths):
    ppt=[Path(p) for p in paths if Path(p).suffix.lower()=='.pptx']
    rep=[Path(p) for p in paths if Path(p).suffix.lower()=='.json']
    img=[Path(p) for p in paths if Path(p).suffix.lower() in ('.png','.jpeg','.jpg')]
    if len(ppt)>1 or len(rep)>1 or len(img)>1 or len(ppt)+len(rep)+len(img)!=len(paths):
        raise ValueError('Supply exactly one saved native PPTX, its reconstruction report, and optionally its original PNG/JPEG; do not substitute other sources')
    if not ppt or not rep:raise MissingInputs('Attach the saved PPTX and its matching reconstruction.json; an optional original PNG/JPEG is independently checked')
    return ppt[0],rep[0],img[0] if img else None


def _capture(p,frozen):
    b=p.read_bytes();h=sha256(b).hexdigest()
    if h!=frozen.get(p):raise ValueError('A supplied file changed after its source SHA was frozen')
    return b,h


def _unique(entries):
    result={}
    for key,v in entries:
        if key in result:raise ValueError('Duplicate reconstruction report key')
        result[key]=v
    return result


def _source_box(v):
    return isinstance(v,list) and len(v)==4 and all(type(x) in (int,float) and abs(x)<1e12 and math.isfinite(x) for x in v)


def _bind(paths,edit,frozen):
    from edit_native import N,_patch_input,_parse,_shapes,EMU_PER_MM,_identity
    from named_label_move import _guard_extensions
    from figure_reconstruction import _box
    from native_scripts import scientific_segments
    from reference_scene import _bounds
    ppt,rp,image=_roles(paths)
    if not edit.get('label') or not edit.get('slide'):raise MissingInputs('Give one explicit slide number and quoted label name or semantic ID')
    if edit['slide']!=1:raise ValueError('This action supports one-slide flat reconstruction bundles on slide 1')
    b,deck_sha=_capture(ppt,frozen);raw,report_sha=_capture(rp,frozen)
    report=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_unique)
    if (not isinstance(report,dict) or report.get('workflow')!='reference_figure_reconstruction' or report.get('backend')
            or report.get('delivery_mode')!='Native' or report.get('figure_sha256')!=deck_sha):
        raise ValueError('Need the exact matching Native object-reconstruction report for this saved PPTX; not a modified deck, Scene IR, chart or stale report')
    scene=report['scene'];size=report['size_px'];region=report['region_px'];wm=report['width_mm'];src=report['sha256']
    if (not isinstance(src,str) or not re.fullmatch('[0-9a-f]{64}',src) or not isinstance(size,list) or len(size)!=2
            or not all(type(n) is int and 0<n<10**8 for n in size) or not _source_box(region)
            or type(wm) not in (int,float) or not 0<wm<10**6):
        raise ValueError('Missing or inconsistent native reference scale')
    _box(region,[0,0,*size]);l,t,rw,rh=region;scale=wm*EMU_PER_MM/rw
    if image:
        from PIL import Image
        ib,im_hash=_capture(image,frozen)
        if im_hash!=src:raise ValueError('Supplied original raster SHA does not match the report and embedded source identities')
        with Image.open(BytesIO(ib)) as ref:
            if ref.format not in ('PNG','JPEG') or list(ref.size)!=size:raise ValueError('Wrong original reference dimensions or format')
            ref.verify()
    parts,pages=_patch_input(b,[{'slide':1}]);rt=pages[0][2];pres=_parse(parts['ppt/presentation.xml']);sz=pres.find('p:sldSz',N)
    if (len(pres.findall('p:sldIdLst/p:sldId',N))!=1 or sz is None or rt.get('show','1') not in ('1','true')
            or abs(int(sz.get('cx','0'))-scale*rw)>1 or abs(int(sz.get('cy','0'))-scale*rh)>1):
        raise ValueError('Native slide count or size does not match the source crop scale')
    if (rt.xpath('.//p:cxnSp|.//a:stCxn|.//a:endCxn|.//p:timing',namespaces=N) or scene.get('relations')!=[]
            or any(scene.get(k) for k in ('particle_fields','trail_links','linked_labels'))):
        raise ValueError('Native connectors, routed relations, linked fields or animation need their own reviewed workflow; no implicit reflow')
    records=report['objects'];rows=list(_shapes(rt));items={};anchors={};hits=set();key=edit['label']
    if not isinstance(records,list) or not 2<=len(records)==len(rows)<=2048:raise ValueError('Missing or unsupported flat native object inventory')
    for rec,(row,node) in zip(records,rows):
        obj=rec['annotation'];mid=row['metadata'];oid=mid.get('id');k=obj.get('kind');box=mid.get('source_box_px')
        if (not isinstance(oid,str) or not oid or oid in items or oid!=obj.get('id') or row['parent_path'] or row['type']!='sp'
                or rec['shape_id']!=row['shape_id'] or mid.get('source_sha256')!=src or mid.get('role')!=obj.get('role',k)
                or mid.keys()-{'id','role','source_sha256','source_box_px','anchor_id'} or k not in {'rect','ellipse','label','path'}
                or rec['bounds_emu']!=row['bounds_emu'] or not _source_box(box) or rec['source_box_px']!=box):
            raise ValueError('PPT object identities, source positions and report records do not match this plain flat bundle')
        nv=node.find('p:nvSpPr/p:cNvSpPr',N)
        if (nv is None or (nv.get('txBox') in ('1','true'))!=(k=='label') or
                (k in ('rect','ellipse') and row.get('geometry')!=k) or _bounds(obj,region)!=box):
            raise ValueError('Report shape type or declared reference geometry differs from the native box')
        if k in ('rect','ellipse','label'):
            if obj.get('box_px')!=box:raise ValueError('Mismatch in native and reported reference boxes')
            _box(box,region)
            xy=[box[0]-l,box[1]-t,*box[2:]]
            if max(abs(a-v*scale) for a,v in zip(row['bounds_emu'],xy))>1.01:
                raise ValueError('Native shape geometry does not corroborate the claimed source-pixel scale')
        if k=='label':
            if row['text']!=''.join(s for s,_ in scientific_segments(obj['text'])):raise ValueError('Label text differs from the matched source report')
        if 'anchor_id' in mid:anchors[oid]=mid['anchor_id']
        if key in (row['name'],oid):hits.add(oid)
        items[oid]=(obj,row,node)
    if len(hits)!=1:raise ValueError('No unique label name or semantic ID in the matched native scene')
    oid=next(iter(hits));obj,row,node=items[oid];native_id=row['shape_id'];parent=anchors.get(oid)
    auto=scene.get('auto_labels');recorded=scene.get('label_boxes')
    if (scene.get('anchors')!=anchors or not isinstance(auto,list) or any(x not in anchors for x in auto)
            or len(set(auto))!=len(auto) or recorded!={k:items[k][0].get('box_px') for k in anchors}
            or not parent or parent not in items or oid in anchors.values() or items[parent][0]['kind'] not in ('ellipse','rect')
            or obj['kind']!='label' or len([1 for r,_ in rows if r['shape_id']==native_id])!=1):
        raise ValueError('Need a unique declared label anchor to a real boxed object, with matching report and embedded anchor/position')
    _guard_extensions(node)
    ident=_identity(node);nv=node.find('p:nvSpPr/p:cNvSpPr',N);xf=node.find('p:spPr/a:xfrm',N)
    if (nv is None or nv.get('txBox') not in ('1','true') or xf is None or xf.get('rot','0')!='0'
            or any(xf.get(k,'0') not in ('0','false') for k in ('flipH','flipV'))
            or ident.get('hidden','0') not in ('0','false') or node.xpath('.//p:ph|.//a:hlinkClick|.//a:hlinkMouseOver|.//a:sp3d|.//a:scene3d|.//a:fld|.//p:custDataLst',namespaces=N)
            or any(el.get(k,'0') not in ('0','false') for el in [*nv.findall('a:spLocks',N),*node.getparent().findall('p:nvGrpSpPr/p:cNvGrpSpPr/a:grpSpLocks',N)] for k in ('noMove','noSelect'))):
        raise ValueError('Cannot move a protected, rotated, hidden or nonordinary source label')
    delta=[n*rw/wm for n in edit['move_mm']];box=obj['box_px'];newbox=[box[0]+delta[0],box[1]+delta[1],*box[2:]]
    _box(newbox,region);expect=[round(v*scale) for v in (newbox[0]-l,newbox[1]-t,*newbox[2:])]
    if expect==row['bounds_emu'] or expect[2:]!=row['bounds_emu'][2:]:raise ValueError('Requested move rounds away or cannot preserve the existing native extent')
    info={'source_sha256':deck_sha,'report_sha256':report_sha,'reference_sha256':src,'original_raster_checked':bool(image),
          'reference_scope':'supplied original raster SHA and dimensions verified' if image else 'original raster not rechecked; matched native/source boxes corroborate the report scale',
          'target_count':1,'targets':[{'id':oid,'shape_id':native_id,'name':row['name'],'anchor_id':parent,'previously_auto_placed_in_report':oid in auto,
            'after_placement':'pinned to requested source position; logical anchor retained','before_box_px':box,'after_box_px':newbox,
            'before_bounds_emu':row['bounds_emu'],'after_bounds_emu':expect}],'parameters':{**edit,'delta_source_px':delta,
            'crop_px':region,'width_mm':wm,'source_px_per_mm':rw/wm}}
    return info,report,ppt,rt


def bind(paths,edit,frozen):
    from lxml import etree as E
    try:return _bind(paths,edit,frozen)
    except (TypeError,IndexError,KeyError,AttributeError,OverflowError,BadZipFile,E.XMLSyntaxError) as err:
        raise ValueError('Malformed or incomplete anchor report/native package') from err


def output_path(destination):
    """Use extended Windows paths for staging without changing the public receipt."""
    path = Path(destination)
    if path.drive and len(str(path)) >= 220 and not str(path).startswith("\\\\?\\"):
        full = str(path.resolve())
        return Path("\\\\?\\UNC\\" + full[2:] if full.startswith("\\\\") else "\\\\?\\" + full)
    return path


def execute(paths,edit,frozen,destination,*,expected_binding):
    from lxml import etree as E
    from edit_native import N,_shapes,_patch_input,META_NS
    from reference_update import refresh
    display=Path(destination)
    destination=output_path(display)
    if destination.exists() or destination.is_symlink() or destination.suffix:raise ValueError('Supply a new bundle directory, not a file or existing location')
    info,original,ppt,before=bind(paths,edit,frozen)
    if info!=expected_binding:raise ValueError('Anchor source binding changed before execution')
    target=info['targets'][0];sid=target['id']
    delta=info['parameters']['delta_source_px'];destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        out=Path(temp)/'candidate'
        updated=refresh(ppt,original,{'move_px':{sid:delta},'expected_sha256':info['source_sha256']},out)
        detail=updated['refresh'];new_ppt=out/'figure.pptx';new_report=out/'reconstruction.json';digest=sha256(new_ppt.read_bytes()).hexdigest()
        with ZipFile(ppt) as a,ZipFile(new_ppt) as b:
            part=detail['slide_part']
            if a.namelist()!=b.namelist() or any(a.read(n)!=b.read(n) for n in a.namelist() if n!=part):raise ValueError('Unexpected changes in other native package parts')
        if (updated['figure_sha256']!=digest or json.loads(new_report.read_bytes())!=updated or detail['changed']!=[sid]
                or detail['routed'] or detail['manual_positions'] or sid not in detail['pinned_labels']
                or updated['scene']['anchors']!=original['scene']['anchors']
                or set(updated['scene']['auto_labels'])!=set(original['scene']['auto_labels'])-{sid}
                or updated['scene']['label_boxes']!={**original['scene']['label_boxes'],sid:target['after_box_px']}):
            raise ValueError('The resulting refresh would change more than this one declared logical label')
        expected=deepcopy(original['objects'])
        rec=next(r for r in expected if r['annotation']['id']==sid)
        rec['annotation']['box_px']=rec['source_box_px']=target['after_box_px'];rec['bounds_emu']=target['after_bounds_emu']
        if updated['objects']!=expected:raise ValueError('Unexpected geometry or source annotation change in the report')
        after=_patch_input(new_ppt.read_bytes(),[{'slide':1}])[1][0][2]
        (r0,s0),(r1,s1)=[next((r,n) for r,n in _shapes(rt) if r['metadata'].get('id')==sid) for rt in (before,after)]
        if r1['bounds_emu']!=target['after_bounds_emu'] or r1['metadata']!={**r0['metadata'],'source_box_px':target['after_box_px']}:
            raise ValueError('Unexpected saved position or semantic metadata')
        # Native writer can choose a new namespace prefix for this one JSON
        # leaf; verify its complete content before comparing all untouched XML.
        n0,n1=[s.find('.//{'+META_NS+'}metadata') for s in (s0,s1)]
        if len(n0) or len(n1) or n0.attrib or n1.attrib:raise ValueError('Nonstandard metadata leaf')
        n1.getparent().replace(n1,deepcopy(n0))
        s1.find('p:spPr/a:xfrm/a:off',N).attrib.update(s0.find('p:spPr/a:xfrm/a:off',N).attrib)
        if E.tostring(before,method='c14n')!=E.tostring(after,method='c14n'):raise ValueError('Unexpected non-target native content change')
        if any(sha256(Path(p).read_bytes()).hexdigest()!=h for p,h in frozen.items()):raise ValueError('An input changed before publication')
        if destination.exists() or destination.is_symlink():raise FileExistsError(destination)
        out.rename(destination)
    return {'workflow':'reference_anchor_move','delivery_mode':'Native','review_required':True,'source_sha256':info['source_sha256'],
            'original_raster_checked':info['original_raster_checked'],'target':target,'delta_source_px':delta,'refresh':detail,
            'updated_pptx':str(display/'figure.pptx'),'updated_report':str(display/'reconstruction.json'),'updated_figure_sha256':digest}
