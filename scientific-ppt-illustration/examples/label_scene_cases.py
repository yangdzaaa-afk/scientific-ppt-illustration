# SPDX-License-Identifier: MIT
"""Paired, conceptual Scene IR examples for the opt-in label_scene adapter."""
from math import cos,pi,sin


def _circle(cx,cy,r,count=40):
    return [[round(cx+r*cos(2*pi*i/count),6),round(cy+r*sin(2*pi*i/count),6)] for i in range(count)]


def _node(identity,source,x,y,w,h,color):
    outer=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]
    region={'op':'polygon','outer':outer}
    return ({'id':'body:'+identity,'type':'region','geometry':region,
             'style':{'fill':color,'stroke':'536C74','line_width':1.2},
             'metadata':{'source_id':source,'role':'conceptual node'}},
            {'id':'obstacle:'+identity,'source_id':source,'outer':outer},(x,y,w,h))


def _device_variant(aperture,scale,translate):
    shell=[[60,24],[380,24],[380,256],[60,256]]
    half=aperture/2
    hole=[[220-half,84],[220+half,84],[220+half,194],[220-half,194]]
    label={'id':'pore-callout','source_id':'device:pore','text':'Pore / 孔径',
        'anchor':[220,137],'fixed_top_left':[184,126],'leader_anchor':[176,137],
        'preferred':['N','S','E','W'],'font':{'family':'sans','fallbacks':['han']},'size':10}
    scene={'schema_version':1,'page':{'width':1200,'height':675},
        'style':{'fill':'E8EFF1','stroke':'607983','line_width':1.2,'text_color':'29434D'},
        'objects':[{'id':'title','type':'text','geometry':{'x':45,'y':28,'width':1100,'height':45,
            'text':f'Conceptual porous body · aperture {aperture} · scale {scale:.2f}'},'style':{'font_size':22}},
          {'id':f'device-{aperture}','type':'group','transform':{'translate':translate,'scale':scale},
           'metadata':{'scope':'schematic geometry only; no measured dimensions'},
           'children':[
             {'id':'backdrop','type':'rect','geometry':{'x':0,'y':0,'width':440,'height':280},
              'style':{'fill':'F7F9F9','stroke':None}},
             {'id':'plate','type':'region','geometry':{'op':'polygon','outer':shell,'holes':[hole]},
              'style':{'fill':'9BB3BB','stroke':'536C74','line_width':1.5},
              'metadata':{'source_id':'device:plate','role':'body with true aperture'}},
             {'id':'callouts','type':'label_scene','geometry':{'canvas':[440,280],
              'obstacles':[{'id':'plate','source_id':'device:plate','outer':shell,'holes':[hole]}],
              'labels':[label]}}
           ]}],
        'metadata':{'example_family':'device_with_hole','parameter_variant':str(aperture)}}
    return scene


def _material_variant(spacing,label_size,translate,scale):
    centers=[(78+c*spacing,67+r*spacing) for r in range(2) for c in range(3)]
    obstacles=[];drawings=[];labels=[]
    colors=('B7CDD4','D6C5A6','B9CEBD','D5B8B0','C7C4DD','D6D9B5')
    for i,(cx,cy) in enumerate(centers,1):
        source=f'material:island-{i}'
        if i==1:
            parts=(_circle(cx-13,cy,10,24),_circle(cx+13,cy,10,24))
            obstacle={'id':f'island-{i}','source_id':source,
                      'parts':[{'outer':ring} for ring in parts]}
            visual={'op':'union','a':{'op':'polygon','outer':parts[0]},
                    'b':{'op':'polygon','outer':parts[1]}}
        else:
            ring=([[cx-20,cy-18],[cx+20,cy-18],[cx+20,cy-7],[cx+3,cy-7],
                   [cx+3,cy+18],[cx-20,cy+18]] if i==3 else _circle(cx,cy,17,36))
            obstacle={'id':f'island-{i}','source_id':source,'outer':ring}
            visual={'op':'polygon','outer':ring}
        obstacles.append(obstacle)
        drawings.append({'id':f'draw-island-{i}','type':'region','geometry':visual,
                         'style':{'fill':colors[(i-1)%len(colors)],'stroke':'607681','line_width':.9},
                         'metadata':{'source_id':source,'role':'schematic island'}})
        labels.append({'id':f'label-island-{i}','source_id':source,'text':f'Island {i}',
                       'anchor':[cx,cy],'preferred':['NE','NW','SE','SW','N','S','E','W'],
                       'font':{'family':'sans'},'size':label_size,'min_gap':3,'max_candidates':64})
    children=[{'id':'field-background','type':'rect','geometry':{'x':0,'y':0,'width':480,'height':270},
               'style':{'fill':'F8FAFB','stroke':None}},*drawings,
              {'id':'island-labels','type':'label_scene','geometry':{'canvas':[480,270],
               'obstacles':obstacles,'labels':labels}}]
    return {'schema_version':1,'page':{'width':1200,'height':675},
      'style':{'fill':'A8BBC6','stroke':None,'line_width':1,'text_color':'293E49'},
      'objects':[{'id':'title','type':'text','geometry':{'x':45,'y':28,'width':1100,'height':45,
                    'text':f'Conceptual material islands · spacing {spacing:g} · {label_size} pt'},
                    'style':{'font_size':22}},
                 {'id':f'material-field-{spacing:g}-{label_size}','type':'group',
                  'transform':{'translate':translate,'scale':scale},'children':children}],
      'metadata':{'example_family':'crowded_material_islands','parameter_variant':f'{spacing:g}/{label_size}'}}


def _network_variant(gap,translate,scale):
    nodes=(('source',45,138,72,48,'Source','C6D5DC'),
           ('mix',205,40,82,50,'Mix node','D5C5A7'),
           ('split',205,240,82,50,'Split node','BCD0C3'),
           ('readout',430,138,90,52,'Readout','D7B9B0'))
    drawings=[];obstacles=[];labels=[];ports={}
    for identity,x,y,w,h,title,fill in nodes:
        x=45+(x-45)*gap;y=40+(y-40)*gap
        source=f'network:{identity}';body,obstacle,(x,y,w,h)=_node(identity,source,x,y,w,h,fill)
        drawings.append(body);obstacles.append(obstacle)
        labels.append({'id':f'label-{identity}','source_id':source,'text':title,
            'anchor':[x+w/2,y+h/2],
            'preferred':{'source':['W','NW','SW'],'mix':['N','NE','NW'],
                         'split':['S','SE','SW'],'readout':['N','NE','E']}[identity],
            'font':{'family':'sans'},'size':9,'min_gap':4,'max_candidates':48})
        ports[identity]=(x,y,w,h)
    routes=[]
    for source,target,route_id,start_offset in (
        ('source','mix','feed-to-mix',-7),('source','split','feed-to-split',7),
        ('mix','readout','mix-to-readout',-8),('split','readout','split-to-readout',8)):
        sx,sy,sw,sh=ports[source];tx,ty,tw,th=ports[target]
        start=(sx+sw+5,sy+sh/2+start_offset)
        end=(tx-5,ty+th/2+start_offset)
        tip=(tx,ty+th/2+start_offset)
        routes.append({'id':route_id,'source_id':f'network:{source}',
           'target_id':f'network:{target}',
           'source_ports':[{'point':list(start)}],
           'target_ports':[{'point':list(end),'arrow_tip':list(tip),'obstacle_id':f'obstacle:{target}'}],
           'clearance':2.5,'tolerance':.1,'width':1.4,'bend_penalty':3,
           'max_nodes':260,'max_visibility_edges':50000,'max_search_states':30000})
    children=[{'id':'network-ground','type':'rect','geometry':{'x':0,'y':0,'width':550,'height':360},
               'style':{'fill':'F8FAFB','stroke':None}},*drawings,
       {'id':'network-labels-and-routes','type':'label_scene','geometry':{
         'canvas':[550,360],'obstacles':obstacles,'labels':labels,'routes':routes,'leader_width':.8}}]
    return {'schema_version':1,'page':{'width':1200,'height':675},
       'style':{'fill':'A8BBC6','stroke':None,'line_width':1,'text_color':'293E49'},
       'objects':[{'id':'title','type':'text','geometry':{'x':45,'y':28,'width':1100,'height':45,
                       'text':f'Conceptual network · gap {gap:.2f}'},'style':{'font_size':22}},
                  {'id':f'concept-network-{gap:.2f}','type':'group',
                   'transform':{'translate':translate,'scale':scale},'children':children}],
       'metadata':{'example_family':'concept_network','parameter_variant':f'{gap:.2f}'}}


def build_cases():
    return (
      {'family':'device_with_hole','variants':(
          {'name':'compact aperture','scene':_device_variant(112,1.0,[80,170])},
          {'name':'expanded aperture and scale','scene':_device_variant(126,1.12,[675,160])})},
      {'family':'crowded_material_islands','variants':(
          {'name':'wide spacing','scene':_material_variant(1.0,10,[65,190],1.0)},
          {'name':'tight spacing with uniform scale','scene':_material_variant(.82,11,[675,185],1.08)})},
      {'family':'concept_network','variants':(
          {'name':'relaxed network','scene':_network_variant(1.0,[65,165],1.0)},
          {'name':'compressed network','scene':_network_variant(.90,[660,165],1.0)})}
    )
