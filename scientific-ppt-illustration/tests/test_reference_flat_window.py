# SPDX-License-Identifier: MIT
from pathlib import Path
import sys,json
from zipfile import ZipFile
from lxml import etree as E
import pytest
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from reference_reconstruction import reconstruction_handoff
from edit_native import N,patch_pptx,read_inventory
from optical_liquid_edit import requested_edit
from optical_flat_window import FlatWindow
R='请按这张观察窗参考图原样重建可编辑的 PPT。'
RAW='只把第1页“CellA”里的电解液改为 #967356，保持玻璃透明度和电极顺序不变。'
def text(old,new):return f'只把第1页“CellA”里的无遮挡液体的可见色从 #{old} 改为 #{new}，保持玻璃和电极顺序不变。'
def params(tmp):
    p=tmp/'source.png';Image.new('RGB',(320,225),'#EBE8E2').save(p)
    h=reconstruction_handoff(p,R);assert 'reviewed_optical_window' in h
    s=h['advanced_plan_template'];ins=[]
    for name,x,slot in [('back',59,'behind_liquid'),('mid',97,'interior'),('front',139,'in_front')]:
        ins.append(dict(name=name,slot=slot,fill='A1876D',commands=[['M',x,46],['L',x+5,46],['L',x+5,155],['L',x,155],['Z']]))
    g={'section':{'kind':'window','outer':[32,30,197,178],'inner':[39,37,191,170]},
       'flat_window':{'backing':'DDDDDD','frame':'576774','pane_rgb':'B2B2B2','pane_opacity':.10,'front_liquid_opacity':.20},
       'liquid':{'level':.56,'color':'446688','opacity':.50},'inserts':ins}
    s['scene_ir']['objects']=[{'id':'CellA','type':'optical_vessel','metadata':{'reference_look':'flat'},'geometry':g}]
    return p,s,g
def save(tmp,p,s):
    plan=tmp/'plan.json';plan.write_text(json.dumps(s));return run_request(R,sources=[p,plan],destination=tmp/'base')
def roles(p):
    with ZipFile(p) as z:
        assert not any(n.startswith('ppt/media/') for n in z.namelist());x=E.fromstring(z.read('ppt/slides/slide1.xml'))
    group=x.xpath('.//p:grpSp',namespaces=N)[0];rows={}
    for leaf in group.xpath('./p:sp',namespaces=N):
        md=leaf.xpath('./p:nvSpPr/p:cNvPr//*[local-name()="metadata"]',namespaces=N);rows[json.loads(md[0].text)['metadata']['optical_role']]=leaf
    return x,rows
def comp(p):
    def calc(i):return round(.9*(.4*221+.6*int(p[2*i:2*i+2],16))+.1*178)
    return bytes(calc(i) for i in range(3)).hex().upper()
def ink(row):return row.find('p:spPr/a:solidFill/a:srgbClr',N)


@pytest.mark.parametrize('visible',[True,False])
def test_native_flat_edit_uses_saved_layers_not_a_raw_display_hex(tmp_path,visible):
    src,s,g=params(tmp_path);assert save(tmp_path,src,s)['status']=='succeeded'
    p=tmp_path/'base/figure.pptx';x,rows=roles(p);assert not x.xpath('.//a:gradFill|.//a:outerShdw',namespaces=N)
    assert list(rows)==['rear_wall','insert_behind_liquid_back','liquid_bulk','insert_interior_mid','liquid_front','front_wall','window_frame','insert_in_front_front']
    assert len(rows['window_frame'].xpath('.//a:close',namespaces=N))==2
    goal=comp('967356') if visible else '967356';cmd=text(comp('446688'),goal) if visible else RAW
    out=tmp_path/'out.pptx';assert run_request(cmd,sources=[p],destination=out)['status']=='succeeded'
    y,new=roles(out);colors=[]
    for k in ('liquid_bulk','liquid_front'):
        c=ink(new[k]);colors.append(c.get('val'));c.set('val',ink(rows[k]).get('val'))
    assert len(set(colors))==1 and (comp(colors[0])==goal and colors[0]!=goal if visible else colors[0]==goal)
    assert E.tostring(x,method='c14n')==E.tostring(y,method='c14n')
    if visible:
        assert run_request(text(goal,comp('446688')),sources=[out],destination=tmp_path/'repeat.pptx')['status']=='succeeded'


@pytest.mark.parametrize('err',['cylinder','light','mysterious','missing_alpha','bad_pane','bad_alpha','invisible','shiny','shape_extent','wrong_trace','loops'])
def test_unreviewed_or_incompatible_finish_never_partially_builds(tmp_path,err):
    src,s,g=params(tmp_path);f=g['flat_window']
    if err=='cylinder':g['section'].update(kind='cylinder',inner=[39,30,190,170],depth_ratio=.16)
    if err=='light':g['light']={'direction':[1,0]}
    if err=='mysterious':g['liquid']['optical_depth']=.4
    if err=='missing_alpha':del g['liquid']['opacity']
    if err=='bad_pane':del f['pane_rgb']
    if err=='bad_alpha':f['pane_opacity']=.81
    if err=='invisible':f['front_liquid_opacity']=g['liquid']['opacity']=0
    if err=='shiny':del g['flat_window']
    if err=='shape_extent':f.update(frame=None,aperture=[['M',40,53],['L',99,53],['L',99,117],['Z']])
    if err=='wrong_trace':f['waterline']=[['M',40,90],['L',51,94]]
    if err=='loops':f['waterline']=[['M',39,95],['L',52,95],['L',48,96],['L',191,95]]
    assert save(tmp_path,src,s)['status']!='succeeded' and not(tmp_path/'base/figure.pptx').exists()


@pytest.mark.parametrize('err',['stale','unreachable','manual_rgb','lost_alpha','empty'])
def test_saved_color_and_original_untouched_on_refusal(tmp_path,err):
    src,s,g=params(tmp_path)
    if err=='empty':g['liquid']['level']=0
    assert save(tmp_path,src,s)['status']=='succeeded';p=tmp_path/'base/figure.pptx'
    if err in ('manual_rgb','lost_alpha'):
        rows=read_inventory(p,slide=1)['slides'][0]['shapes'];row=next(r for r in rows if (r['metadata'].get('metadata') or {}).get('optical_role')=='liquid_front')
        out=tmp_path/'manual.pptx';patch_pptx(p,out,[{'slide':1,'shape_id':row['shape_id'],**({'fill_rgb':'AA7A3E'} if err=='manual_rgb' else {'opacity':100})}]);p=out
    req=text('010101' if err=='stale' else comp('446688'),'000000' if err=='unreachable' else comp('967356'))
    orig=p.read_bytes();out=tmp_path/'wrong.pptx';assert run_request(req,sources=[p],destination=out)['status']!='succeeded' and p.read_bytes()==orig and not out.exists()


def test_no_naked_part_or_implied_recolor():
    assert requested_edit(text('AA3366','336699'))=={'slide':1,'vessel':'CellA','visible_from_rgb':'AA3366','rgb':'336699'}
    assert requested_edit('是否能'+text('AA3366','336699')) is None
    assert requested_edit(text('AA3366','336699')+'并把液位升高') is None
    with pytest.raises(ValueError):FlatWindow('FFFFFF',None,pane_rgb='FFFFFF',pane_opacity=.9)


def test_reviewed_curved_aperture_really_clips_the_native_fill(tmp_path):
    from optical_layers import ellipse_path
    from shapely.geometry import Polygon,Point
    src,s,g=params(tmp_path);f=g['flat_window']
    cmds=[list(r) for r in ellipse_path(115,103.5,76,66.5)]
    cmds[-2][-2:]=cmds[0][1:]
    f.update(frame=None,aperture=cmds,waterline=[['M',39,94],['C',79,99,148,99,191,94]])
    # Uncovered point outside the actual ellipse must not have a hidden rectangle
    # there after later removing the separately authored rim.
    assert save(tmp_path,src,s)['status']=='succeeded'
    x,rows=roles(tmp_path/'base/figure.pptx');assert 'window_frame' not in rows and not x.xpath('.//a:gradFill',namespaces=N)
    bulk=rows['liquid_bulk'];xf=bulk.find('p:spPr/a:xfrm',N);off=xf.find('a:off',N);ext=xf.find('a:ext',N)
    l,t=[int(off.get(k))/10160 for k in ('x','y')];w,h=[int(ext.get(k))/10160 for k in ('cx','cy')]
    path=bulk.find('p:spPr/a:custGeom/a:pathLst/a:path',N);pw,ph=int(path.get('w')),int(path.get('h'))
    points=[(l+int(pt.get('x'))*w/pw,t+int(pt.get('y'))*h/ph) for pt in path.xpath('./a:moveTo/a:pt|./a:lnTo/a:pt',namespaces=N)]
    shape=Polygon(points)
    assert shape.is_valid and shape.contains(Point(105,125)) and not shape.covers(Point(42,165)) and not shape.covers(Point(115,90))


def test_visible_target_does_not_fall_back_to_gradient_pigment(tmp_path):
    from pptx_primitives import Canvas
    from optical_layers import Section,Liquid,prepare_optical,emit_optical
    plan=prepare_optical(Section('window',(0,0,150,110),(6,7,144,104),0),liquid=Liquid(level=.6,color='4699A8'))
    canvas=Canvas(320,225);emit_optical(canvas,'CellA',plan);p=tmp_path/'gradient.pptx';canvas.save(p)
    out=tmp_path/'not-raw.pptx';assert run_request(text('EEABCC','BB9977'),sources=[p],destination=out)['status']!='succeeded' and not out.exists()
