# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Four original native geometry recipes; requires a new --out-dir.

No source artwork or renderer is loaded. These are schematic contour/native
3D constructions, not pipe sweeps, shell booleans or a physical surface model.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import Canvas,MATERIALS,native3d,native_scene,transform_path
from contour_geometry import (annular_sector_path,centerline_path,corrugated_profile,
                              radial_paths,ribbon_path,wave_edge_path)
from audit_pptx import audit
from pptx import Presentation


def heading(canvas,title,subtitle):
    canvas.text(title+' / heading',title,42,24,1120,48,26,'263D4A')
    canvas.text(title+' / subtitle',subtitle,44,79,1110,50,14,'526C7A')


def page(canvas,title,subtitle):
    canvas.slide=canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    heading(canvas,title,subtitle)


def caption(canvas,name,text,x,y,width=470):
    canvas.text(name,text,x,y,width,48,12,'526C7A')


def build():
    canvas=Canvas();records=[]
    heading(canvas,'Smooth bands and wide curved lines',
            'One continuous centerline generates an editable closed band, or one open wide line with native bevels.')
    centers=((0,0),(65,-10),(115,60),(185,95),(265,55))
    widths=(24,28,36,30,24)
    closed=canvas.path('Closed band / one contour',transform_path(ribbon_path(centers,widths),origin=(140,250)),
                       MATERIALS['glass'],'738F9B',.7)
    native3d(closed,depth=4,bevel_top=(3,4),bevel_bottom=(2,2),material='softmetal',
             camera='orthographicFront',rotation=(20,340,0),light='threePt',direction='tl')
    canvas.text('Closed band label','A: centerline + variable width',110,420,455,35,19,'263D4A')
    caption(canvas,'Closed band note','Closed path; width changes by knot. Planar offset; no hollow pipe.',110,469,480)
    opened=canvas.path('Wide curve / open centerline',transform_path(centerline_path(centers),origin=(710,250)),
                       None,'B9A278',32)
    native3d(opened,depth=0,bevel_top=(12.8,12.8),bevel_bottom=(12.8,12.8),
             material='softmetal',camera='orthographicFront',rotation=(20,340,0),light='threePt',direction='tl')
    canvas.text('Wide curve label','B: wide line + zero-depth bevel',680,420,480,35,19,'263D4A')
    caption(canvas,'Wide curve note','Open path; line width plus bevel create volume. Ends stay on the curve.',680,469,480)
    records.append({'page':1,'mechanism':'closed band / wide open line','centerline_px':centers,
                    'closed_widths_px':widths,'closed_depth_pt':4,'open_line_width_px':32,
                    'open_depth_pt':0,'open_top_bottom_bevel_pt':[12.8,12.8],
                    'boundary':'Schematic editable contours; no true pipe sweep or fluid bore is claimed.'})

    page(canvas,'Annular walls and an open half-cylinder',
         'Outer and reversed inner arcs keep the opening real. All three walls use the same radii, depth and view.')
    for index,(name,sweep) in enumerate((('Ring wall',360),('Open cavity wall',270),('Half-cylinder wall',180))):
        cx=210+390*index;cy=300
        canvas.rect(name+' / background probe',cx-115,cy-105,230,260,'E7BC4A')
        canvas.rect(name+' / background stripe',cx-10,cy-105,55,260,'00A8C3')
        commands=annular_sector_path(cx,cy,78,50,start_deg=0,sweep_deg=sweep)
        wall=canvas.path(name+' / compound contour',commands,'AABBC4','506C7A',.7)
        native3d(wall,depth=60,bevel_top=(1.5,2),bevel_bottom=(1.5,2),
                 bevel_type='angle',material='metal',camera='isometricOffAxis2Right',
                 light='threePt',direction='tl',extrusion_color='61798B')
        canvas.text(name+' / label',name,cx-140,479,310,35,18,'263D4A')
        caption(canvas,name+' / note',f'R 78/50 px · sweep {sweep}° · depth 60 pt.',cx-145,527,310)
        records.append({'page':2,'name':name,'outer_radius_px':78,'inner_radius_px':50,
                        'sweep_deg':sweep,'depth_pt':60,'top_bottom_bevel_pt':[1.5,2],
                        'boundary':'Native annular-profile extrusion, not a general shell boolean.'})

    page(canvas,'Radial units with one original leaf profile',
         'Unit positions and forward directions rotate together. Each leaf stays independently editable inside its group.')
    leaf=[('M',0,0),('C',20,-18,62,-24,92,0),('C',65,15,25,17,0,0),('Z',)]
    for name,center,count,orientation in (
        ('Radial leaves',(310,315),12,'radial'),('Tangential leaves',(865,315),18,'tangential')):
        parts=[]
        for item in radial_paths(leaf,center=center,count=count,radius=55,orientation=orientation):
            shape=canvas.path(name+f' / leaf {item.index+1}',item.path,'9BBEC5','597783',.55)
            native3d(shape,depth=0,bevel_top=(6,18),bevel_bottom=(1,2),material='softmetal',scene=False)
            parts.append(shape)
        group=canvas.group(name,parts)
        native_scene(group,camera='perspectiveFront',rotation=(25,335,0),
                     camera_fov_deg=45,light='threePt',direction='tl',light_rotation=(0,0,25))
        canvas.text(name+' / label',name,center[0]-175,500,420,35,19,'263D4A')
        caption(canvas,name+' / note',f'{count} copies · radius 55 px · {orientation} · one group camera.',center[0]-190,548,440)
        records.append({'page':3,'name':name,'unit_profile':leaf,'count':count,'radius_px':55,
                        'orientation':orientation,'depth_pt':0,'top_bevel_pt':[6,18],
                        'bottom_bevel_pt':[1,2],'group_camera':'perspectiveFront',
                        'camera_rotation_deg':[25,335,0],'camera_fov_deg':45,
                        'boundary':'Original schematic leaf array, not a measured crystal or atomic arrangement.'})

    page(canvas,'Wavy edge extrusion and shared-outline layers',
         'Open edge + stroke + depth forms a wavy wall. A closed outline is a different construction and remains a flat native face.')
    for name,origin,commands,fill,stroke,line_width,depth,pitch in (
        ('Open wave wall',(145,285),wave_edge_path(310,22,2),None,'91AEB9',6,42,64),
        ('Closed outline layers',(705,280),corrugated_profile(310,65,22,2),'B1CDD3','64828F',.6,3,18)):
        parts=[]
        for layer in range(3):
            shape=canvas.path(name+f' / layer {layer+1}',transform_path(commands,origin=origin),fill,stroke,line_width)
            native3d(shape,depth=depth,bevel_top=(0,0),bevel_bottom=(0,0),
                     material='metal' if fill is None else 'matte',z=layer*pitch,scene=False)
            parts.append(shape)
        group=canvas.group(name,parts)
        native_scene(group,camera='perspectiveRelaxedModerately',rotation=(20,335,0),
                     camera_fov_deg=45,light='threePt',direction='tl')
        x=105 if fill is None else 665
        canvas.text(name+' / label',name,x,498,480,35,19,'263D4A')
        caption(canvas,name+' / note',f'3 contours · depth {depth} pt · z pitch {pitch} pt · '+
                ('open edge' if fill is None else 'planar face'),x,547,480)
        records.append({'page':4,'name':name,'length_px':310,'amplitude_px':22,'waves':2,
                        'outline_width_px':65 if fill is not None else None,'stroke_width_px':line_width,
                        'closed':fill is not None,'layers':3,'extrusion_pt':depth,'layer_z_pitch_pt':pitch,
                        'boundary':'Open-edge extrusion and a closed wavy boundary are distinct; neither is an arbitrary 3D surface deformation.'})
    return canvas,records


def write_json(path,value):
    with path.open('x',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2);stream.write('\n')


def generate(out_dir):
    destination=Path(out_dir).expanduser().absolute();destination.mkdir(parents=True,exist_ok=False)
    output=destination/'native-3d-recipes.pptx'
    canvas,records=build();canvas.save(output)
    restored=Presentation(output)
    assert len(restored.slides)==4
    structure=audit(output,require_native=True)
    assert not structure['errors'],structure['errors']
    assert not structure['media_files']
    write_json(destination/'native-3d-recipes-audit.json',structure)
    manifest={'generator':str(Path(__file__).resolve()),'pptx':str(output),'page_count':4,
              'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'pptx_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
              'recipes':records,'native_only':True,'saved_reopened':True,
              'audit_errors':structure['errors'],'audit_warnings':structure['warnings'],
              'powerpoint_visual_verification':'pending separate native render and inspection',
              'image_or_reference_artwork_loaded':False}
    write_json(destination/'native-3d-recipes-manifest.json',manifest)
    return manifest


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path,help='A new output directory; existing paths are refused')
    args=parser.parse_args(argv);manifest=generate(args.out_dir)
    print(json.dumps({'pptx':manifest['pptx'],'pages':4,'audit_errors':len(manifest['audit_errors']),
                      'audit_warnings':len(manifest['audit_warnings'])},ensure_ascii=False))


if __name__=='__main__':main()
