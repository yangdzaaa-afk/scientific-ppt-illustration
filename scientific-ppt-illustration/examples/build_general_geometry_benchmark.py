# SPDX-License-Identifier: MIT
"""Build eight composable native probes using the optional planar runtime."""
from __future__ import annotations
import argparse
import hashlib
import json
from math import cos,sin,pi,hypot
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from pptx_primitives import Canvas,gradient,radial_gradient
from planar_geometry import PolygonRegion,union,intersection,difference,xor,offset,stroke_to_region,draw_region
from sweep_geometry import sweep_tube
from spatial_geometry import Camera,draw_mesh
from instance_arrays import rectangular_array,hex_lattice,radial_array,path_array,pack_disks,instantiate
from native_connections import connect_shapes
from advanced_drawingml import adjustable_frame
from cube_data import read_cube
from volume_geometry import extract_isosurface
from audit_pptx import audit


def rectangle(x,y,w,h):
    return PolygonRegion(((x,y),(x+w,y),(x+w,y+h),(x,y+h)))


def disk(x,y,r,n=48):
    return PolygonRegion(tuple((x+r*cos(2*pi*i/n),y+r*sin(2*pi*i/n)) for i in range(n)))


def page(c,title,note):
    if len(c.slide.shapes):c.slide=c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
    c.text('Title',title,48,25,1110,55,size=25)
    c.text('Scope',note,50,90,1100,64,size=13)


def label(c,name,text,x,y,w=300):
    return c.text(name,text,x,y,w,50,size=14)


def particle(c,name,x,y,rotation,scale):
    r=10*scale
    return c.ellipse(name,x-r,y-r,2*r,2*r,radial_gradient([(0,'E9EFF2',100),(40,'A8BEC8',100),(100,'597C8F',100)]))


def bar(c,name,x,y,rotation,scale):
    shape=c.rect(name,x-15*scale,y-5*scale,30*scale,10*scale,'8BABB8')
    shape.rotation=rotation
    return shape


def _write_sphere_cube(path):
    count,step,radius=15,.6,2.7;origin=(-step*(count-1)/2,)*3
    rows=['Analytic fixture: x*x+y*y+z*z-r*r','Validation only; not DFT or experimental data',
          f'0 {origin[0]} {origin[1]} {origin[2]}',f'{count} {step} 0 0',f'{count} 0 {step} 0',f'{count} 0 0 {step}']
    values=[]
    for i in range(count):
        for j in range(count):
            for k in range(count):
                point=tuple(origin[axis]+step*(i,j,k)[axis] for axis in range(3))
                values.append(sum(value*value for value in point)-radius*radius)
    rows.extend(' '.join(f'{value:.12g}' for value in values[start:start+6]) for start in range(0,len(values),6))
    path.write_text('\n'.join(rows)+'\n')


def _assert_outward_sphere_winding(mesh,center=(0.0,0.0,0.0)):
    for face in mesh.faces:
        a,b,c=(mesh.vertices[index] for index in face)
        u=tuple(y-x for x,y in zip(a,b));v=tuple(y-x for x,y in zip(a,c))
        normal=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
        centroid=tuple((a[axis]+b[axis]+c[axis])/3-center[axis] for axis in range(3))
        if sum(x*y for x,y in zip(normal,centroid))<=0:
            raise ValueError('analytic sphere contains a triangle without outward winding')


def build(cube_path=None):
    c=Canvas(1200,675);stats={}
    page(c,'Planar Boolean operations','Area operations become native compound paths; polygonized circles have explicit vertex budgets')
    a=rectangle(0,0,155,150);b=disk(145,75,76)
    for i,(name,result) in enumerate((('Union',union(a,b)),('Intersection',intersection(a,b)),
                                    ('Difference',difference(a,b)),('Exclusive OR',xor(a,b)))):
        x=55+i*290
        c.rect(f'{name} / background',x+70,190,45,260,'F0C286')
        draw_region(c,name,result,'96B7C6',origin=(x,260))
        label(c,name+' label',name,x,465,270)
        label(c,name+' area',f'Area = {result.area:.1f}',x,510,270)
        stats[name]={'area':result.area,'islands':result.island_count,'holes':result.hole_count}

    page(c,'Offsets and stroke-to-outline','Positive/negative planar offsets; opposite-winding holes reveal the background')
    base=rectangle(0,0,260,190)
    shell=difference(base,offset(base,-18))
    c.rect('Aperture background',155,165,90,330,'F0C286')
    draw_region(c,'Native wall shell',shell,'A6C1CE',origin=(70,235))
    label(c,'Shell label','Difference with an inward offset',65,480,380)
    profile=((460,420),(565,240),(690,420),(805,260),(1080,390))
    for i,(cap,color) in enumerate((('round','A9C3CF'),('flat','658DA0'))):
        shifted=tuple((x,y+125*i) for x,y in profile)
        region=stroke_to_region(shifted,24,cap=cap,join='round')
        draw_region(c,cap+' stroke outline',region,gradient([(0,'DCE8ED',100),(100,color,100)],90))
    label(c,'Stroke label','Round and flat caps; each band is a filled native outline',455,580,680)
    stats['offset_shell']={'area':shell.area,'holes':shell.hole_count}

    page(c,'Spatial sweep with transported frames','Open sampled paths; shared vertices, bounded faces, tapered circular and twisted convex sections')
    path=tuple((22*sin(pi*t/40),t*3.5,18*sin(2*pi*t/40)) for t in range(41))
    tube=sweep_tube(path,radius=9,segments=12,taper=(1,.55),max_faces=1500)
    draw_mesh(c,'Tapered spatial tube',tube,Camera(origin=(300,540),scale=2.55),fill='A2BAC6',max_shapes=1300)
    ribbon=sweep_tube(path,radius=22,section=((-1,-.14),(1,-.14),(1,.14),(-1,.14)),
                      twist=135,taper=(1,.8),max_faces=800)
    draw_mesh(c,'Twisted section ribbon',ribbon,Camera(origin=(870,540),scale=2.55),fill='BBA58E',max_shapes=700)
    label(c,'Tube label','Circular section; taper 1.00 to 0.55',105,580,450)
    label(c,'Ribbon label','Convex section; 135 degree total twist',680,580,470)
    stats['sweep']={'tube_vertices':len(tube.vertices),'tube_faces':len(tube.faces),
                    'ribbon_vertices':len(ribbon.vertices),'ribbon_faces':len(ribbon.faces)}

    page(c,'Repeatable placements with semantic groups','Regular and staggered point arrays; radial orientations and equal-distance path placements')
    instantiate(c,'Rectangular particle array',rectangular_array(4,6,pitch=(48,48),origin=(80,205)),particle)
    instantiate(c,'Staggered particle array',hex_lattice(4,6,pitch=48,origin=(80,445)),particle)
    instantiate(c,'Radial blades',radial_array(16,105,center=(850,285)),bar)
    centerline=((590,480),(715,480),(820,550),(1090,470))
    c.path('Placement guide',[('M',*centerline[0]),*[('L',*p) for p in centerline[1:]]],None,'CCD6DB',width=.8)
    instantiate(c,'Along-path bars',path_array(centerline,13),bar)
    label(c,'Rect label','Rectangular: 24 instances',60,375,410)
    label(c,'Hex label','Staggered: 24 instances',60,590,410)
    label(c,'Radial label','Radial: 16 oriented units',650,410,460)
    label(c,'Path label','Path: 13 units at equal arc distance',600,580,530)

    page(c,'Seeded particles with a minimum gap','Conceptual distributions only; neither measured size statistics nor atomistic structures')
    for i,seed in enumerate((42,43)):
        x=65+i*585;bounds=(x,220,480,285)
        c.rect(f'Container seed {seed}',*bounds,('DFE9ED',45),'A3B5BE')
        particles=pack_disks(35,bounds=bounds,radius_range=(9,23),min_gap=10,seed=seed,max_attempts=10000)
        instantiate(c,f'Particles seed {seed}',[p.pose(base_radius=10) for p in particles],particle)
        minimum=min(hypot(a.x-b.x,a.y-b.y)-a.radius-b.radius for j,a in enumerate(particles) for b in particles[j+1:])
        label(c,f'Packing label {seed}',f'Seed {seed}: 35 disks; smallest gap {minimum:.2f}',x,545,540)
        stats[f'packing_{seed}']={'count':len(particles),'seed':seed,'minimum_gap':minimum,'required_gap':10}

    page(c,'Attached native connectors','Move Target in PowerPoint to test native attachment separately from export or XML validity')
    source=c.rect('Source',100,280,230,100,'ACC5D1','6B8795')
    target=c.rect('Target',800,280,230,100,'D8BEA3','A18A73')
    connect_shapes(c,'Dynamic transfer',source,target,width=2)
    label(c,'Source caption','Source',155,305,180)
    label(c,'Target caption','Target',865,305,180)
    frame=adjustable_frame(c,'Custom connector frame',360,460,210,115,.16)
    circle=c.ellipse('Auxiliary circle',775,480,90,90,'ADBEC7')
    connect_shapes(c,'Custom-site transfer',frame,circle,source_site=0,target_site=1,tail='arrow')
    label(c,'Connector note','Top-level 2D targets; custom site order is read from cxnLst',75,180,1070)

    page(c,'A new object composed from general tools','Conceptual perforated manifold: Boolean body, native ports, sampled 3D lead and repeated details')
    body=union(rectangle(0,0,365,210),disk(0,105,105),rectangle(365,45,100,120))
    holes=union(*[disk(40+85*i,105,24) for i in range(4)])
    perforated=difference(body,holes)
    c.rect('Manifold through-hole probe',220,325,390,50,'EAC38F')
    draw_region(c,'Manifold / housing',perforated,gradient([(0,'D8E2E7',100),(45,'9FB3BE',100),(100,'6E8896',100)],90),origin=(230,245))
    instantiate(c,'Manifold / upper fasteners',rectangular_array(1,5,pitch=(68,40),origin=(240,267),scale=.55),particle)
    lead_path=tuple((t*4,12*sin(pi*t/30),8*sin(2*pi*t/30)) for t in range(31))
    lead=sweep_tube(lead_path,radius=6,segments=10,max_faces=800)
    draw_mesh(c,'Manifold / swept lead',lead,Camera(origin=(690,350),scale=1.45,azimuth=5,elevation=15),fill='B9A08A',max_shapes=700)
    label(c,'Composition note','Four true ports remain editable paths. Components are illustrative, without equipment specifications.',65,555,1090)
    stats['composed_object']={'holes':perforated.hole_count,'islands':perforated.island_count,
                               'source':'Conceptual geometry; no physical apparatus claim'}
    if cube_path is not None:
        page(c,'Single-scalar Cube isosurface','Analytic sphere fixture only; bounded triangle mesh extracted from supplied scalar data')
        cube=read_cube(cube_path,length_unit='angstrom',scalar_unit='analytic units')
        mesh=extract_isosurface(cube,0,high_inside=False,max_faces=6000,max_vertices=5000)
        if mesh.metadata['boundary_status']!='closed_within_sampled_volume':
            raise ValueError('analytic sphere is unexpectedly truncated at the sampled volume')
        _assert_outward_sphere_winding(mesh)
        draw_mesh(c,'Extracted isosurface',mesh,Camera(origin=(590,430),scale=34),
                  fill='A5BAC7',max_shapes=5500)
        label(c,'Isosurface metadata',f"{len(mesh.vertices)} shared vertices; {len(mesh.faces)} triangles; {mesh.metadata['boundary_status']}",
              130,560,950)
        stats['volume_isosurface']={'vertices':len(mesh.vertices),'faces':len(mesh.faces),
              'boundary_status':mesh.metadata['boundary_status'],'level':0,'cube_sha256':cube.source_sha256,
              'winding':'outward_verified',
              'source_scope':'analytic fixture only; not a calculation or experiment'}
    return c,stats


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    args=parser.parse_args(argv);out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    cube_path=out/'analytic-sphere-fixture.cube';_write_sphere_cube(cube_path)
    c,stats=build(cube_path);pptx=out/'general-geometry-benchmark.pptx';c.save(pptx)
    report=audit(pptx,require_native=True)
    (out/'structure-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    import shapely
    proof={'schema_version':1,'generator':'examples/build_general_geometry_benchmark.py',
           'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'runtime_source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                                    for p in sorted((ROOT/'scripts').glob('*.py'))},
           'shapely_version':shapely.__version__,'geos_version':shapely.geos_version_string,
           'pptx_sha256':hashlib.sha256(pptx.read_bytes()).hexdigest(),'slides':8,'metrics':stats,
           'cases':['planar_boolean','offset_and_stroke','spatial_sweep','instance_arrays','seeded_packing',
                    'native_connectors','composed_new_object','volume_isosurface'],
           'render':'pending','visual_inspection':'pending','native_dynamic_follow':'pending'}
    (out/'benchmark-manifest.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2)+'\n')
    if report['errors']:raise RuntimeError(report['errors'])
    print(f'Eight native geometry pages -> {pptx}')


if __name__=='__main__':main()
