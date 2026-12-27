# SPDX-License-Identifier: MIT
"""Opt-in encoded fields: source/OOXML oracle, legacy bytes, costs and rollback."""
from dataclasses import asdict,replace
from copy import deepcopy
from pathlib import Path
from types import ModuleType
from unittest.mock import patch
from zipfile import ZipFile
import hashlib,json,os,subprocess,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
import oblique_tube_surface as oblique
from oblique_tube_surface import (prepare_oblique_tube,emit_oblique_tube,SharedTubeOptions,
    ObliqueTubeBudget,ObliqueTubeTolerance,ObliqueTubeBudgetError,ObliqueTubeError)
from shared_color_cases import cases,xml_oracle
from build_shared_color_benchmark import draw
from pptx_primitives import Canvas
from pptx import Presentation
from audit_pptx import audit


BASE='b6666aa152de8c8970f221e97b54f4c7cfef3f2d'


class ObliqueColorFieldTests(unittest.TestCase):
    def test_publication_explicit_font_sizes_scale_with_text_boxes_and_group(self):
        from lxml import etree
        from shared_color_cases import N
        for case in cases():
            for mode in ('legacy','shared'):
                original,_=draw(case,mode,geometry_mode='shared-grid-cover')
                publication,_=draw(case,mode,geometry_mode='shared-grid-cover',scale=.45)
                roots=[etree.fromstring(c.slide._element.xml.encode(),etree.XMLParser(remove_blank_text=True)) for c in (original,publication)]
                texts=[{s.find('p:nvSpPr/p:cNvPr',N).get('name'):s for s in r.findall('.//p:sp',N)
                        if s.findall('.//a:t',N)} for r in roots]
                self.assertEqual(set(texts[0]),set(texts[1]));self.assertGreater(len(texts[0]),2)
                for name,source in texts[0].items():
                    target=texts[1][name]
                    self.assertEqual(etree.tostring(source.find('p:spPr/a:xfrm',N)),etree.tostring(target.find('p:spPr/a:xfrm',N)))
                    a=source.xpath('.//a:rPr[@sz] | .//a:defRPr[@sz] | .//a:endParaRPr[@sz]',namespaces=N)
                    b=target.xpath('.//a:rPr[@sz] | .//a:defRPr[@sz] | .//a:endParaRPr[@sz]',namespaces=N)
                    self.assertEqual(len(a),len(b));self.assertTrue(a)
                    for before,after in zip(a,b):
                        with self.subTest(case=case['name'],mode=mode,text=name):
                            self.assertEqual(int(after.get('sz')),round(int(before.get('sz'))*.45))
                tr=roots[1].find('p:cSld/p:spTree/p:grpSp/p:grpSpPr/a:xfrm',N)
                self.assertIsNotNone(tr)
                for dimension in ('cx','cy'):
                    self.assertEqual(int(tr.find('a:ext',N).get(dimension)),round(int(tr.find('a:chExt',N).get(dimension))*.45))
                self.assertEqual(publication.presentation.slide_width,round(original.presentation.slide_width*.45))
                self.assertEqual(publication.presentation.slide_height,round(original.presentation.slide_height*.45))

    def test_publication_scales_default_and_end_paragraph_sizes(self):
        from lxml import etree
        from pptx.oxml.xmlchemy import OxmlElement
        import build_shared_color_benchmark as benchmark
        original_draw=benchmark.old_benchmark.draw
        def custom(*args,**kwargs):
            canvas,components=original_draw(*args,**kwargs)
            paragraph=canvas.slide.shapes[1].text_frame.paragraphs[0]._p
            default=OxmlElement('a:defRPr');default.set('sz','1537');paragraph.get_or_add_pPr().append(default)
            end=OxmlElement('a:endParaRPr');end.set('sz','2173');paragraph.append(end)
            return canvas,components
        with patch.object(benchmark.old_benchmark,'draw',side_effect=custom):
            canvas,_=draw(cases()[0],'legacy',scale=.45)
        root=etree.fromstring(canvas.slide._element.xml.encode())
        self.assertEqual(root.xpath('string(.//a:defRPr/@sz)',namespaces={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}),str(round(1537*.45)))
        self.assertEqual(root.xpath('string(.//a:endParaRPr/@sz)',namespaces={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}),str(round(2173*.45)))

    def test_publication_independent_layout_oracle_rejects_font_box_and_group_changes(self):
        from lxml import etree
        from shared_color_cases import N
        from build_shared_color_benchmark import publication_layout_oracle
        original,_=draw(cases()[0],'shared',geometry_mode='shared-grid-cover')
        publication,_=draw(cases()[0],'shared',geometry_mode='shared-grid-cover',scale=.45)
        source=original.slide._element.xml;serialized=publication.slide._element.xml
        report=publication_layout_oracle(source,serialized,.45)
        self.assertEqual(report['text_boxes'],8);self.assertEqual(report['explicit_size_counts']['rPr'],8)
        mutations=(lambda r:r.find('.//a:rPr',N).set('sz','2900'),
                   lambda r:r.find('.//p:sp[p:txBody]/p:spPr/a:xfrm/a:off',N).set('x','123'),
                   lambda r:r.find('p:cSld/p:spTree/p:grpSp/p:grpSpPr/a:xfrm/a:ext',N).set('cx','123'))
        for mutate in mutations:
            tree=etree.fromstring(serialized.encode());mutate(tree)
            with self.assertRaises(AssertionError):publication_layout_oracle(source,etree.tostring(tree),.45)

    def test_existing_figures_and_diagnostics_actual_XML_and_python_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            for case in cases():
                for scale in (1.,.45):
                    canvas,components=draw(case,'shared',scale=scale,background='DCE7EF')
                    target=Path(temp)/(case['name']+str(scale)+'.pptx');canvas.save(target)
                    report=audit(target,require_native=True)
                    self.assertEqual((report['errors'],report['warnings'],report['media_files']),([],[],[]))
                    with ZipFile(target) as archive:result=xml_oracle(archive.read('ppt/slides/slide1.xml'),case['tubes'],scale=scale)
                    for row,(name,plan,_) in zip(result,components):
                        self.assertLessEqual(row['max_RGB'],12);self.assertLessEqual(row['RMS_RGB'],3);self.assertLessEqual(row['shared_boundary_RGB'],2)
                        self.assertEqual(row['costs']['shapes_including_group'],plan.shape_count)
                        self.assertEqual(row['costs']['path_commands'],plan.path_commands)
                        self.assertEqual(row['costs']['gradient_stops'],plan.gradient_stops)
                        old=prepare_oblique_tube(plan.tube,plan.camera,style=plan.style)
                        self.assertLessEqual(plan.shape_count,len(old.layers)+3)
                    reopened=Presentation(target);copy=Path(temp)/('reopen-'+target.name);reopened.save(copy)
                    with ZipFile(copy) as archive:self.assertEqual(xml_oracle(archive.read('ppt/slides/slide1.xml'),case['tubes'],scale=scale),result)

    def test_default_plan_and_emitted_XML_equal_untouched_exact_base_implementation(self):
        # Pin the exact historical implementation as a test fixture so this
        # regression runs from release archives and shallow checkouts as well.
        # b6666aa:scientific-ppt-illustration/scripts/oblique_tube_surface.py
        # Git blob 2bc1cfbf7fe488c33094e55afe8c669d4d993ed3 (MIT).
        raw=(ROOT/'tests/fixtures/historical/round9-oblique-tube-b6666aa.py.txt').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         'd6a37d89f7ae0bf3e3a5bbefcb6abc08cc520ae0cf1e1246d82a73bbb3bc68be')
        source=raw.decode('utf-8')
        module=ModuleType('round9_frozen_oblique');sys.modules[module.__name__]=module
        exec(compile(source,'frozen:'+BASE,'exec'),module.__dict__)
        for case in cases()[:3]:
            for name,tube,camera,style in case['tubes']:
                old=module.prepare_oblique_tube(module.ObliqueTube(**asdict(tube)),camera,style=style)
                new=prepare_oblique_tube(tube,camera,style=style)
                self.assertEqual(old.record(),new.record())
                a,b=Canvas(),Canvas();module.emit_oblique_tube(a,name,old);emit_oblique_tube(b,name,new)
                self.assertEqual(a.slide._element.xml,b.slide._element.xml)

    def test_shared_source_boundary_color_and_scalar_are_not_only_endpoint_labels(self):
        case=cases()[0];name,tube,camera,style=case['tubes'][0]
        p=prepare_oblique_tube(tube,camera,style=style,color_mode='shared');self.assertGreater(len(p.color_fields),2)
        self.assertEqual(len(p.shared_knots),len(set(u for u,c in p.shared_knots)))
        left,right=p.color_fields[:2];a=left.frame.control_box
        from shared_color_cases import projection
        lo,hi=p.layers[1].interval[:2];v0,v1=projection(tube,camera,0,lo),projection(tube,camera,1,hi)
        for i in range(129):
            t=i/128;point=tuple(x+t*(y-x) for x,y in zip(v0,v1));u=lo+t*(hi-lo)
            for fill in (left,right):self.assertAlmostEqual(sum(x*y for x,y in zip(fill.field[:2],point))+fill.field[2],u,places=11)
            self.assertLess(max(abs(x-y) for x,y in zip(left.color(point),right.color(point))),2)
        self.assertNotEqual(left.angle_units,right.angle_units)

    def test_cylinder_has_one_whole_side_field_arc_tolerance_does_not_force_strips(self):
        name,tube,camera,style=cases()[1]['tubes'][0]
        for arc in (8,2,1):
            p=prepare_oblique_tube(tube,camera,style=style,color_mode='shared',tolerance=ObliqueTubeTolerance(arc))
            self.assertEqual(len(p.color_fields),1);self.assertEqual(p.shape_count,4)
            exact=ObliqueTubeBudget(max_shapes=4,max_commands=p.path_commands,max_strips=4)
            q=prepare_oblique_tube(tube,camera,style=style,color_mode='shared',tolerance=p.tolerance,budget=exact)
            emit_oblique_tube(Canvas(),'exact cylinder',q)

    def test_budget_failures_are_explicit_and_targets_do_not_relax(self):
        name,tube,camera,style=cases()[0]['tubes'][0]
        p=prepare_oblique_tube(tube,camera,style=style,color_mode='shared')
        for options in (SharedTubeOptions(max_patches=2),SharedTubeOptions(max_stops=4,max_patches=2),SharedTubeOptions(max_samples=1),SharedTubeOptions(max_total_stops=8)):
            with self.subTest(options=options),self.assertRaises(ValueError):prepare_oblique_tube(tube,camera,style=style,color_mode='shared',shared_options=options)
        for budget in (replace(p.budget,max_shapes=p.shape_count-1),replace(p.budget,max_commands=p.path_commands-1)):
            with self.assertRaises(ObliqueTubeBudgetError):prepare_oblique_tube(tube,camera,style=style,color_mode='shared',budget=budget)
        for key in asdict(SharedTubeOptions()):
            for value in (True,float('nan')):
                with self.assertRaises(ValueError):SharedTubeOptions(**{key:value})
        with self.assertRaises(ValueError):prepare_oblique_tube(tube,camera,color_mode='other')
        with self.assertRaises(ValueError):prepare_oblique_tube(tube,camera,shared_options=SharedTubeOptions())

    def test_stop_exhaustion_refines_space_within_the_same_explicit_caps(self):
        name,tube,camera,style=cases()[0]['tubes'][0]
        p=prepare_oblique_tube(tube,camera,style=style,color_mode='shared',shared_options=SharedTubeOptions(max_stops=4))
        self.assertTrue(all(len(l.fill.stops)<=4 for l in p.layers))
        self.assertGreater(dict(p.evidence)['stop_cap_spatial_refinements'],0)
        self.assertLessEqual(len(p.color_fields),48)

    def test_prepared_plan_tampering_rejects_before_any_Canvas_call(self):
        name,tube,camera,style=cases()[0]['tubes'][0];p=prepare_oblique_tube(tube,camera,style=style,color_mode='shared')
        variants=(replace(p,layers=p.layers*20),replace(p,color_fields=p.color_fields[::-1]),replace(p,shared_knots=p.shared_knots[:-1]),
            replace(p,layers=list(p.layers)),replace(p,sample_work=False),replace(p,evidence=()),
            replace(p,layers=(p.layers[0],replace(p.layers[1],commands=p.layers[1].commands*500),*p.layers[2:])),
            replace(p,color_fields=(replace(p.color_fields[0],angle_units=0),*p.color_fields[1:])))
        canvas=Canvas();prior=canvas.rect('user',10,10,20,20,'123456');before=canvas.slide._element.xml
        for v in variants:
            with patch.object(canvas,'path') as path,patch.object(canvas,'group') as group:
                with self.assertRaises(ValueError):emit_oblique_tube(canvas,'forged',v)
                path.assert_not_called();group.assert_not_called()
            self.assertEqual(canvas.slide._element.xml,before);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_path_and_group_failures_after_mutation_roll_back_user_XML_identity(self):
        name,tube,camera,style=cases()[0]['tubes'][0];p=prepare_oblique_tube(tube,camera,style=style,color_mode='shared')
        for method in ('path','group'):
            canvas=Canvas();prior=canvas.rect('user',10,10,20,20,'123456');before=canvas.slide._element.xml
            original=getattr(canvas,method)
            def fail(*a,**k):original(*a,**k);raise RuntimeError('after mutation')
            with patch.object(canvas,method,side_effect=fail),self.assertRaises(RuntimeError):emit_oblique_tube(canvas,'rollback',p)
            self.assertEqual(canvas.slide._element.xml,before);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_hash_seed_determinism(self):
        code='from oblique_tube_cases import cases;from oblique_tube_surface import prepare_oblique_tube;import hashlib;_,t,c,s=cases()[0]["tubes"][0];print(hashlib.sha256(repr(prepare_oblique_tube(t,c,style=s,color_mode="shared").record()).encode()).hexdigest())'
        values=[]
        for seed in ('1','227','92817'):
            env=dict(os.environ,PYTHONHASHSEED=seed,PYTHONPATH=os.pathsep.join(map(str,(ROOT/'scripts',ROOT/'examples'))))
            values.append(subprocess.check_output([sys.executable,'-B','-c',code],env=env,text=True))
        self.assertEqual(len(set(values)),1)

    def test_shared_grid_cover_actual_XML_exact_partition_containment_and_costs(self):
        for case in cases():
            for scale in (1.,.45):
                canvas,components=draw(case,'shared',scale=scale,geometry_mode='shared-grid-cover')
                records=xml_oracle(canvas.slide._element.xml,case['tubes'],scale=scale,dense=41)
                for record,(_,plan,_) in zip(records,components):
                    self.assertEqual(record['native_boundary_endpoint_gap_px'],0)
                    partition=record['native_partition'];self.assertEqual(partition['unmatched_internal_edges'],0)
                    self.assertEqual(partition['outer_edge_control_difference'],0)
                    self.assertEqual(record['costs']['shapes_including_group'],plan.shape_count)
                    cover=record['native_cover'];self.assertEqual(cover['extra_native_shapes'],0)
                    for r in cover['records']:
                        self.assertLessEqual(r['max_into_later_patch_px'],.8000001*scale)
                        self.assertLessEqual(r['max_back_into_owner_px'],.0800001*scale)
                        self.assertGreaterEqual(r['covered_edge_fraction'],.8)
                    if 'independent_geometry' in cover:
                        for key in ('max_cover_outside_incident_area_px2','union_outer_expansion_area_px2','union_missing_area_px2'):
                            self.assertLess(cover['independent_geometry'][key],1e-7)

    def test_native_diagonal_extrema_reject_original_arc_crossing_and_select_valid_alternative(self):
        name,tube,camera,style=cases()[0]['tubes'][0]
        p=prepare_oblique_tube(tube,camera,style=style,color_mode='shared',shared_options=SharedTubeOptions(geometry_mode='shared-grid'))
        alternate=[l for l in p.layers if l.role.startswith('shared-field') and l.interval[3]]
        self.assertEqual(len(alternate),2)
        a,b=alternate[0].interval[:2];p00,p10,p11=(oblique._theta_point(tube,camera,t,u) for t,u in ((0,a),(1,a),(1,b)))
        controls=[];current=p10
        for row in oblique._arc_commands(tube,camera,1,a,b,p.tolerance):
            controls.append((current,row[1:3],row[3:5],row[5:7]));current=row[-2:]
        self.assertFalse(oblique._diagonal_valid(controls,p00,p11,p10,grid=True))
        self.assertEqual(dict(p.evidence)['common_signed_area_residual_exact'],0)

    def test_cover_budgets_tamper_and_local_frame_emission_failure_are_preflighted(self):
        name,tube,camera,style=cases()[0]['tubes'][0]
        p=prepare_oblique_tube(tube,camera,style=style,color_mode='shared',shared_options=SharedTubeOptions(geometry_mode='shared-grid-cover'))
        self.assertGreater(len(p.coverage_records),0)
        self.assertLess(p.sample_work,p.options.max_samples)
        with self.assertRaises(ValueError):prepare_oblique_tube(tube,camera,style=style,color_mode='shared',shared_options=replace(p.options,max_samples=p.sample_work-1))
        for forged in (replace(p,coverage_records=()),replace(p,coverage_records=(p.coverage_records[0]*2,)),
                       replace(p,coverage_records=(replace_record:=(*p.coverage_records[0][:2],p.coverage_records[0][2]*100,*p.coverage_records[0][3:]),))):
            canvas=Canvas()
            with patch.object(canvas,'path') as spy,self.assertRaises(ValueError):emit_oblique_tube(canvas,'bad cover',forged)
            spy.assert_not_called()
        canvas=Canvas();prior=canvas.rect('user',10,10,20,20,'123456');before=canvas.slide._element.xml
        original=oblique._emit_common_frame
        def fail(*a,**k):original(*a,**k);raise RuntimeError('after local-frame mutation')
        with patch.object(oblique,'_emit_common_frame',side_effect=fail),self.assertRaises(RuntimeError):emit_oblique_tube(canvas,'rollback',p)
        self.assertEqual(canvas.slide._element.xml,before);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_new_figure_leaders_start_outside_text_boxes_and_flow_panel_is_parallel_AB(self):
        for mode in ('legacy','shared'):
            canvas,_=draw(cases()[0],mode,geometry_mode='shared-grid-cover')
            shapes={s.name:s for s in canvas.slide.shapes};self.assertIn('Flow label contrast panel',shapes)
            for i in range(1,5):
                label=shapes[f'Label {i}'];leader=shapes[f'Leader {i}'];ns='{http://schemas.openxmlformats.org/drawingml/2006/main}'
                tr=leader._element.find('.//'+ns+'xfrm');o=tr.find(ns+'off');e=tr.find(ns+'ext');path=leader._element.find('.//'+ns+'path')
                pt=path[0][0];x=int(o.get('x'))+int(pt.get('x'))/int(path.get('w'))*int(e.get('cx'));y=int(o.get('y'))+int(pt.get('y'))/int(path.get('h'))*int(e.get('cy'))
                self.assertFalse(label.left<=x<=label.left+label.width and label.top<=y<=label.top+label.height)

    def test_actual_native_small_self_crossing_regression_in_earlier_fixed_diagonal(self):
        try:from shapely.geometry import Polygon
        except ImportError:self.skipTest('independent GEOS self-crossing regression in geometry interpreter')
        from shared_color_cases import XMLGradient,N
        from lxml import etree
        def polygon(shape):
            points=[];current=None
            for row in shape.subpaths[0]:
                if row[0] in ('M','L'):current=row[1:];points.append(current)
                elif row[0]=='C':
                    controls=(current,row[1:3],row[3:5],row[5:7])
                    for i in range(1,129):
                        t=i/128;weights=((1-t)**3,3*(1-t)**2*t,3*(1-t)*t*t,t**3)
                        points.append(tuple(sum(w*p[k] for w,p in zip(weights,controls)) for k in (0,1)))
                    current=row[-2:]
            return Polygon(points)
        counts=[]
        for geometry in ('independent','shared-grid-cover'):
            canvas,_=draw(cases()[0],'shared',geometry_mode=geometry);root=etree.fromstring(canvas.slide._element.xml.encode())
            shapes=[XMLGradient(s) for s in root.findall('.//p:sp',N) if ' / shared-field' in s.find('p:nvSpPr/p:cNvPr',N).get('name','')]
            counts.append(sum(not polygon(s).is_valid for s in shapes))
        self.assertGreater(counts[0],0);self.assertEqual(counts[1],0)


if __name__=='__main__':unittest.main()
