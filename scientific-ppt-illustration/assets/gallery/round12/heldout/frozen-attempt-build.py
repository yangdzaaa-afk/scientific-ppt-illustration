#!/usr/bin/env python3
"""One-shot task-local Figure 1c composition. Uses the frozen R11 Canvas only.

This is a fixed screen-coordinate redraw, not a reusable electrolyzer module.
No Office, replacement renderer, raster or SVG image is used.
"""
import argparse
import hashlib
import json
import math
import platform
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parent / 'runtime'
SCRIPTS = RUNTIME / 'scientific-ppt-illustration' / 'scripts'
COMMIT = 'bd5bee40e07134c3bf2b714db401ffc5ac54face'
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=RUNTIME, text=True).strip() == COMMIT
sys.path.insert(0, str(SCRIPTS))
from pptx_primitives import Canvas, paint, U
from advanced_drawingml import set_stroke
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN, MSO_AUTO_SIZE
from pptx.util import Pt
from lxml import etree


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--parameters', type=Path, default=HERE / 'parameters.json')
    parser.add_argument('--out', type=Path, default=HERE / 'tandem-cell-figure1c-native.pptx')
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    t0 = time.perf_counter()
    P = json.loads(args.parameters.read_text())
    C = P['colors']
    c = Canvas(*P['canvas'])
    inventory = []

    def tag(shape, role, extra=None):
        node = shape._element.xpath('.//p:cNvPr')[0]
        node.set('descr', json.dumps({'role': role, 'source': 'Möller et al. (2023), Fig. 1c', **(extra or {})}, ensure_ascii=False))
        return shape

    def group(name, shapes, role, extra=None):
        g = c.group(name, shapes)
        tag(g, role, extra)
        inventory.append({'name': name, 'role': role})
        return g

    def line(name, points, color, width=2.0, dash='solid'):
        s = c.path(name, [('M', *points[0])] + [('L', *p) for p in points[1:]], None, color, width)
        # API stroke widths are points; convert the screen-coordinate width.
        set_stroke(s, color, width=width * .8, cap='round', join='round', dash=dash)
        return s

    def text(name, value, box, size, bold=False, rotate=0, formula=False, color=None, align='center'):
        if formula:
            s = c.formula_text(name, value, *box, size=size, hex_color=color or C['ink'],
                               font_name=P['font'], bold=bold, auto_subscripts=False)
        else:
            s = c.text(name, value, *box, size=size, hex_color=color or C['ink'])
        tf = s.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.word_wrap = False
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        for p in tf.paragraphs:
            p.alignment = PP_ALIGN.CENTER if align == 'center' else PP_ALIGN.LEFT
            p.space_before = p.space_after = Pt(0)
            for r in p.runs:
                r.font.name = P['font']
                r.font.bold = bold
        s.rotation = rotate
        return tag(s, 'editable scientific text', {'literal': value})

    def arrow(name, tip, previous, color, length=20, half=6.2):
        dx, dy = tip[0] - previous[0], tip[1] - previous[1]
        norm = math.hypot(dx, dy)
        ux, uy = dx / norm, dy / norm
        bx, by = tip[0] - length * ux, tip[1] - length * uy
        q = [('M', *tip), ('L', bx - half * uy, by + half * ux),
             ('L', bx + half * uy, by - half * ux), ('Z',)]
        return c.path(name, q, color)

    def round_box(name, box, stroke=C['vessel'], width=2.2, fill=None, radius=4):
        x, y, w, h = box
        r = radius
        cmds = [('M', x+r,y),('L',x+w-r,y),('Q',x+w,y,x+w,y+r),
                ('L',x+w,y+h-r),('Q',x+w,y+h,x+w-r,y+h),
                ('L',x+r,y+h),('Q',x,y+h,x,y+h-r),
                ('L',x,y+r),('Q',x,y,x+r,y),('Z',)]
        return c.path(name, cmds, fill, stroke, width)

    def route(item, medium):
        pts = item['points']
        color = C[medium]
        width = 5.7 if medium != 'heat' else 5.3
        shapes = [line(item['id']+' / line', pts, color, width)]
        shapes.append(arrow(item['id']+' / arrow', pts[-1], pts[-2], color,
                            length=22 if medium != 'heat' else 20, half=7))
        return group(item['id'], shapes, medium+' route',
                     {k: item[k] for k in ('from','to','via')} | {'composition': item.get('composition')})

    # Entire scientific graph is drawn first; component symbols cover their own
    # intervening pipe portions, exactly as a process-schematic symbol does.
    for medium, key in [('gas','gas_routes'),('liquid','liquid_routes'),('heat','heat_routes')]:
        group(medium.capitalize()+' routes', [route(item, medium) for item in P[key]], medium+' circuit collection')

    # Two different compartments, not two copies of a single cell.
    for cell in P['cells']:
        name = cell['id']; x,y,w,h = cell['box']
        shapes = [round_box(name+' / outer frame', cell['box'])]
        shapes.append(line(name+' / compartment dividers',
                           [(cell['dividers'][0],y),(cell['dividers'][0],y+h)], C['vessel'], 2.2))
        for i, xx in enumerate(cell['dividers'][1:],1):
            shapes.append(line(name+f' / divider {i+1}',[(xx,y),(xx,y+h)],C['vessel'],2.2))
        for label, cx in cell['compartments']:
            s = text(name+' / '+label, label, [cx-65,407.5-15,130,30], 18.0, True, 270)
            tag(s, 'cell compartment label', {'compartment':label,'cell':name})
            shapes.append(s)
        shapes.append(text(name+' / title',name,[x-10,280,w+20,44],27.5,True))
        group(name, shapes, 'electrolyzer cell', {'left_to_right_compartments':[v[0] for v in cell['compartments']]})

    # Three opaque, unfilled-internally reservoirs: no inferred liquid level.
    for tank in P['reservoirs']:
        name=tank['id']; x,y,w,h=tank['box']
        shapes=c.cylinder(name,x,y,w,h,22,'FFFFFF','FFFFFF',C['vessel'])
        for s in shapes:
            paint(s,'FFFFFF',C['vessel'],2.2)
        for i,xx in enumerate(tank['ports']):
            port=[('M',xx-7,485),('L',xx-7,511),('C',xx-7,517,xx+7,517,xx+7,511),('L',xx+7,485),('Z',)]
            shapes.append(c.path(name+f' / top port {i+1}',port,'FFFFFF',C['vessel'],2.0))
            shapes.append(c.ellipse(name+f' / top port {i+1} rim',xx-7,481,14,8,'FFFFFF',C['vessel'],2.0))
        if 'side_port' in tank:
            sx,sy,sw=tank['side_port']
            shapes.append(c.path(name+' / liquid side port',
                [('M',sx,sy-7),('L',sx+sw,sy-7),('Q',sx+sw+5,sy,sx+sw,sy+7),
                 ('L',sx,sy+7),('Z',)],'FFFFFF',C['vessel'],2.0))
            shapes.append(c.ellipse(name+' / liquid side port rim',sx-4,sy-7,8,14,'FFFFFF',C['vessel'],2.0))
        shapes.append(text(name+' / title',tank['label'],[x-4,548,w+8,38],17.0,True,color='333333'))
        group(name,shapes,'reservoir',{'liquid_circuit':tank['label'],'no_liquid_level_inferred':True})

    def pump(name,cx,cy,r,direction,label=None,label_box=None):
        shapes=[c.ellipse(name+' / outline',cx-r,cy-r,2*r,2*r,'FFFFFF',C['ink'],1.7)]
        sign=1 if direction=='right' else -1
        shapes.append(line(name+' / internal direction',[(cx-sign*r*.42,cy-r*.87),
                            (cx+sign*r*.94,cy),(cx-sign*r*.42,cy+r*.87)],C['ink'],1.5))
        if label:
            shapes.append(text(name+' / flow label',label,label_box,20.0,formula=True))
        return group(name,shapes,'pump',{'direction':direction})

    for p in P['pumps']:
        pump(p['id'],*p['center'],p['radius'],p['direction'],p['flow_formula'],p['label_box'])

    def controller(name,kind,cx,cy,direction,label=None,label_box=None,legend=False):
        shapes=[]
        if direction == 'up':
            shapes.append(c.rect(name+' / body',cx-27,cy-17.5,48,35,'FFFFFF',C['ink']))
            shapes.append(c.rect(name+' / foot',cx+21,cy-26,10,48,'FFFFFF',C['ink']))
            shapes.append(text(name+' / symbol',kind,[cx-18,cy-11,24,22],9.5,True,270))
            shapes.append(line(name+' / internal shaft',[(cx+15,cy+12),(cx+15,cy-12)],C['ink'],1.4))
            shapes.append(arrow(name+' / internal arrow',(cx+15,cy-12),(cx+15,cy+12),C['ink'],5,2.2))
        else:
            shapes.append(c.rect(name+' / body',cx-18,cy-26,36,49,'FFFFFF',C['ink']))
            shapes.append(c.rect(name+' / foot',cx-26,cy+23,52,10,'FFFFFF',C['ink']))
            shapes.append(text(name+' / symbol',kind,[cx-18,cy-15,36,24],10.0,True))
            tip=(cx+12,cy+19) if direction=='right' else (cx-12,cy+19)
            start=(cx-12,cy+19) if direction=='right' else (cx+12,cy+19)
            shapes.append(line(name+' / internal shaft',[start,tip],C['ink'],1.3))
            shapes.append(arrow(name+' / internal arrow',tip,start,C['ink'],5,2.0))
        if label:
            shapes.append(text(name+' / flow label',label,label_box,20.0,formula=True))
        return group(name,shapes,'legend controller' if legend else kind,{'flow_direction':direction})

    for p in P['controllers']:
        controller(p['id'],p['kind'],*p['center'],p['direction'],p['flow_formula'],p['label_box'])

    def bottle(name,formula,box,legend=False):
        x,y,w,h=box
        cmds=[('M',x,y+h),('L',x,y+h*.28),
              ('Q',x,y+h*.22,x+w*.2,y+h*.18),('L',x+w*.2,y+h*.095),
              ('C',x+w*.2,y-h*.031,x+w*.8,y-h*.031,x+w*.8,y+h*.095),
              ('L',x+w*.8,y+h*.18),('Q',x+w,y+h*.22,x+w,y+h*.28),
              ('L',x+w,y+h),('Z',)]
        shapes=[c.path(name+' / outline',cmds,'FCFCFC',C['ink'],2.3 if not legend else 1.4)]
        shapes.append(text(name+' / gas identity',formula,[x+1,y+h*.48,w-2,h*.22],
                           12.0 if not legend else 6.5,True,formula=True))
        return group(name,shapes,'gas bottle',{'gas':formula})

    for b in P['bottles']:
        bottle(b['id'],b['formula'],b['box'])

    def heater(name,box,formula=None,label_box=None):
        x,y,w,h=box
        shapes=[c.rect(name+' / frame',x,y,w,h,'FFFFFF',C['ink'])]
        pts=[(x,y+h*.5),(x+w*.16,y+h*.5),(x+w*.27,y+h*.69),
             (x+w*.37,y+h*.3),(x+w*.48,y+h*.7),(x+w*.59,y+h*.3),
             (x+w*.7,y+h*.51),(x+w,y+h*.51)]
        shapes.append(line(name+' / waveform',pts,C['ink'],1.6))
        if formula:
            shapes.append(text(name+' / temperature',formula,label_box,20.0,formula=True))
        return group(name,shapes,'heater')

    for h in P['heaters']:
        heater(h['id'],h['box'],h['formula'],h['label_box'])

    def crosspiece(name,cx,cy,w,h):
        a=w*.255/2; b=h*.32/2
        pts=[(cx-a,cy-h/2),(cx+a,cy-h/2),(cx+a,cy-b),
             (cx+w/2,cy-b),(cx+w/2,cy+b),(cx+a,cy+b),
             (cx+a,cy+h/2),(cx-a,cy+h/2),(cx-a,cy+b),
             (cx-w/2,cy+b),(cx-w/2,cy-b),(cx-a,cy-b)]
        return c.path(name,[('M',*pts[0])]+[('L',*p) for p in pts[1:]]+[('Z',)],'000000')

    cp=P['crosspiece']
    group(cp['id'],[crosspiece(cp['id']+' / four arm junction',*cp['center'],*cp['extent'])],
          'four arm gas junction',{'left':'Cell 2 cathode via DeltaP1','bottom':'Catholyte offgas via DeltaP2',
                                  'top':'N2 via G3','right':'Gas chromatography'})
    gc=P['chromatography']
    group(gc['id'],[round_box(gc['id']+' / frame',gc['box'],fill='FFFFFF'),
          text(gc['id']+' / label','Gas\nchromatography',[1311,194,136,52],13.5,True,color='333333')],
          'gas analysis instrument')

    # Source-style legend: the dashed frame and each instrument remain editable.
    legend=[]
    legend.append(line('Legend / dashed boundary',[(88,32),(654,32),(654,265),(88,265),(88,32)],'000000',3.0,'dash'))
    for label,yy,medium in [('Gas',90,'gas'),('Liquid',149,'liquid'),('Heat',204,'heat')]:
        legend.append(text('Legend / '+label,label,[111,yy,99,29],20.0,True,align='left'))
        legend.append(line('Legend / '+label+' sample',[(111,yy+29),(185,yy+29)],C[medium],5.2))
    legend.append(text('Legend / Back-Pressure-Regulator','Back-Pressure-\nRegulator',[237,35,145,45],11.5,True))
    legend.append(controller('Legend BPR','BPR',307,109,'right',legend=True))
    legend.append(text('Legend / Mass-Flow-Controller','Mass-Flow-\nController',[244,151,132,44],11.5,True))
    legend.append(controller('Legend MFC','MFC',305,227,'right',legend=True))
    legend.append(text('Legend / Pump','Pump',[404,40,88,36],21.0,True))
    legend.append(pump('Legend Pump',444,110,23.3,'right'))
    legend.append(text('Legend / Heater','Heater',[541,40,105,36],21.0,True))
    legend.append(heater('Legend Heater',[563,89,54,39]))
    legend.append(text('Legend / Crosspiece','Crosspiece',[368,149,145,34],20.0,True))
    legend.append(crosspiece('Legend / Crosspiece symbol',444,231,51,47))
    legend.append(text('Legend / Gas-Bottle','Gas-Bottle',[516,149,134,34],20.0,True))
    legend.append(bottle('Legend Gas Bottle','CO_2',[578,187,28,74],legend=True))
    group('Legend',legend,'process legend')

    root=group('Tandem CO2 electrolyzer process',list(c.slide.shapes),'complete process schematic',
               {'attempt':1,'runtime_commit':COMMIT,'reference_panel':'Figure 1c','nonconnecting_crossings':P['nonconnecting_crossings']})
    props=c.presentation.core_properties
    props.title='Tandem CO2 electrolyzer process: native Figure 1c reconstruction'
    props.subject='One-page editable redraw of Möller et al. (2023), Figure 1c'
    props.keywords='CO2; tandem electrolyzer; native editable PowerPoint; CC BY 4.0'
    props.comments=''
    c.slide.notes_slide.notes_text_frame.text=P['attribution']+'\n\nScientific context: Cell 1 outlet is the unseparated CO2/CO gas mixture supplied directly to Cell 2.\nStatic screen-coordinate paths; moving objects does not reroute their connections.\nPowerPoint display/edit/save-reopen: not verified by the independent executor.'
    c.save(args.out)
    elapsed=time.perf_counter()-t0
    assert len(c.presentation.slides)==1
    module_files={name:str(Path(mod.__file__).resolve()) for name,mod in sys.modules.items()
                  if getattr(mod,'__file__',None) and Path(mod.__file__).resolve().is_relative_to(RUNTIME)}
    imported={name:{'path':path,'sha256':digest(path)} for name,path in module_files.items()}
    # This evidence is a declaration plus a structural audit request, not a score.
    report={'attempt':1,'status':'first draft frozen; unscored','runtime_commit':COMMIT,
            'output':str(args.out.resolve()),'output_sha256':digest(args.out),
            'script_sha256':digest(__file__),'parameters_sha256':digest(args.parameters),
            'elapsed_seconds':elapsed,'python':sys.executable,'python_version':sys.version,
            'platform':platform.platform(),'runtime_imports':imported,'semantic_groups':inventory,
            'native_edit_targets':{
                'root':'Tandem CO2 electrolyzer process',
                'root_move_logical_px':[10,-6],
                'tank':'Cell 2 Catholyte reservoir','tank_move_logical_px':[6,0],
                'tank_title':'Cell 2 Catholyte reservoir / title','new_title':'Catholyte*',
                'pump_outline':'Pump Vdot L3 / outline','pump_outline_edit':'change stroke color only',
                'route':'Cell 1 to Cell 2 mixed gas / line'},
            'not_verified':['real Microsoft PowerPoint display','180 mm publication and fit/200% review',
                            'real Microsoft PowerPoint native edits','PowerPoint save/reopen','independent first scoring'],
            'attribution':P['attribution']}
    with (args.out.parent/'build-record.json').open('x') as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
    print(json.dumps({'pptx':str(args.out),'sha256':report['output_sha256'],'seconds':elapsed,
                      'semantic_group_count':len(inventory)},ensure_ascii=False))


if __name__=='__main__':
    main()
