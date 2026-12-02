# SPDX-License-Identifier: MIT
"""Measured fixed-view reconstruction of the user-supplied C–N reference.

Landmarks are screen-space observations, not computed molecular XYZ. Atom
identities and explicit bonds are kept separate from the observed pose. The
surface is illustrative packing, not a crystallographic surface structure.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx_primitives import Canvas, U, gradient, radial_gradient, el
from projected_illustration import (ProjectedAtom as P, projected_molecule,
                                    sphere,rod,blend,packed_surface_rows,bezier_ribbon,
                                    contact_shadow)

WIDTH,HEIGHT=1752,897


def group_after(c,name,start):
    return c.group(name,list(c.slide.shapes)[start:])


def formula(c,name,value,x,y,w,h,pixels,color='191919',bold=True):
    sh=c.formula_text(name,value,x,y,w,h,size=pixels*.8,hex_color=color,bold=bold)
    tf=sh.text_frame
    tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
    tf.vertical_anchor=MSO_ANCHOR.MIDDLE
    tf.paragraphs[0].alignment=PP_ALIGN.CENTER
    return sh


def multiline(c,name,lines,x,y,w,h,pixels,color):
    for i,line in enumerate(lines):
        formula(c,f'{name} / line {i+1}',line,x,y+h/len(lines)*i,w,h/len(lines),pixels,color)


def round_rect(c,name,x,y,w,h,r,fill,stroke=None,line=1):
    r=min(r,w/2,h/2); k=.55228475
    cmd=[('M',x+r,y),('L',x+w-r,y),('C',x+w-r+k*r,y,x+w,y+r-k*r,x+w,y+r),
         ('L',x+w,y+h-r),('C',x+w,y+h-r+k*r,x+w-r+k*r,y+h,x+w-r,y+h),
         ('L',x+r,y+h),('C',x+r-k*r,y+h,x,y+h-r+k*r,x,y+h-r),
         ('L',x,y+r),('C',x,y+r-k*r,x+r-k*r,y,x+r,y),('Z',)]
    return c.path(name,cmd,fill,stroke,line)


def dashed(c,name,points,color='999EA8',width=2,arrow=False):
    sh=c.path(name,points,None,color,width)
    line=sh._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}ln')
    line.append(el('prstDash',val='dash'))
    if arrow:
        line.append(el('tailEnd',type='triangle',w='med',len='med'))
    return sh


def arrow(c,name,x1,y1,x2,y2,color='6389D5',width=3):
    dx,dy=x2-x1,y2-y1;d=(dx*dx+dy*dy)**.5
    nx,ny=-dy/d,dx/d;bx,by=x2-dx/d*16,y2-dy/d*16
    c.path(name+' / stem',[('M',x1,y1),('L',bx+3*dx/d,by+3*dy/d)],None,color,width)
    c.path(name+' / head',[('M',x2,y2),('L',bx+nx*8,by+ny*8),
                           ('L',bx+dx/d*4,by+dy/d*4),('L',bx-nx*8,by-ny*8),('Z',)],color)


def slab(c,name,x,y,w):
    start=len(c.slide.shapes)
    round_rect(c,name+' / front',x,y+9,w,15,4,
               gradient([(0,'F9D8E5',100),(55,'E9A2BC',100),(100,'C57B98',100)],90))
    cmd=[('M',x+11,y),('L',x+w-13,y),('C',x+w-7,y,x+w-5,y+5,x+w,y+10),
         ('C',x+w,y+14,x+w-6,y+14,x+w-11,y+14),('L',x+9,y+14),
         ('C',x+3,y+14,x,y+12,x,y+9),('L',x+7,y+2),('C',x+8,y,x+10,y,x+11,y),('Z',)]
    c.path(name+' / top',cmd,gradient([(0,'FFF7FC',100),(65,'FFCBE6',100),(100,'F2ADCE',100)],90),('FFFFFF',65),.9)
    c.path(name+' / rim',[('M',x+8,y+14),('C',x+w*.35,y+17,x+w*.7,y+17,x+w-8,y+14)],None,('FFFFFF',80),1.2)
    group_after(c,name,start)


def co2_pose(*,tilted=False):
    return [P('O',-41,8 if tilted else 0,15,1),P('C',0,0,14,0),
            P('O',42,-5 if tilted else -1,15,1)],[(0,1,2),(1,2,2)]


def cooh_pose():
    return [P('C',0,0,14,0),P('O',-40,-20,14,1),P('O',38,-15,14,2),
            P('H',32,-45,10,3)],[(0,1,2),(0,2,1),(2,3,1)]


def amine_pose(*,nh=True):
    atoms=[P('N',0,0,17,2),P('C',-43,-13,17,1),P('C',39,-31,17,1),
           P('H',-64,-40,12,0),P('H',-70,13,13,3),P('H',-43,-3,11,-1),
           P('H',42,-54,12,0),P('H',63,-26,13,3),P('H',29,-36,10,-1)]
    bonds=[(0,1,1),(0,2,1),(1,3,1),(1,4,1),(1,5,1),(2,6,1),(2,7,1),(2,8,1)]
    if nh:
        atoms.append(P('H',7,40,13,4));bonds.append((0,9,1))
    return atoms,bonds


def surface_amine_pose():
    atoms=[P('N',0,0,18,2),P('C',-42,-28,18,1),P('C',51,-18,18,1),
           P('H',-55,-44,13,0),P('H',-75,-26,14,3),P('H',-57,13,13,3),
           P('H',69,-45,13,0),P('H',75,13,14,3),P('H',37,-29,12,-1)]
    return atoms,amine_pose(nh=False)[1]


def amide_pose(*,formyl=True,first=False):
    atoms=[P('C',0,0,14,1),P('O',-3,-43,14,1),P('N',35,17,14,3),
           P('C',77,-7,14,2),P('C',32,27,12,0),
           P('H',71,-26,10,1),P('H',91,-17,10,2),P('H',96,8,11,4),
           P('H',25,24,9,-2),P('H',39,28,9,-2),P('H',33,37,9,-1)]
    bonds=[(0,1,2),(0,2,1),(2,3,1),(2,4,1),(3,5,1),(3,6,1),(3,7,1),
           (4,8,1),(4,9,1),(4,10,1)]
    if formyl:
        atoms.append(P('H',-34,24,11,2));bonds.append((0,11,1))
    if first:
        atoms=[P(a.element,a.x*.92+a.y*.30,a.y*.78-a.x*.28,a.radius,a.depth) for a in atoms]
    return atoms,bonds


def draw_pose(c,name,pose,origin,scale=1,opacity=100):
    return projected_molecule(c,name,*pose,origin=origin,scale=scale,opacity=opacity,
                              depth_scale=.012)


def activation(c,name,start,end,color):
    x,y=end
    c.ellipse(name+' / glow',x-42,y-27,84,54,
              radial_gradient([(0,'FFFFDF',85),(22,'FFD163',65),(55,color,24),(100,color,0)],(.5,.5)))
    c.ellipse(name+' / site',x-22,y-9,44,18,
              radial_gradient([(0,'FFFFC1',100),(55,'FFBA3E',100),(100,'F58026',100)],(.5,.35)),('FFFFFF',85),1.6)
    rod(c,name+' / support',start,(x,y-3),10,color)
    contact_shadow(c,name+' / contact shadow',x,y+2,26,9,color,32)


def surface(c):
    start=len(c.slide.shapes)
    records=packed_surface_rows(width=WIDTH,rows=9,seed=2761)
    for i,p in enumerate(records):
        x,y,r=p['x'],p['y'],p['radius'];row=p['row']
        if y-r>HEIGHT:
            continue
        if x<598+row*2:
            material,base='Er2O3','C5A0DA'
        elif x<1145+row*6:
            material,base='Cu','F0BA5D'
        else:
            material,base='ZnO','5CC6E7'
        base=blend(base,'FFFFFF' if p['tint']>0 else '81596B',abs(p['tint']))
        sphere(c,f'{material} / surface unit {i+1:03d}',x,y,r,base,
               appearance='polished_surface')
    group_after(c,'Three-material illustrative packed surface',start)
    c.rect('surface foreground white fade',0,682,WIDTH,HEIGHT-682,
           gradient([(0,'FFFFFF',0),(38,'FFFFFF',12),(72,'FFFFFF',50),(100,'FFFFFF',78)],90))
    c.rect('surface left-edge white fade',0,545,250,352,
           gradient([(0,'FFFFFF',78),(70,'FFFFFF',20),(100,'FFFFFF',0)],0))
    c.rect('surface right-edge white fade',1530,545,222,352,
           gradient([(0,'FFFFFF',0),(45,'FFFFFF',15),(100,'FFFFFF',65)],0))


def background_mesh(c):
    """Low-contrast native nodes convey the distant flanking surface planes."""
    start=len(c.slide.shapes)
    for side in (-1,1):
        for row in range(12):
            y=415+row*18
            reach=40+row*23
            for col in range(max(1,round(reach/18))):
                x=col*18+(row%2)*9
                if side==1:
                    x=WIDTH-x
                r=5+row*.35
                opacity=7+row*.45
                c.ellipse(f'distant surface {side} / unit {row}-{col}',x-r,y-r,2*r,2*r,
                          radial_gradient([(0,'FFFFFF',opacity),(40,'A9CDD9',opacity),
                                           (100,'96BACD',0)],(.35,.25)))
    group_after(c,'Distant surface texture',start)


def badge(c,name,label,cx,y,w,color):
    start=len(c.slide.shapes)
    round_rect(c,name+' / white halo',cx-w/2-5,y-4,w+10,60,27,('FFFFFF',65))
    round_rect(c,name+' / contour',cx-w/2,y,w,54,24,
               gradient([(0,'FFFFFF',100),(45,blend(color,'FFFFFF',.94),100),
                         (100,blend(color,'FFFFFF',.85),100)],90),color,1.8)
    formula(c,name+' / formula',label,cx-w/2+8,y+4,w-16,45,34,color)
    group_after(c,name,start)


def callout(c,name,lines,x,y,w,color):
    start=len(c.slide.shapes);h=80;cx=x+w/2;r=38
    cmd=[('M',x+r,y),('L',cx-18,y),('L',cx,y-24),('L',cx+18,y),('L',x+w-r,y),
         ('C',x+w-15,y,x+w,y+15,x+w,y+40),('C',x+w,y+65,x+w-15,y+h,x+w-r,y+h),
         ('L',x+r,y+h),('C',x+15,y+h,x,y+65,x,y+40),('C',x,y+15,x+15,y,x+r,y),('Z',)]
    c.path(name+' / halo',cmd,('FFFFFF',75),('FFFFFF',80),10)
    c.path(name+' / contour',cmd,
           gradient([(0,'FFFFFF',99),(52,blend(color,'FFFFFF',.92),95),(100,'FFFFFF',98)],90),color,2)
    multiline(c,name,lines,x+15,y+12,w-30,h-24,30,color)
    group_after(c,name,start)


def dual_site_co2(c):
    """One CO2, O anchored on Cu and its central C anchored on ZnO."""
    start=len(c.slide.shapes)
    pose=co2_pose(tilted=True)
    origin=(1230,510);scale=1.55
    o=pose[0][0];carbon=pose[0][1]
    oxygen_center=(origin[0]+o.x*scale,origin[1]+o.y*scale)
    carbon_center=(origin[0]+carbon.x*scale,origin[1]+carbon.y*scale)
    # Guide starts lie at the lower atom edges; they are adsorption contacts,
    # separate from the intramolecular O=C=O double-bond topology.
    oxygen_start=(oxygen_center[0],oxygen_center[1]+o.radius*scale*.9)
    carbon_start=(carbon_center[0],carbon_center[1]+carbon.radius*scale*.9)
    cu_site=(1128,631);zno_site=(1240,623)
    for name,target,base in (('Cu O-binding site',cu_site,'ECB14B'),
                             ('ZnO C-binding site',zno_site,'21BAED')):
        x,y=target
        c.ellipse(name+' / halo',x-35,y-23,70,46,
                  radial_gradient([(0,'FFFFFF',85),(35,base,50),(100,base,0)],(.5,.5)))
        sphere(c,name,x,y,18,base)
    dashed(c,'CO2 / O-to-Cu adsorption',[('M',*oxygen_start),('L',*cu_site)],'B66817',3)
    dashed(c,'CO2 / C-to-ZnO adsorption',[('M',*carbon_start),('L',*zno_site)],'087BAB',3)
    draw_pose(c,'Interfacial dual-site CO2',pose,origin,scale)
    formula(c,'dual-site CO2 formula','CO_2',1192,435,96,39,31)
    round_rect(c,'oxygen contact label backing',1062,650,128,31,11,('FFFFFF',87))
    round_rect(c,'carbon contact label backing',1205,646,145,31,11,('FFFFFF',87))
    formula(c,'oxygen binds copper label','O ··· Cu',1067,651,118,29,22,'A3540A')
    formula(c,'carbon binds zinc-oxide label','C ··· ZnO',1210,647,135,29,22,'0A659D')
    group_after(c,'CO2 O→Cu and C→ZnO adsorption',start)
    return {'molecule':'CO2','pose_origin':origin,'pose_scale':scale,
            'contacts':[{'atom_index':0,'element':'O','center':oxygen_center,'start':oxygen_start,
                         'target_material':'Cu','site':cu_site},
                        {'atom_index':1,'element':'C','center':carbon_center,'start':carbon_start,
                         'target_material':'ZnO','site':zno_site}]}


def build(*,co2_adsorption='dual-site'):
    c=Canvas(WIDTH,HEIGHT)
    c.rect('cool diffuse background',0,0,WIDTH,HEIGHT,'F4F7FF')
    c.rect('central diffuse illumination',0,0,WIDTH,HEIGHT,
           gradient([(0,'FFFFFF',10),(45,'FFFFFF',24),(100,'FFFFFF',0)],90))
    c.path('left pale surface slope',[('M',0,399),('C',100,430,200,546,440,606),
                                      ('L',0,735),('Z',)],gradient([(0,'D6E6F7',3),(100,'D6E6F7',14)],90))
    c.path('right pale surface slope',[('M',1752,398),('C',1630,430,1570,534,1370,612),
                                       ('L',1752,732),('Z',)],gradient([(0,'D8EBF5',3),(100,'D8EBF5',14)],90))
    background_mesh(c)
    surface(c)

    round_rect(c,'successful reaction pink band',323,35,1388,184,47,
               gradient([(0,'FBE6F0',92),(55,'FDECF4',90),(100,'F7E5F0',88)],0))
    slab(c,'CO2 platform',142,146,113)
    draw_pose(c,'CO2',co2_pose(),(199,133))
    formula(c,'CO2 formula','CO_2',163,175,76,33,27,'444444')
    arrow(c,'CO2 activation',296,136,369,136)
    slab(c,'carboxyl platform',388,139,112)
    rod(c,'carboxyl surface bond',(443,117),(443,148),10,'E999AE')
    draw_pose(c,'adsorbed carboxyl',cooh_pose(),(443,106))
    formula(c,'carboxyl formula','*COOH',390,173,110,36,28)
    formula(c,'reactant plus','+',515,119,35,34,32)
    formula(c,'formula plus','+',516,175,35,34,31)
    slab(c,'amine platform',573,139,111)
    rod(c,'amine surface bond',(623,115),(625,148),9,'C9BDD5')
    draw_pose(c,'adsorbed dimethylamine',amine_pose(nh=False),(623,103),.78)
    formula(c,'amine formula','*N(CH_3)_2',570,173,138,36,27)
    arrow(c,'C–N formation',712,136,785,136)
    slab(c,'coupled intermediate platform',815,144,177)
    rod(c,'coupled intermediate support',(875,126),(875,153),10,'DCA2AF')
    draw_pose(c,'first coupled intermediate',amide_pose(first=True,formyl=False),(875,119),.98)
    arrow(c,'dehydration',1030,134,1130,134)
    formula(c,'proton condition','+H^+',1044,91,67,30,25,'4C4C4C')
    formula(c,'water loss condition','−H_2O',1032,143,80,30,25,'4C4C4C')
    slab(c,'formyl intermediate platform',1154,145,151)
    rod(c,'formyl intermediate support',(1243,136),(1243,155),8,'CFA7B6')
    draw_pose(c,'formyl intermediate',amide_pose(),(1211,115),.87)
    arrow(c,'final hydrogenation',1337,134,1439,134,'859ED9',2.7)
    formula(c,'hydrogenation conditions','+e^-, +H^+',1331,92,111,30,23,'4C4C4C')
    slab(c,'product platform',1466,145,144)
    draw_pose(c,'dimethylformamide product',amide_pose(),(1515,108),.97)
    formula(c,'product formula','HCON(CH_3)_2',1456,172,184,35,27)
    sphere(c,'successful reaction',1669,124,26,'5AAC66',gloss=False)
    c.path('success check',[('M',1655,124),('L',1666,135),('L',1684,114)],None,'FFFFFF',7)

    sh=round_rect(c,'rejected pathway frame',455,234,950,129,33,('FFFFFF',32),'A9ADB5',1.2)
    sh._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}ln').append(el('prstDash',val='dash'))
    c.path('rejected pathway branch',[('M',379,225),('L',379,279),
                                      ('C',379,288,383,292,393,292),('L',430,292)],None,'96999C',3)
    arrow(c,'rejected branch arrow',415,292,441,292,'96999C',2.8)
    atoms,bonds=cooh_pose()
    draw_pose(c,'rejected carboxylate',(atoms[:3],bonds[:2]),(545,287),.93,62)
    rod(c,'rejected carboxylate support',(545,299),(545,317),8,'DBA7A7',opacity=65)
    formula(c,'rejected carboxylate formula','*COO',502,324,88,31,25,'7E7E7E')
    formula(c,'rejected plus','+',617,281,28,30,30,'6D6D6D')
    draw_pose(c,'rejected dimethylamine',amine_pose(),(718,282),.70,65)
    formula(c,'rejected amine formula','NH(CH_3)_2',665,324,133,31,25,'7E7E7E')
    dashed(c,'rejected reaction arrow',[('M',829,291),('L',924,291)],'A0A0A0',2,True)
    draw_pose(c,'rejected product',amide_pose(),(1019,293),.81,65)
    sphere(c,'rejected reaction',1354,289,26,'B9B9B9',opacity=85,gloss=False)
    c.path('rejected cross 1',[('M',1342,277),('L',1366,301)],None,'FFFFFF',6)
    c.path('rejected cross 2',[('M',1366,277),('L',1342,301)],None,'FFFFFF',6)

    round_rect(c,'coupling title white halo',746,382,270,63,29,('FFFFFF',65))
    c.path('coupling title contour',[
        ('M',777,390),('C',840,383,925,383,983,390),
        ('C',1005,392,1013,402,1012,416),('C',1011,432,1001,440,984,440),
        ('C',915,433,845,435,778,441),('C',759,442,751,432,750,416),
        ('C',749,402,759,392,777,390),('Z',)],
        gradient([(0,'FFF3F8',100),(55,'FBDDEB',100),(100,'F5D5E6',100)],90),'D06B9F',2)
    title=formula(c,'coupling title','C–N coupling',764,392,234,43,32,'800C36')
    for run in title.text_frame.paragraphs[0].runs:
        run.font.italic=True
    bezier_ribbon(c,'C–N coupling ribbon',[(749,500),(830,420),(913,457),(991,524)],
                  tail_width=24,head_width=52,head_length=42,color='F37AA1')
    bezier_ribbon(c,'amine H transfer ribbon',[(429,554),(480,606),(553,613),(639,573)],
                  tail_width=14,head_width=32,head_length=32,color='B76BCC')
    dashed(c,'amine proton transfer contact',[('M',334,510),('L',374,535)],'8F3BAB',3)
    c.ellipse('hydrogen violet halo',367,503,72,72,
              radial_gradient([(0,'EAB8F7',55),(45,'DE8EFF',46),(100,'D79BF4',0)],(.5,.5)))
    sphere(c,'transferred H',403,537,26,'E2B9ED')
    formula(c,'transferred H label','H',386,516,34,43,32,'1E1127')
    draw_pose(c,'surface free dimethylamine',amine_pose(),(302,466),1.16)
    formula(c,'surface amine formula','HN(CH_3)_2',143,371,187,39,30)
    # Carbonyl O, rather than the carboxyl C, connects to the copper surface.
    activation(c,'carboxyl O-to-Cu adsorption',(645.6,564),(650,650),'E6AB40')
    activation(c,'amine adsorption',(1052,592),(1052,643),'EDB136')
    draw_pose(c,'Cu surface carboxyl',cooh_pose(),(704,576),1.46)
    draw_pose(c,'Cu surface dimethylamine',surface_amine_pose(),(1052,577))
    formula(c,'surface carboxyl formula','*COOH',605,460,121,39,29)
    formula(c,'surface adsorbed amine formula','*N(CH_3)_2',951,478,170,39,29)
    if co2_adsorption=='dual-site':
        adsorption_record=dual_site_co2(c)
    elif co2_adsorption=='separate':
        draw_pose(c,'ZnO carbon dioxide',co2_pose(tilted=True),(1454,496),1.47)
        dashed(c,'ZnO carbon adsorption',[('M',1454,517),('L',1416,619)],'087BAB',3)
        sphere(c,'ZnO active site',1416,619,20,'20B9EF')
        formula(c,'surface CO2 formula','CO_2',1390,421,107,39,31)
        adsorption_record=None
    else:
        raise ValueError('unknown CO2 adsorption mode')

    badge(c,'Er2O3 material','Er_2O_3',340,672,147,'7C298F')
    badge(c,'Cu material','Cu',875,674,120,'A54A07')
    badge(c,'ZnO material','ZnO',1397,674,136,'07508D')
    callout(c,'Er2O3 function',['H transfer from amine'],148,771,411,'9134A7')
    callout(c,'Cu function',['O-end adsorption','& amine activation'],681,771,394,'A9520B')
    callout(c,'ZnO function',['C-end adsorption'],1243,773,359,'0E5F9E')
    dashed(c,'carboxyl material relation',[('M',650,661),('L',650,750)],'FFFFFF',2)
    dashed(c,'amine material relation',[('M',1038,655),('L',981,696)],'FFFFFF',2)

    # Keep a normal physical width while preserving the reference aspect ratio.
    root=c.group('C–N coupling reference reconstruction',list(c.slide.shapes))
    scale=(13.333333*914400)/(WIDTH*U)
    ns='{http://schemas.openxmlformats.org/drawingml/2006/main}'
    xfrm=root._element.grpSpPr.find(ns+'xfrm')
    for tag,attrs in (('off',{'x':0,'y':0}),('ext',{'cx':round(WIDTH*U*scale),'cy':round(HEIGHT*U*scale)}),
                      ('chOff',{'x':0,'y':0}),('chExt',{'cx':WIDTH*U,'cy':HEIGHT*U})):
        for key,value in attrs.items():
            xfrm.find(ns+tag).set(key,str(value))
    # Text font sizes are physical DrawingML points and are not reliably scaled
    # with a parent group's geometric mapping by every renderer.
    for node in c.slide._element.xpath('.//a:rPr[@sz]'):
        node.set('sz',str(round(int(node.get('sz'))*scale)))
    for node in c.slide._element.xpath('.//a:ln[@w]'):
        node.set('w',str(round(int(node.get('w'))*scale)))
    for node in c.slide._element.xpath('.//a:outerShdw'):
        for key in ('blurRad','dist'):
            node.set(key,str(round(int(node.get(key))*scale)))
    c.presentation.slide_width=round(WIDTH*U*scale)
    c.presentation.slide_height=round(HEIGHT*U*scale)
    c.slide.notes_slide.notes_text_frame.text=(
        'Reconstruction of a user-supplied illustration. Molecular positions are '
        'traced 2D screen landmarks; they are not computed XYZ coordinates. '
        'Surface spheres are illustrative packing and do not claim a crystal lattice. '
        'The lower CO2 adsorption is updated at the user request: one oxygen '
        'contacts Cu and the central carbon contacts ZnO. The carboxyl O also '
        'contacts Cu; no surface contact originates from its carbon. '
        'The original mechanism labels are preserved; their scientific assertions '
        'are not established by this drawing. All artwork is native editable shapes.')
    c.adsorption_record=adsorption_record
    return c


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True)
    parser.add_argument('--co2-adsorption',choices=['dual-site','separate'],default='dual-site')
    parser.add_argument('--adsorption-record')
    args=parser.parse_args();c=build(co2_adsorption=args.co2_adsorption);c.save(args.out)
    if args.adsorption_record:
        import json
        Path(args.adsorption_record).write_text(json.dumps(c.adsorption_record,indent=2)+'\n')


if __name__=='__main__':
    main()
