# SPDX-License-Identifier: MIT
"""Original typed process concepts and an independent saved-OOXML oracle.

No article diagrams, measured quantities, inferred chemistry or mass-balance
claims. Node placement and all conditions are explicit author declarations.
"""
from dataclasses import asdict
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from lxml import etree
from pptx import Presentation
from shapely.geometry import LineString, Point, Polygon, MultiPolygon, box
from shapely.ops import unary_union
from audit_pptx import audit
from edit_native import _identity, _metadata, set_semantic_metadata
from font_metrics import resolve_font
from planar_geometry import PolygonRegion
from pptx_primitives import Canvas
from scientific_process_graph import (GraphNode, GraphPort, GraphEdge, GraphLabel, GraphCondition,
    ProcessGraphOptions, prepare_process_graph, emit_process_graph)

NS = {'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}


def write(path, value):
    with Path(path).open('x', encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False); handle.write('\n')


def rectangle(identity, source, x, y, w, h, anchors, fill, holes=()):
    return GraphNode(identity, source, PolygonRegion(((x,y),(x+w,y),(x+w,y+h),(x,y+h)), holes),
        tuple((key,(x+dx,y+dy)) for key,dx,dy in anchors), fill)


def cases():
    result = []
    for variant in (1, 2):
        dy = 20*(variant-1)
        nodes = (
            rectangle('feed','material:feed',65,335+dy,130,80,(('out',130,40),),'E2EAF0'),
            rectangle('treat','stage:authored-treatment',360,330+dy,150,90,
                (('in',0,45),('out',150,45),('reagent',75,0),('return',75,90)),'EAE2D8'),
            rectangle('split','stage:separation',720,330+dy,150,90,
                (('in',0,45),('solid',150,20),('carrier',150,70)),'DFEBE7',
                (((765,355+dy),(765,395+dy),(800,395+dy),(800,355+dy)),)),
            rectangle('solid','material:solid-product',970,180+dy,145,65,(('in',0,32),),'E6ECD9'),
            rectangle('carrier','material:carrier',970,520+dy,145,65,
                (('in',0,25),('out',0,52)),'E9E3EF'))
        ports = (
            GraphPort('feed-out','feed','out',(219,375+dy)),
            GraphPort('treat-in','treat','in',(336,375+dy)),
            GraphPort('treat-out','treat','out',(534,375+dy)),
            GraphPort('split-in','split','in',(696,375+dy)),
            GraphPort('split-solid','split','solid',(894,350+dy)),
            GraphPort('solid-in','solid','in',(946,212+dy)),
            GraphPort('split-carrier','split','carrier',(894,400+dy)),
            GraphPort('carrier-in','carrier','in',(946,545+dy)),
            GraphPort('carrier-out','carrier','out',(946,572+dy)),
            GraphPort('treat-return','treat','return',(435,444+dy)))
        edges = (
            GraphEdge('feed-transfer','author:feed-transfer','feed-out','treat-in','transport'),
            GraphEdge('authored-change','author:treatment-step','treat-out','split-in','authored_conversion'),
            GraphEdge('solid-branch','author:solid-branch','split-solid','solid-in','product_branch'),
            GraphEdge('carrier-branch','author:carrier-branch','split-carrier','carrier-in','product_branch'),
            GraphEdge('carrier-return','author:carrier-return','carrier-out','treat-return','recycle'))
        rows = [('feed-name','Recovered feed',(65,295+dy),'feed'),
                ('treat-name','Authored treatment',(280,288+dy),'treat'),
                ('split-name','Separation stage',(720,288+dy),'split'),
                ('solid-name','Solid collection',(970,140+dy),'solid'),
                ('carrier-name','Carrier collection',(970,610+dy),'carrier')]
        conditions = (
            GraphCondition('treatment','author:treatment-condition','edge','authored-change','author-defined step',
                (535,333+dy),fixed_top_left=(535,333+dy),size=11),
            GraphCondition('return','author:return-condition','edge','carrier-return','carrier return',
                (585,595+dy),fixed_top_left=(585,595+dy),size=11,max_distance_px=100))
        labels = tuple(GraphLabel(i,'caption:'+i,text,pos,node_id=node,fixed_top_left=pos,size=12)
                       for i,text,pos,node in rows)
        labels += (GraphLabel('title','author:title','Material processing, branches and carrier return',(40,24),fixed_top_left=(40,24),size=22),
            GraphLabel('scope','author:scope','Original author-declared process; no measured rate, chemistry or mass-balance claim.',(40,78),fixed_top_left=(40,78),size=12),
            GraphLabel('legend','author:legend','Blue: transport | ochre: authored change | green: product branch | purple: carrier return',(40,690),fixed_top_left=(40,690),size=11),
            GraphLabel('symbol','author:symbol','Open center is a schematic stage symbol, not measured material porosity.',(40,736),fixed_top_left=(40,736),size=10))
        result.append({'id':f'materials-{variant}','nodes':nodes,'ports':ports,'edges':edges,
            'labels':labels,'conditions':conditions,'background':'FFFFFF' if variant==1 else 'F0F4F6'})

    for variant in (1, 2):
        dy = 20*(variant-1)
        nodes = (
            rectangle('input-a','material:input-A',65,255+dy,145,70,(('out',145,35),),'E2EAF0'),
            rectangle('input-b','material:input-B',65,510+dy,145,70,(('out',145,35),),'E2EAF0'),
            rectangle('interface','stage:declared-interface',505,330+dy,160,110,
                (('a',0,25),('b',0,85),('reagent',80,0),('p',160,25),('q',160,85)),'DDEAE7'),
            rectangle('reagent','material:declared-reagent',515,165+dy,140,55,(('out',70,55),),'EAE2D8'),
            rectangle('product-a','material:output-A',955,255+dy,160,70,(('in',0,35),),'E7ECD9'),
            rectangle('product-b','material:output-B',955,510+dy,160,70,(('in',0,35),),'E7ECD9'))
        ports = (
            GraphPort('a-out','input-a','out',(234,290+dy)), GraphPort('a-in','interface','a',(481,355+dy)),
            GraphPort('b-out','input-b','out',(234,545+dy)), GraphPort('b-in','interface','b',(481,415+dy)),
            GraphPort('r-out','reagent','out',(585,244+dy)), GraphPort('r-in','interface','reagent',(585,306+dy)),
            GraphPort('p-out','interface','p',(689,355+dy)), GraphPort('p-in','product-a','in',(931,290+dy)),
            GraphPort('q-out','interface','q',(689,415+dy)), GraphPort('q-in','product-b','in',(931,545+dy)))
        edges = (GraphEdge('input-A','author:input-A','a-out','a-in','transport'),
            GraphEdge('input-B','author:input-B','b-out','b-in','transport'),
            GraphEdge('reagent','author:reagent','r-out','r-in','reagent_entry'),
            GraphEdge('output-A','author:output-A','p-out','p-in','authored_conversion'),
            GraphEdge('output-B','author:output-B','q-out','q-in','product_branch'))
        rows = [('a-name','Explicit input A',(65,213+dy),'input-a'),
                ('b-name','Explicit input B',(65,598+dy),'input-b'),
                ('interface-name','Declared interface',(400,288+dy),'interface'),
                ('r-name','Declared co-input',(515,123+dy),'reagent'),
                ('p-name','Collection A',(955,213+dy),'product-a'),
                ('q-name','Collection B',(955,598+dy),'product-b')]
        labels = tuple(GraphLabel(i,'caption:'+i,text,pos,node_id=node,fixed_top_left=pos,size=12)
                       for i,text,pos,node in rows)
        labels += (GraphLabel('title','author:title','Multiple explicit inputs at one declared interface',(40,24),fixed_top_left=(40,24),size=22),
            GraphLabel('scope','author:scope','An original process concept; arrows preserve authored relations rather than imply a mechanism.',(40,78),fixed_top_left=(40,78),size=12),
            GraphLabel('legend','author:legend','Independent ports bind each input/output to a named anchor; conditions belong to declared edge IDs.',(40,690),fixed_top_left=(40,690),size=11),
            GraphLabel('limits','author:limits','No chemical bonds, intermediate species, reaction yields or conservation law are inferred.',(40,736),fixed_top_left=(40,736),size=10))
        conditions = (
            GraphCondition('input-a-condition','author:a-condition','edge','input-A','declared feed A',(270,255+dy),fixed_top_left=(270,255+dy),size=11),
            GraphCondition('input-b-condition','author:b-condition','edge','input-B','declared feed B',(270,570+dy),fixed_top_left=(270,570+dy),size=11,max_distance_px=110),
            GraphCondition('output-condition','author:output-condition','edge','output-A','author-defined change',(710,250+dy),fixed_top_left=(710,250+dy),size=11,max_distance_px=110))
        result.append({'id':f'interface-{variant}','nodes':nodes,'ports':ports,'edges':edges,
            'labels':labels,'conditions':conditions,'background':'FFFFFF' if variant==1 else 'F0F4F6'})
    return tuple(result)


def decode_path(shape):
    """Independent saved integer-grid/EMU/group decoder; no production mapping."""
    tr=shape.find('p:spPr/a:xfrm',NS); o,e=tr.find('a:off',NS),tr.find('a:ext',NS)
    path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',NS); commands=[]
    for row in path:
        points=[]
        for p in row:
            x=(int(o.get('x'))+int(p.get('x'))*int(e.get('cx'))/int(path.get('w')))/10160
            y=(int(o.get('y'))+int(p.get('y'))*int(e.get('cy'))/int(path.get('h')))/10160
            for group in shape.iterancestors('{'+NS['p']+'}grpSp'):
                g=group.find('p:grpSpPr/a:xfrm',NS)
                off,ext,co,ce=(g.find('a:'+v,NS) for v in ('off','ext','chOff','chExt'))
                assert not g.get('rot') and not g.get('flipH') and not g.get('flipV')
                x=int(off.get('x'))/10160+(x-int(co.get('x'))/10160)*int(ext.get('cx'))/int(ce.get('cx'))
                y=int(off.get('y'))/10160+(y-int(co.get('y'))/10160)*int(ext.get('cy'))/int(ce.get('cy'))
            points.extend((x,y))
        commands.append(({'moveTo':'M','lnTo':'L','cubicBezTo':'C','close':'Z'}[etree.QName(row).localname],*points))
    return commands


def native_box(shape):
    tr=shape.find('p:spPr/a:xfrm',NS); o,e=tr.find('a:off',NS),tr.find('a:ext',NS)
    points=[(int(o.get('x'))/10160,int(o.get('y'))/10160),
            ((int(o.get('x'))+int(e.get('cx')))/10160,(int(o.get('y'))+int(e.get('cy')))/10160)]
    for group in shape.iterancestors('{'+NS['p']+'}grpSp'):
        g=group.find('p:grpSpPr/a:xfrm',NS); off,ext,co,ce=(g.find('a:'+v,NS) for v in ('off','ext','chOff','chExt'))
        points=[(int(off.get('x'))/10160+(x-int(co.get('x'))/10160)*int(ext.get('cx'))/int(ce.get('cx')),
                 int(off.get('y'))/10160+(y-int(co.get('y'))/10160)*int(ext.get('cy'))/int(ce.get('cy'))) for x,y in points]
    return (*points[0],*points[1])


def saved_oracle(path, case, name='Process graph'):
    """Frozen explicit input -> actual saved endpoints, types and condition owners.

    This verifies preservation of author intent, not scientific inference of
    what an alternative valid owner, mechanism or material balance should be.
    """
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        xml=archive.read('ppt/slides/slide1.xml')
        assert not any(n.startswith('ppt/media/') for n in archive.namelist())
    assert b'/Users/' not in xml and b'/System/Library/' not in xml, 'private runtime path leaked into native metadata'
    tree=etree.fromstring(xml); named={s.find('p:nvSpPr/p:cNvPr',NS).get('name'):s for s in tree.findall('.//p:sp',NS)}
    nodes={n.instance_id:n for n in case['nodes']}; ports={p.port_id:p for p in case['ports']}
    inks={}; endpoint_error=0.; relations=[]
    for edge in case['edges']:
        shaft=named[name+'/routes/edge:'+edge.edge_id+'/shaft']
        head=named.get(name+'/routes/edge:'+edge.edge_id+'/head')
        assert (head is None) == (edge.kind=='association'), 'saved edge direction changed'
        assert all(m.get('type')=='none' for m in shaft.xpath('.//a:headEnd | .//a:tailEnd',namespaces=NS)), 'unexpected shaft marker'
        sp,tp=ports[edge.source_port],ports[edge.target_port]
        for shape in ((shaft,) if head is None else (shaft,head)):
            meta=_metadata(_identity(shape))
            assert (meta['edge_kind'],meta['relation_source_id'],meta['source_instance'],meta['target_instance']) == (edge.kind,edge.source_id,sp.node_id,tp.node_id),'saved edge type/source/instance changed'
            assert meta['source_scientific_id']==nodes[sp.node_id].source_id and meta['target_scientific_id']==nodes[tp.node_id].source_id
            assert meta['source_port']['port_id']==sp.port_id and meta['target_port']['port_id']==tp.port_id
        rows=decode_path(shaft); first=rows[0][1:]; tip=rows[-1][-2:] if head is None else decode_path(head)[0][1:]
        source=dict(nodes[sp.node_id].anchors)[sp.anchor_id]; target=dict(nodes[tp.node_id].anchors)[tp.anchor_id]
        error=max(hypot(first[0]-source[0],first[1]-source[1]),hypot(tip[0]-target[0],tip[1]-target[1]))
        endpoint_error=max(endpoint_error,error); assert error < .003,'saved endpoint left its named source/target anchor'
        points=[]; current=None
        for row in rows:
            if row[0]=='M': current=row[1:]; points.append(current)
            else:
                assert row[0]=='C'
                control=(current,row[1:3],row[3:5],row[5:7])
                for i in range(1,257):
                    t=i/256;q=1-t
                    points.append(tuple(q**3*control[0][k]+3*q*q*t*control[1][k]+3*q*t*t*control[2][k]+t**3*control[3][k] for k in (0,1)))
                current=row[-2:]
        width=int(shaft.find('p:spPr/a:ln',NS).get('w'))/10160
        ink=LineString(points).buffer(width/2+.006,quad_segs=32)
        if head is not None:ink=ink.union(Polygon([r[1:] for r in decode_path(head) if r[0] in ('M','L')]).buffer(.004))
        inks[edge.edge_id]=ink
        for node in case['nodes']:
            allowed=[]
            for port in (sp,tp):
                if port.node_id != node.instance_id: continue
                anchor=dict(node.anchors)[port.anchor_id]; dx,dy=(b-a for a,b in zip(anchor,port.escape)); length=hypot(dx,dy)
                ux,uy=dx/length,dy/length; r=port.corridor_radius_px
                a=(anchor[0]-r*ux,anchor[1]-r*uy); b=(port.escape[0]+r*ux,port.escape[1]+r*uy)
                allowed.append(Polygon(((a[0]-r*uy,a[1]+r*ux),(b[0]-r*uy,b[1]+r*ux),(b[0]+r*uy,b[1]-r*ux),(a[0]+r*uy,a[1]-r*ux))))
            forbidden=node.contour.to_geometry().difference(unary_union(allowed)) if allowed else node.contour.to_geometry()
            assert ink.intersection(forbidden).area<1e-6,'saved edge used a nonincident node corridor'
        relations.append((edge.edge_id,edge.kind,sp.node_id,tp.node_id))
    texts={n:box(*native_box(s)) for n,s in named.items() if s.findall('p:txBody//a:t',NS)}
    for edge_id,ink in inks.items():
        assert all(ink.intersection(frame).area<1e-6 for frame in texts.values()),'saved arrow intersects text'
        for other,second in inks.items():
            if edge_id<other: assert ink.intersection(second).area<1e-6,'saved arrow ink intersects another edge'
    for c in case['conditions']:
        shape=named[name+'/routes/labels/label:condition:'+c.condition_id]
        meta=_metadata(_identity(shape)); text=''.join(shape.findall('p:txBody//a:t',NS)[i].text or '' for i in range(len(shape.findall('p:txBody//a:t',NS))))
        assert (meta['condition_id'],meta['condition_source_id'],meta['owner_kind'],meta['owner_id'],text)==(c.condition_id,c.source_id,c.owner_kind,c.owner_id,c.text),'saved condition owner/source/text changed'
        owner=inks[c.owner_id] if c.owner_kind=='edge' else nodes[c.owner_id].contour.to_geometry()
        frame=box(*native_box(shape));distance=frame.distance(owner)
        assert distance<=c.max_distance_px+.01
        owners=inks if c.owner_kind=='edge' else {n.instance_id:n.contour.to_geometry() for n in case['nodes']}
        assert all(distance+.001<frame.distance(other) for identity,other in owners.items() if identity!=c.owner_id),'saved condition no longer has a unique geometric owner'
    node_holes={}
    for node in case['nodes']:
        leaf=named.get(name+'/node:'+node.instance_id)
        if leaf is None: continue
        rows=decode_path(leaf); rings=[]; current=[]
        for row in rows:
            if row[0]=='Z': rings.append(current);current=[]
            else: assert row[0] in ('M','L');current.append(row[1:])
        parts=[]; cursor=0
        for shell,holes in node.contour.polygons:
            parts.append(Polygon(rings[cursor],rings[cursor+1:cursor+1+len(holes)]));cursor+=1+len(holes)
        actual=MultiPolygon(parts)
        assert actual.is_valid and cursor==len(rings)
        assert actual.symmetric_difference(node.contour.to_geometry()).area < .003*node.contour.to_geometry().length
        node_holes[node.instance_id]=sum(len(p.interiors) for p in parts)
        assert node_holes[node.instance_id]==node.contour.hole_count
    cost={'shapes':len(tree.xpath('.//p:sp | .//p:grpSp | .//p:cxnSp | .//p:pic',namespaces=NS)),
          'commands':len(tree.xpath('.//a:pathLst/a:path/*',namespaces=NS)),
          'stops':len(tree.xpath('.//a:gs',namespaces=NS)),'media':0}
    return {'relations':relations,'condition_owners':[(c.condition_id,c.owner_kind,c.owner_id) for c in case['conditions']],
        'max_endpoint_error_px':endpoint_error,'node_holes':node_holes,'cost':cost,
        'saved_text_count':len(texts),'scope':'frozen author input vs saved native metadata, paths, full ink and text frames; finite curve sampling, no Office evidence'}


def negative_saved_files(path,out,case):
    with ZipFile(path) as archive: members=[(i,archive.read(i.filename)) for i in archive.infolist()]
    results=[]
    for kind in ('condition-owner','source-instance','target-moved','edge-kind'):
        tree=etree.fromstring(dict((i.filename,b) for i,b in members)['ppt/slides/slide1.xml'])
        shapes={s.find('p:nvSpPr/p:cNvPr',NS).get('name'):s for s in tree.findall('.//p:sp',NS)}
        edge=case['edges'][-1]
        if kind=='condition-owner':
            c=case['conditions'][0]; shape=shapes['Process graph/routes/labels/label:condition:'+c.condition_id]
            meta=_metadata(_identity(shape));meta['owner_id']=next((e.edge_id for e in case['edges'] if e.edge_id!=c.owner_id),'wrong-owner')
            set_semantic_metadata(shape,meta)
        else:
            shape=shapes['Process graph/routes/edge:'+edge.edge_id+('/head' if kind=='target-moved' and edge.kind!='association' else '/shaft')]
            if kind=='target-moved':
                off=shape.find('p:spPr/a:xfrm/a:off',NS);off.set('x',str(int(off.get('x'))+101600))
            else:
                meta=_metadata(_identity(shape))
                if kind=='source-instance':
                    meta['source_instance']=next(n.instance_id for n in case['nodes'] if n.instance_id!=meta['source_instance'])
                if kind=='edge-kind':meta['edge_kind']='association' if edge.kind!='association' else 'transport'
                set_semantic_metadata(shape,meta)
        target=out/(case['id']+'-negative-'+kind+'.pptx')
        with ZipFile(target,'x') as archive:
            for info,data in members:archive.writestr(info,etree.tostring(tree) if info.filename=='ppt/slides/slide1.xml' else data)
        try:saved_oracle(target,case)
        except AssertionError as error:results.append({'file':target.name,'mutation':kind,'detected':True,'reason':str(error)})
        else:raise AssertionError('saved oracle missed '+kind)
    return results


def build(out,only=None):
    out=Path(out).expanduser().absolute();out.mkdir(parents=True,exist_ok=False)
    started=perf_counter();results=[]
    for case in cases():
        if only and case['id']!=only:continue
        plan=prepare_process_graph(case['nodes'],case['ports'],case['edges'],case['labels'],case['conditions'],
            canvas=(1200,800),font_faces={'sans':resolve_font('Arial')},draw_nodes=True)
        write(out/(case['id']+'-plan.json'),plan.record())
        if not plan.ready:raise ValueError(case['id']+': '+json.dumps(plan.report))
        canvas=Canvas(1200,800);canvas.rect('Background',0,0,1200,800,case['background'])
        emit_process_graph(canvas,'Process graph',plan)
        path=out/(case['id']+'.pptx');canvas.save(path)
        report=audit(path,require_native=True);assert not report['errors'] and not report['warnings'],report
        oracle=saved_oracle(path,case)
        assert oracle['cost']['shapes']==dict(plan.cost)['shapes']+1
        assert oracle['cost']['commands']==dict(plan.cost)['commands']
        write(out/(case['id']+'-audit.json'),report);write(out/(case['id']+'-oracle.json'),oracle)
        resave=out/(case['id']+'-python-resaved.pptx')
        with resave.open('xb') as handle:Presentation(path).save(handle)
        assert saved_oracle(resave,case)==oracle
        resave_audit=audit(resave,require_native=True);assert not resave_audit['errors'] and not resave_audit['warnings']
        negatives=negative_saved_files(path,out,case)
        result={'id':case['id'],'file':path.name,'oracle':oracle,'negative_saved_files':negatives,
            'targets':{'root':'Process graph','edge':'Process graph/routes/edge:'+case['edges'][0].edge_id+'/shaft',
                'node':'Process graph/node:'+case['nodes'][0].instance_id,
                'condition':'Process graph/routes/labels/label:condition:'+case['conditions'][0].condition_id,
                'PowerPoint':'not run; root move, one edge/condition edit, save and independent reopen required'}}
        results.append(result);print(json.dumps({'ready':str(path),'cost':oracle['cost'],'targets':result['targets']}),flush=True)
    if not results:raise ValueError('unknown requested case')
    runtime={str(Path(m.__file__).resolve().relative_to(ROOT)):sha256(Path(m.__file__).read_bytes()).hexdigest()
        for m in tuple(sys.modules.values()) if getattr(m,'__file__',None) and Path(m.__file__).resolve().is_relative_to(ROOT) and Path(m.__file__).is_file()}
    manifest={'schema':1,'kind':'original-explicit-process-graph-benchmark','cases':results,
        'source_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),'runtime_sha256':runtime,
        'runtime':sys.executable,'seconds':perf_counter()-started,'scientific_scope':'author-supplied relations; no chemical/physical inference',
        'candidate_policy':'existing shared labels/C1 planner; all attempts debit the same budgets; finite original-ink corridor checks',
        'PowerPoint':'not run','files':{p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir()) if p.is_file()}}
    write(out/'benchmark-manifest.json',manifest);return manifest


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--case');args=parser.parse_args();build(args.out_dir,args.case)
