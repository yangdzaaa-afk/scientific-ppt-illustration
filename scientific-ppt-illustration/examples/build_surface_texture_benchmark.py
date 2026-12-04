# SPDX-License-Identifier: MIT
"""Fresh-directory native A/Bs, integrated annotation figure and frozen evidence.

All PNGs emitted here are explicitly source diagnostics, NOT PowerPoint renders.
"""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from audit_pptx import audit
from edit_native import set_semantic_metadata
from pptx_primitives import Canvas
from oblique_tube_surface import emit_oblique_tube
from surface_coordinates import SurfaceMap
from surface_texture import prepare_surface_texture,emit_surface_texture
from surface_texture_cases import cases,source_record,inspect_mapping,inspect_integrated,decode_path,NS,analytic


def digest(path):return sha256(path.read_bytes()).hexdigest()


def write(path,data):
    with path.open('x',encoding='utf8') as stream:json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)


def render_case(case,scale,background,mode):
    camera=replace(case['camera'],origin=tuple(x*scale for x in case['camera'].origin),scale=case['camera'].scale*scale)
    style=replace(case['style'],edge_width=case['style'].edge_width*scale)
    plan=prepare_surface_texture(case['tube'],camera,case['marks'],style=style)
    canvas=Canvas(1200*scale,675*scale)
    canvas.rect('Background',0,0,1200*scale,675*scale,background)
    canvas.text('Title',case['title'],48*scale,25*scale,1100*scale,48*scale,26*scale,'263F4B')
    canvas.text('Concept scope','Conceptual surface finish / declared UV regions; no measured microstructure',
                51*scale,83*scale,1100*scale,28*scale,12*scale,'617C86')
    if mode=='B':emit_surface_texture(canvas,'Specimen',plan)
    else:
        children=[emit_oblique_tube(canvas,'Specimen / material',plan.body)]
        mapping=SurfaceMap(plan.tube,plan.camera)
        for index,piece in enumerate(plan.pieces):
            geom=__import__('shapely').geometry.Polygon(*piece.uv_polygons[0])
            u0,v0,u1,v1=geom.bounds
            if case['family']=='functional-fiber':
                x,y=mapping.evaluate(geom.centroid.x,geom.centroid.y,wrap=True).projected
                shape=canvas.ellipse(f'Specimen / fixed-page-mark:{index}',x-4*scale,y-4*scale,8*scale,8*scale,
                                     (piece.color,piece.opacity),None)
            else:
                # Baseline deliberately projects a spine then assigns one page
                # width. Its UV area boundaries/holes are not mapped.
                original=next(m for m in plan.marks if m.mark_id==piece.mark_id)
                left,right=original.outer[0],original.outer[1]
                width=original.outer[-1][1]-original.outer[0][1]
                def v(u):return left[1]+(u-left[0])*(right[1]-left[1])/(right[0]-left[0])+width/2+piece.turn_shift
                uv=[(u0+(u1-u0)*i/32,v(u0+(u1-u0)*i/32)) for i in range(33)]
                # Clip the baseline's spine to the same guarded source domain.
                uv=[(u,max(plan.uv_domain[2],min(plan.uv_domain[3],w))) for u,w in uv]
                pts=[mapping.evaluate(*p,wrap=True).projected for p in uv]
                shape=canvas.path(f'Specimen / fixed-page-mark:{index}',(('M',*pts[0]),*(('L',*p) for p in pts[1:])),
                                  None,(piece.color,piece.opacity),3*scale)
            set_semantic_metadata(shape,{'role':'fixed-page-width-baseline','mark_id':piece.mark_id,
                'source_id':piece.source_id,'source_digest':plan.source_digest,
                'page_width_px':(8 if case['family']=='functional-fiber' else 3)*scale})
            children.append(shape)
        canvas.group('Specimen',children)
    caption='B / mapped finite UV areas' if mode=='B' else 'A / projected spines with fixed page width'
    canvas.text('A-B caption',caption,52*scale,565*scale,1100*scale,29*scale,15*scale,'365866')
    canvas.text('Edit note','Separate material, pigment marks and text remain native editable objects.',
                52*scale,603*scale,1100*scale,26*scale,12*scale,'617C86')
    return canvas,plan


def native_stats(xml):
    tree=etree.fromstring(xml)
    return {'shapes':len(tree.xpath('.//p:sp | .//p:grpSp',namespaces=NS)),
            'path_commands':len(tree.xpath('.//a:pathLst/a:path/*',namespaces=NS)),
            'gradient_stops':len(tree.xpath('.//a:gsLst/a:gs',namespaces=NS)),
            'text_shapes':len(tree.xpath('.//p:sp[p:txBody//a:t[string-length(text())>0]]',namespaces=NS)),
            'pictures':len(tree.xpath('.//p:pic | .//a:blip | .//p:graphicFrame',namespaces=NS))}


def material_signature(xml):
    tree=etree.fromstring(xml); rows=[]
    for shape in tree.findall('.//p:sp',NS):
        name=shape.find('p:nvSpPr/p:cNvPr',NS).get('name','')
        if name.startswith('Specimen / material / '):
            rows.append((name,etree.tostring(shape.find('p:spPr',NS))))
    return rows


def save_check(canvas,path):
    canvas.save(path)
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('ZIP CRC')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
        xml=archive.read('ppt/slides/slide1.xml')
    report=audit(path,require_native=True)
    if report['errors'] or report['warnings']:raise AssertionError(report)
    Presentation(path)
    return xml,report


def diagnostic(xml,path,background):
    """Source/OOXML diagnostic only: finite cubic sampling, flat mean gradients."""
    from PIL import Image,ImageDraw,ImageFont
    tree=etree.fromstring(xml); image=Image.new('RGB',(1200,675),'#'+background); draw=ImageDraw.Draw(image)
    for shape in tree.findall('.//p:sp',NS):
        name=shape.find('p:nvSpPr/p:cNvPr',NS).get('name','')
        if not name.startswith('Specimen /'):continue
        if shape.find('p:spPr/a:custGeom',NS) is None:continue
        rows=decode_path(shape); rings=[]; ring=[];current=None
        for row in rows:
            if row[0]=='M':ring=[row[1:]];current=row[1:]
            elif row[0]=='L':ring.append(row[1:]);current=row[1:]
            elif row[0]=='C':
                controls=(current,row[1:3],row[3:5],row[5:7])
                for i in range(1,33):
                    t=i/32;q=1-t;ring.append(tuple(q**3*controls[0][k]+3*q*q*t*controls[1][k]+3*q*t*t*controls[2][k]+t**3*controls[3][k] for k in (0,1)))
                current=row[-2:]
            else:rings.append(ring);ring=[]
        color=shape.find('p:spPr/a:solidFill/a:srgbClr',NS)
        if color is None:
            colors=shape.findall('p:spPr/a:gradFill/a:gsLst/a:gs/a:srgbClr',NS)
            if not colors:continue
            color=colors[len(colors)//2]
        fill='#'+color.get('val');alpha=color.find('a:alpha',NS)
        mask=Image.new('L',image.size);md=ImageDraw.Draw(mask)
        if rings:
            for index,points in enumerate(rings):md.polygon(points,fill=0 if index else 255)
            opacity=int(alpha.get('val'))/100000 if alpha is not None else 1
            if opacity<1:mask=mask.point(lambda x:round(x*opacity))
            image.paste(Image.new('RGB',image.size,fill),mask=mask)
        elif ring:draw.line(ring,fill=fill,width=3)
    draw=ImageDraw.Draw(image);font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',20)
    draw.text((35,25),'SOURCE DIAGNOSTIC - NOT A POWERPOINT RENDER',font=font,fill='#344E5C')
    draw.text((35,610),'Geometry preview only; gradients shown with a representative stop.',font=font,fill='#617C86')
    image.save(path)


def integrated_figure(case):
    """Reuse explicit curve-scene adapter and one true same-source body mask."""
    from font_metrics import resolve_font
    from path_regions import fill_path
    from planar_geometry import PolygonRegion
    from shapely.ops import unary_union
    from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
    from scene_curve_arrows import register_curve_arrow_scene,external_curve_geometry
    canvas,plan=render_case(case,1,'FFFFFF','B')
    body=unary_union([fill_path(layer.commands,tolerance=.02).as_polygon_region().to_geometry()
                      for layer in (plan.body.layers[0],plan.body.layers[-1])])
    # Convex solid projection: a conservative simplified contour keeps routing
    # work finite. .75px inflation exceeds the .20px simplification + .02px
    # sampled native-cubic boundary allowances. No rectangle substitutes it.
    body=body.convex_hull.simplify(.20,preserve_topology=True).buffer(.75,join_style=2)
    region=PolygonRegion.from_geometry(body)
    xmin,ymin,xmax,ymax=body.bounds
    mapping=SurfaceMap(plan.tube,plan.camera); uv=(.42,.20); sample=mapping.evaluate(*uv)
    labels=[{'id':'surface-label','source_id':case['family'],'text':'Mapped conceptual finish',
        'anchor':[600,180],'preferred':['N','NE','NW'],'min_gap':12,
        'font':{'family':'sans'},'size':15},
        {'id':'site-label','source_id':'site:A','text':'Declared surface site A',
        'anchor':list(sample.projected),'preferred':['S','SE','SW'],'min_gap':145,
        'font':{'family':'sans'},'size':15}]
    routes=[{'id':'concept-link','source_id':case['family'],'target_id':'site:A',
        'source_ports':[{'point':[xmin-90,ymin+35]}],'target_ports':[{'point':[xmax+90,ymax-15]}],
        'source_direction':[1,0],'target_direction':[1,0],'width':2,'clearance':5,
        'head_length':10,'head_width':8,'smoothing':12,'lead_length':42,'curve_tolerance':.08,
        'strategies':[{'routing_margin':v} for v in (4,12)],'max_nodes':900,'max_visibility_edges':500000,
        'max_search_states':100000,'max_curve_evaluations':50000,'max_curve_samples':256,
        'max_curve_segments':128,'max_curve_commands':1024,'ink':'AA764E'}]
    geometry=external_curve_geometry(canvas=[1200,675],obstacle_regions=[('specimen',case['family'],region)],labels=labels,routes=routes)
    registry=default_registry();register_curve_arrow_scene(registry,PreparedGeometry,font_faces={'sans':resolve_font('Arial')})
    compiler=SceneCompiler(registry=registry)
    scene={'schema_version':1,'page':{'width':1200,'height':675},'objects':[{
        'id':'annotations','type':'curve_arrow_scene','geometry':geometry,'style':{'stroke':None,'text_color':'294653'}}]}
    prepared=compiler.prepare(scene)[3][0].geometry.payload
    compiled=compiler.compile(scene)
    # Reuse the emitted annotation root on this task-created canvas. Its native
    # page coordinates remain final; parent group transform is identity.
    annotation=compiled.objects['annotations']._element
    next_id=max(int(p.get('id')) for p in canvas.slide._element.xpath('.//p:cNvPr'))+1
    for node in annotation.xpath('.//p:cNvPr'):
        node.set('id',str(next_id));next_id+=1
    canvas.slide.shapes._spTree.append(annotation)
    x,y=sample.projected
    marker=canvas.ellipse('site-A',x-4,y-4,8,8,'E4AF62','FFFFFF',.6)
    set_semantic_metadata(marker,{'role':'declared-functional-site','source_id':'site:A','uv':uv,
        'world':sample.world,'normal':sample.normal,'source_digest':plan.source_digest,'concept_only':True})
    return canvas,plan,{'annotation_source':scene,'unplaced':list(prepared.unplaced),
        'label_unplaced':list(dict(prepared.labels.diagnostics).get('unplaced',())),
        'costs':{'shapes':prepared.shape_count,'commands':prepared.path_commands},
        'body_obstacle_vertices':region.vertex_count,'site_uv':uv,
        'routing_reservations':dict(prepared.routing.reservations),'routing_measured':dict(prepared.routing.measured),
        'font_evidence':[asdict(font) for text in prepared.labels.texts for font in text.fonts],
        'font_scope':'local FreeType/RAQM estimates, not PowerPoint calibration'}


def build(out):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    manifest={'protocol':'surface_texture_benchmark_v1','base_commit':'e055243c72e8241ce33b32619a0e98a2e9f2f4ea',
        'powerpoint':{'render':'not run','visual':'not run','edit':'not run','save_reopen':'not run'},
        'diagnostics':'Every diagnostic PNG is marked NOT A POWERPOINT RENDER; it uses representative flat gradient stops.',
        'source_hashes':{str(p.relative_to(ROOT)):digest(p) for p in [Path(__file__),ROOT/'examples/surface_texture_cases.py',
            ROOT/'scripts/surface_texture.py',ROOT/'tests/test_surface_texture.py',ROOT/'references/surface-texture.md']},
        'readonly_runtime_hashes':{f'scripts/{name}.py':digest(ROOT/'scripts'/(name+'.py')) for name in
            ('surface_coordinates','oblique_tube_surface','native_color_field','surface_shading','planar_geometry',
             'path_regions','pptx_primitives','scene_compiler','scene_label','scene_curve_arrows','font_metrics')},
        'pairs':[],'integrated':[]}
    for case in cases():
        for scale,size in ((1,'original'),(.5,'publication')):
            for background,bg_name in (('FFFFFF','white'),('EDF2EF','color')):
                stem=case['name']+'-'+size+'-'+bg_name; pair={'id':stem,'source':source_record(case),'scale':scale,'background':background,'outputs':{}}
                signatures=[]
                for mode in ('A','B'):
                    started=perf_counter();canvas,plan=render_case(case,scale,background,mode)
                    path=out/(stem+'-'+mode+'.pptx');xml,report=save_check(canvas,path)
                    elapsed=perf_counter()-started;stats=native_stats(xml)
                    if stats['pictures']:raise AssertionError('native-only benchmark')
                    signatures.append(material_signature(xml))
                    evidence=inspect_mapping(xml,plan) if mode=='B' else {'scope':'fixed page-width negative baseline; not admitted as UV area geometry'}
                    if mode=='B':
                        expected=dict(plan.costs)
                        if stats['shapes']!=expected['shapes']+5 or stats['path_commands']!=expected['path_commands'] or stats['gradient_stops']!=expected['gradient_stops']:
                            raise AssertionError(('declared vs native cost',stats,expected))
                    if scale==1 and bg_name=='white':diagnostic(xml,out/(stem+'-'+mode+'-SOURCE-DIAGNOSTIC.png'),background)
                    params=out/(stem+'-'+mode+'-parameters.json')
                    write(params,{'source':source_record(case),'scale':scale,'background':background,'mode':mode,'plan':plan.record()})
                    pair['outputs'][mode]={'pptx':path.name,'sha256':digest(path),'parameters':params.name,'parameters_sha256':digest(params),
                        'generation_seconds':elapsed,'native':stats,'adapter_costs':dict(plan.costs),'oracle':evidence,
                        'strict_audit':{'errors':report['errors'],'warnings':report['warnings']},
                        'edit_cost':{'one_pigment_region_shapes':1,'all_pigment_regions':len(plan.pieces),'material_group':1}}
                if signatures[0]!=signatures[1]:raise AssertionError('A/B material geometry or shader differs')
                pair['same_geometry_camera_light_material_proof']='all material spPr XML byte-equal; source parameters/background/page size equal'
                manifest['pairs'].append(pair)
    for case in (cases()[0],cases()[2],cases()[4]):
        started=perf_counter()
        canvas,plan,details=integrated_figure(case);path=out/(case['family']+'-integrated.pptx')
        xml,report=save_check(canvas,path);probe=inspect_mapping(xml,plan)
        integrated_probe=inspect_integrated(xml,plan,details['site_uv'])
        write(out/(case['family']+'-integrated-source.json'),details)
        manifest['integrated'].append({'pptx':path.name,'sha256':digest(path),'native':native_stats(xml),
            'oracle':probe,'integrated_probe':integrated_probe,'generation_seconds':perf_counter()-started,**details})
    targets={'root':'Specimen','material':'Specimen / material','pigment_prefix':'Specimen / texture:',
             'integrated_site':'site-A','label':'annotations/labels/label:surface-label',
             'arrow':'annotations/edge:concept-link/shaft','state':'PowerPoint not run; main session serial checks required'}
    write(out/'powerpoint-targets.json',targets)
    write(out/'manifest.json',manifest)
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',required=True)
    args=parser.parse_args();result=build(args.out_dir)
    print(json.dumps({'out_dir':str(Path(args.out_dir).resolve()),'pairs':len(result['pairs']),
                      'integrated_figures':len(result['integrated']),'powerpoint':'not run'},ensure_ascii=False))
