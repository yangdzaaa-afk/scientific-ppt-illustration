# SPDX-License-Identifier: MIT
"""Three complete conceptual science compositions using one optical section API."""
from optical_layers import Section,Glass,Liquid,View,Light,Insert,prepare_optical,rectangle
from scene_optical import plan_node


GLASS=Glass(tint='A7D3DF',edge='507786',index_proxy=1.47)
LIGHT=Light((-.6,-.8))


def text(identity,value,x,y,w=400,h=30,size=16,color='294958'):
    return {'id':identity,'type':'text','geometry':{'x':x,'y':y,'width':w,'height':h,'text':value},
            'style':{'font_size':size,'text_color':color}}


def path(identity,commands,fill=None,stroke='607D8B',width=1.5):
    return {'id':identity,'type':'path','geometry':{'commands':[list(row) for row in commands]},
            'style':{'fill':fill,'stroke':stroke,'line_width':width}}


def arrow(identity,start,end,color='2B8396',width=2):
    from math import hypot
    x,y=start;u,v=end;length=hypot(u-x,v-y);dx,dy=(u-x)/length,(v-y)/length
    neck=(u-dx*10,v-dy*10);normal=(-dy*4,dx*4)
    return [path(identity+'Line',(('M',x,y),('L',*neck)),stroke=color,width=width),
            path(identity+'Head',(('M',u,v),('L',neck[0]+normal[0],neck[1]+normal[1]),
                ('L',neck[0]-normal[0],neck[1]-normal[1]),('Z',)),fill=color,stroke=None)]


def base(title,subtitle,background):
    return {'schema_version':1,'page':{'width':1200,'height':760},
        'metadata':{'science_scope':'Original conceptual apparatus and relationships; not measured device parameters.',
            'optical_model':'static visual approximation; native gradients uncalibrated; no physical ray tracing'},
        'objects':[{'id':'Background','type':'rect','geometry':{'x':0,'y':0,'width':1200,'height':760},
                    'style':{'fill':background}},
            text('Title',title,45,20,1110,42,25),text('Subtitle',subtitle,47,66,1110,30,13,'5D7480'),
            text('Footnote','CONCEPTUAL · editable paths / gradients / text · liquid levels are height fractions, not volume or concentration data',45,712,1110,28,10,'5D7480')]}


def panel(scene,identity,x,color):
    scene['objects'].append({'id':identity,'type':'rect','geometry':{'x':x,'y':130,'width':510,'height':530},
        'style':{'fill':color,'stroke':None}})


def add_plan(scene,plans,identity,section,liquid,origin,inserts=(),scale=1):
    plan=prepare_optical(section,glass=GLASS,liquid=liquid,view=View(origin,scale),light=LIGHT,inserts=inserts)
    scene['objects'].append(plan_node(plan,identity));plans.append((identity,plan))
    return dict(plan.anchors)


def reaction_case():
    scene=base('Transparent reaction interfaces','One glass recipe, two liquid heights and wall sections. Gas path and catalyst zone are illustrative.','FFFFFF')
    plans=[]
    for suffix,x,thickness,level,color in (('A',70,7,.40,'62B9C2'),('B',630,14,.70,'62B9C2')):
        panel(scene,'ReactionPanel'+suffix,x,'F0F6F7' if suffix=='A' else 'E1EBED')
        section=Section('cylinder',(0,0,170,270),(thickness,0,170-thickness,270-thickness),.22)
        rods=(Insert('feed_tube',rectangle((48,-48,56,172)),'D6E0E4','788B93',.8,above_mouth=True),
              Insert('catalyst',rectangle((70,230,116,241)),'B08C54','8B6D3D',.6))
        anchors=add_plan(scene,plans,'Reaction'+suffix,section,Liquid(level,color,.30,.8),
            (x+140,255),rods)
        scene['objects'] += [text('ReactionLabel'+suffix,('A  /  thinner wall · lower fill' if suffix=='A' else 'B  /  thicker wall · higher fill'),x+20,151,470,30,16),
            text('GasLabel'+suffix,'gas feed',x+30,200,130,28,13),
            text('LiquidLabel'+suffix,'liquid interface',x+305,310 if suffix=='A' else 270,175,27,13),
            text('CatalystLabel'+suffix,'catalyst zone',x+305,540,175,28,13)]
        scene['objects']+=arrow('GasArrow'+suffix,(x+92,224),(x+187,240))
        scene['objects']+=arrow('SurfaceArrow'+suffix,(x+312,337 if suffix=='A' else 297),anchors['liquid_right'])
        scene['objects']+=arrow('CatalystArrow'+suffix,(x+316,552),(x+242,490),color='9D7D48',width=1.4)
        scene['objects']+=arrow('FlowArrow'+suffix,(x+218,432),(x+218,400),width=1.7)
        scene['objects'].append(text('LevelLabel'+suffix,'height fraction '+str(level),x+145,593,280,28,12))
    return scene,plans


def observation_case():
    scene=base('Electrochemical observation window','A true frame aperture, transparent pane and explicit interior slots keep electrodes behind the front surface.','E8EFF3')
    plans=[]
    for suffix,x,thickness,level in (('A',65,12,.48),('B',630,22,.68)):
        panel(scene,'WindowPanel'+suffix,x,'FFFFFF' if suffix=='A' else 'D6E4EB')
        section=Section('window',(0,0,250,245),(thickness,thickness,250-thickness,245-thickness),0)
        items=(Insert('working_electrode',rectangle((62,36,74,204)),'B79763','796B50',.7),
               Insert('counter_electrode',rectangle((176,36,188,204)),'71828D','4E606C',.7),
               Insert('inlet',(('M',26,70),('C',52,70,96,70,119,106)),None,'526F7D',3.2,'behind_liquid'),
               Insert('outlet',(('M',130,148),('C',154,161,183,161,222,161)),None,'526F7D',3.2,'behind_liquid'))
        anchors=add_plan(scene,plans,'Window'+suffix,section,Liquid(level,'55AEBF',.24,.7,.018),(x+125,285),items)
        scene['objects'] += [text('WindowLabel'+suffix,('A  /  shallow optical layer' if suffix=='A' else 'B  /  deeper layer · thick frame'),x+20,151,470,30,16),
            text('WorkingLabel'+suffix,'working',x+145,218,100,24,12),
            text('CounterLabel'+suffix,'counter',x+265,218,100,24,12),
            path('WireWorking'+suffix,(('M',x+193,321),('L',x+193,250)),stroke='9C824E',width=2),
            path('WireCounter'+suffix,(('M',x+307,321),('L',x+307,250)),stroke='536F7C',width=2),
            text('ViewLabel'+suffix,'front pane / no ray tracing',x+113,582,350,26,12),
            text('WindowLevelLabel'+suffix,'liquid level',x+356,518,145,26,12)]
        scene['objects']+=arrow('WindowInlet'+suffix,(x+22,355),(x+149,355),color='4A99AA')
        scene['objects']+=arrow('WindowOutlet'+suffix,(x+347,446),(x+482,446),color='4A99AA')
        scene['objects']+=arrow('WindowMeniscus'+suffix,(x+463,510),anchors['liquid_right'],width=1.3)
    return scene,plans


def assembly_case():
    scene=base('Coupled transparent compartments','Two prepared containers and an external bridge show controlled transfer without an H-cell template.','FFFFFF')
    plans=[]
    for suffix,x,level_a,level_b,thickness in (('A',65,.63,.35,7),('B',630,.38,.66,11)):
        panel(scene,'AssemblyPanel'+suffix,x,'E7EFF0' if suffix=='A' else 'DBE6EB')
        scene['objects'].append(text('AssemblyLabel'+suffix,('A  /  donor → receiver' if suffix=='A' else 'B  /  reversed transfer state'),x+20,151,470,30,16))
        section=Section('cylinder',(0,0,120,225),(thickness,0,120-thickness,225-thickness),.20)
        local=(Insert('probe',rectangle((52,-25,58,170)),'9DADAF','697F83',.7,above_mouth=True),)
        left=add_plan(scene,plans,'Pair'+suffix+'Left',section,Liquid(level_a,'53AEB4',.26,.7),(x+67,330),local)
        right=add_plan(scene,plans,'Pair'+suffix+'Right',section,Liquid(level_b,'53AEB4',.26,.7),(x+300,330),local)
        scene['objects'] += [path('Bridge'+suffix,(('M',x+121,326),('L',x+121,272),('C',x+121,235,x+354,235,x+354,272),('L',x+354,326)),
            stroke='718994',width=7),
            path('BridgeLight'+suffix,(('M',x+121,326),('L',x+121,272),('C',x+121,235,x+354,235,x+354,272),('L',x+354,326)),
            stroke=['D8E6E8',80],width=3.5),
            text('LeftReservoir'+suffix,'compartment 1',x+45,594,190,26,13),
            text('RightReservoir'+suffix,'compartment 2',x+282,594,190,26,13),
            text('BridgeLabel'+suffix,'transfer bridge',x+164,210,220,28,13)]
        scene['objects']+=arrow('Transfer'+suffix,(x+200,283) if suffix=='A' else (x+285,283),
            (x+285,283) if suffix=='A' else (x+200,283),color='377D8F')
    return scene,plans


def cases():
    return [('reaction-interfaces',*reaction_case()),('observation-window',*observation_case()),
            ('coupled-compartments',*assembly_case())]
