# SPDX-License-Identifier: MIT
"""SVG clipping uses independent analytic geometry and decoded native contours."""
from pathlib import Path
import importlib.util
import math
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_import import import_svg
from svg_clip import ClipOptions
from scene_compiler import SceneCompiler
from pptx_primitives import U
from audit_pptx import audit
from compile_svg import main

HAS_GEOMETRY=importlib.util.find_spec('shapely') is not None


def svg(content,attributes='width="400" height="300"'):
    return '<svg xmlns="http://www.w3.org/2000/svg" '+attributes+'>'+content+'</svg>'


def leaves(scene):
    def visit(node):
        if node['type']=='group':
            for child in node['children']:yield from visit(child)
        else:yield node
    return list(visit(scene['objects'][0]))


def signed_area(points):
    return sum(x*v-u*y for (x,y),(u,v) in zip(points,points[1:]+points[:1]))/2


def decoded_rings(shape):
    """Decode the actual DrawingML local grid and rounded EMU frame."""
    path=shape._element.xpath('.//a:custGeom/a:pathLst/a:path')[0]
    width,height=float(path.get('w')),float(path.get('h'))
    rings=[];points=[]
    for command in path:
        tag=command.tag.rsplit('}',1)[-1]
        if tag=='close':
            rings.append(points);points=[];continue
        if tag not in ('moveTo','lnTo'):raise AssertionError('clipped output must contain only polygon contours')
        point=command[0]
        points.append((shape.left/U+int(point.get('x'))/width*shape.width/U,
                       shape.top/U+int(point.get('y'))/height*shape.height/U))
    return rings


@unittest.skipUnless(HAS_GEOMETRY,'optional geometry backend')
class SvgClipTests(unittest.TestCase):
    def assert_native(self,source,area,islands=1,holes=0,delta=.02,**options):
        scene=import_svg(source,**options);nodes=leaves(scene)
        compiled=SceneCompiler().compile(scene)
        rings=[ring for node in nodes for ring in decoded_rings(compiled.objects[node['id']])]
        self.assertAlmostEqual(sum(signed_area(ring) for ring in rings),area,delta=delta)
        self.assertEqual(sum(signed_area(ring)>0 for ring in rings),islands)
        self.assertEqual(sum(signed_area(ring)<0 for ring in rings),holes)
        self.assertTrue(any(node['type']=='path' for node in nodes))
        return scene,compiled

    def test_local_window_real_coordinates_native_audit_and_alpha(self):
        source=svg('<defs><clipPath id="window"><rect x="20" y="30" width="40" height="50"/></clipPath></defs>'
            '<rect id="channel" x="10" y="10" width="100" height="100" fill="rgba(0,128,255,.4)" clip-path="url(#window)"/>')
        scene,compiled=self.assert_native(source,2000)
        node=leaves(scene)[0];self.assertEqual(node['style']['fill'],['0080FF',40])
        self.assertEqual(node['metadata']['source_id'],'channel')
        self.assertEqual(node['metadata']['svg_clip']['original_geometric_bounds'],[10,10,110,110])
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'clip.pptx';compiled.canvas.save(target)
            result=audit(target,require_native=True)
            self.assertEqual(result['package_image_usage'],{'pictures':0,'picture_fills':0,'blips':0})
            self.assertEqual(result['media_files'],[]);self.assertEqual(result['errors'],[])

    def test_children_union_overlapping_and_disconnected(self):
        for second,area,islands in ((40,6000,1),(100,7200,2)):
            with self.subTest(second=second):
                self.assert_native(svg('<defs><clipPath id="c"><rect x="0" y="0" width="60" height="60"/>'
                    f'<rect x="{second}" y="0" width="60" height="60"/></clipPath></defs>'
                    '<rect width="200" height="100" clip-path="url(#c)"/>'),area,islands)
        # A second child fills the hole: union of silhouettes, not an AND of rings.
        self.assert_native(svg('<defs><clipPath id="c" clip-rule="evenodd">'
            '<path d="M0 0H100V100H0Z M25 25H75V75H25Z"/>'
            '<rect x="20" y="20" width="60" height="60"/></clipPath></defs>'
            '<rect width="120" height="120" clip-path="url(#c)"/>'),10000)

    def test_clip_rule_not_fill_rule_and_true_hole(self):
        ring='M10 10H110V110H10Z M35 35H85V85H35Z'
        for rule,area,holes in (('evenodd',7500,1),('nonzero',10000,0)):
            self.assert_native(svg('<defs><clipPath id="c" clip-rule="'+rule+'"><path fill-rule="evenodd" d="'+ring+'"/>'
                '</clipPath></defs><rect width="150" height="150" clip-path="url(#c)"/>'),area,holes=holes)
        self.assert_native(svg('<defs><clipPath id="c"><rect width="150" height="150"/></clipPath></defs>'
            '<path fill-rule="evenodd" d="'+ring+'" clip-path="url(#c)"/>'),7500,holes=1)

    def test_ancestor_and_nested_clip_intersection(self):
        self.assert_native(svg('<defs><clipPath id="a"><rect width="100" height="80"/></clipPath>'
            '<clipPath id="b" clip-path="url(#a)"><rect x="50" y="20" width="100" height="100"/></clipPath>'
            '<clipPath id="d"><rect width="200" height="60"/></clipPath></defs>'
            '<g clip-path="url(#d)"><rect width="200" height="200" clip-path="url(#b)"/></g>'),2000)

    def test_child_clip_and_direct_use_override(self):
        self.assert_native(svg('<defs><rect id="bar" width="100" height="50"/>'
            '<clipPath id="limit"><rect width="30" height="100"/></clipPath>'
            '<clipPath id="c"><use href="#bar" x="20" y="10" clip-path="url(#limit)"/></clipPath></defs>'
            '<rect width="200" height="200" clip-path="url(#c)"/>'),1500)

    def test_clip_child_target_transforms_and_invisible_paint_silhouette(self):
        source=svg('<defs><rect id="p" width="10" height="10" transform="translate(1 2)"/>'
            '<clipPath id="c" transform="translate(10 20)"><use href="#p" x="5" y="7"'
            ' transform="scale(2 3)" fill="none" stroke="none" fill-opacity="0"/></clipPath></defs>'
            '<rect width="100" height="100" style="clip-path:url(#c)"/>')
        scene,compiled=self.assert_native(source,600)
        points=decoded_rings(compiled.objects[leaves(scene)[0]['id']])[0]
        self.assertEqual((min(x for x,y in points),min(y for x,y in points),
                          max(x for x,y in points),max(y for x,y in points)),(22,47,42,77))

    def test_subgrid_hole_rejected_before_native_emission(self):
        with self.assertRaisesRegex(ValueError,'quantiz|native|collapse|clearance'):
            import_svg(svg('<defs><clipPath id="c" clip-rule="evenodd">'
                '<path d="M0 0H100V100H0Z M20 20H20.0001V80H20Z"/></clipPath></defs>'
                '<rect width="100" height="100" clip-path="url(#c)"/>'))

    def test_bbox_group_uses_unclipped_geometry_and_noninherited_clip(self):
        scene,_=self.assert_native(svg('<defs><clipPath id="half" clipPathUnits="objectBoundingBox">'
            '<rect width=".5" height="1"/></clipPath><clipPath id="local">'
            '<rect x="50" width="50" height="100"/></clipPath></defs>'
            '<g id="g" transform="translate(20 30) scale(2)" clip-path="url(#half)">'
            '<rect id="left" width="100" height="100" clip-path="url(#local)"/>'
            '<rect id="right" x="110" width="100" height="100"/></g>'
            '<rect id="keep" x="300" y="10" width="20" height="20"/>'),20000+400,islands=2)
        self.assertEqual(scene['metadata']['clipping']['omissions'][0]['source']['source_id'],'right')
        self.assertEqual(leaves(scene)[-1]['type'],'svg_path')

    def test_viewbox_bbox_transform_and_reflection(self):
        for transform in ('translate(5 7) scale(2 1)','translate(205 7) scale(-2 1)'):
            source=svg('<defs><clipPath id="c" clipPathUnits="objectBoundingBox" transform="translate(.25 .25)">'
                '<rect width=".5" height=".5"/></clipPath></defs>'
                '<g transform="'+transform+'"><rect width="100" height="80" clip-path="url(#c)"/></g>',
                'width="400" height="300" viewBox="0 0 400 200" preserveAspectRatio="none"')
            self.assert_native(source,6000)

    def test_multiple_use_instances_and_target_clipping_mapping(self):
        source=svg('<defs><clipPath id="c"><rect x="20" width="30" height="50"/></clipPath>'
            '<rect id="part" width="80" height="50" clip-path="url(#c)"/></defs>'
            '<use id="first" href="#part" x="10" y="20"/>'
            '<use id="second" href="#part" x="130" y="20" transform="scale(1.5)"/>')
        scene,_=self.assert_native(source,1500*(1+2.25),islands=2)
        nodes=leaves(scene)
        self.assertEqual([node['metadata']['source_id'] for node in nodes],['part','part'])
        self.assertNotEqual(nodes[0]['metadata']['instance_path'],nodes[1]['metadata']['instance_path'])

    def test_local_clip_on_use_includes_xy_in_clip_user_space(self):
        # SVG2 explicitly applies the supplemental translation to the use itself.
        scene,_=self.assert_native(svg('<defs><rect id="part" width="80" height="50"/>'
            '<clipPath id="c"><rect x="25" width="25" height="50"/></clipPath></defs>'
            '<use href="#part" x="20" y="10" transform="translate(5 7)" clip-path="url(#c)"/>'),1250)
        self.assertEqual(leaves(scene)[0]['metadata']['svg_clip']['original_geometric_bounds'],[25,17,105,67])

    def test_curve_circle_area_against_analytic_oracle(self):
        for radius in (20,35):
            source=svg('<defs><clipPath id="c"><circle cx="70" cy="70" r="'+str(radius)+'"/></clipPath></defs>'
                '<path d="M0 0C40 -5 120 -5 150 0V150H0Z" clip-path="url(#c)"/>')
            self.assert_native(source,math.pi*radius**2,delta=2*math.pi*radius*.025,
                               clip_options=ClipOptions(tolerance=.025))

    def test_empty_omissions_and_wholly_empty_rejection(self):
        base='<defs><clipPath id="c"/></defs><rect id="gone" width="20" height="20" clip-path="url(#c)"/>'
        scene=import_svg(svg(base+'<rect id="keep" x="50" width="20" height="20"/>'))
        self.assertEqual(len(leaves(scene)),1)
        self.assertEqual(scene['metadata']['clipping']['omissions'][0]['reason'],'empty clip intersection')
        with self.assertRaisesRegex(ValueError,'no drawable'):import_svg(svg(base))

    def test_reject_strokes_gradients_open_crossing_and_thin_native(self):
        start='<defs><clipPath id="c"><rect width="100" height="100"/></clipPath>'
        gradient='<linearGradient id="p"><stop offset="0" stop-color="black"/><stop offset="1" stop-color="white"/></linearGradient>'
        failures=[(start+'</defs><rect width="80" height="80" stroke="red" clip-path="url(#c)"/>','visible strokes'),
            (start+gradient+'</defs><rect width="80" height="80" fill="url(#p)" clip-path="url(#c)"/>','clipped gradients'),
            (start+'</defs><path d="M0 0L50 0L50 50" clip-path="url(#c)"/>','closed'),
            (start+'</defs><path d="M0 0L50 50L0 50L50 0Z" clip-path="url(#c)"/>','invalid filled ring'),
            (start+'</defs><rect width="80" height=".00001" clip-path="url(#c)"/>','viewport')]
        for content,message in failures:
            with self.subTest(message=message),self.assertRaisesRegex(ValueError,message):
                import_svg(svg(content),gradient_mode='native-approximation')

    def test_lower_dimensional_contact_rejected(self):
        with self.assertRaisesRegex(ValueError,'lower-dimensional'):
            import_svg(svg('<defs><clipPath id="c"><rect x="50" width="50" height="50"/></clipPath></defs>'
                '<rect width="50" height="50" clip-path="url(#c)"/>'))

    def test_all_cost_budgets_fail_reproducibly(self):
        source=svg('<defs><clipPath id="c"><circle cx="50" cy="50" r="40"/>'
            '<rect x="70" y="20" width="40" height="60"/></clipPath></defs>'
            '<rect width="100" height="100" clip-path="url(#c)"/>')
        for options in (ClipOptions(max_instances=1),ClipOptions(max_points=4),
            ClipOptions(max_subdivisions=1),ClipOptions(max_boolean_operations=1),
            ClipOptions(max_work_vertices=4),ClipOptions(max_output_commands=4)):
            with self.subTest(options=options),self.assertRaisesRegex(ValueError,'budget'):
                import_svg(source,clip_options=options)

    def test_cli_failure_leaves_original_and_no_partial_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory);source=directory/'in.svg';output=directory/'out.pptx'
            original=svg('<defs><clipPath id="c"><rect width="50" height="50"/></clipPath></defs>'
                '<rect width="100" height="100" stroke="red" clip-path="url(#c)"/>')
            source.write_text(original)
            with self.assertRaises(ValueError):main(['--svg',str(source),'--output',str(output)])
            self.assertEqual(source.read_text(),original);self.assertEqual(list(directory.iterdir()),[source])
            source.write_text(original.replace(' stroke="red"',''))
            real_link=os.link;published=[]
            def failing_link(first,second):
                if published:raise OSError('publish failure')
                real_link(first,second);published.append(second)
            with patch('compile_svg.os.link',side_effect=failing_link):
                with self.assertRaises(OSError):main(['--svg',str(source),'--output',str(output)])
            self.assertEqual(list(directory.iterdir()),[source])
            with self.assertRaisesRegex(ValueError,'budget'):
                main(['--svg',str(source),'--output',str(output),'--clip-max-points','4'])
            self.assertEqual(list(directory.iterdir()),[source])
            main(['--svg',str(source),'--output',str(output),'--clip-tolerance','.02'])
            self.assertTrue(output.is_file());self.assertTrue(output.with_suffix('.scene.json').is_file())

    def test_cli_rollback_preserves_concurrent_published_sidecar_changes(self):
        source_text=svg('<defs><clipPath id="c"><rect width="50" height="50"/></clipPath></defs>'
            '<rect width="100" height="100" clip-path="url(#c)"/>')
        for replacement in (False,True):
            with self.subTest(replacement=replacement),tempfile.TemporaryDirectory() as directory:
                directory=Path(directory);source=directory/'in.svg';output=directory/'out.pptx'
                source.write_text(source_text);sidecar=output.with_suffix('.scene.json')
                real_link=os.link;published=[]
                def racing_link(first,second):
                    if not published:
                        real_link(first,second);published.append(second)
                        return
                    if replacement:sidecar.unlink()
                    sidecar.write_text('USER CONCURRENT CONTENT')
                    raise OSError('forced second publication failure')
                with patch('compile_svg.os.link',side_effect=racing_link):
                    with self.assertRaises(OSError):main(['--svg',str(source),'--output',str(output)])
                self.assertEqual(sidecar.read_text(),'USER CONCURRENT CONTENT')
                self.assertEqual(source.read_text(),source_text)
                self.assertFalse(output.exists())
                self.assertEqual(set(directory.iterdir()),{source,sidecar})

    def test_cli_detects_changed_sidecar_after_successful_publication_links(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory);source=directory/'in.svg';output=directory/'out.pptx'
            source.write_text(svg('<defs><clipPath id="c"><rect width="50" height="50"/></clipPath></defs>'
                '<rect width="100" height="100" clip-path="url(#c)"/>'))
            sidecar=output.with_suffix('.scene.json');real_link=os.link
            def racing_link(first,second):
                real_link(first,second)
                if Path(second)==output:sidecar.write_text('USER CONCURRENT CONTENT')
            with patch('compile_svg.os.link',side_effect=racing_link):
                with self.assertRaisesRegex(ValueError,'changed during publication'):
                    main(['--svg',str(source),'--output',str(output)])
            self.assertEqual(sidecar.read_text(),'USER CONCURRENT CONTENT')
            self.assertFalse(output.exists())
            self.assertEqual(set(directory.iterdir()),{source,sidecar})

    def test_three_scientific_cases_two_variants_and_independent_native_oracle(self):
        root=Path(__file__).resolve().parents[1]
        sys.path.insert(0,str(root/'examples'))
        from svg_clip_oracle import compare,persisted_objects
        scene=import_svg((root/'examples/svg/clip-science.svg').read_bytes(),
                         clip_options=ClipOptions(tolerance=.025))
        compiled=SceneCompiler().compile(scene);records=compare(scene,compiled,.025)
        self.assertEqual(len(records),26);self.assertEqual(len({r['variant'] for r in records}),6)
        self.assertEqual(sum(n['metadata']['svg_clip']['holes'] for n in leaves(scene)),4)
        self.assertEqual(len(scene['metadata']['clipping']['omissions']),2)
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'case.pptx';compiled.canvas.save(target)
            report=audit(target,require_native=True)
            self.assertEqual(report['errors'],[]);self.assertEqual(report['warnings'],[])
            self.assertEqual(records,compare(scene,persisted_objects(target),.025))
        # Same input and fixed budgets produce stable IDs, coordinates and provenance.
        self.assertEqual(scene,import_svg((root/'examples/svg/clip-science.svg').read_bytes(),
                         clip_options=ClipOptions(tolerance=.025)))


class SvgClipValidationTests(unittest.TestCase):
    def test_bad_and_hidden_references_unsupported_and_cycles(self):
        bad=[('<rect width="10" height="10" clip-path="url(file.svg#c)"/>','local'),
             ('<defs><g id="hidden" clip-path="url(#missing)"><rect width="5" height="5"/></g></defs>','missing clipPath'),
             ('<defs><clipPath id="c" clip-path="url(#c)"/></defs>','circular'),
             ('<defs><clipPath id="a" clip-path="url(#b)"/><clipPath id="b" clip-path="url(#a)"/></defs>','circular'),
             ('<defs><rect id="p" width="5" height="5" clip-path="url(#c)"/>'
              '<clipPath id="c"><use href="#p"/></clipPath></defs>','circular'),
             ('<defs><g id="g"><rect width="5" height="5"/></g><clipPath id="c"><use href="#g"/></clipPath></defs>','directly'),
             ('<defs><clipPath id="c"><g><rect width="5" height="5"/></g></clipPath></defs>','children'),
             ('<defs><clipPath id="c"><text>no</text></clipPath></defs>','unsupported'),
             ('<defs><clipPath id="c" clipPathUnits="viewport"/></defs>','clipPathUnits'),
             ('<defs><clipPath id="c"/><clipPath id="c"/></defs>','duplicate'),
             ('<rect width="20" height="20" clip-path="inherit"/>','inherit'),
             ('<rect width="20" height="20" style="clip-rule:bad"/>','clip-rule')]
        for content,message in bad:
            with self.subTest(content=content),self.assertRaisesRegex(ValueError,message):
                import_svg(svg(content+'<rect x="200" width="20" height="20"/>'))

    def test_options_and_pure_color_legacy(self):
        for args in ({'tolerance':float('nan')},{'min_feature':0},{'max_points':True},{'max_instances':2001}):
            with self.assertRaises(ValueError):ClipOptions(**args)
        scene=import_svg(svg('<rect width="20" height="20" fill="rgb(10,20,30)"/>'))
        self.assertNotIn('clipping',scene['metadata']);self.assertEqual(leaves(scene)[0]['type'],'svg_path')

    def test_unclipped_import_does_not_require_geometry_backend(self):
        with patch('planar_geometry._backend',side_effect=RuntimeError('geometry backend unavailable')):
            import_svg(svg('<rect width="20" height="20"/>'))
            with self.assertRaisesRegex(RuntimeError,'geometry backend unavailable'):
                import_svg(svg('<defs><clipPath id="c"><rect width="20" height="20"/></clipPath></defs>'
                    '<rect width="50" height="50" clip-path="url(#c)"/>'))

    def test_hidden_reference_depth_and_empty_foreign_target(self):
        definitions=''.join('<clipPath id="c'+str(i)+'"'+
            (' clip-path="url(#c'+str(i-1)+')"' if i else '')+'/>' for i in range(5))
        with self.assertRaisesRegex(ValueError,'depth budget'):
            import_svg(svg('<defs>'+definitions+'</defs><rect width="20" height="20"/>'),max_depth=4)
        with self.assertRaisesRegex(ValueError,'missing clipPath'):
            import_svg(svg('<defs><rect id="c" width="20" height="20"/></defs>'
                '<rect width="50" height="50" clip-path="url(#c)"/>'))


if __name__=='__main__':unittest.main()
