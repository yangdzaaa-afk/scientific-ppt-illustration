# SPDX-License-Identifier: MIT
"""Six labelled concept diagrams, dense OOXML oracles and mesh cost references."""
import argparse
from dataclasses import replace
import hashlib
import json
from math import hypot,cos,sin,pi
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from smooth_surface import prepare_surface,emit_surface,RadiusTube,BentRibbon,SurfaceBudget
from surface_shading import SurfaceStyle
from spatial_geometry import emit_mesh_scene
from pptx_primitives import Canvas
from pptx import Presentation
from audit_pptx import audit
from smooth_surface_cases import cases,dense_oracle,reference_mesh,mesh_shader_oracle,analytic,projection,native_commands,native_gradient,gradient_at


def write(path,data):
    with path.open('x') as stream:json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def package(canvas,path):
    from lxml import etree
    canvas.save(path);report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
    restored=Presentation(path)
    return {'file':path.name,'sha256':sha(path),'bytes':path.stat().st_size,'slides':len(restored.slides),
        'native_audit':{'errors':0,'warnings':0,'media':0},'ZIP_CRC':'pass','XML_parse':'pass','Python_readback':'pass',
        'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run'}


class Diagram:
    """Keep preview instructions beside native primitives; never embeds images."""
    def __init__(self):self.canvas=Canvas(1200,675);self.preview=[]
    def rect(self,name,x,y,w,h,fill,stroke=None):
        self.preview.append(('rect',(x,y,w,h),fill,stroke));return self.canvas.rect(name,x,y,w,h,fill,stroke)
    def text(self,name,text,x,y,w,h,size=16,color='334B59'):
        self.preview.append(('text',(x+8,y+3,size),text,color));return self.canvas.text(name,text,x,y,w,h,size,hex_color=color)
    def line(self,name,points,color='82949D',width=1):
        commands=(('M',*points[0]),*(('L',*p) for p in points[1:]))
        self.preview.append(('line',points,color,width));return self.canvas.path(name,commands,None,color,width)
    def arrow(self,name,a,b,color='344F61',width=2):
        dx,dy=b[0]-a[0],b[1]-a[1];length=hypot(dx,dy);u,v=dx/length,dy/length
        self.line(name+' shaft',(a,(b[0]-9*u,b[1]-9*v)),color,width)
        points=(b,(b[0]-12*u+4.5*v,b[1]-12*v-4.5*u),(b[0]-12*u-4.5*v,b[1]-12*v+4.5*u))
        self.preview.append(('polygon',points,color,None));return self.canvas.path(name+' tip',
            (('M',*points[0]),('L',*points[1]),('L',*points[2]),('Z',)),color)
    def surface(self,name,surface,camera,style):
        prepared=prepare_surface(surface,camera,style=style);group=emit_surface(self.canvas,name,prepared)
        self.preview.append(('surface',prepared,group,None));return prepared,group


def draw(case):
    d=Diagram();d.rect('Paper',0,0,1200,675,'FFFFFF')
    d.text('Title',case['title'],55,26,1090,48,29,'263F4D')
    d.text('Variant',case['variant']+'  /  light '+('A' if case['components'][0][3].light[1]>0 else 'B'),58,81,1040,32,16,'607C8B')
    components=[]
    for name,surface,camera,style in case['components']:
        prepared,group=d.surface(name,surface,camera,style);components.append((name,prepared,group))
    if case['kind']=='flow':
        d.text('Inlet label','Inlet',90,173,150,30,18)
        d.line('Inlet leader',((180,204),(240,260)))
        d.text('Outlet label','Outlet',965,173,150,30,18)
        d.line('Outlet leader',((1020,204),(945,260)))
        d.arrow('Flow left',(350,300),(485,300),'FFFFFF',2.7)
        d.arrow('Flow right',(675,300),(810,300),'FFFFFF',2.7)
        d.text('Flow note','Flow direction (schematic)',420,370,450,30,17)
        d.text('Feature label','Continuous radius profile',390,150,450,30,18)
        d.line('Feature leader',((575,183),(575,254)))
        d.text('View label','Outer body shown in side view; interior flow is indicated by arrows.',180,420,850,35,15,'607C8B')
    elif case['kind']=='membrane':
        d.text('Coating label','Conductive sheet',80,126,270,30,18,'89613E')
        d.line('Coating leader',((260,156),(330,204)))
        d.text('Carrier label','Flexible carrier',960,354,220,34,18)
        d.line('Carrier leader',((970,392),(895,392)))
        upper,lower=components[0][1],components[1][1]
        y0=upper.camera.project(upper.surface.point(.5,-1))[1]
        y1=lower.camera.project(lower.surface.point(.5,1))[1]
        d.arrow('Assembly arrow',(580,y0+5),(580,y1-5),'607C8B',1.8)
        d.text('Assembly label','Assembly',610,(y0+y1)/2-12,170,28,14,'607C8B')
        d.arrow('Transport direction',(425,245),(555,245),'FFFFFF',2.4)
        d.text('Layer note','Exploded layers; zero-thickness sheets with explicit open ends.',220,max(480,lower.bounds[3]+4),850,23,12,'607C8B')
    else:
        d.rect('Collector',950,173,58,277,'DCE5E9','A2B4BE')
        d.rect('Collector contact',931,196,19,230,'9AAEB9')
        d.text('Collector label','Collector',975,124,170,30,18)
        d.line('Collector leader',((1040,155),(980,175)))
        d.text('Fiber label','Aligned filaments',95,128,310,30,18)
        d.line('Fiber leader',((245,160),(285,208)))
        for i,y in enumerate((225,310,395)):d.arrow('Directed transfer '+str(i),(425,y),(570,y),'FFFFFF',2)
        d.text('Bundle note','Separate conductive elements; assembly spacing is schematic.',220,459,850,30,15,'607C8B')
    name,surface,camera,style=case['components'][0]
    d.rect('Flat reference panel',64,530,390,105,'F3F6F7')
    d.text('Flat reference caption','Base color / no lighting',74,535,360,26,14,'607C8B')
    flat=replace(style,mode='flat');small_camera=replace(camera,origin=(260,589),scale=28 if case['kind']!='fiber' else 32)
    d.surface('Flat color reference',surface,small_camera,flat)
    d.rect('Light reference panel',760,530,375,105,'F3F6F7')
    d.text('Light reference caption','Same geometry / diagram lighting',768,535,355,26,14,'607C8B')
    d.surface('Lighting reference',surface,replace(camera,origin=(945,589),scale=28 if case['kind']!='fiber' else 32),style)
    d.text('Concept declaration','Analytic concept  |  normalized dimensions  |  no experimental or simulation data',60,638,1100,25,12,'758A96')
    return d,components


def preview(diagram,path):
    """Diagnostic Pillow rendering of the native paths; not Office evidence."""
    from PIL import Image,ImageDraw,ImageFont
    from path_geometry import flatten_path
    scale=2;image=Image.new('RGB',(2400,1350),'white')
    def color(s):return '#'+s if s else None
    def points(ps):return tuple((round(x*scale),round(y*scale)) for x,y in ps)
    for kind,value,fill,extra in diagram.preview:
        pen=ImageDraw.Draw(image)
        if kind=='rect':
            x,y,w,h=value;pen.rectangle((x*scale,y*scale,(x+w)*scale,(y+h)*scale),fill=color(fill),outline=color(extra))
        elif kind=='text':
            from font_metrics import resolve_font
            x,y,size=value;font=ImageFont.truetype(resolve_font('Arial').path,round(size*1.25*scale))
            pen.text((x*scale,y*scale),fill,font=font,fill=color(extra))
        elif kind=='line':pen.line(points(value),fill=color(fill),width=max(1,round(extra*scale)))
        elif kind=='polygon':pen.polygon(points(value),fill=color(fill))
        elif kind=='surface':
            prepared,group=value,fill
            for patch,shape in zip(prepared.patches,group.shapes):
                commands,viewport=native_commands(shape)
                paths=flatten_path(commands,tolerance=.04).subpaths
                if patch.stroke is not None:
                    for subpath in paths:ImageDraw.Draw(image).line(points(subpath.points),fill=color(patch.stroke),width=max(1,round(patch.stroke_width*scale)))
                    continue
                mask=Image.new('L',image.size,0)
                for subpath in paths:ImageDraw.Draw(mask).polygon(points(subpath.points),fill=255)
                stops,angle=native_gradient(shape);x,y,w,h=viewport
                # The preview follows the same declared RGB interpolation;
                # dense validation independently decodes the actual OOXML.
                count=max(2,round((w if angle==0 else h)*scale));ramp=Image.new('RGB',(count,1) if angle==0 else (1,count))
                ramp.putdata([tuple(max(0,min(255,round(v))) for v in gradient_at((viewport,stops,angle),
                    (x+i*w/(count-1),y) if angle==0 else (x,y+i*h/(count-1)))) for i in range(count)])
                rectangle=(round(x*scale),round(y*scale),round((x+w)*scale),round((y+h)*scale))
                tile=ramp.resize((max(1,rectangle[2]-rectangle[0]),max(1,rectangle[3]-rectangle[1])))
                layer=Image.new('RGB',image.size);layer.paste(tile,rectangle[:2]);image.paste(layer,(0,0),mask)
    image.resize((1200,675),Image.Resampling.LANCZOS).save(path)


def rejections():
    from spatial_geometry import Camera
    surface=RadiusTube(8,(.8,.4,.4,.8));camera=Camera(azimuth=0,elevation=0,scale=60)
    probes={
        'nonfinite_radius':lambda:RadiusTube(8,(.8,float('nan'),.4,.8)),
        'pinched_radius':lambda:RadiusTube(8,(.8,0,.4,.8)),
        'oblique_tube':lambda:prepare_surface(surface,replace(camera,azimuth=8)),
        'perspective':lambda:prepare_surface(surface,Camera('perspective')),
        'folded_ribbon':lambda:prepare_surface(BentRibbon(((0,0,0),(2,0,1),(-1,0,1),(3,0,0)),1),camera),
        'invalid_parameter':lambda:surface.point(.5,float('inf'))}
    probes.update({key:(lambda key=key:prepare_surface(surface,camera,
        budget=SurfaceBudget(**{key:2 if key=='max_stops' else 1}))) for key in SurfaceBudget.__dataclass_fields__})
    result={}
    for name,probe in probes.items():
        try:probe()
        except ValueError as error:result[name]={'class':type(error).__name__,'message':str(error),'Canvas':'not created','fallback':False}
        else:raise AssertionError('rejection probe unexpectedly accepted: '+name)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--preview',action='store_true',help='diagnostic Pillow PNGs; never PPT media or PowerPoint evidence')
    args=parser.parse_args(argv);out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    records={}
    for case in cases():
        start=perf_counter();diagram,components=draw(case);elapsed=perf_counter()-start
        component_records=[]
        for name,prepared,group in components:
            oracle=dense_oracle(prepared,group)
            native_count=len(group._element.xpath('.//p:sp | .//p:grpSp'))+1
            if native_count!=prepared.shape_count or len(group._element.xpath('.//a:path/*'))!=prepared.path_commands:
                raise AssertionError('native surface costs differ from prepared plan')
            component_records.append({'name':name,'family':type(prepared.surface).__name__,'parameters':prepared.record(),
                'oracle':oracle,'shapes':prepared.shape_count,'path_commands':prepared.path_commands})
        # One representative object per full diagram gets an equal-contour
        # faceted comparison, including the same declared RGB light model.
        name,prepared,group=components[0];start=perf_counter();mesh,cost=reference_mesh(prepared);mesh_time=perf_counter()-start
        baseline=Canvas(1200,675);emit_mesh_scene(baseline,'Equal-contour mesh',mesh)
        mesh_file=package(baseline,out/(case['name']+'-mesh.pptx'))
        surface_only=Canvas(1200,675);emit_surface(surface_only,'Analytic surface',prepared)
        vector_file=package(surface_only,out/(case['name']+'-surface.pptx'))
        cost.update({'prepare_seconds':mesh_time,'package':mesh_file,'contour_chord_error_measured_px':component_records[0]['oracle']['mesh_contour_chord_error_measured_px']})
        count=len(diagram.canvas.slide._element.xpath('.//p:sp | .//p:grpSp'))
        commands=len(diagram.canvas.slide._element.xpath('.//a:path/*'))
        if count>350 or commands>2500:raise AssertionError('full diagram publication object/path budget exceeded')
        full_file=package(diagram.canvas,out/(case['name']+'.pptx'))
        if args.preview:preview(diagram,out/(case['name']+'-diagnostic.png'))
        cost['shader_oracle']=mesh_shader_oracle(prepared,mesh,cost)
        record={'title':case['title'],'variant':case['variant'],'scope':'Analytic normalized conceptual construction; no measured/simulation data.',
            'prepare_and_draw_seconds':elapsed,'full_native_objects':count,'full_path_commands':commands,'components':component_records,
            'full_package':full_file,'representative_surface_package':vector_file,'mesh_comparison':cost,
            'shape_ratio_surface_over_mesh':prepared.shape_count/mesh.shape_count,
            'publication_scale_probe':dict(prepare_surface(prepared.surface,replace(prepared.camera,scale=prepared.camera.scale*.5),style=prepared.style).evidence),
            'PowerPoint_targets':{'file':full_file['file'],'root':name,'gradient_leaf':next(s.name for s in group.shapes if '/ front-gradient ' in s.name),
                'edge_leaf':next(s.name for s in group.shapes if '/ end-edge ' in s.name),
                'checks':'Inspect curvature, light coherence, native seams, labels/arrows. Move root and a gradient leaf in independent copies; recolor a flat/edge leaf; save and reopen.'}}
        write(out/(case['name']+'-evidence.json'),record);records[case['name']]=record
        print(case['name'],'full',count,'objects;',prepared.shape_count,'surface vs',mesh.shape_count,'mesh shapes;',
              'dense RGB',round(component_records[0]['oracle']['RGB_shader_error_measured'],3),'outline px',round(component_records[0]['oracle']['native_outline_paired_error_measured_px'],6),flush=True)
    source_paths=[ROOT/'scripts/smooth_surface.py',ROOT/'scripts/surface_shading.py',Path(__file__),ROOT/'examples/smooth_surface_cases.py',
        ROOT/'tests/test_smooth_surface.py',ROOT/'references/smooth-surfaces.md',
        ROOT/'scripts/path_geometry.py',ROOT/'scripts/pptx_primitives.py',ROOT/'scripts/spatial_geometry.py']
    manifest={'protocol':'analytic_surface_benchmark_v1','source_sha256':{str(p.relative_to(ROOT)):sha(p) for p in source_paths},
        'geometry_error':'analytic projected cubics; adaptive chord bounds and native control displacement separately recorded',
        'shading_error':'independent dense RGB interpolation model, actual OOXML decoded; measured, not global proof or Office pixels',
        'publication_budget':{'max_full_native_objects':350,'max_full_path_commands':2500},
        'preview':'Diagnostic Pillow render only; not PowerPoint render; PNGs not embedded in PPTX',
        'sources':['https://agg.sourceforge.net/antigrain.com/research/adaptive_bezier/',
            'https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lineargradientfill?view=openxml-3.0.1'],
        'cases':records,'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run'}
    write(out/'rejection-matrix.json',rejections())
    write(out/'benchmark-manifest.json',manifest)
    print('6 labelled diagrams + 6 analytic-only + 6 equal-contour mesh packages ->',out,flush=True)


if __name__=='__main__':main()
