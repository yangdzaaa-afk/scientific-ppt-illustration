# SPDX-License-Identifier: MIT
"""Original multi-view material concepts and independent saved-OOXML oracle."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
import sys
import textwrap
import time
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from source_region_views import (SourceRegion,SourceFeature,Selection,View,
    RegionViewStyle,prepare_region_views,emit_region_views)
from planar_geometry import PolygonRegion
from path_regions import fill_path
from pptx_primitives import Canvas,U
from audit_pptx import audit
from pptx import Presentation

N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
   'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}


def rect(x,y,w,h):
    return PolygonRegion(((x,y),(x+w,y),(x+w,y+h),(x,y+h)))


def cases():
    result=[]
    for variant in (0,1):
        hole2=((75,25),(95+4*variant,25),(95+4*variant,43),(75,43))
        source_geometry=PolygonRegion(((15,10),(115+8*variant,10),(115+8*variant,95),
            (82,95),(82,65),(52,65),(52,95),(15,95)),
            (((35,30),(50,30),(50,45),(35,45)),hole2))
        source=SourceRegion('porous-sheet',source_geometry,'planar','um (schematic geometry)',
            (SourceFeature('site-A',(58,35)),SourceFeature('site-B',(92,55)),
             SourceFeature('outside-ROI',(24,60))),('Original authored material concept; not literature geometry',))
        selection=Selection('common-ROI',source.source_id,rect(42,18,64+4*variant,63),source.coordinate_kind,source.units)
        views=(View('overview',source.source_id,'common-ROI','overview',(2.35,0,0,2.35,50,215),'2.35 page px / source unit; schematic'),
            View('detail-main',source.source_id,'common-ROI','geometric-planar',(3.3,0,0,3.3,370,180),'3.3 page px / source unit; same planar selection'),
            View('detail-reflected',source.source_id,'common-ROI','geometric-planar',(-1.8,0,0,1.8,1140,245),'1.8 page px / source unit; reflected similarity'))
        result.append((f'porous-sheet-{variant+1}',source,selection,views,RegionViewStyle()))
    for variant in (0,1):
        p=PolygonRegion.from_polygons((
            (((-5,8),(36+3*variant,8),(36+3*variant,55),(-5,55)),
             (((8,20),(8,35),(20+2*variant,35),(20+2*variant,20)),)),
            (((50,12),(105,12),(105,60),(78,60),(78,42),(50,42)),()),
            (((18,72),(58+5*variant,72),(58+5*variant,95),(18,95)),())))
        # One case consumes a PathRegion area snapshot, without losing its history.
        geometry=fill_path(p.to_commands(),tolerance=.02) if variant else p
        source=SourceRegion('active-domains',geometry,'parameter','dimensionless u,v (authored chart)',
            (SourceFeature('domain-A',(1,42)),SourceFeature('domain-B',(64,20)),
             SourceFeature('domain-C',(35,80))),('Original disconnected-domain parameter chart; no physical surface metric',))
        selection=Selection('common-ROI',source.source_id,rect(0,15,98,70+3*variant),source.coordinate_kind,source.units)
        views=(View('overview',source.source_id,'common-ROI','overview',(2.35,0,0,2.35,70,215),'Parameter-domain overview; no physical metric'),
            View('detail-main',source.source_id,'common-ROI','parameter-chart',(3,.4,.6,2.4,450,200),'Declared affine chart; not a geometric zoom'),
            View('detail-reflected',source.source_id,'common-ROI','parameter-chart',(-1.4,.25,.25,1.2,1120,310),'Reflected/sheared chart; no length or area claim'))
        result.append((f'active-domains-{variant+1}',source,selection,views,
                       RegionViewStyle('8C8EAD','B9CFBC','B95E68',3)))
    return tuple(result)


def _geometry(polygons):
    from shapely.geometry import Polygon,MultiPolygon
    parts=[Polygon(shell,holes) for shell,holes in polygons]
    return parts[0] if len(parts)==1 else MultiPolygon(parts)


def decode_leaf(shape):
    """Independent OOXML integer-grid + EMU inverse viewport; no library decoder."""
    from shapely.geometry import Polygon,MultiPolygon
    xf=shape.find('p:spPr/a:xfrm',N);off=xf.find('a:off',N);ext=xf.find('a:ext',N)
    def group_map(point):
        x,y=point
        for group in shape.iterancestors('{'+N['p']+'}grpSp'):
            g=group.find('p:grpSpPr/a:xfrm',N)
            if g.get('rot','0')!='0' or g.get('flipH') or g.get('flipV'):
                raise AssertionError('unexpected extra group rotation/reflection')
            go,ge,gco,gce=[g.find('a:'+tag,N) for tag in ('off','ext','chOff','chExt')]
            x=int(go.get('x'))+(x-int(gco.get('x')))*int(ge.get('cx'))/int(gce.get('cx'))
            y=int(go.get('y'))+(y-int(gco.get('y')))*int(ge.get('cy'))/int(gce.get('cy'))
        return x/U,y/U
    polygons=[];shell=None;holes=[]
    for path in shape.findall('p:spPr/a:custGeom/a:pathLst/a:path',N):
        ring=[]
        for command in path:
            op=command.tag.split('}')[-1]
            if op in ('moveTo','lnTo'):
                pt=command.find('a:pt',N)
                ring.append(group_map((int(off.get('x'))+int(pt.get('x'))*int(ext.get('cx'))/int(path.get('w')),
                    int(off.get('y'))+int(pt.get('y'))*int(ext.get('cy'))/int(path.get('h')))))
            elif op=='close':
                signed=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:]+ring[:1]))
                if signed>0:
                    if shell is not None:polygons.append(Polygon(shell,holes))
                    shell=ring;holes=[]
                else:
                    if shell is None:raise AssertionError('hole before shell')
                    holes.append(ring)
                ring=[]
            else:raise AssertionError('unexpected nonpolygon command')
    if shell is not None:polygons.append(Polygon(shell,holes))
    geometry=polygons[0] if len(polygons)==1 else MultiPolygon(polygons)
    assert geometry.is_valid and not geometry.is_empty
    return geometry


def inspect_saved(path,source,selection,requests,style,root_name='Source views'):
    """Source-based area/topology/IDs/styles and anchor oracle on saved XML."""
    from lxml import etree
    from shapely.affinity import affine_transform
    from shapely.geometry import Point
    with ZipFile(path) as z:
        assert z.testzip() is None
        xml=etree.fromstring(z.read('ppt/slides/slide1.xml'))
        assert not any(n.startswith('ppt/media/') for n in z.namelist())
    roots=xml.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@name=$name]]',namespaces=N,name=root_name)
    assert len(roots)==1;root=roots[0]
    source_geometry=_geometry(source.geometry.polygons)
    expected_selection=source_geometry.intersection(_geometry(selection.geometry.polygons))
    # Rebuild source identity from public scientific inputs; do not trust a saved hash.
    geometry_record=dict(kind=type(source.geometry).__name__,polygons=source.geometry.polygons)
    if hasattr(source.geometry,'records'):
        geometry_record['history']=tuple(asdict(r) for r in source.geometry.records)
    source_record=dict(source_id=source.source_id,geometry=geometry_record,
        coordinate_kind=source.coordinate_kind,units=source.units,
        features=tuple(asdict(f) for f in source.features),provenance=source.provenance)
    source_sha=sha256(json.dumps(source_record,sort_keys=True,separators=(',',':'),
        ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    root_identity=json.loads(root.find('p:nvGrpSpPr/p:cNvPr',N).get('descr'))
    assert root_identity['source_sha256']==source_sha
    assert root_identity['source_id']==source.source_id and root_identity['selection_id']==selection.selection_id
    results=[];max_boundary=0;max_area=0;max_anchor=0
    for request in requests:
        groups=root.xpath('./p:grpSp[p:nvGrpSpPr/p:cNvPr[@name=$name]]',namespaces=N,name=root_name+' / '+request.view_id)
        assert len(groups)==1
        gd=json.loads(groups[0].find('p:nvGrpSpPr/p:cNvPr',N).get('descr'))
        assert (gd['source_id'],gd['selection_id'],gd['view_id'],gd['coordinate_kind'])==(source.source_id,selection.selection_id,request.view_id,source.coordinate_kind)
        assert tuple(gd['transform'])==request.transform
        assert gd['source_sha256']==source_sha and gd['units']==source.units
        assert gd['view_kind']==request.view_kind and gd['display_scale_note']==request.display_scale_note
        assert tuple(gd['source_bounds'])==source_geometry.bounds and tuple(gd['selection_bounds'])==expected_selection.bounds
        a,b,c,d,e,f=request.transform;det=a*d-b*c
        inv=(d/det,-c/det,-b/det,a/det,(c*f-d*e)/det,(b*e-a*f)/det)
        overview=request.view_kind=='overview';stats={};feature_ids=set()
        for shape in groups[0].findall('p:sp',N):
            nv=shape.find('p:nvSpPr/p:cNvPr',N);meta=json.loads(nv.get('descr'))
            assert (meta['source_id'],meta['selection_id'],meta['view_id'])==(source.source_id,selection.selection_id,request.view_id)
            assert meta['source_sha256']==source_sha
            role=meta['role'];native=decode_leaf(shape)
            color=shape.find('p:spPr/a:solidFill/a:srgbClr',N).get('val')
            if role in ('body','selected'):
                assert role not in stats
                expected=(source_geometry if overview and role=='body' else expected_selection)
                actual=affine_transform(native,inv)
                assert actual.geom_type==expected.geom_type
                ah=sum(len(p.interiors) for p in getattr(actual,'geoms',(actual,)))
                eh=sum(len(p.interiors) for p in getattr(expected,'geoms',(expected,)))
                assert ah==eh
                boundary=actual.boundary.hausdorff_distance(expected.boundary)
                area=actual.symmetric_difference(expected).area
                assert boundary<.004 and area<.004*expected.length,(boundary,area)
                assert color==(style.body_rgb if overview and role=='body' else style.selection_rgb)
                stats[role]=dict(islands=len(getattr(actual,'geoms',(actual,))),holes=ah,
                    area=actual.area,expected_area=expected.area,source_boundary_error=boundary,symmetric_difference_area=area)
                max_boundary=max(max_boundary,boundary);max_area=max(max_area,area)
            else:
                feature_id=meta['feature_id'];feature=next(v for v in source.features if v.feature_id==feature_id)
                assert role=='feature:'+feature_id and feature_id not in feature_ids
                feature_ids.add(feature_id)
                assert overview or expected_selection.covers(Point(feature.point))
                expected=(a*feature.point[0]+c*feature.point[1]+e,b*feature.point[0]+d*feature.point[1]+f)
                error=hypot(native.centroid.x-expected[0],native.centroid.y-expected[1])
                assert error<.002 and color==style.feature_rgb
                max_anchor=max(max_anchor,error)
        assert set(stats)==({'body','selected'} if overview else {'body'})
        expected_features={f.feature_id for f in source.features if overview or expected_selection.covers(Point(f.point))} if style.feature_radius_px else set()
        assert feature_ids==expected_features
        results.append(dict(view_id=request.view_id,roles=stats))
    cost=dict(shapes=len(root.xpath('.//p:sp | .//p:grpSp',namespaces=N))+1,
              commands=len(root.xpath('.//a:path/*',namespaces=N)),stops=len(root.xpath('.//a:gs',namespaces=N)))
    declared=json.loads(root.find('p:nvGrpSpPr/p:cNvPr',N).get('descr'))['cost']
    assert (cost['shapes'],cost['commands'])==(declared['shapes'],declared['commands'])
    assert cost['stops']==0
    return dict(views=results,cost=cost,max_source_boundary_error=max_boundary,
        max_source_symmetric_difference_area=max_area,max_page_anchor_error=max_anchor,
        scope='Measured sampled-region/source comparison, not ideal-curve or PowerPoint pixel certificate')


def diagnostic_saved(path,out_path):
    """Saved native paths and explicit text only; deliberately not an Office render."""
    from lxml import etree
    from PIL import Image,ImageDraw,ImageFont
    with ZipFile(path) as z:xml=etree.fromstring(z.read('ppt/slides/slide1.xml'))
    image=Image.new('RGB',(1200,800),'#F8FAFB');draw=ImageDraw.Draw(image)
    from font_metrics import resolve_font
    font_path=resolve_font('Arial').path
    def font(size):
        return ImageFont.truetype(font_path,size) if Path(font_path).is_file() else ImageFont.load_default(size=size)
    for shape in xml.findall('.//p:sp',N):
        if shape.find('p:spPr/a:custGeom',N) is not None:
            region=decode_leaf(shape)
            color='#'+shape.find('p:spPr/a:solidFill/a:srgbClr',N).get('val')
            for part in getattr(region,'geoms',(region,)):
                draw.polygon(tuple(part.exterior.coords),fill=color)
                for hole in part.interiors:draw.polygon(tuple(hole.coords),fill='#F8FAFB')
        elif shape.find('p:txBody',N) is not None:
            off=shape.find('p:spPr/a:xfrm/a:off',N)
            props=shape.find('.//a:rPr',N)
            if props is None:continue
            text_font=font(round(int(props.get('sz'))/100*1.25))
            color=props.find('a:solidFill/a:srgbClr',N)
            text=''.join(shape.xpath('./p:txBody//a:t/text()',namespaces=N))
            draw.multiline_text((int(off.get('x'))/U,int(off.get('y'))/U),text,font=text_font,
                fill='#'+color.get('val'),spacing=4)
    draw.rectangle((0,0,1200,22),fill='#FCE2BF')
    draw.text((10,2),'SOURCE / SAVED PATH DIAGNOSTIC - NOT A POWERPOINT RENDER',
              font=font(14),fill='#713C16')
    image.save(out_path)


def compose(case,out):
    name,source,selection,views,style=case
    plan=prepare_region_views(source,selection,views,style=style)
    c=Canvas(1200,800);c.rect('Background',0,0,1200,800,'F8FAFB')
    def text(name,label,x,y,w,h=30,size=14,color='304D5E'):
        s=c.text(name,label,x,y,w,h,size,color)
        s.text_frame.margin_left=s.text_frame.margin_right=0
        s.text_frame.margin_top=s.text_frame.margin_bottom=0
        return s
    text('Title',('Porous catalyst sheet' if source.coordinate_kind=='planar' else 'Disconnected active domains')+' / variant '+name[-1],45,30,1110,50,25)
    text('Disclosure','One source + one ROI -> three independently editable native views. Original authored geometry.',45,88,1110,35,14)
    text('Overview heading','Overview + selected source region',55,160,340,42,16)
    text('Detail heading','Detail 1 / shared intersection',490,160,360,42,16)
    text('Alternate heading','Detail 2 / same ROI',910,160,270,42,16)
    emit_region_views(c,'Source views',plan)
    text('Source note','Source: '+source.source_id+'\nUnits: '+source.units+'\nSelection: '+selection.selection_id,55,520,340,100,13)
    text('Topology note','Source holes/islands: '+str(source.geometry.hole_count)+' / '+str(source.geometry.island_count)+
         '\nSelected holes/islands: '+str(plan.selected_region.hole_count)+' / '+str(plan.selected_region.island_count),490,520,340,85,13)
    text('Transform note','\n'.join(textwrap.wrap(views[2].display_scale_note,width=29)),910,520,260,85,13)
    text('Coordinate disclosure',('Geometric planar views use similarities only; reflected view preserves shape up to uniform scale.' if source.coordinate_kind=='planar'
         else 'AFFINE PARAMETER CHART: no length/area preservation, 3D camera zoom or isometric unfolding claim.'),45,655,1100,48,14)
    text('Cost',f'Component cost: {plan.cost.shapes} native objects / {plan.cost.commands} path commands / 0 stops',45,717,1100,30,12)
    text('Edit note','Native manual edits do not recompute the source, selection, other views or planner contours.',45,757,1100,25,10)
    path=out/(name+'.pptx');c.save(path)
    report=audit(path,require_native=True)
    assert not report['errors'] and not report['warnings'],report
    evidence=inspect_saved(path,source,selection,views,style)
    diagnostic_saved(path,out/(name+'-diagnostic.png'))
    assert len(Presentation(path).slides)==1
    (out/(name+'.plan.json')).write_text(json.dumps(plan.record(),indent=2,ensure_ascii=False),encoding='utf8')
    (out/(name+'.oracle.json')).write_text(json.dumps(evidence,indent=2),encoding='utf8')
    from lxml import etree
    with ZipFile(path) as z:xml=etree.fromstring(z.read('ppt/slides/slide1.xml'))
    whole_page_cost=dict(shapes=len(xml.xpath('.//p:sp | .//p:grpSp',namespaces=N)),
        commands=len(xml.xpath('.//a:path/*',namespaces=N)),stops=len(xml.xpath('.//a:gs',namespaces=N)))
    return dict(case=name,pptx=path.name,sha256=sha256(path.read_bytes()).hexdigest(),source_sha256=plan.source_sha256,
        whole_page_cost=whole_page_cost,
        cost=asdict(plan.cost),audit_errors=0,audit_warnings=0,media=0,oracle=evidence,
        PowerPoint=dict(status='not_run',root='Source views',view='Source views / detail-main',
            color_leaf='Source views / detail-main / body',move_root=[12,-6],move_view=[10,-6],color='E3A964',
            note='Edit copies, save and independently reopen; static edits do not regenerate other views.'))


def main():
    p=argparse.ArgumentParser();p.add_argument('--out-dir',type=Path,required=True);a=p.parse_args()
    a.out_dir.mkdir(parents=True,exist_ok=False)
    started=time.perf_counter();artifacts=[compose(case,a.out_dir) for case in cases()]
    module=ROOT/'scripts/source_region_views.py'
    source_files=(module,Path(__file__).resolve(),ROOT/'scripts/planar_geometry.py',
                  ROOT/'scripts/path_regions.py',ROOT/'scripts/pptx_primitives.py')
    manifest=dict(model='source-region-views-benchmark-v1',runtime=sys.executable,
        module_sha256=sha256(module.read_bytes()).hexdigest(),elapsed_seconds=time.perf_counter()-started,
        source_hashes={str(p.relative_to(ROOT)):sha256(p.read_bytes()).hexdigest() for p in source_files},
        artifact_hashes={p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(a.out_dir.iterdir()) if p.is_file()},
        artifacts=artifacts,PowerPoint='not_run',scientific_source='Original authored concepts; no literature reproduction')
    (a.out_dir/'benchmark-manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(dict(output=str(a.out_dir),cases=len(artifacts),seconds=manifest['elapsed_seconds'])))


if __name__=='__main__':main()
