# SPDX-License-Identifier: MIT
"""Compose material, grains, mapped sites, spatial faces and planned annotations.

This is an authored integration example, not a device or reaction model. One
world-space declaration drives each visible contour and its planning obstacle.
"""
from dataclasses import dataclass
from hashlib import sha256
import argparse
import json
from math import hypot
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from audit_pptx import audit
from edit_native import set_semantic_metadata
from font_metrics import resolve_font
from oblique_tube_surface import ObliqueTube, SharedTubeOptions, prepare_oblique_tube, emit_oblique_tube
from planar_geometry import PolygonRegion
from pptx import Presentation
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_curve_arrows import register_curve_arrow_scene
from scene_visual import register_visual_scene
from spatial_geometry import Camera
from surface_coordinates import SurfaceMap
from surface_shading import SurfaceStyle


@dataclass(frozen=True)
class ScaffoldPlan:
    tube: object
    sites: tuple
    commands: int
    shapes: int
    bounds: tuple


def register_scaffold(registry):
    """Example-owned adapter: both the body and sites consume one tube/camera."""
    def prepare(geometry, context):
        settings = geometry['camera']
        camera = Camera(azimuth=context.numeric(settings['azimuth']),
                        elevation=context.numeric(settings['elevation']),
                        origin=context.point(*settings['origin']),
                        scale=context.numeric(settings['scale'])*context.scale)
        tube = ObliqueTube(**geometry['tube'])
        style = SurfaceStyle(**geometry['surface_style'])
        options=SharedTubeOptions(geometry_mode='shared-grid-cover') if geometry['color_mode']=='shared' else None
        plan = prepare_oblique_tube(tube, camera, style=style, color_mode=geometry['color_mode'],shared_options=options)
        mapping = SurfaceMap(tube, camera)
        sites = []
        bounds = [plan.bounds]
        for identity, u, v in geometry['sites']:
            sample = mapping.evaluate(u, v)
            if sample.facing != 'front':
                raise ValueError('authored attachment example only selects front-facing sites')
            # A normal tether is a geometric construction, not an atomic bond.
            tip = tuple(a+.11*b for a, b in zip(sample.world, sample.normal))
            projected_tip = camera.project(tip)[:2]
            sites.append((identity, u, v, sample.world, sample.normal, sample.projected, projected_tip))
            x, y = sample.projected
            bounds.append((x-4, y-4, x+4, y+4))
            x, y = projected_tip
            bounds.append((x-3, y-3, x+3, y+3))
        box = (min(b[0] for b in bounds), min(b[1] for b in bounds),
               max(b[2] for b in bounds), max(b[3] for b in bounds))
        shapes = len(plan.layers)+2+4*len(sites)
        commands = plan.path_commands+2*len(sites)
        return PreparedGeometry(ScaffoldPlan(plan, tuple(sites), commands, shapes, box), box, commands, shapes)

    def emit(canvas, name, payload, style):
        children = [emit_oblique_tube(canvas, name+' / surface', payload.tube)]
        for identity, u, v, world, normal, point, tip in payload.sites:
            stem = canvas.path(name+' / '+identity+'/tether', (('M', *point), ('L', *tip)), None, 'B57E45', .8)
            dot = canvas.ellipse(name+' / '+identity+'/site', point[0]-3.5, point[1]-3.5, 7, 7, 'E2AE60', 'FCF6E9', .5)
            end = canvas.ellipse(name+' / '+identity+'/tip', tip[0]-2.5, tip[1]-2.5, 5, 5, 'F3D494')
            label = canvas.text(name+' / '+identity+'/identity',identity,point[0]+6,point[1]-17,22,19,10,hex_color='FCF7E8')
            for role, shape in (('tether', stem), ('site', dot), ('normal_offset', end), ('site_identity', label)):
                set_semantic_metadata(shape, {'owner': name, 'role': role, 'site_id': identity,
                    'uv': [u,v], 'world': world, 'normal': normal, 'concept_only': True})
            children.extend((stem, dot, end, label))
        group = canvas.group(name, children)
        actual = 1+len(group._element.xpath('.//p:sp | .//p:grpSp'))
        if actual != payload.shapes:
            raise AssertionError(f'integrated scaffold object count {actual} differs from declared {payload.shapes}')
        return group
    return registry.register('analytic_scaffold', prepare, emit)


def project(camera, point):
    return tuple(camera.project(point)[:2])


def design_inputs():
    return {'tube': {'length': 7.2, 'radius_start': .5, 'radius_end': .7},
            'camera': {'azimuth': 25, 'elevation': 28, 'origin': [675,392], 'scale': 74},
            'platform': {'half_length': 4.5, 'half_depth': 1.4, 'thickness': .20,
                         'windows': [[-3.9,-3.10,.75,1.15], [2.7,3.5,.78,1.18]]},
            'light': [-.3,.65,1.0], 'grain_pitch': 89., 'grain_width': 1., 'seed': 8147,
            'sites': [['A',.18,.06], ['B',.4,.29], ['C',.65,.06], ['D',.82,.29]]}


def world_geometry(inputs):
    tube = ObliqueTube(**inputs['tube'])
    camera = Camera(**inputs['camera'])
    platform = inputs['platform']
    def top(x,z):
        # This plane is tangent to the lower generator of the linear frustum.
        return (x, -tube.radius_start-(x+tube.length/2)*tube.slope, z)
    x,z = platform['half_length'],platform['half_depth']
    outer = tuple(top(a,b) for a,b in ((-x,-z),(x,-z),(x,z),(-x,z)))
    holes = tuple(tuple(top(a,b) for a,b in ((x0,z0),(x1,z0),(x1,z1),(x0,z1)))
                  for x0,x1,z0,z1 in platform['windows'])
    outer_page = tuple(project(camera,p) for p in outer)
    holes_page = tuple(tuple(project(camera,p) for p in hole) for hole in holes)
    region = PolygonRegion(outer_page, holes_page)
    # Open plate walls; its top and apertures come from the same world rings.
    layers = []
    for ring_index, ring in enumerate((outer,*holes)):
        low = tuple((a,b-platform['thickness'],c) for a,b,c in ring)
        for j in range(4):
            k=(j+1)%4
            points=(ring[j],ring[k],low[k],low[j])
            a,b,c=points[:3]
            normal=((b[1]-a[1])*(c[2]-a[2])-(b[2]-a[2])*(c[1]-a[1]),
                    (b[2]-a[2])*(c[0]-a[0])-(b[0]-a[0])*(c[2]-a[2]),
                    (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))
            if ring_index:normal=tuple(-v for v in normal)
            if sum(a*b for a,b in zip(normal,camera.view_direction))<=0:
                continue
            layers.append({'name':f'wall-{ring_index}-{j}', 'vertices':points,
                           'faces':[[0,1,2,3]], 'fill':'5B7480' if not ring_index else '526976'})
    return tube,camera,region,layers


def commands_region(commands):
    from shapely.geometry import MultiPoint
    # This one domain is a convex opaque frustum. Its Bezier control hull
    # conservatively contains the entire actual curve with fewer graph nodes.
    # It retains the oblique outline; no rectangle replaces the silhouette.
    points=tuple((row[i],row[i+1]) for row in commands for i in range(1,len(row),2))
    hull=MultiPoint(points).convex_hull
    return PolygonRegion.from_geometry(hull)


def obstacle(identity, source_id, region):
    return {'id':identity, 'source_id':source_id,
            'parts':[{'outer':outer,'holes':holes} for outer,holes in region.polygons]}


def build_scene(inputs, *, color_mode='shared'):
    tube,camera,region,walls=world_geometry(inputs)
    outer,holes=region.polygons[0]
    scene={'schema_version':1, 'page':{'width':1400,'height':825},
           'style':{'fill':'92ACB8','stroke':None,'line_width':.6,'text_color':'294653'},
           'metadata':{'scope':'Authored conceptual catalytic interface, not an experimental apparatus, measured microstructure or reaction mechanism.'},
           'objects':[
               {'id':'paper','type':'rect','geometry':{'x':0,'y':0,'width':1400,'height':825},'style':{'fill':'FFFFFF','stroke':None}},
               {'id':'title','type':'text','geometry':{'x':64,'y':38,'width':1270,'height':55,
                   'text':'Transport at a hierarchical catalytic interface'},'style':{'font_size':28}},
               {'id':'subtitle','type':'text','geometry':{'x':67,'y':100,'width':1260,'height':40,
                   'text':'Surface functionalization on a polycrystalline support · schematic geometry'},'style':{'font_size':16,'text_color':'647F8C'}},
               {'id':'support-walls','type':'mesh_scene','geometry':{'camera':inputs['camera'],'layers':walls,
                   'ambient':1,'cull_backfaces':False,'seam_width':0}},
               {'id':'support','type':'visual_region','geometry':{'region':{'op':'polygon','outer':outer,'holes':holes},
                   'material':{'recipe':'metal','roughness':.46,'specular_strength':.20,
                               'edge_darkening':.18,'highlight_width':.45,'light_direction':inputs['light']},
                   'textures':[{'id':'grains','kind':'grain','color':'657E89','seed':inputs['seed'],
                               'spacing':inputs['grain_pitch'],'width':inputs['grain_width'],'angle_degrees':11}],
                   'finish':{'coordinated':True,'edge_width':1.2,'edge_strength':.32,
                             'min_texture_width':.5,'min_texture_pitch':8,'max_texture_coverage':.16}},
                'style':{'fill':'ADC1CA','stroke':'5C7683','line_width':.65}},
               {'id':'scaffold','type':'analytic_scaffold','geometry':{'tube':inputs['tube'],'camera':inputs['camera'],
                   'surface_style':{'base':'67988E','light':inputs['light'],'ambient':.38,'specular':.10,'edge_width':.5},
                   'color_mode':color_mode,'sites':inputs['sites']}},
               {'id':'geometry-parameters','type':'text','geometry':{'x':82,'y':704,'width':1210,'height':34,
                   'text':f"Schematic dimensions (a.u.)   L = {tube.length:g}    r = {tube.radius_start:.2f} → {tube.radius_end:.2f}    |    Sites A–D are declared surface coordinates"},
                   'style':{'font_size':13,'text_color':'657C88'}},
               {'id':'scope','type':'text','geometry':{'x':82,'y':756,'width':1210,'height':30,
                   'text':'Concept diagram: grain boundaries and functional sites do not imply measured crystal orientation, atomic coordinates or a verified reaction pathway.'},
                   'style':{'font_size':11,'text_color':'748A94'}}]}
    return scene


def add_annotations(scene,compiler):
    from shapely.geometry import Polygon,Point,LineString
    from shapely.ops import unary_union,nearest_points
    prepared=compiler.prepare(scene)[3]
    nodes={node.identity:node for node in prepared}
    material=nodes['support'].geometry.payload
    scaffold=nodes['scaffold'].geometry.payload
    surface_region=commands_region(scaffold.tube.layers[0].commands)
    # One prepared contour supplies the picture and the annotation planner.
    wall_source=next(row['geometry'] for row in scene['objects'] if row['id']=='support-walls')
    camera=Camera(**wall_source['camera'])
    wall_shapes=[Polygon([project(camera,p) for p in layer['vertices']]) for layer in wall_source['layers']]
    support=PolygonRegion.from_geometry(unary_union([*[Polygon(o,hs) for o,hs in material.obstacle_region.polygons],*wall_shapes]).buffer(.35,join_style=2))
    surface_region=PolygonRegion.from_geometry(Polygon(*surface_region.polygons[0]).buffer(.26,join_style=2))
    obstacles=[obstacle('support','support',support),obstacle('scaffold','scaffold',surface_region)]
    merged=unary_union([Polygon(o,hs) for r in (support,surface_region) for o,hs in r.polygons])
    def access(target):
        q=nearest_points(merged.boundary,Point(target))[0]
        dx,dy=target[0]-q.x,target[1]-q.y
        length=hypot(dx,dy)
        return (q.x+7*dx/length,q.y+7*dy/length)
    # Labels search finite positions around authored semantic neighborhoods.
    labels=[{'id':'surface-label','source_id':'scaffold','text':'Functionalized scaffold',
             'anchor':[670,218],'leader_anchor':access((670,218)), 'preferred':['N','NE','NW'], 'min_gap':12,
             'font':{'family':'sans'},'size':16},
            {'id':'support-label','source_id':'support','text':'Polycrystalline support',
             'anchor':[775,610],'leader_anchor':access((775,610)), 'preferred':['S','SE','SW'],'min_gap':14,
             'font':{'family':'sans'},'size':16},
            {'id':'feed-label','source_id':'feed','text':'Feed delivery','anchor':[205,242],
             'preferred':['W','NW','N'],'min_gap':10,'font':{'family':'sans'},'size':15},
            {'id':'product-label','source_id':'product','text':'Product transfer','anchor':[1190,545],
             'preferred':['E','SE','S'],'min_gap':10,'font':{'family':'sans'},'size':15}]
    site_a=scaffold.sites[0][5]
    section=Polygon(*surface_region.polygons[0]).intersection(LineString(((site_a[0],0),(site_a[0],825))))
    tip=[site_a[0],section.bounds[1]+5]
    routes=[{'id':'surface-delivery','source_id':'feed','target_id':'scaffold',
             'source_ports':[{'point':[220,270]}],
             'target_ports':[{'point':[tip[0],tip[1]-40],'arrow_tip':tip,'obstacle_id':'scaffold'}],
             'source_direction':[1,0],'target_direction':[0,1],
             'clearance':7,'width':2.8,'head_length':16,'head_width':12,'smoothing':26,'lead_length':28,
             'curve_tolerance':.10,'strategies':[{'routing_margin':v} for v in (0,8)],
             'max_nodes':400,'max_visibility_edges':100000,'max_search_states':20000,
             'max_curve_evaluations':40000,'max_curve_samples':256,'max_curve_segments':128,'max_curve_commands':1024,
             'ink':'AD7741'}]
    release=access((1190,525))
    release=(release[0]+5,release[1])
    outlet=dict(routes[0]);outlet.update(id='product-egress',source_id='support',target_id='product',
        source_ports=[{'point':release}],target_ports=[{'point':[1190,525]}],
        source_direction=[1,0],target_direction=[1,0],smoothing=16,
        strategies=[{'routing_margin':0}],max_nodes=900,max_visibility_edges=500000,max_search_states=100000)
    routes.append(outlet)
    protected=[]
    for row in scene['objects']:
        if row['type']!='text':continue
        g=row['geometry'];x,y,w,h=(g[k] for k in ('x','y','width','height'))
        protected.append({'id':'frame-'+row['id'],'source_id':row['id'],
            'outer':[[x-5,y-5],[x+w+5,y-5],[x+w+5,y+h+5],[x-5,y+h+5]]})
    scene['objects'].append({'id':'annotations','type':'curve_arrow_scene',
        'geometry':{'canvas':[1400,825],'obstacles':obstacles,'draw_obstacles':False,
                    'labels':labels,'routes':routes,'leader_width':1.0,
                    'forbidden':protected,
                    'budgets':{'max_route_nodes':2000,'max_visibility_edges':1000000,'max_search_states':200000}},
        'style':{'stroke':None,'fill':'ADC1CA','line_width':.6,'text_color':'314E5D'}})
    return scene


def registry():
    value=register_visual_scene(default_registry(),PreparedGeometry)
    value=register_scaffold(value)
    return register_curve_arrow_scene(value,PreparedGeometry,font_faces={'sans':resolve_font('Arial')})


def write_new(path,value):
    with path.open('x',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False);stream.write('\n')


def integration_oracle(path,inputs,source,prepared):
    """Read actual OOXML; independently check world sites and the combined ink."""
    from lxml import etree
    from math import sin,cos,pi,radians,atan2,acos
    from shapely.geometry import Point,Polygon,LineString,box
    from shapely.ops import unary_union
    from build_curve_scene_benchmark import native_path,polygon_from_path,native_text_box
    ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
        'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
    with ZipFile(path) as archive:
        xml=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    named={s.find('p:nvSpPr/p:cNvPr',ns).get('name'):s for s in xml.findall('.//p:sp',ns)}
    nodes={n.identity:n for n in prepared}
    annotations=nodes['annotations'].geometry.payload
    def fill(name):return polygon_from_path(native_path(named[name])[0])
    support=fill('support / material/base')
    tube,camera,expected_support,layers=world_geometry(inputs)
    expected_support_shape=unary_union([Polygon(o,holes) for o,holes in expected_support.polygons])
    support_error=expected_support_shape.hausdorff_distance(support)
    if support_error>.003:raise AssertionError('serialized support differs from shared world source')
    walls=[];wall_errors=[]
    for layer in layers:
        name='support-walls / '+layer['name']+' / face 0'
        if name not in named:raise AssertionError('missing authored spatial wall '+name)
        actual=fill(name);expected=Polygon([project(camera,p) for p in layer['vertices']])
        error=actual.hausdorff_distance(expected);wall_errors.append(error)
        if error>.003:raise AssertionError('spatial wall differs from shared world rings')
        walls.append(actual)
    caps=[name for name in named if name.startswith('scaffold / surface / near-end-face')]
    if len(caps)!=1:raise AssertionError('missing or duplicate native near-end face')
    cap_name=caps[0]
    surface_name=next(name for name in named if name.startswith('scaffold / surface / lateral-underlay'))
    def dense_path(name):
        rows,width=native_path(named[name]);points=[];current=None
        for row in rows:
            if row[0]=='M':current=row[1];points.append(current)
            elif row[0]=='L':current=row[1];points.append(current)
            elif row[0]=='C':
                controls=(current,*row[1:])
                for i in range(1,257):
                    t=i/256;q=1-t
                    points.append(tuple(q**3*controls[0][k]+3*q*q*t*controls[1][k]+3*q*t*t*controls[2][k]+t**3*controls[3][k] for k in (0,1)))
                current=row[-1]
        return points,width
    surface=Polygon(dense_path(surface_name)[0])
    cap=Polygon(dense_path(cap_name)[0])
    body=unary_union([support,surface,cap,*walls])
    a,e=map(radians,(inputs['camera']['azimuth'],inputs['camera']['elevation']))
    scale=inputs['camera']['scale'];ox,oy=inputs['camera']['origin']
    def independent_projection(world):
        x,y,z=world
        return ox+scale*(x*cos(a)-z*sin(a)),oy+scale*(x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e))
    # Independent analytic ring/normal equations, never prepared control points.
    # Dense finite curves test the serialized underlay and near disk against
    # the shared source; this remains a measured check, not a continuous bound.
    g=inputs['tube'];slope=(g['radius_end']-g['radius_start'])/g['length']
    vx,vy,vz=sin(a)*cos(e),sin(e),cos(a)*cos(e)
    middle=atan2(vz,vy);half=acos(slope*vx/hypot(vy,vz))
    low,high=middle-half,middle+half
    def ring(t,theta):
        radius=g['radius_start']+t*(g['radius_end']-g['radius_start'])
        return independent_projection((g['length']*(t-.5),radius*cos(theta),radius*sin(theta)))
    back=[ring(0,low+(high-low)*i/4096) for i in range(4097)]
    front=[ring(1,high-(high-low)*i/4096) for i in range(4097)]
    expected_surface=Polygon(back+front)
    expected_cap=Polygon([ring(1 if vx>0 else 0,2*pi*i/4096) for i in range(4096)])
    surface_error=surface.hausdorff_distance(expected_surface)
    cap_error=cap.hausdorff_distance(expected_cap)
    if surface_error>.003 or cap_error>.003:raise AssertionError('serialized scaffold surface or cap differs from shared tube source')
    site_errors=[];tip_errors=[]
    for identity,u,v in inputs['sites']:
        theta=2*pi*v;g=inputs['tube'];radius=g['radius_start']+u*(g['radius_end']-g['radius_start'])
        world=(g['length']*(u-.5),radius*cos(theta),radius*sin(theta))
        expected=independent_projection(world)
        frame=native_text_box(named['scaffold / '+identity+'/site'])
        center=((frame[0]+frame[2])/2,(frame[1]+frame[3])/2)
        site_errors.append(hypot(*(x-y for x,y in zip(expected,center))))
        slope=(g['radius_end']-g['radius_start'])/g['length']
        norm=hypot(slope,1);normal=(-slope/norm,cos(theta)/norm,sin(theta)/norm)
        tip=independent_projection(tuple(x+.11*y for x,y in zip(world,normal)))
        f=native_text_box(named['scaffold / '+identity+'/tip'])
        tip_errors.append(hypot(tip[0]-(f[0]+f[2])/2,tip[1]-(f[1]+f[3])/2))
    if max(site_errors+tip_errors)>.001:raise AssertionError('mapped sites disagree with independent world source')
    text_boxes={name:box(*native_text_box(shape)) for name,shape in named.items()
                if any((t.text or '').strip() for t in shape.findall('p:txBody//a:t',ns))}
    label_boxes={name:frame for name,frame in text_boxes.items() if name.startswith('annotations/labels/label:')}
    outside_boxes={name:frame for name,frame in text_boxes.items() if not name.startswith('scaffold /')}
    for name,frame in label_boxes.items():
        if frame.intersects(body):raise AssertionError('auto label overlaps actual body: '+name)
    for i,(name,frame) in enumerate(outside_boxes.items()):
        for other,second in list(outside_boxes.items())[i+1:]:
            if frame.intersection(second).area>1e-6:raise AssertionError('actual text boxes overlap: '+name+' / '+other)
    leaders=[]
    for name in named:
        if not name.startswith('annotations/labels/leader:'):continue
        points,width=dense_path(name);ink=LineString(points).buffer(width/2+.003,cap_style=2)
        owner=name.rsplit(':',1)[-1]
        for text,frame in outside_boxes.items():
            if text=='annotations/labels/label:'+owner:continue
            if ink.intersection(frame).area>1e-6:raise AssertionError('complete leader ink intersects text: '+text)
        if ink.intersection(body).area>1e-6:raise AssertionError('leader intersects visible bodies')
        leaders.append(ink)
    clearances=[];arrows=[];terminal_contacts=[]
    for edge in annotations.routing.edges:
        if edge.arrow is None:raise AssertionError('required integration edge was unplaced')
        prefix='annotations/edge:'+edge.edge_id
        points,width=dense_path(prefix+'/shaft')
        shaft=LineString(points).buffer(width/2+.003,cap_style=2,quad_segs=32)
        head=fill(prefix+'/head');ink=unary_union([shaft,head])
        clearances.append(ink.distance(body))
        if shaft.intersection(body).area>1e-6:raise AssertionError('complete arrow shaft ink crosses source bodies')
        exempt=edge.arrow.spec.target_port.obstacle_id
        head_obstacles=support if exempt=='obstacle:scaffold' else body
        if head.intersection(head_obstacles).area>1e-6:raise AssertionError('head crosses an unexempted source body')
        if exempt=='obstacle:scaffold':
            contact=head.intersection(surface).area
            if contact<=1e-6:raise AssertionError('surface-delivery head does not actually contact the visible scaffold')
            terminal_contacts.append({'edge':edge.edge_id,'actual_surface_contact_area_px2':contact})
        for name,frame in outside_boxes.items():
            if ink.intersection(frame).area>1e-6:raise AssertionError('complete arrow ink intersects actual text '+name)
        if any(ink.intersects(lead) for lead in leaders):raise AssertionError('arrow intersects actual leader ink')
        if any(ink.intersects(other) for other in arrows):raise AssertionError('arrow ink crossing')
        arrows.append(ink)
    # Tangency follows the authored equation, independent of drawing plans.
    tube=inputs['tube']
    contact=[]
    for i in range(21):
        x=tube['length']*(i/20-.5)
        radius=tube['radius_start']+(i/20)*(tube['radius_end']-tube['radius_start'])
        top_y=-tube['radius_start']-(x+tube['length']/2)*(tube['radius_end']-tube['radius_start'])/tube['length']
        contact.append(abs(-radius-top_y))
    if max(contact)>1e-12:raise AssertionError('tube/support contact changed')
    actual_shapes=len(xml.findall('.//p:sp',ns))+len(xml.findall('.//p:grpSp',ns))
    actual_commands=len(xml.findall('.//a:path/*',ns))
    declared_shapes=sum(n.geometry.shape_count for n in prepared)
    declared_commands=sum(n.geometry.path_commands for n in prepared)
    if (actual_shapes,actual_commands)!=(declared_shapes,declared_commands):
        raise AssertionError('serialized complete scene cost differs from compiled declarations')
    return {'mapped_site_error_px':max(site_errors),'normal_tip_error_px':max(tip_errors),
            'shared_world_support_native_error_px':support_error,'spatial_walls_checked':len(walls),
            'spatial_wall_native_error_px':max(wall_errors),'native_end_cap_checked':cap_name,
            'independent_surface_native_error_px':surface_error,'independent_cap_native_error_px':cap_error,
            'actual_labels_checked':len(label_boxes),'actual_leaders_checked':len(leaders),
            'actual_curve_arrows_checked':len(arrows),'minimum_arrow_body_clearance_px':min(clearances),
            'terminal_contact_checks':terminal_contacts,
            'source_analytic_contact_residual':max(contact),'native_text_overlap':'none',
            'parameter_text_protection':'actual saved frame checked against complete arrow and leader ink',
            'native_shapes_including_groups':actual_shapes,'path_commands':actual_commands,
            'gradient_stops':len(xml.findall('.//a:gradFill/a:gsLst/a:gs',ns)),
            'scope':'Finite dense checks from actual serialized output; source shader and renderer pixels remain separate.'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--inputs',type=Path)
    args=parser.parse_args(argv)
    args.out_dir.mkdir(parents=True,exist_ok=False)
    inputs=json.loads(args.inputs.read_text()) if args.inputs else design_inputs()
    compiler=SceneCompiler(registry())
    source=add_annotations(build_scene(inputs),compiler)
    prepared=compiler.prepare(source)[3]
    result=compiler.compile(source)
    target=args.out_dir/'integrated-catalytic-interface.pptx';result.canvas.save(target)
    oracle=integration_oracle(target,inputs,source,prepared)
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    with ZipFile(target) as archive:
        assert archive.testzip() is None
    assert len(Presentation(target).slides)==1
    write_new(args.out_dir/'source-inputs.json',inputs)
    write_new(args.out_dir/'compiled-source.json',source)
    write_new(args.out_dir/'scene-record.json',result.record())
    costs={node.identity:{'type':node.kind,'shapes':node.geometry.shape_count,'commands':node.geometry.path_commands}
           for node in prepared}
    scaffold=next(n.geometry.payload for n in prepared if n.identity=='scaffold')
    annotations=next(n.geometry.payload for n in prepared if n.identity=='annotations')
    write_new(args.out_dir/'integration-evidence.json',{'concept_only':True,
        'shared_geometry':'World platform rings drive walls, finished top and protected contours. One tube/camera drives the surface, UV sites and planning silhouette.',
        'sites':[{'id':s[0],'uv':s[1:3],'world':s[3],'normal':s[4],'projected':s[5],'normal_offset':s[6]} for s in scaffold.sites],
        'costs':costs,'routed_edges':[{'id':e.edge_id,'status':e.status,'strategy':e.selected_strategy,
            'attempts':[{'status':a.status,'reason':a.reason} for a in e.attempts]} for e in annotations.routing.edges],
        'native_audit':{'errors':0,'warnings':0,'media':0},'independent_final_XML':oracle,
        'pptx_sha256':sha256(target.read_bytes()).hexdigest(),'PowerPoint_render':'not run',
        'PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run'})
    print(str(target.resolve()))
    return 0


if __name__=='__main__':raise SystemExit(main())
