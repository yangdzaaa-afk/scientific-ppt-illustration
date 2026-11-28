# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Original native atlas comparing PowerPoint 3-D parameter families.

The source deck is never loaded. Shapes are generated from original paths and
presets. The JSON manifest records each controlled experiment and its scope.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import Canvas, native3d, native_scene, group_transform, transform_path
from scientific_components import ellipse_path, plate_profile, irregular_profile
from audit_pptx import audit

BEVELS=['circle','cross','slope','artDeco','angle','relaxedInset','softRound',
        'coolSlant','convex','riblet','hardEdge','divot']
MATERIALS=['warmMatte','clear','plastic','metal','dkEdge','flat','matte','softEdge','powder']
LIGHTS=['soft','threePt','flood','balanced','contrasting','harsh','flat','morning',
        'chilly','twoPt','brightRoom','glow','sunrise','freezing']
CAMERAS=['orthographicFront','isometricOffAxis1Top','isometricOffAxis1Right',
    'isometricOffAxis1Left','isometricOffAxis2Top','isometricOffAxis2Right',
    'isometricOffAxis2Left','isometricLeftDown','isometricTopUp','isometricRightUp',
    'isometricBottomDown','perspectiveRelaxedModerately','perspectiveRelaxed',
    'perspectiveContrastingLeftFacing','perspectiveContrastingRightFacing',
    'perspectiveHeroicExtremeLeftFacing','perspectiveHeroicExtremeRightFacing',
    'perspectiveAbove','perspectiveFront','perspectiveRight','perspectiveLeft','obliqueTopRight']
FOVS=[0,35,45,50,55,75,80,95,105,110,120]


def build():
    c=Canvas();pages=[]

    def page(title,subtitle,kind,settings):
        if pages:
            c.slide=c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
        c.text(title+' title',title,42,23,1110,47,26,'243F50')
        c.text(title+' subtitle',subtitle,44,80,1105,40,13,'587382')
        pages.append({'page':len(pages)+1,'title':title,'mechanism':kind,'settings':settings})

    def label(name,text,x,y,w=300):
        c.text(name,text,x,y,w,45,13,'243F50')

    def bead(name,x,y,*,diameter=100,**settings):
        s=c.ellipse(name,x,y,diameter,diameter,'91BBC8')
        options=dict(depth=0,bevel_top=(26,26),bevel_bottom=(0,0),material='plastic',
            camera='orthographicFront',light='threePt',direction='t',rotation=(20,330,0))
        options.update(settings);native3d(s,**options)
        return s

    for start in range(0,len(BEVELS),4):
        names=BEVELS[start:start+4]
        page('Bevel profiles '+str(start//4+1),
            'Identical ellipse and plate outlines; one bevel preset changes at a time. Values are drawing points.',
            'bevel_type',names)
        for i,name in enumerate(names):
            x=90+(i%2)*550;y=160+(i//2)*225
            bead(name+' ellipse',x,y,diameter=115,bevel_type=name,
                 bevel_top=(26,22),bevel_bottom=(5,4))
            plate=c.rect(name+' plate',x+175,y+5,155,95,'91BBC8')
            native3d(plate,depth=9,bevel_top=(10,7),bevel_bottom=(2,2),
                bevel_type=name,bottom_bevel_type=name,material='plastic',
                camera='orthographicFront',rotation=(20,330,0),direction='t')
            label(name+' label',name+' | ellipse 26/22; plate 10/7',x,y+135,440)

    for start in range(0,len(MATERIALS),6):
        names=MATERIALS[start:start+6]
        page('Material response '+str(start//6+1),
            'Same geometry, fill, alpha, bevel, camera and light. Material appearance does not define physical composition.',
            'material',names)
        for i,name in enumerate(names):
            x=110+(i%3)*360;y=170+(i//3)*215
            c.rect(name+' backdrop',x-25,y-12,225,140,'E1EDF0')
            c.rect(name+' stripe',x-25,y+50,225,12,'C39964')
            bead(name+' bead',x+30,y,diameter=125,material=name,bevel_top=(40,40))
            label(name+' label',name,x,y+150,270)

    for start in range(0,len(LIGHTS),6):
        names=LIGHTS[start:start+6]
        page('Lighting response '+str(start//6+1),
            'Same softmetal sphere-like cap; direction t, no light rotation. Light rig changes without changing camera.',
            'light_rig',names)
        for i,name in enumerate(names):
            x=120+(i%3)*355;y=170+(i//3)*210
            bead(name+' light bead',x,y,diameter=120,material='softmetal',
                 bevel_top=(45,45),light=name,rotation=(0,0,0))
            label(name+' label',name,x-15,y+145,300)

    profile=plate_profile(116,145,round_holes=((18,18,7),(98,127,7)),window=(32,40,50,65))
    for start in range(0,len(CAMERAS),6):
        names=CAMERAS[start:start+6]
        page('Camera projections '+str(start//6+1),
            'Shared apertured profile, depth 12 pt and light; preset camera changes. No extra Euler rotation is applied.',
            'camera',names)
        for i,name in enumerate(names):
            x=125+(i%3)*360;y=150+(i//3)*230
            c.rect(name+' back reference',x-40,y-10,205,165,'DCEAED')
            s=c.path(name+' plate',transform_path(profile,origin=(x,y)),'98B9C3')
            native3d(s,depth=12,bevel=(1.5,1),material='metal',camera=name,light='threePt',direction='t')
            label(name+' label',name,x-55,y+177,335)

    for start in range(0,len(FOVS),6):
        values=FOVS[start:start+6]
        page('Perspective field of view '+str(start//6+1),
            'Same perspectiveFront camera and rotation; only camera fov changes. fov=0 is retained as a reference-file case.',
            'field_of_view',values)
        for i,value in enumerate(values):
            x=125+(i%3)*360;y=150+(i//3)*230
            c.rect('FOV '+str(value)+' reference',x-45,y-12,220,180,'E1EDF0')
            s=c.path('FOV '+str(value)+' plate',transform_path(profile,origin=(x,y)),'98B9C3')
            native3d(s,depth=18,bevel=(2,2),material='plastic',camera='perspectiveFront',
                rotation=(25,330,0),camera_fov_deg=value,direction='t')
            label('FOV '+str(value)+' label',str(value)+' degrees',x-20,y+180,260)

    page('Theme sides and contour edges',
        'Fill, extrusion color and contour color are independent. Theme shade/tint transforms stay editable in the theme.',
        'theme_colors_contour',[0,.5,1,3])
    for i,width in enumerate((0,.5,1,3)):
        x=85+i*285
        s=c.path('Contour '+str(width),transform_path(profile,origin=(x,205),scale=1.35),'B3CBD2')
        native3d(s,depth=22,bevel=(2,2),material='metal',camera='orthographicFront',rotation=(25,325,0),
            extrusion_color={'scheme':'accent2','lum_mod':60,'lum_off':15},
            contour_width=width,contour_color={'scheme':'accent1','lum_mod':45},direction='t')
        label('Contour label '+str(i),f'Contour {width} pt',x-8,470,260)

    page('Geometry controls the 3D result',
        'The same bevel/material can create a bead, rod, collar or irregular grain when the base contour changes.',
        'base_geometry',['ellipse','elongated ellipse','compound ring','irregular outline'])
    bead('Sphere-like cap',100,240,diameter=130,bevel_top=(52,52),rotation=(15,335,0))
    rod=c.ellipse('Elongated rod',355,255,240,72,'91BBC8')
    native3d(rod,depth=10,bevel=(25,25),material='plastic',camera='orthographicFront',rotation=(15,335,0))
    ring=ellipse_path(0,0,66,66)+ellipse_path(0,0,39,39,clockwise=False)
    rs=c.path('Open collar',transform_path(ring,origin=(770,305)),'91BBC8')
    native3d(rs,depth=35,bevel=(3,3),material='metal',camera='orthographicFront',rotation=(45,325,0))
    grain=c.path('Irregular grain',transform_path(irregular_profile((1,.92,1.06,.95,1.02,.90,1.05,.99),radius=66),origin=(1040,305)),'91BBC8')
    native3d(grain,depth=0,bevel_top=(15,15),bevel_bottom=(3,3),material='powder',camera='orthographicFront',rotation=(15,335,0))
    for i,text in enumerate(['cap','rod','true open collar','continuous grain']):label('Geometry '+text,text,75+i*285,450,260)

    page('Axial stack and exploded state',
        'A shared ring profile uses native z and depth. One group owns camera and light; assembled and separated states share parts.',
        'native_z_assembly',{'depths':[10,24,10],'assembled_z':[0,10,34],'exploded_z':[0,45,95]})
    for state,zs,origin in [('Assembled',[0,10,34],(330,315)),('Exploded',[0,45,95],(840,315))]:
        parts=[]
        for i,(z,depth) in enumerate(zip(zs,(10,24,10))):
            ring=ellipse_path(0,0,105,105)+ellipse_path(0,0,70,70,clockwise=False)
            s=c.path(state+' collar '+str(i+1),transform_path(ring,origin=origin),['8AAAB6','C2CFD1','8AAAB6'][i])
            native3d(s,depth=depth,bevel=(1.5,1.5),z=z,material='metal' if i!=1 else 'matte',scene=False)
            parts.append(s)
        group=c.group(state+' shared scene',parts)
        native_scene(group,camera='orthographicFront',rotation=(55,325,0),light='threePt',direction='t')
        label(state+' label',state,origin[0]-90,535,290)

    page('Nested scenes and local orientation',
        'Compare parent only, children only, both and explicit child-scene removal; do not assume which scene wins.',
        'scene_ownership',['parent only','children only','parent + children','clear child scenes'])
    for k,mode in enumerate(['parent only','children only','parent + children','clear child scenes']):
        origin=(90+k*280,265);children=[]
        for row in range(2):
            items=[]
            for col in range(3):
                s=bead(mode+f' bead {row}-{col}',origin[0]+col*48,origin[1]+row*70,
                       diameter=38,bevel_top=(15,15),z=(row+col)*5,scene=False)
                items.append(s)
            row_group=c.group(mode+' row '+str(row),items)
            if k: native_scene(row_group,camera='orthographicFront',rotation=(0,25+row*30,0))
            children.append(row_group)
        parent=c.group(mode+' parent',children)
        if k!=1:
            native_scene(parent,camera='orthographicFront',rotation=(30,325,10),clear_child_scenes=k==3)
        label(mode+' label',mode,origin[0]-25,470,260)

    page('Text-driven layered sensing fixture',
        'Original schematic: two perforated clamp plates surround an insulating spacer and three rounded sensing elements.',
        'original_assembly',{'meaning':'plate-spacer-plate, repeated sensing elements; illustrative dimensions'})
    parts=[]
    base=plate_profile(310,200,round_holes=((24,24,12),(286,24,12),(24,176,12),(286,176,12)),window=(58,55,194,90))
    for name,z,depth,fill,material in [('Rear clamp',0,14,'A5B8C4','metal'),('Insulating spacer',23,16,'CCD5CC','matte'),('Front clamp',50,14,'A5B8C4','metal')]:
        s=c.path(name,transform_path(base,origin=(455,225)),fill)
        native3d(s,depth=depth,bevel=(2,2),z=z,material=material,scene=False)
        parts.append(s)
    for i in range(3):
        s=c.ellipse('Sensing element '+str(i+1),535+i*62,300,42,42,'C8A16D')
        native3d(s,depth=0,bevel_top=(16,16),bevel_bottom=(3,3),z=35,material='plastic',scene=False)
        parts.append(s)
    fixture=c.group('Sensing fixture assembly',parts)
    native_scene(fixture,camera='orthographicFront',rotation=(45,325,0),direction='t',light_rotation=(0,0,30))
    label('Fixture note','Shared hole coordinates and explicit layer positions; no source artwork loaded.',150,550,980)
    return c,pages


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args();out=args.out_dir.expanduser().resolve()
    out.mkdir(parents=True,exist_ok=False)
    canvas,pages=build();target=out/'native-3d-learning-atlas.pptx';canvas.save(target)
    checked=audit(target,require_native=True)
    if checked['errors'] or checked['warnings']:raise RuntimeError(str(checked['errors'])+str(checked['warnings']))
    manifest={'generator':str(Path(__file__).resolve()),'source_deck_loaded':False,'pages':pages,
        'coverage':{'bevel_presets':BEVELS,'materials':MATERIALS,'light_rigs':LIGHTS,'cameras':CAMERAS,'fov_deg':FOVS,
            'additional':['theme extrusion/contour','native z assembly','geometry topology','nested scene ownership','text-driven original fixture']},
        'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'powerpoint_visual_status':'pending; structure only at build time'}
    for name,data in [('atlas-manifest.json',manifest),('atlas-audit.json',checked)]:
        (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'pptx':str(target),'pages':len(pages),'errors':len(checked['errors']),'warnings':len(checked['warnings'])}))


if __name__=='__main__':main()
