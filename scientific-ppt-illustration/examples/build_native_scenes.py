# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Original six-page native construction examples from a text brief.

No source PPT, image, SVG object or third-party path is used. Pass --parameters
to change dimensions, states or arrangement without rewriting the geometry.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import (Canvas,MATERIALS,U,group_transform,native3d,
                             native_scene,project,transform_path)
from scientific_components import (axis_positions,ellipse_path,interdigitated,
    irregular_profile,plate_profile,polygon,polyline,repeat_unit,transparent_vessel)


def heading(c,title,subtitle):
    c.text(title+' / title',title,45,24,1110,48,26,'263D4A')
    c.text(title+' / subtitle',subtitle,47,78,1100,34,14,'59717D')


def page(c,title,subtitle):
    c.slide=c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
    heading(c,title,subtitle)


def exploded_layout(settings,width=130,height=175):
    """Fit the projected assembly, guides and label anchors into the page.

    The local plate basis is perpendicular to common_normal. The normal is a
    geometric direction, not merely a label or a replacement for screen x/y.
    Labels retain fixed text sizes while the shared construction is fitted.
    """
    normal=axis_positions((0,0,0),settings['common_normal'],2,1)[1]
    reference=(1,0,0) if abs(normal[0])<.9 else (0,1,0)
    dot=sum(a*b for a,b in zip(reference,normal))
    tangent=tuple(a-dot*b for a,b in zip(reference,normal))
    u=axis_positions((0,0,0),tangent,2,1)[1]
    v=(normal[1]*u[2]-normal[2]*u[1],
       normal[2]*u[0]-normal[0]*u[2],
       normal[0]*u[1]-normal[1]*u[0])
    positions=axis_positions((0,0,0),normal,settings['part_count'],settings['pitch'])
    distances=[sum(a*b for a,b in zip(position,normal)) for position in positions]
    az=settings['azimuth_deg'];el=settings['elevation_deg']
    def world(x,y,d):return tuple(x*a+y*b+d*n for a,b,n in zip(u,v,normal))
    def raw(x,y,d):return project(world(x,y,d),azimuth=az,elevation=el)
    outer=((0,0),(width,0),(width,height),(0,height))
    samples=[]
    for i,d in enumerate(distances):
        depth=9 if i in (0,len(distances)-1) else 4
        samples.extend(raw(x,y,z) for z in (d,d-depth) for x,y in outer)
    samples.extend(raw(x,y,d) for x,y in outer for d in (-12,distances[-1]+20))
    x0=min(p[0] for p in samples);x1=max(p[0] for p in samples)
    y0=min(p[1] for p in samples);y1=max(p[1] for p in samples)
    left,top,right,bottom=140,145,1060,530
    # Keep a separate band below the assembly for text and leaders.
    scale=min((right-left-160)/max(x1-x0,1),(bottom-top)/max(y1-y0,1))
    origin=((left+right)/2-scale*(x0+x1)/2,(top+bottom)/2-scale*(y0+y1)/2)
    def point(x,y,d):
        px,py,_=raw(x,y,d)
        return origin[0]+scale*px,origin[1]+scale*py
    return {'point':point,'world':world,'raw':raw,'normal':normal,'u':u,'v':v,
            'distances':distances,'scale':scale}


def electrode_callouts(vessel,x=450,y=265):
    """Leaders end at visible rod sides below the mouth, without crossings."""
    width=vessel['width'];height=vessel['height'];result=[]
    for index,(name,fraction,rod_width,above,depth,fill) in enumerate(vessel['electrodes']):
        cx=x+fraction*width;middle=y+depth/2
        if index==0:
            label=(x-345,middle-16)
            points=[(label[0]+315,middle),(cx-rod_width/2,middle)]
        elif index==len(vessel['electrodes'])-1:
            label=(x+width+80,middle-16)
            points=[(label[0]-15,middle),(cx+rod_width/2,middle)]
        else:
            label=(x+width+80,y+height+14+(index-1)*42)
            elbow=cx+rod_width/2+20
            points=[(label[0]-15,label[1]+16),(elbow,label[1]+16),
                    (elbow,middle),(cx+rod_width/2,middle)]
        result.append((name,label,points))
    return result


def build(parameters):
    p=parameters
    vessel_settings=p['vessel']
    level=vessel_settings['level_height_fraction']
    if level<=0:
        raise ValueError('三电极示例要求液位大于 0，且所有电极均浸没。')
    immersion_threshold=vessel_settings['height']*(1-level)
    for electrode in vessel_settings['electrodes']:
        name=electrode[0];depth=electrode[4]
        if depth<=immersion_threshold:
            raise ValueError(
                f'三电极示例要求 {name} 浸没；其浸入深度 {depth:g} 必须大于'
                f'液位对应深度 {immersion_threshold:g}。'
            )
    c=Canvas();heading(c,'Apertured plates','One compound path keeps the window and four bolt holes open.')
    profile=plate_profile(p['plate']['width'],p['plate']['height'],
                          round_holes=p['plate']['round_holes'],window=p['plate']['window'])
    # Separate 2D anchors coordinate each native shape; sp3d.z is NOT used as
    # a substitute for screen placement or an automatic assembly engine.
    variants=[(110,155,4,(1,1),'Thin'),(455,155,p['plate']['depth_pt'],tuple(p['plate']['bevel_pt']),'Base'),
              (800,155,24,(4,3),'Thick')]
    for x,y,depth,bevel,label in variants:
        c.rect(label+' / background probe',x+12,y+35,120,105,'D6E8EC')
        s=c.path(label+' / machined plate',transform_path(profile,origin=(x,y),scale=1.45),'B3BDC3')
        native3d(s,depth=depth,bevel_top=bevel,bevel_bottom=(.8,.8),bevel_type='angle',
                 material='metal',camera='isometricOffAxis2Right',light='threePt',direction='tl',
                 extrusion_color='7B8B96')
        c.text(label+' / label',label,x-10,515,240,35,18)
        c.text(label+' / parameters',f'depth {depth} pt | bevel {bevel[0]} pt',x-10,554,280,30,12)

    page(c,'Bevelled particles','Curved bevels, material and lighting can provide volume even with zero extrusion.')
    particles=p['particles']
    for index,variation in enumerate(particles['variants']):
        settings={**particles,**variation};name=settings['name']
        x=220+index*355;y=300;d=settings['diameter_px']
        shape=c.ellipse(name+' / particle',x-d/2,y-d/2,d,d,'A9C7D1')
        # Canvas uses 90 logical px/in, while native 3D lengths use points.
        bevel=(d*.8*settings['bevel_width_diameter_ratio'],
               d*.8*settings['bevel_height_diameter_ratio'])
        native3d(shape,depth=settings['extrusion_pt'],bevel_top=bevel,bevel_bottom=(0,0),
                 material=settings['material'],camera=settings['camera'],light=settings['light'],
                 direction=settings['light_direction'],rotation=settings.get('camera_rotation'),
                 light_rotation=settings.get('light_rotation'))
        c.text(name+' / label',settings['material'],x-90,445,230,35,18)
        c.text(name+' / setting',f"extrusion {settings['extrusion_pt']:g} pt | bevel {bevel[0]:.1f}/{bevel[1]:.1f} pt",
               x-140,486,330,30,12)
    # One smooth irregular profile, reused at a different scale.
    unit=irregular_profile((1,.93,1.08,.98,.88,1.06,.97,1.02),radius=20)
    grain=c.path('Schematic irregular grain',transform_path(unit,origin=(1050,575)),'ADC4BB')
    native3d(grain,depth=0,bevel=(5,5),material='matte',camera='orthographicFront',light='soft')

    page(c,'An open three-electrode cell','A text-defined undivided cell; independent liquid, electrodes and glass walls.')
    electrodes=tuple(tuple(row) for row in p['vessel']['electrodes'])
    cell=transparent_vessel(c,'Three-electrode cell',450,265,p['vessel']['width'],p['vessel']['height'],
        level=p['vessel']['level_height_fraction'],electrodes=electrodes)
    c.rect('Potentiostat',150,175,195,115,'E6EDF0','8098A4',True)
    c.text('Potentiostat label','Potentiostat',175,210,170,40,18)
    # Wires are explicit named native polylines anchored to electrode tops.
    for i,(name,_,_,_,_,fill) in enumerate(electrodes):
        anchor=cell.point(name)
        polyline(c,name+' / wire',[(345,195+i*27),(390+i*18,195+i*27),
                 (390+i*18,anchor[1]-25), (anchor[0],anchor[1]-25),anchor],fill,1.6)
    for name,(x,y),points in electrode_callouts(p['vessel']):
        c.text(name+' label',name,x,y,300 if x<450 else 360,34,17)
        polyline(c,name+' / leader',points,'9AADB6',.8)
    c.text('Liquid label','Electrolyte',750,450,250,35,17)
    polyline(c,'Liquid leader',[(730,466),(650,466)],'9AADB6',.8)

    page(c,'An aligned exploded assembly','A shared local profile and assembly normal preserve all hole axes.')
    w,h=130,175
    outer=((0,0),(w,0),(w,h),(0,h));hole=((38,52),(38,123),(92,123),(92,52))
    corners=((16,16),(114,16),(16,159),(114,159))
    layout=exploded_layout(p['exploded'],w,h);pt=layout['point'];distances=layout['distances']
    for j,(x,y) in enumerate(corners):
        polyline(c,'Bolt axis '+str(j+1),[pt(x,y,-12),pt(x,y,distances[-1]+20)],'B8C7CE',.65)
    # Painter order follows actual camera depth, including a reversed normal.
    order=sorted(enumerate(distances),key=lambda item:layout['raw'](0,0,item[1])[2])
    front_normal_visible=layout['raw'](0,0,1)[2]>=0
    for i,z in order:
        parts=[];depth=9 if i in (0,len(distances)-1) else 4
        face_z=z if front_normal_visible else z-depth
        front=[pt(x,y,face_z) for x,y in outer]
        back=[pt(x,y,z-depth if front_normal_visible else z) for x,y in outer]
        for a,b in ((0,1),(1,2),(2,3),(3,0)):
            dx=outer[b][0]-outer[a][0];dy=outer[b][1]-outer[a][1]
            # Outward side normal is (dy,-dx) in the local plate plane.
            if layout['raw'](dy,-dx,0)[2]>0:
                parts.append(c.path(f'Layer {i+1} / edge {a}',polygon((back[a],back[b],front[b],front[a])),'81939E'))
        commands=polygon(front)+polygon([pt(x,y,face_z) for x,y in hole])
        for x,y in corners:
            # Project every endpoint/control point from the same local plane.
            for cmd in ellipse_path(x,y,5,5,clockwise=False):
                op,*values=cmd;mapped=[]
                for k in range(0,len(values),2):mapped.extend(pt(values[k],values[k+1],face_z))
                commands.append((op,*mapped))
        parts.append(c.path(f'Layer {i+1} / aperture face',commands,
                     MATERIALS['steel'] if i in (0,len(distances)-1) else 'A7C7CC','718992',.7))
        c.group('Assembly / layer '+str(i+1),parts)
    anchors=[]
    for i,z in enumerate(distances):
        depth=9 if i in (0,len(distances)-1) else 4
        face_z=z if front_normal_visible else z-depth
        anchors.append((i,max((pt(x,y,face_z) for x,y in outer),key=lambda xy:xy[1])))
    anchors.sort(key=lambda item:item[1][0])
    label_centres=[]
    for _,(x,y) in anchors:
        label_centres.append(max(x,label_centres[-1]+135) if label_centres else x)
    shift=(anchors[0][1][0]+anchors[-1][1][0]-label_centres[0]-label_centres[-1])/2
    shift=max(215-label_centres[0],min(shift,985-label_centres[-1]))
    for (i,(ax,ay)),centre in zip(anchors,label_centres):
        lx=centre+shift
        polyline(c,'Layer leader '+str(i+1),[(ax,ay+5),(lx,563)],'9AADB6',.75)
        label='End plate' if i in (0,len(distances)-1) else ('Gasket' if i%2 else 'Spacer')
        c.text('Layer label '+str(i+1),label,lx-58,572,116,33,14)

    page(c,'A layered support with repeated units','Three planes share one projection; particles are schematic units, not atomic coordinates.')
    az=p['layers']['azimuth_deg'];el=p['layers']['elevation_deg']
    origin=(500,440)
    def lp(x,y,z):return project((x,y,z),azimuth=az,elevation=el,origin=origin)[:2]
    for layer in range(p['layers']['layers']):
        height=layer*p['layers']['layer_pitch'];items=[]
        verts=[lp(x,height,z) for x,z in ((0,0),(310,0),(310,170),(0,170))]
        items.append(c.path(f'Support layer {layer+1} / plane',polygon(verts),
                           (['B6CED3','9DBFC8','77A5B3'][layer%3],78),'7897A3',.7))
        row_positions=axis_positions((42,height,30),(0,0,1),p['layers']['rows'],p['layers']['in_plane_pitch'][1])
        positions=[]
        for _,yy,zz in row_positions:
            for xx,_,_ in axis_positions((42,yy,zz),(1,0,0),p['layers']['columns'],p['layers']['in_plane_pitch'][0]):
                positions.append(lp(xx,yy,zz))
        unit=ellipse_path(0,0,5,5)
        items.append(repeat_unit(c,f'Support layer {layer+1} / particles',unit,positions,'D8B27C'))
        c.group('Support layer '+str(layer+1),items)
    comb=interdigitated(c,'Interdigitated sensor',870,250,teeth=6,pitch=28,tooth_width=7,length=140,gap=6)
    c.text('Comb label','Interdigitated pair',840,455,320,35,18)
    c.text('Support label','Repeated units on shared planes',250,540,560,35,18)

    page(c,'A group scene and depth positions','Children retain native 3D format; one group owns camera and light.')
    scene=p['group_scene']
    def group_example(name,origin,camera_rotation):
        items=[]
        diameter=scene['bead_diameter_px']
        bevel=diameter*.8*scene['bevel_width_diameter_ratio'],diameter*.8*scene['bevel_height_diameter_ratio']
        for row in range(scene['rows']):
            for col in range(scene['columns']):
                s=c.ellipse(f'{name} / bead {row}-{col}',origin[0]+col*scene['pitch_px'],
                            origin[1]+row*scene['pitch_px'],diameter,diameter,'A5C7CC')
                native3d(s,depth=scene['extrusion_pt'],bevel_top=bevel,bevel_bottom=(0,0),material=scene['material'],
                         z=(row+col)*scene['depth_step_pt'],scene=False)
                items.append(s)
        group=c.group(name,items)
        native_scene(group,camera=scene['camera'],rotation=camera_rotation,
                     light=scene['light'],direction=scene['light_direction'],light_rotation=scene['light_rotation'])
        return group
    for group in scene['groups']:
        group_example(group['name'],group['origin'],group['camera_rotation'])
    c.text('A label','Front group scene',145,485,350,40,18)
    c.text('B label','Rotated group scene',570,485,420,40,18)
    c.text('Scene note','The group scene changes projection; explicit anchors still control assembly.',95,555,1050,35,14)
    return c


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True)
    parser.add_argument('--parameters',type=Path,default=Path(__file__).with_name('native-scene-parameters.json'))
    parser.add_argument('--overwrite',action='store_true')
    args=parser.parse_args()
    build(json.loads(args.parameters.read_text())).save(args.out,overwrite=args.overwrite)


if __name__=='__main__':main()
