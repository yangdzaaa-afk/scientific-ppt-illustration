# SPDX-License-Identifier: MIT
"""Three native integration probes: signed analytic surfaces and metal groups."""
import argparse
import hashlib
import json
from math import exp
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from cube_data import read_cube
from pptx_primitives import Canvas
from projected_illustration import native_metal_sphere,native_metal_cluster
from spatial_geometry import Camera,MeshLayer,draw_mesh_scene
from volume_geometry import extract_signed_isosurfaces


def write_fixture(path):
    counts=(19,15,15);origin=(-4.5,-3.5,-3.5);step=.5
    rows=['Analytic signed lobes: difference of Gaussians centered at x = +/-2',
          'Test fixture only; not orbital phase, charge density, DFT or experimental data',
          '0 '+' '.join(map(str,origin)),
          '19 0.5 0 0','15 0 0.5 0','15 0 0 0.5']
    values=[]
    for i in range(counts[0]):
        for j in range(counts[1]):
            for k in range(counts[2]):
                x,y,z=tuple(origin[a]+step*(i,j,k)[a] for a in range(3))
                values.append(exp(-((x-2)**2+y*y+z*z)/1.8)-
                              exp(-((x+2)**2+y*y+z*z)/1.8))
    rows.extend(' '.join(f'{v:.12g}' for v in values[start:start+6])
                for start in range(0,len(values),6))
    path.write_text('\n'.join(rows)+'\n')


def page(canvas,title,note):
    if len(canvas.slide.shapes):
        canvas.slide=canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    canvas.text('Title',title,48,25,1110,55,size=25)
    canvas.text('Scope',note,50,90,1100,65,size=13)


def build(cube_path):
    cube=read_cube(cube_path,length_unit='angstrom',scalar_unit='analytic units')
    before=cube.values
    pair=extract_signed_isosurfaces(cube,.37,max_faces=7000,max_vertices=4000)
    for mesh,center in ((pair.positive,(2,0,0)),(pair.negative,(-2,0,0))):
        if mesh.metadata['boundary_status']!='closed_within_sampled_volume':
            raise ValueError('analytic signed lobe unexpectedly open')
        for face in mesh.faces:
            a,b,c=(mesh.vertices[index] for index in face)
            u=tuple(y-x for x,y in zip(a,b));v=tuple(y-x for x,y in zip(a,c))
            normal=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
            radial=tuple((a[i]+b[i]+c[i])/3-center[i] for i in range(3))
            if sum(x*y for x,y in zip(normal,radial))<=0:
                raise ValueError('analytic lobe face is not outward')
    canvas=Canvas(1200,675);views=[]
    layers=(MeshLayer('Positive',pair.positive,'BF775F'),MeshLayer('Negative',pair.negative,'6B94AD'))
    for azimuth,title in ((35,'Signed surfaces share one camera'),(75,'Overlapping projection uses a shared face order')):
        page(canvas,title,'Analytic test field only; positive and negative identify scalar signs without a physical interpretation')
        group=draw_mesh_scene(canvas,'Signed surfaces',layers,
              Camera(azimuth=azimuth,elevation=20,origin=(600,385),scale=76),max_shapes=4000)
        canvas.rect('Positive swatch',125,560,20,20,'BF775F')
        canvas.text('Positive legend','+0.37 analytic units',155,553,320,35,size=15)
        canvas.rect('Negative swatch',700,560,20,20,'6B94AD')
        canvas.text('Negative legend','-0.37 analytic units',730,553,320,35,size=15)
        canvas.text('Projection note','Fixed-view native paths; shared face order; no intersecting-surface or transparent visibility solver',70,620,1100,32,size=11)
        views.append({'azimuth':azimuth,'visible_paths':len(group.shapes)})
    page(canvas,'Native metal beads remain organized and bounded','Illustration recipe only; native bevel, material and light survive as editable PowerPoint properties')
    native_metal_sphere(canvas,'Metal site',280,350,68,'B5BEC5')
    cluster=native_metal_cluster(canvas,'Metal cluster',800,355,118,bead_radius=22,seed=71,
                               max_candidates=10000,max_beads=200,max_shapes=450)
    canvas.text('Site caption','Native zero-depth bevel and contact shadow',85,530,430,45,size=14)
    canvas.text('Cluster caption','Seeded conceptual packing; per-bead native geometry',565,530,560,45,size=14)
    if cube.values!=before:raise ValueError('Cube scalar data changed')
    metrics={'magnitude':pair.magnitude,'vertices':pair.total_vertices,'faces':pair.total_faces,
             'positive':dict(pair.positive.metadata),'negative':dict(pair.negative.metadata),
             'views':views,'metal_beads':len(cluster.shapes)-1,'scalar_values_changed':False}
    for side in ('positive','negative'):metrics[side]['source_name']=cube_path.name
    return canvas,metrics


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path);args=parser.parse_args()
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    source=out/'analytic-signed-lobes.cube';write_fixture(source)
    canvas,metrics=build(source);target=out/'signed-surface-benchmark.pptx';canvas.save(target)
    result=audit(target,require_native=True)
    if result['errors'] or result['warnings']:raise ValueError(result)
    manifest={'schema_version':1,'generator':'examples/build_signed_surface_benchmark.py',
              'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'runtime_source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                                      for p in sorted((ROOT/'scripts').glob('*.py'))},
              'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
              'cube_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
              'slides':3,'metrics':metrics,'render':'pending','visual_inspection':'pending',
              'scope':'Analytic signed lobes and conceptual native metal groups only'}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (out/'structure-audit.json').write_text(json.dumps(result,indent=2)+'\n')
    print(f'Three native integration pages -> {target}')


if __name__=='__main__':main()
