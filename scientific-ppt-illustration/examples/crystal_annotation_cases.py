# SPDX-License-Identifier: MIT
"""Explicit metric cases and an independent final-OOXML annotation oracle.

The oracle never calls the layout, routing, obstacle or measurement helpers.
It decodes actual text frames, path grids, line widths and group transforms.
"""
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from math import cos,sin,radians,hypot

from crystal_geometry_cases import cases as crystal_cases,analytic_intersection
from crystal_geometry import prepare_crystal
from crystal_annotations import FixedText,AnnotationOptions
from font_metrics import TextRun

N={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


def cases():
    result=[]
    for c in crystal_cases():
        small=c['family']=='monoclinic' and c['variant']==2
        canvas=(1000,650) if small else (1200,675)
        camera=replace(c['camera'],origin=(400 if small else 430,425),scale=105 if c['family']=='monoclinic' else 155,
            azimuth=(-12 if c['family'] in ('monoclinic','hexagonal') and c['variant']==2 else c['camera'].azimuth),
            elevation=20 if small else c['camera'].elevation)
        args={key:value for key,value in c.items() if key not in ('name','family','variant')}
        args['camera']=camera;args['style']=replace(c['style'],label_size_pt=8 if small else 9,
            annotation_origin=(55,160),edge_width_pt=1.15 if c['variant']==2 else .9)
        crystal=prepare_crystal(**args)
        title=FixedText('heading',f"{c['family'].capitalize()} lattice / Miller geometry",(35,20,canvas[0]-35,75),22,background='FFFFFF')
        scope=FixedText('scope','Explicit author-supplied lattice and Si/O basis; no phase or bonds inferred.',(38,80,canvas[0]-38,121),10,background='FFFFFF')
        left=770 if small else 900
        vectors='\n'.join(f'{key} = {getattr(crystal.lattice,key)}' for key in ('a','b','c'))
        params=FixedText('parameters',f"Metric / source contract\n{vectors}\nUnit: model length\nReplicas: {crystal.supercell.counts}\nReciprocal: "+('2π' if crystal.reciprocal_two_pi else 'without 2π')+
            '\nPlane: h·f = offset\nBasis: explicit Si / O\nNo chemical bonds inferred',
            (left,150,canvas[0]-25,510),8.2 if small else 9)
        params=replace(params,text=(*params.text,TextRun('\nReciprocal basis: a'),TextRun('*',.7,-.4),
            TextRun(', b'),TextRun('*',.7,-.4),TextRun(', c'),TextRun('*',.7,-.4)))
        relation=FixedText('relationship',('Section incidence uses fractional coordinates.\nSlice rings denote membership; a vacancy symbol does not remove a site.' if c['variant']==2 else
            'Miller plane intersects the same lattice replicas.\nGrid edges are cell geometry; site glyph size is a page convention.'),
            (40,565 if small else 590,canvas[0]-35,canvas[1]-18),9,background='FFFFFF')
        overrides=()
        if c['family']=='monoclinic' and c['variant']==2:
            p=next(p for p in crystal.primitives if p.role=='plane_label')
            overrides=(('plane_label:0',(TextRun(p.text+'\nn'),TextRun('hkl',.7,.25),TextRun(' parallel g'),TextRun('hkl',.7,.25))),)
        result.append({'name':c['name'],'family':c['family'],'variant':c['variant'],'crystal':crystal,
            'fixed':(title,scope,params,relation),'overrides':overrides,
            'options':AnnotationOptions(canvas=canvas,font_size_pt=8 if small else 9),
            'scientific_relation':'Explicit direct-lattice geometry and h·f=offset section / inclusive slice membership',
            'publication_probe':small})
    return tuple(result)


def metadata(shape):
    found=shape.xpath('.//*[local-name()="metadata"]')
    if not found:return {}
    # A group contains child metadata; identity-local extension comes first
    # only for leaves. The oracle invokes this on p:sp leaves exclusively.
    return json.loads(found[0].text)


def through_groups(shape,point):
    x,y=point
    for group in shape.iterancestors('{'+N['p']+'}grpSp'):
        tr=group.find('p:grpSpPr/a:xfrm',N)
        if tr is None:continue
        off,ext,ch,ce=(tr.find('a:'+tag,N) for tag in ('off','ext','chOff','chExt'))
        x=int(off.get('x'))+(x-int(ch.get('x')))*int(ext.get('cx'))/int(ce.get('cx'))
        y=int(off.get('y'))+(y-int(ch.get('y')))*int(ext.get('cy'))/int(ce.get('cy'))
    return x/10160,y/10160


def decode(shape):
    from shapely.geometry import box,LineString,Polygon
    tr=shape.find('p:spPr/a:xfrm',N);off=tr.find('a:off',N);ext=tr.find('a:ext',N)
    x,y,w,h=int(off.get('x')),int(off.get('y')),int(ext.get('cx')),int(ext.get('cy'))
    a,b=through_groups(shape,(x,y)),through_groups(shape,(x+w,y+h))
    frame=(a[0],a[1],b[0],b[1]);path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',N)
    ln=shape.find('p:spPr/a:ln',N);width=int(ln.get('w','0'))/10160 if ln is not None and ln.find('a:noFill',N) is None else 0.
    paths=[];points=[]
    if path is not None:
        pw,ph=int(path.get('w')),int(path.get('h'))
        for row in path:
            op=row.tag.split('}')[-1]
            if op=='moveTo':
                if len(points)>1:paths.append(tuple(points))
                points=[]
            if op=='close':points.append(points[0]);continue
            for pt in row:
                points.append(through_groups(shape,(x+int(pt.get('x'))*w/pw,y+int(pt.get('y'))*h/ph)))
        if len(points)>1:paths.append(tuple(points))
    paras=shape.findall('p:txBody/a:p',N)
    text='\n'.join(''.join(t.text or '' for t in p.findall('.//a:t',N)) for p in paras)
    return {'shape':shape,'metadata':metadata(shape),'frame':frame,'width':width,'paths':tuple(paths),'text':text,
        'text_box':box(*frame),'name':shape.find('p:nvSpPr/p:cNvPr',N).get('name')}


def projection(c,f):
    lattice=c.lattice
    xyz=tuple(lattice.origin[k]+lattice.a[k]*f[0]+lattice.b[k]*f[1]+lattice.c[k]*f[2] for k in range(3))
    x,y,z=xyz;a,e=radians(c.camera.azimuth),radians(c.camera.elevation)
    return (c.camera.origin[0]+c.camera.scale*(x*cos(a)-z*sin(a)),c.camera.origin[1]+c.camera.scale*(x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e)))


def final_xml_oracle(xml,crystal,*,expected_sources=None,overrides=(),strict=True):
    """Decode ink and compare labels/lines/source invariants independently."""
    from lxml import etree
    from shapely.geometry import LineString,box,Point
    from shapely.ops import unary_union
    root=etree.fromstring(xml);leaves=[decode(s) for s in root.findall('.//p:sp',N)]
    labels=[s for s in leaves if s['metadata'].get('role')=='scientific_label']
    leaders=[s for s in leaves if s['metadata'].get('role')=='scientific_leader']
    fixed=[s for s in leaves if s['metadata'].get('role')=='fixed_parameter_frame' and s['text']]
    old_text=[s for s in leaves if s['metadata'].get('role') in ('atom_label','plane_label','basis_axis_label','defect_label')]
    text=labels+fixed+old_text
    geometry=[s for s in leaves if s['metadata'].get('role') in ('cell_edge','miller_section','atom_point','slice_atom_mark','defect_mark','defect_cross')]
    ink=[]
    for s in geometry:
        if s['paths']:
            g=unary_union([LineString(p) for p in s['paths']]).buffer(s['width']/2,quad_segs=32)
        else:g=box(*s['frame']).buffer(s['width']/2,join_style='mitre')
        ink.append((s,g))
    errors=[];text_hits=[];leader_hits=[];crossings=[]
    for t in text:
        for s,g in ink:
            if t['text_box'].intersects(g):text_hits.append((t['name'],s['name']))
    for i,a in enumerate(text):
        for b in text[i+1:]:
            if a['text_box'].intersects(b['text_box']):errors.append(('text_text_overlap',a['name'],b['name']))
    emitted_ids=[s['metadata']['annotation_source'] for s in labels]
    leader_ids=[s['metadata']['annotation_source'] for s in leaders]
    expected=set(expected_sources) if expected_sources is not None else {p.role+':'+p.key for p in crystal.primitives if p.text}
    expected_text={p.role+':'+p.key:p.text for p in crystal.primitives if p.text}
    expected_text.update({key:''.join(run.text for run in runs) for key,runs in overrides})
    if labels and (set(emitted_ids)!=expected or len(emitted_ids)!=len(expected) or set(leader_ids)!=expected or len(leader_ids)!=len(expected)):
        errors.append(('scientific_source_identity_mismatch',))
    for s in labels+leaders:
        meta=s['metadata']
        if meta.get('annotation_source')!=meta.get('crystal_role','')+':'+meta.get('crystal_key',''):
            errors.append(('annotation_source_key_mismatch',s['name']))
        if meta.get('role')=='scientific_label' and s['text']!=expected_text.get(meta.get('annotation_source')):
            errors.append(('scientific_text_content_changed',s['name']))
    anchor_rows=[]
    for ijk in product(*(range(s,e) for s,e in zip(crystal.supercell.start,crystal.supercell.end))):
        for basis in crystal.basis:
            f=tuple(a+b for a,b in zip(ijk,basis.fractional))
            world=tuple(crystal.lattice.origin[k]+sum(v[k]*q for v,q in zip((crystal.lattice.a,crystal.lattice.b,crystal.lattice.c),f)) for k in range(3))
            a,e=radians(crystal.camera.azimuth),radians(crystal.camera.elevation)
            depth=world[0]*sin(a)*cos(e)+world[1]*sin(e)+world[2]*cos(a)*cos(e)
            anchor_rows.append((depth,projection(crystal,f)))
    source_anchors={'atom_label:'+str(i):point for i,(_,point) in enumerate(sorted(anchor_rows,key=lambda r:r[0]))}
    for axis in range(3):source_anchors['basis_axis_label:'+str(axis)]=projection(crystal,tuple(v+(.5 if i==axis else 0) for i,v in enumerate(crystal.supercell.start)))
    for i,section in enumerate(crystal.sections):
        points=tuple(projection(crystal,f) for f in analytic_intersection(crystal.supercell,section.plane))
        source_anchors['plane_label:'+str(i)]=tuple(sum(p[k] for p in points)/len(points) for k in (0,1))
    for i,mark in enumerate(crystal.markers):source_anchors['defect_label:'+str(i)]=projection(crystal,mark.fractional)
    for s in leaders:
        meta=s['metadata'];paths=s['paths'];line=LineString(paths[0]);g=line.buffer(s['width']/2,quad_segs=32)
        anchor=meta['scientific_anchor'];attachment=Point(anchor).buffer(meta['attachment_radius_px'])
        expected_anchor=source_anchors.get(meta['annotation_source'])
        if expected_anchor is None or hypot(anchor[0]-expected_anchor[0],anchor[1]-expected_anchor[1])>.003:
            errors.append(('scientific_anchor_identity_mismatch',s['name']))
        if Point(paths[0][0]).distance(Point(anchor))>.003:errors.append(('leader_source_endpoint_moved',s['name']))
        own=next((t for t in labels if t['metadata'].get('annotation_source')==meta['annotation_source']),None)
        if own is None or Point(paths[0][-1]).distance(own['text_box'].boundary)>4:
            errors.append(('leader_detached_from_text_frame',s['name']))
        for t in text:
            if g.intersects(t['text_box']):leader_hits.append((s['name'],t['name']))
        for body,body_ink in ink:
            key=body['metadata'].get('role','')+':'+body['metadata'].get('crystal_key','')
            probe=g.difference(attachment) if key in meta['attachment_ids'] else g
            if probe.intersects(body_ink):
                if body['metadata']['role'] in ('cell_edge','miller_section'):crossings.append((s['name'],body['name']))
                else:errors.append(('leader_protected_glyph_collision',s['name'],body['name']))
    for i,a in enumerate(leaders):
        for b in leaders[i+1:]:
            if LineString(a['paths'][0]).buffer(a['width']/2).intersects(LineString(b['paths'][0]).buffer(b['width']/2)):
                errors.append(('leader_leader_collision',a['name'],b['name']))
    # Independently derive every expected point and every logical unit edge
    # from lattice columns / half-open translations, without prepared atoms.
    expected_atoms={}
    cell=crystal.supercell
    for ijk in product(*(range(s,e) for s,e in zip(cell.start,cell.end))):
        for index,basis in enumerate(crystal.basis):
            f=tuple(a+b for a,b in zip(ijk,basis.fractional));expected_atoms[(index,ijk)]=(f,projection(crystal,f))
    residual=0.;seen=set()
    for s in geometry:
        meta=s['metadata']
        if meta.get('role')!='atom_point':continue
        key=(meta.get('basis_index'),tuple(meta.get('cell',())))
        if key not in expected_atoms:errors.append(('atom_source_identity_mismatch',s['name']));continue
        f,point=expected_atoms[key];seen.add(key)
        if tuple(meta.get('fractional',()))!=f:errors.append(('atom_fractional_identity_mismatch',s['name']))
        center=((s['frame'][0]+s['frame'][2])/2,(s['frame'][1]+s['frame'][3])/2)
        residual=max(residual,hypot(center[0]-point[0],center[1]-point[1]))
    if seen!=set(expected_atoms):errors.append(('atom_source_set_changed',))
    if residual>.003:errors.append(('scientific_site_moved',residual))
    import ast
    expected_edges={}
    for axis in range(3):
        ranges=[range(s,e+(0 if k==axis else 1)) for k,(s,e) in enumerate(zip(cell.start,cell.end))]
        for start in product(*ranges):
            end=tuple(v+int(i==axis) for i,v in enumerate(start));points=tuple(projection(crystal,f) for f in (start,end))
            if hypot(points[1][0]-points[0][0],points[1][1]-points[0][1])>=.002:expected_edges[(axis,start)]=points
    edge_seen=set();edge_error=0.
    for s in geometry:
        role=s['metadata'].get('role');key=s['metadata'].get('crystal_key')
        source=next((p for p in crystal.primitives if p.role==role and p.key==key),None)
        if source is None:errors.append(('geometry_source_identity_mismatch',s['name']));continue
        if abs(s['width']-round(source.width*10160)/10160)>.0001:errors.append(('geometry_width_changed',s['name']))
        if role=='cell_edge':
            axis,start=key.split(':',1);edge=(int(axis),ast.literal_eval(start))
            if edge not in expected_edges:errors.append(('cell_edge_identity_changed',s['name']));continue
            edge_seen.add(edge)
            actual=s['paths'][0]
            error=max(hypot(a[0]-b[0],a[1]-b[1]) for a,b in zip(actual,expected_edges[edge]))
            edge_error=max(edge_error,error)
            if len(actual)!=2 or error>.003:errors.append(('cell_edge_coordinates_changed',s['name']))
        if s['metadata'].get('role')=='miller_section':
            for point in s['paths'][0][:-1]:
                section=crystal.sections[int(s['metadata']['crystal_key'])]
                if min(hypot(point[0]-projection(crystal,f)[0],point[1]-projection(crystal,f)[1]) for f in analytic_intersection(crystal.supercell,section.plane))>.003:
                    errors.append(('section_native_vertex_changed',s['name']))
    if edge_seen!=set(expected_edges):errors.append(('cell_edge_source_set_changed',))
    if strict and (text_hits or leader_hits):errors.extend([('text_geometry_collision',*hit) for hit in text_hits]+[('leader_text_collision',*hit) for hit in leader_hits])
    return {'errors':errors,'text_geometry_intersections':text_hits,'leader_text_intersections':leader_hits,
        'permitted_xray_leader_geometry_crossings':crossings,'labels':len(labels),'old_labels':len(old_text),'leaders':len(leaders),
        'max_site_projection_residual_px':residual,'max_cell_edge_residual_px':edge_error,'cell_edges_checked':len(edge_seen),
        'decoded_widths_px':sorted(set(s['width'] for s in geometry+leaders)),
        'native_objects':len(root.findall('.//p:sp',N))+len(root.findall('.//p:grpSp',N)),
        'path_commands':sum(len(p) for p in root.findall('.//a:custGeom/a:pathLst/a:path',N)),
        'gradient_stops':len(root.findall('.//a:gs',N)),
        'oracle':'Final OOXML page/group transforms, actual textbox rectangles, integer path grids and native line widths; no production layout/route/metrics calls',
        'limits':['whole native text frame is conservative; FreeType not PowerPoint glyph calibration','X-ray leader/grid crossings explicitly counted','not exact X-ray occlusion']}
