# SPDX-License-Identifier: MIT
"""Single-source authored contours/labels/ports; no manual route polylines."""


def label(identity,source,text,position,anchor=None):
    return dict(id=identity,source_id=source,text=text,anchor=anchor or position,fixed_top_left=position,
                font={'family':'sans'},size=10)


def edge(identity,source,target,start,end,*,direction=(1,0),strategies=(0,8,16)):
    return dict(id=identity,source_id=source,target_id=target,source_ports=[{'point':list(start)}],
        target_ports=[{'point':list(end)}],source_direction=list(direction),target_direction=list(direction),
        clearance=3,width=1.8,head_length=10,head_width=7,smoothing=5,lead_length=14,
        strategies=[{'routing_margin':margin} for margin in strategies],
        max_nodes=250,max_visibility_edges=60000,max_search_states=30000,
        max_curve_evaluations=20000,max_curve_samples=256,max_curve_segments=64,max_curve_commands=512)


def scene(identity,title,geometry,*,scale=1.8,translation=(115,120),parameters=None):
    return {'schema_version':1,'page':{'width':1200,'height':675},'parameters':parameters or {},
        'style':{'fill':'B7CDD5','stroke':'607E8D','line_width':.8,'text_color':'294653'},
        'objects':[{'id':'title','type':'text','geometry':{'x':50,'y':25,'width':1100,'height':45,'text':title},
                    'style':{'font_size':25,'stroke':None}},
                   {'id':identity,'type':'curve_arrow_scene','transform':{'translate':list(translation),'scale':scale},
                    'geometry':geometry}],
        'metadata':{'scope':'authored schematic relations; no reaction/transport inference'}}


def build_cases():
    result=[]
    for variant in (0,1):
        block_width=74+variant*28
        geometry={'canvas':[500,270],
            'obstacles':[{'id':'catalyst','source_id':'reaction:catalyst',
                'outer':[['=250-bed/2',90],['=250+bed/2',90],['=250+bed/2',180],['=250-bed/2',180]]}],
            'labels':[label('feed-label','reaction:feed','Reactant feed',[18,25]),
                      label('product-label','reaction:product','Product',[395,25]),
                      label('catalyst-label','reaction:catalyst','Catalyst interface',[190,225])],
            'routes':[edge('conversion','reaction:feed','reaction:product',(35,135),(465,135))]}
        geometry['routes'][0]['curve_tolerance']=.1
        result.append(scene('reaction-'+str(variant+1),'Catalytic conversion around a protected interface',geometry,
            scale=1.85 if not variant else 1.65,translation=(125,125),parameters={'bed':block_width}))
        opening=115+variant*30
        geometry={'canvas':[500,270],
            'obstacles':[{'id':'housing','source_id':'device:housing','outer':[[105,45],[395,45],[395,225],[105,225]],
                'holes':[[[155,85],['=155+opening',85],['=155+opening',185],[155,185]]] },
                {'id':'outlet','source_id':'device:outlet','outer':[[450,220],[475,220],[475,250],[450,250]]}],
            'labels':[label('inlet-label','device:inlet','Inlet',[35,15]),
                      label('outlet-label','device:outlet','Outlet',[390,15]),
                      label('pore-label','device:pore','Open pore',[170,115])],
            'routes':[edge('bypass','device:inlet','device:outlet',(45,135),(440,235),strategies=(0,5,10))]}
        geometry['routes'][0]['target_ports'][0].update(arrow_tip=[450,235],obstacle_id='outlet')
        result.append(scene('device-'+str(variant+1),'Fluid path beside a body with a true aperture',geometry,
            scale=1.75,translation=(135,135),parameters={'opening':opening}))
        # A pair of independent links shares all node/label footprints once.
        offset=variant*20
        geometry={'canvas':[500,270],
            'obstacles':[{'id':'processor','source_id':'network:processor',
                'outer':[[215-offset,95],[285+offset,95],[285+offset,175],[215-offset,175]]}],
            'labels':[label('source-label','network:source','Source',[20,18]),
                      label('readout-label','network:readout','Readout',[395,18]),
                      label('process-label','network:processor','Protected node',[185,120]),
                      label('sink-label','network:sink','Secondary sink',[360,228])],
            'routes':[edge('upper-link','network:source','network:readout',(40,115),(460,75),strategies=(0,5,10)),
                      edge('lower-link','network:source','network:sink',(40,155),(460,205),strategies=(0,5,10))]}
        # The processor label is a protected label placed above the solid node.
        geometry['labels'][2]['fixed_top_left']=[190,42]
        result.append(scene('network-'+str(variant+1),'Scientific network with shared text and contour protection',geometry,
            scale=1.8,translation=(125,135)))
    combined=build_combined(result[0])
    return tuple((*result,combined))


def build_combined(reference):
    from copy import deepcopy
    combined=deepcopy(reference)
    combined['objects'][0]['geometry']['text']='Shared labels, obstacles and replanned C1 arrows in one Scene IR'
    combined['objects'][1]['id']='coexisting-assembly'
    combined['objects'][1]['transform']={'translate':[135,145],'scale':1.7}
    combined['objects'][1]['layout']={'target':'title','self_anchor':'top','target_anchor':'bottom','offset':[0,50]}
    geometry=combined['objects'][1]['geometry']
    for row in geometry['labels']:
        if row['id']=='catalyst-label':
            row.pop('fixed_top_left');row['preferred']=['S','N','E','W'];row['min_gap']=8
    combined['objects'].append({'id':'native-note','type':'text',
        'geometry':{'x':140,'y':625,'width':1000,'height':25,'text':'Dimensions and ports are authored schematic inputs; changing the bed width recomputes the route.'},
        'style':{'font_size':12,'stroke':None}})
    return combined
