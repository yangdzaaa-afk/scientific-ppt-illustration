# SPDX-License-Identifier: MIT
"""Six index/reference workloads: exact payload/native parity and measured cost."""
import argparse
from dataclasses import asdict,replace
import hashlib
import importlib.util
import json
from pathlib import Path
from statistics import median
import sys
import subprocess
from time import perf_counter
import tracemalloc
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from audit_pptx import audit
import mesh_visibility as mv
from mesh_index_cases import cases,patches,assert_equivalent,native_xml,execution,stable_hash
from mesh_visibility_oracle import verify_visibility
from pptx import Presentation
from spatial_geometry import Camera,Mesh,MeshLayer


def write(path,value):
    with path.open('x') as stream:json.dump(value,stream,indent=2,ensure_ascii=False,allow_nan=False)


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def package(canvas,path):
    from lxml import etree
    canvas.save(path);report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    restored=Presentation(path)
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('ZIP CRC failure')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
        members={name:hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist() if name!='docProps/core.xml'}
    return {'file':path.name,'sha256':sha(path),'bytes':path.stat().st_size,'slides':len(restored.slides),
        'audit':{'errors':report['errors'],'warnings':report['warnings'],'media_files':report['media_files']},
        'zip_crc':'pass','all_xml_parse':'pass','python_readback':'pass','noncore_member_hashes':members,
        'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run'}


def rejection_matrix():
    _,sparse,camera,_,_=cases()[0];one=patches(((0,0,2,2,0),))
    bad=(('coplanar_positive_area',(MeshLayer('A',one),MeshLayer('B',one)),camera,{}),
         ('near_coplanar',(MeshLayer('A',one),MeshLayer('B',patches(((0,0,2,2,1e-10),)))),camera,{}),
         ('same_layer_contact',(MeshLayer('Contact',patches(((0,0,1,1,0),(1,0,2,1,0)))),),camera,{}),
         ('same_layer_intersection',(MeshLayer('Cross',patches(((0,0,2,2,lambda x,y:x),(0,0,2,2,lambda x,y:-x+2)))),),camera,{}),
         ('nonmanifold_adjacency',(MeshLayer('Nonmanifold',Mesh(one.vertices,((0,1,2),(0,1,3)))),),camera,{}),
         ('logical_pair_budget',sparse,camera,{'budget':mv.VisibilityBudget(max_pair_tests=1)}),
         ('logical_collision_budget',sparse,camera,{'budget':mv.VisibilityBudget(max_collision_tests=1)}),
         ('logical_edge_budget',sparse,camera,{'budget':mv.VisibilityBudget(max_edge_face_tests=1)}),
         ('perspective',sparse,Camera('perspective'),{}),
         ('nonfinite_clip',sparse,camera,{'depth_clip':(0,float('inf'))}))
    result={}
    for name,layers,view,options in bad:
        errors=[]
        for mode in ('indexed','brute_force'):
            try:mv.prepare_opaque_scene(layers,view,execution_mode=mode,**options)
            except ValueError as error:errors.append({'class':type(error).__name__,'message':str(error)})
            else:raise AssertionError(name+' unexpectedly succeeded')
        if errors[0]!=errors[1]:raise AssertionError((name,errors))
        result[name]={'indexed':errors[0],'brute_force':errors[1],'equal':True,'output':'no Canvas created'}
    for key in mv.VisibilityIndexBudget.__dataclass_fields__:
        try:mv.prepare_opaque_scene(sparse,camera,index_budget=replace(mv.VisibilityIndexBudget(),**{key:1}))
        except mv.VisibilityBudgetError as error:result[key]={'class':type(error).__name__,'message':str(error),'output':'no Canvas created','fallback':False}
        else:raise AssertionError(key+' unexpectedly succeeded')
    return result


def legacy_regression(out,parent_root):
    """Run the unchanged four centroid Scene IR variants in two runtimes."""
    current=out/'legacy-current';parent=out/'legacy-parent'
    for root,target in ((ROOT,current),(parent_root,parent)):
        subprocess.run([sys.executable,'-B',str(root/'examples/build_mesh_scene_benchmark.py'),
                        '--out-dir',str(target)],check=True)
    result={}
    for source in sorted(current.glob('*.pptx')):
        other=parent/source.name
        with ZipFile(source) as a,ZipFile(other) as b:
            names=sorted(a.namelist());excluded=['docProps/core.xml']
            if names!=sorted(b.namelist()):raise AssertionError('centroid member set changed')
            if any(a.read(name)!=b.read(name) for name in names if name not in excluded):
                raise AssertionError('centroid package changed: '+source.name)
        sidecar=source.with_suffix('.scene.json')
        if json.loads(sidecar.read_text())!=json.loads((parent/sidecar.name).read_text()):
            raise AssertionError('centroid complete Scene IR sidecar changed')
        result[source.stem]={'noncore_members_equal':True,'complete_scene_sidecar_equal':True,
            'current_pptx_sha256':sha(source),'parent_pptx_sha256':sha(other),'excluded_package_members':excluded}
    if len(result)!=4:raise AssertionError('four legacy variants required')
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--grid',type=int,default=41)
    parser.add_argument('--runs',type=int,default=3)
    parser.add_argument('--baseline-module',type=Path)
    parser.add_argument('--parent-root',type=Path,help='Parent scientific-ppt-illustration package for four default variants')
    args=parser.parse_args(argv)
    if not 11<=args.grid<=201 or not 3<=args.runs<=20:raise ValueError('grid 11..201, runs 3..20 required')
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    baseline=None
    if args.baseline_module:
        spec=importlib.util.spec_from_file_location('mesh_visibility_parent_reference',args.baseline_module)
        baseline=importlib.util.module_from_spec(spec);sys.modules[spec.name]=baseline;spec.loader.exec_module(baseline)
    manifest={};equivalence={};performance={}
    for stem,layers,camera,options,note in cases():
        prepared={mode:mv.prepare_opaque_scene(layers,camera,execution_mode=mode,**options) for mode in ('indexed','brute_force')}
        equal=assert_equivalent(prepared['indexed'],prepared['brute_force'])
        if baseline:
            old=baseline.prepare_opaque_scene(layers,camera,**options)
            equal['parent_reference']=assert_equivalent(prepared['indexed'],old)
            from pptx_primitives import Canvas
            canvas=Canvas(1200,675);baseline.emit_opaque_scene(canvas,'Indexed visibility',old)
            if canvas.slide._element.xml!=native_xml(prepared['indexed'])[2]:raise AssertionError('parent native XML changed')
            equal['parent_native_xml_equal']=True
        # Prepared once per mode above is the unmeasured warmup. Alternate
        # first mode every repetition; no tracemalloc during wall timing.
        times={mode:[] for mode in prepared}
        for run in range(args.runs):
            for mode in (('indexed','brute_force') if run%2==0 else ('brute_force','indexed')):
                start=perf_counter();actual=mv.prepare_opaque_scene(layers,camera,execution_mode=mode,**options)
                times[mode].append(perf_counter()-start)
                if asdict(actual)!=asdict(prepared[mode]):raise AssertionError('same-mode replay differs')
        memory={}
        for mode in prepared:
            tracemalloc.start();mv.prepare_opaque_scene(layers,camera,execution_mode=mode,**options)
            current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
            memory[mode]={'current_python_traced_bytes':current,'peak_python_traced_bytes':peak}
        oracle=verify_visibility(layers,camera,prepared['indexed'],grid=args.grid,edge_samples=19)
        if any(oracle[k] for k in ('surface_source_mismatches','native_surface_source_mismatches','hidden_interval_mismatches')):
            raise AssertionError((stem,oracle))
        packages={};xmls={};targets={}
        for mode,item in prepared.items():
            canvas,group,xml=native_xml(item);xmls[mode]=xml
            packages[mode]=package(canvas,out/(stem+'-'+mode+'.pptx'))
            face=next(shape.name for shape in group.shapes if '/ face ' in shape.name)
            edge=next((shape.name for shape in group.shapes if '/ edge ' in shape.name),None)
            targets[mode]={'file':packages[mode]['file'],'root_group':group.name,'source_face_leaf':face,'source_edge_leaf':edge}
            write(out/(stem+'-'+mode+'.json'),item.record())
        if xmls['indexed']!=xmls['brute_force']:raise AssertionError('native slide XML differs')
        if packages['indexed']['noncore_member_hashes']!=packages['brute_force']['noncore_member_hashes']:
            raise AssertionError('noncore package members differ')
        equal.update(native_slide_xml_equal=True,all_noncore_package_members_equal=True,
            native_slide_xml_sha256=hashlib.sha256(xmls['indexed'].encode()).hexdigest())
        equivalence[stem]=equal
        counters={mode:dict(execution(item)['counts']) for mode,item in prepared.items()}
        for key in ('face_intersection_calls','edge_intersection_calls'):
            if counters['indexed'].get(key,0)!=counters['brute_force'].get(key,0):raise AssertionError(key+' differs')
        ratios={key:counters['indexed'].get(key,0)/counters['brute_force'][key] for key in
            ('collision_candidate_visits','face_candidate_visits','edge_candidate_visits') if counters['brute_force'].get(key)}
        if stem.startswith('sparse') and any(value>.25 for value in ratios.values()):raise AssertionError('sparse <=25% target failed')
        timing={mode:{'samples_seconds':values,'median_seconds':median(values),'min_seconds':min(values),'max_seconds':max(values)} for mode,values in times.items()}
        performance[stem]={'timing':timing,'indexed_over_brute_median':timing['indexed']['median_seconds']/timing['brute_force']['median_seconds'],
            'candidate_visit_ratios':ratios,'execution':{mode:execution(p) for mode,p in prepared.items()},'memory':memory}
        manifest[stem]={'note':note,'camera':asdict(camera),'options':options,
            'input_layers':len(layers),'input_faces':sum(len(l.mesh.faces) for l in layers),
            'input_vertices':sum(len(l.mesh.vertices) for l in layers),
            'fan_triangles':sum(len(f)-2 for l in layers for f in l.mesh.faces),
            'source_edges':sum(len({tuple(sorted((a,b))) for f in l.mesh.faces for a,b in zip(f,f[1:]+f[:1])}) for l in layers),
            'logical_counters':dict(dict(prepared['indexed'].statistics)['counters']),
            'native_shapes':prepared['indexed'].shape_count,'path_commands':prepared['indexed'].path_commands,
            'oracle':oracle,'packages':packages,'PowerPoint_targets':targets,
            'visibility_statistics':dict(prepared['indexed'].statistics)}
        write(out/(stem+'-oracle.json'),oracle)
        print(stem,'index/brute median',round(performance[stem]['indexed_over_brute_median'],3),
              'visits',ratios,'oracle mismatches 0',flush=True)
    write(out/'equivalence-summary.json',{'excluded_paths':['/statistics/execution'],'normalization':'none','cases':equivalence})
    write(out/'performance-summary.json',{'warmup_per_mode':1,'interleaved_runs':args.runs,'sparse_candidate_ratio_maximum':.25,
        'memory_method':'Separate tracemalloc runs: Python-managed allocations only; excludes GEOS/native allocations and is not process RSS. Index structural slots are separately bounded coordinates/references, not bytes.',
        'GEOS_note':'Face/edge intersection calls equal the reference; gains are Python scans and triangle collision calls.',
        'cases':performance})
    write(out/'rejection-matrix.json',rejection_matrix())
    if args.parent_root:write(out/'legacy-equivalence.json',legacy_regression(out,args.parent_root.resolve()))
    sources=[Path(__file__),ROOT/'examples/mesh_index_cases.py',ROOT/'examples/mesh_visibility_oracle.py',
        ROOT/'scripts/mesh_visibility.py',ROOT/'scripts/mesh_processing.py',ROOT/'scripts/spatial_geometry.py',
        ROOT/'scripts/path_regions.py',ROOT/'scripts/pptx_primitives.py']
    write(out/'benchmark-manifest.json',{'scope':'Analytic conceptual surfaces; no experimental/simulation data or CSG claim.',
        'source_sha256':{str(p.relative_to(ROOT)):sha(p) for p in sources},
        'baseline_module_sha256':sha(args.baseline_module) if args.baseline_module else None,'cases':manifest,
        'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run'})
    print('12 native files, complete payload/native equality, six independent ray/edge oracles ->',out,flush=True)


if __name__=='__main__':main()
