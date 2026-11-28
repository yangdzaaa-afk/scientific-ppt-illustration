# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Original native probes for PowerPoint aperture and zero-extrusion inspection.

Pass --out-dir for a directory that does not exist. No reference artwork is
loaded, and no renderer or Office process is started. Existing output is refused.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import Canvas,native3d,transform_path
from scientific_components import plate_profile
from audit_pptx import audit
from pptx import Presentation

N={'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
   'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


def title(canvas,text,subtitle):
    canvas.text(text+' / title',text,40,22,1120,48,26,'263D4A')
    canvas.text(text+' / subtitle',subtitle,42,78,1115,42,14,'526C7A')


def build():
    """Return two native diagnostic pages and the controlled 3D parameters."""
    canvas=Canvas()
    title(canvas,'Native 3D apertures: one geometry, three views',
          'The wide colour bands are behind every aperture. Inspect continuity and visible hole walls in PowerPoint.')
    profile=plate_profile(180,235,
        round_holes=((24,24,10),(156,24,10),(24,211,10),(156,211,10)),
        window=(52,64,76,108))
    cameras=[('Front',(0,0,0)),('Rotate left',(20,330,0)),('Rotate right',(20,30,0))]
    records=[]
    for index,(name,rotation) in enumerate(cameras):
        center=210+390*index;parts=[]
        # Bands extend past the plate to cover projected holes in every view.
        for band,(fill,offset) in enumerate(zip(('F3CD28','00AEC7','B32A91','162E52'),(-150,-75,0,75))):
            parts.append(canvas.rect(f'{name} / background band {band+1}',center+offset,145,75,360,fill))
        plate=canvas.path(name+' / compound apertured plate',
                          transform_path(profile,origin=(center-90,205)),'B5BEC7','445A68',.8)
        native3d(plate,depth=12,bevel_top=(1.5,1.2),bevel_bottom=(1.5,1.2),
                 bevel_type='angle',material='metal',camera='orthographicFront',rotation=rotation,
                 light='threePt',direction='tl',light_rotation=(0,0,25),extrusion_color='5B6B79')
        parts.append(plate)
        canvas.group(name+' / complete probe',parts)
        canvas.text(name+' / label',name,center-135,526,290,34,18,'263D4A')
        canvas.text(name+' / camera',f'camera lat/lon/rev: {rotation[0]}/{rotation[1]}/{rotation[2]}',
                    center-145,565,310,28,11,'526C7A')
        records.append({'page':1,'shape':plate.name,'camera':'orthographicFront',
                        'rotation_deg':rotation,'extrusion_pt':12,
                        'top_bevel_pt':[1.5,1.2],'bottom_bevel_pt':[1.5,1.2],
                        'contours':6,'apertures':5,'same_geometry':True})
    canvas.text('Aperture inspection note',
                'Same outline, fill, thickness, bevel and lighting. Only camera rotation changes. All holes are compound-path contours.',
                55,622,1100,30,12,'526C7A')

    canvas.slide=canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    title(canvas,'Zero extrusion: asymmetric top and bottom bevels',
          'A parameter diagnostic, not a claim about a physical particle. The two rows use the same native ellipse geometry.')
    variants=[('A: top dominant',(24,20),(6,4)),
              ('B: bevels swapped',(6,4),(24,20)),
              ('C: bottom removed',(24,20),(0,0))]
    views=[('Oblique',(25,325,0),290),('Side request',(0,90,0),490)]
    for column,(name,top,bottom) in enumerate(variants):
        center=260+365*column
        canvas.text(name+' / heading',name,center-135,131,300,34,17,'263D4A')
        canvas.text(name+' / parameters',f'Top w/h {top[0]}/{top[1]} pt; bottom {bottom[0]}/{bottom[1]} pt',
                    center-135,171,300,29,11,'526C7A')
        for view,rotation,y in views:
            parts=[]
            parts.append(canvas.rect(f'{name} / {view} backdrop',center-110,y-75,220,150,'E8F0F2'))
            parts.append(canvas.rect(f'{name} / {view} reference stripe',center-110,y-3,220,6,'AAC2CB'))
            particle=canvas.ellipse(f'{name} / {view} particle',center-60,y-60,120,120,'B5D2D8','526C7A',.6)
            native3d(particle,depth=0,bevel_top=top,bevel_bottom=bottom,
                     bevel_type='circle',bottom_bevel_type='circle',material='softmetal',
                     camera='orthographicFront',rotation=rotation,light='threePt',
                     direction='tl',light_rotation=(0,0,25),extrusion_color='7596A4')
            parts.append(particle)
            canvas.group(name+' / '+view+' probe',parts)
            records.append({'page':2,'shape':particle.name,'camera':'orthographicFront',
                            'rotation_deg':rotation,'extrusion_pt':0,
                            'top_bevel_pt':top,'bottom_bevel_pt':bottom,
                            'ellipse_diameter_px':120,'bevel_preset':'circle',
                            'material':'softmetal','light':'threePt',
                            'light_direction':'tl','light_rotation_deg':[0,0,25]})
    canvas.text('Oblique row label','OBLIQUE\n25 / 325 / 0',35,245,130,70,12,'526C7A')
    canvas.text('Side row label','SIDE REQUEST\n0 / 90 / 0',35,445,130,70,12,'526C7A')
    canvas.text('Bevel inspection note',
                'All extrusionH = 0. Compare A/B for top-bottom exchange, A/C for bottom contribution; confirm actual camera orientation visually.',
                48,604,1110,47,12,'526C7A')
    return canvas,records


def generate(out_dir):
    """Create a new directory; preserve any existing file or directory."""
    destination=Path(out_dir).expanduser().absolute()
    destination.mkdir(parents=True,exist_ok=False)
    output=destination/'native-aperture-bevel-probes.pptx'
    canvas,records=build()
    canvas.save(output)
    restored=Presentation(output)
    assert len(restored.slides)==2
    for record in records:
        page=restored.slides[record['page']-1]
        descendants=[shape for group in page.shapes if hasattr(group,'shapes') for shape in group.shapes]
        shape=next(item for item in descendants if item.name==record['shape'])
        settings=shape._element.spPr.find('a:sp3d',N)
        assert int(settings.get('extrusionH'))==record['extrusion_pt']*12700
        for tag,key in (('a:bevelT','top_bevel_pt'),('a:bevelB','bottom_bevel_pt')):
            bevel=settings.find(tag,N)
            assert [int(bevel.get(value)) for value in ('w','h')]==[round(value*12700) for value in record[key]]
    structure=audit(output,require_native=True)
    assert not structure['errors'],structure['errors']
    write_json(destination/'native-probes-audit.json',structure)
    manifest={'pptx':str(output),'generator':str(Path(__file__).resolve()),
              'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'pptx_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
              'page_count':2,'records':records,
              'structural_verification':{'saved_reopened':True,'native_only':True,
                                         'errors':structure['errors'],'warnings':structure['warnings']},
              'powerpoint_verification':{'performed':False,
                'page_1':['All 5 apertures reveal the correct band behind them in each view.',
                          'Plate thickness and hole walls appear coherent; no white masks fill the holes.'],
                'page_2':['Confirm oblique and side camera orientation.',
                          'Compare top/bottom bevel exchange and removal with extrusionH=0.',
                          'Do not infer measured physical shape from these appearance controls.']}}
    write_json(destination/'native-probes-manifest.json',manifest)
    return manifest


def write_json(path,value):
    with path.open('x',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2);stream.write('\n')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path,help='A new output directory; existing paths are refused')
    args=parser.parse_args(argv)
    manifest=generate(args.out_dir)
    print(json.dumps({'pptx':manifest['pptx'],'pages':manifest['page_count'],
                      'native_audit_errors':len(manifest['structural_verification']['errors']),
                      'native_audit_warnings':len(manifest['structural_verification']['warnings'])},ensure_ascii=False))


if __name__=='__main__':main()
