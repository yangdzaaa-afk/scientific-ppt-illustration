# SPDX-License-Identifier: MIT
"""Build complete native optical figures, independent XML evidence and diagnostics."""
import argparse
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from math import cos,exp,pi,sin,radians
from pathlib import Path
import sys
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import U
from scene_compiler import SceneCompiler
from optical_cases import cases


def decoded_commands(shape):
    """Independent decode of actual DrawingML grid and rounded shape frame."""
    path=shape._element.xpath('.//a:custGeom/a:pathLst/a:path')[0]
    w,h=float(path.get('w')),float(path.get('h'))
    result=[]
    for command in path:
        name=command.tag.rsplit('}',1)[-1]
        op={'moveTo':'M','lnTo':'L','cubicBezTo':'C','quadBezTo':'Q','close':'Z'}[name]
        values=[]
        for point in command:
            values.extend((shape.left/U+float(point.get('x'))/w*shape.width/U,
                           shape.top/U+float(point.get('y'))/h*shape.height/U))
        result.append((op,*values))
    return tuple(result)


def sample_commands(commands,steps=64):
    """Independent Bernstein sampling used only for numeric/preview inspection."""
    parts=[];points=[];current=None;start=None
    for op,*values in commands:
        if op=='M':
            if points:parts.append(points)
            current=start=tuple(values);points=[current]
        elif op=='L':current=tuple(values);points.append(current)
        elif op=='Z':
            points.append(start);parts.append(points);points=[];current=start
        else:
            controls=[current,*[tuple(values[i:i+2]) for i in range(0,len(values),2)]]
            for i in range(1,steps+1):
                t=i/steps;u=1-t
                weights=(u*u,2*u*t,t*t) if op=='Q' else (u**3,3*u*u*t,3*u*t*t,t**3)
                points.append(tuple(sum(p[j]*v for p,v in zip(controls,weights)) for j in (0,1)))
            current=controls[-1]
    if points:parts.append(points)
    return parts


def signed_area(points):
    return sum(x*v-u*y for (x,y),(u,v) in zip(points,points[1:]+points[:1]))/2


def xml_evidence(plan,identity,objects):
    rows=[];ordered=[]
    group=objects[identity]
    if [s.name for s in group.shapes]!=[identity+'_'+l.role for l in plan.layers]:
        raise ValueError('native optical role order changed')
    for layer in plan.layers:
        name=identity+'_'+layer.role;shape=objects[name];native=decoded_commands(shape)
        if any(row[0]!=decoded[0] or len(row)!=len(decoded) for row,decoded in zip(layer.commands,native)):
            raise ValueError('native optical command type changed')
        displacement=max((abs(x-y) for row,decoded in zip(layer.commands,native)
            for x,y in zip(row[1:],decoded[1:])),default=0)
        if len(native)!=len(layer.commands) or displacement>.0011:
            raise ValueError('native coordinate quantization exceeds case limit')
        if layer.paint:
            if len(layer.paint.stops)>1:
                colors=shape._element.xpath('./p:spPr/a:gradFill/a:gsLst/a:gs')
                actual=[]
                for item in colors:
                    color=item[0];alpha=color.find('{http://schemas.openxmlformats.org/drawingml/2006/main}alpha')
                    actual.append((int(item.get('pos')),color.get('val'),int(alpha.get('val')) if alpha is not None else 100000))
                expected=[(round(p*100000),c.upper(),round(a*100000)) for p,c,a in layer.paint.stops]
                if actual!=expected:raise ValueError('native gradient color/alpha stop mismatch '+name)
                gradient=shape._element.xpath('./p:spPr/a:gradFill')[0]
                linear=gradient.find('{http://schemas.openxmlformats.org/drawingml/2006/main}lin')
                if (gradient.get('rotWithShape')!='1' or linear is None or
                    int(linear.get('ang'))!=round(layer.paint.angle%360*60000)):
                    raise ValueError('native optical gradient direction changed')
            else:
                color=shape._element.xpath('./p:spPr/a:solidFill/a:srgbClr')[0]
                alpha=color.find('{http://schemas.openxmlformats.org/drawingml/2006/main}alpha')
                actual_alpha=int(alpha.get('val')) if alpha is not None else 100000
                if actual_alpha!=round(layer.paint.stops[0][2]*100000):raise ValueError('native alpha mismatch')
        if layer.stroke:
            color=shape._element.xpath('./p:spPr/a:ln/a:solidFill/a:srgbClr')[0]
            alpha=color.find('{http://schemas.openxmlformats.org/drawingml/2006/main}alpha')
            actual_alpha=int(alpha.get('val')) if alpha is not None else 100000
            if color.get('val')!=layer.stroke[0].upper() or actual_alpha!=round(layer.stroke[1]*1000):
                raise ValueError('native optical edge alpha/color changed')
        parts=sample_commands(native)
        rows.append({'role':layer.role,'name':name,'commands':len(native),
            'max_coordinate_displacement':displacement,
            'signed_subpath_areas':[signed_area(p) for p in parts if p[0]==p[-1]]})
        ordered.append(name)
    il,it,ir,ib=plan.section.inner;scale=plan.view.scale;radius=(ir-il)/2
    oracle={'empty_liquid':plan.liquid.level==0}
    if plan.liquid.level:
        volume=decoded_commands(objects[identity+'_liquid_bulk'])
        actual=sum(signed_area(p) for p in sample_commands(volume,256))
        expected=((ir-il)*(ib-it)*plan.liquid.level+pi*radius**2*plan.section.depth_ratio)*scale**2
        if abs(actual-expected)>max(.01,expected*.00035):raise ValueError('independent liquid area oracle failed')
        axis=plan.view.origin[1]+(ib-(ib-it)*plan.liquid.level)*scale
        meniscus=decoded_commands(objects[identity+'_meniscus'])
        left=(plan.view.origin[0]+il*scale,axis);right=(plan.view.origin[0]+ir*scale,axis)
        error=max(abs(a-b) for point,reference in ((meniscus[0][1:],left),(meniscus[-1][-2:],right))
                  for a,b in zip(point,reference))
        if error>.0011:raise ValueError('independent liquid-wall contact oracle failed')
        oracle.update(ideal_projected_liquid_area=expected,native_sampled_liquid_area=actual,
            relative_area_difference=abs(actual-expected)/expected,
            independent_axis_y=axis,maximum_contact_displacement=error,
            opacity_bottom_formula=1-(1-plan.liquid.opacity)*exp(-plan.liquid.optical_depth*plan.liquid.level),
            scope='analytic rectangle + ellipse area and wall endpoints; cubic approximation and native rounding included in case thresholds')
    ring_role='mouth_ring' if plan.section.kind=='cylinder' else 'window_frame'
    ring_parts=sample_commands(decoded_commands(objects[identity+'_'+ring_role]),256)
    areas=[signed_area(p) for p in ring_parts]
    if len(areas)!=2 or areas[0]<=0 or areas[1]>=0:raise ValueError('independent ring-hole winding oracle failed')
    oracle['true_ring_hole']={'role':ring_role,'outer_signed_area':areas[0],'hole_signed_area':areas[1]}
    return {'source_sha256':plan.source_sha256,'plan_sha256':plan.plan_sha256,
        'cost':dict(plan.cost),'role_order':ordered,'layers':rows,
        'anchors':dict(plan.anchors),'parameters':{'section':asdict(plan.section),'glass':asdict(plan.glass),
            'liquid':asdict(plan.liquid),'view':asdict(plan.view),'light':asdict(plan.light)},
        'model_evidence':dict(plan.evidence),'independent_section_oracle':oracle,
        'scope':'encoded coordinate/alpha/order and section geometry checks only; not rendered pixels'}


def index_shapes(shapes):
    result={}
    for shape in shapes:
        result[shape.name]=shape
        if hasattr(shape,'shapes'):result.update(index_shapes(shape.shapes))
    return result


def diagnostic_preview(scene,path):
    """Pillow diagnostic of source geometry, not a PowerPoint render/emulator."""
    from PIL import Image,ImageDraw,ImageFont
    from scene_compiler import SceneCompiler
    # Scene uses only standard nodes; prepare validates before diagnostic output.
    SceneCompiler().prepare(scene)
    image=Image.new('RGBA',(1200,760),(255,255,255,255))
    from font_metrics import resolve_font
    font_path=resolve_font('Arial').path
    def render(node):
        if node['type']=='group':
            for child in node['children']:render(child)
            return
        geometry=node['geometry'];style=node.get('style',{});kind=node['type']
        if kind=='text':
            draw=ImageDraw.Draw(image)
            try:font=ImageFont.truetype(font_path,round(style.get('font_size',14)*1.25))
            except OSError:font=ImageFont.load_default()
            draw.text((geometry['x']+3,geometry['y']+3),geometry['text'],font=font,fill='#'+style.get('text_color','333333'))
            return
        if kind=='rect':
            x,y,w,h=(geometry[k] for k in ('x','y','width','height'))
            parts=[[(x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)]]
        else:parts=sample_commands(geometry['commands'])
        mask=Image.new('L',image.size,0);md=ImageDraw.Draw(mask)
        fill=style.get('fill')
        if fill is not None:
            closed=[p for p in parts if p[0]==p[-1]]
            for p in sorted(closed,key=lambda p:abs(signed_area(p)),reverse=True):
                md.polygon(p,fill=255 if signed_area(p)>0 else 0)
            overlay=Image.new('RGBA',image.size,(0,0,0,0))
            bounds=mask.getbbox()
            if bounds:
                l,t,r,b=bounds
                if isinstance(fill,dict):
                    stops=sorted(fill['stops']);angle=radians(fill.get('angle',0));dx,dy=cos(angle),sin(angle)
                    lo=min(0,dx)+min(0,dy);span=abs(dx)+abs(dy)
                    pixels=[]
                    for py in range(t,b):
                        for px in range(l,r):
                            s=((px-l)/max(1,r-l)*dx+(py-t)/max(1,b-t)*dy-lo)/span*100
                            pair=next(((a,z) for a,z in zip(stops,stops[1:]) if a[0]<=s<=z[0]),(stops[0],stops[0]) if s<stops[0][0] else (stops[-1],stops[-1]))
                            a,z=pair;ratio=(s-a[0])/(z[0]-a[0]) if z[0]!=a[0] else 0
                            first=tuple(int(a[1][i:i+2],16) for i in (0,2,4))+(a[2]*2.55,)
                            last=tuple(int(z[1][i:i+2],16) for i in (0,2,4))+(z[2]*2.55,)
                            pixels.append(tuple(round(v+(u-v)*ratio) for v,u in zip(first,last)))
                    patch=Image.new('RGBA',(r-l,b-t));patch.putdata(pixels);overlay.paste(patch,(l,t))
                else:
                    color,alpha=(fill,100) if isinstance(fill,str) else fill
                    overlay.paste(tuple(int(color[i:i+2],16) for i in (0,2,4))+(round(alpha*2.55),),(l,t,r,b))
                from PIL import ImageChops
                overlay.putalpha(ImageChops.multiply(overlay.getchannel('A'),mask));image.alpha_composite(overlay)
        stroke=style.get('stroke')
        if stroke:
            color,alpha=(stroke,100) if isinstance(stroke,str) else stroke
            overlay=Image.new('RGBA',image.size,(0,0,0,0));draw=ImageDraw.Draw(overlay)
            rgba=tuple(int(color[i:i+2],16) for i in (0,2,4))+(round(alpha*2.55),)
            for p in parts:draw.line(p,fill=rgba,width=max(1,round(style.get('line_width',1))))
            image.alpha_composite(overlay)
    for node in scene['objects']:render(node)
    draw=ImageDraw.Draw(image);draw.rectangle((0,741,1200,760),fill=(38,63,75,255))
    draw.text((12,744),'SOURCE PLAN DIAGNOSTIC - NOT POWERPOINT; gradient interpolation is illustrative',fill='white')
    image.convert('RGB').save(path)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args(argv);started=perf_counter();prepared=[]
    for name,scene,plans in cases():
        compiled=SceneCompiler().compile(scene)
        records={identity:xml_evidence(plan,identity,compiled.objects) for identity,plan in plans}
        prepared.append((name,scene,plans,compiled,records))
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    page_records=[];deck=prepared[0][3].canvas
    for index,(name,scene,plans,compiled,records) in enumerate(prepared):
        target=out/(name+'.pptx');compiled.canvas.save(target)
        presentation=Presentation(target);saved=index_shapes(presentation.slides[0].shapes)
        saved_records={identity:xml_evidence(plan,identity,saved) for identity,plan in plans}
        if records!=saved_records:raise ValueError('optical saved native evidence changed')
        report=audit(target,require_native=True)
        if report['errors'] or report['warnings']:raise ValueError('optical native audit failed '+str(report))
        (out/(name+'.scene.json')).write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
        diagnostic_preview(scene,out/(name+'-plan-diagnostic.png'))
        if index:
            slide=deck.presentation.slides.add_slide(deck.presentation.slide_layouts[6])
            for shape in compiled.canvas.slide.shapes:slide.shapes._spTree.insert_element_before(deepcopy(shape._element),'p:extLst')
        page_records.append({'page':index+1,'case':name,'pptx':target.name,'sha256':sha256(target.read_bytes()).hexdigest(),
            'scene_sha256':compiled.source_sha256,'native_objects':len(compiled.objects),
            'optical_plans':records,'native_audit':{'errors':report['errors'],'warnings':report['warnings'],
                'media_files':report['media_files'],'package_image_usage':report['package_image_usage']},
            'powerpoint_review_objects':[identity+'_'+role for identity,plan in plans for role in
                ('liquid_bulk','meniscus','front_wall','light_highlight') if role in [l.role for l in plan.layers]]})
    combined=out/'optical-science.pptx';deck.save(combined)
    report=audit(combined,require_native=True)
    if report['errors'] or report['warnings']:raise ValueError('combined optical native audit failed')
    sources={str(Path(__file__).relative_to(ROOT)):sha256(Path(__file__).read_bytes()).hexdigest()}
    for relative in ('examples/optical_cases.py','scripts/optical_layers.py','scripts/scene_optical.py'):
        sources[relative]=sha256((ROOT/relative).read_bytes()).hexdigest()
    manifest={'schema_version':1,'source_hashes':sources,'generation_seconds':perf_counter()-started,
        'combined_pptx':combined.name,'combined_sha256':sha256(combined.read_bytes()).hexdigest(),
        'pages':page_records,'powerpoint_status':'not run; main serial render, visual review and edit/save/reopen required',
        'diagnostic_scope':'Pillow source-plan sketches only; not PPT/Office previews or a native gradient interpolation emulator',
        'limits':['Static front-view cylinder/flat window sections, no arbitrary transparent meshes or multibody visibility solver.',
            'Fresnel/grazing, absorption/depth and meniscus are bounded visual proxies, not calibrated physical optics.',
            'Native gradient/alpha XML checks do not promise rendered color/opacity equality.',
            'Internal slot order is caller-selected; no exact refraction, volumetric interpenetration or ray tracing.',
            'Native shape editing does not rerun optical preparation; regenerate to change section or liquid parameters.']}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(str(combined));print('3 complete figures / 6 variants / 8 optical components; native-only audit clean')


if __name__=='__main__':main()
