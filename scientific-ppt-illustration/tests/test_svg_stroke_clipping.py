# SPDX-License-Identifier: MIT
"""Native stroke entities: independent geometry, paint order and transactional bounds."""
import importlib.util
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
sys.path.insert(0,str(ROOT/'examples'))
from svg_import import import_svg
from svg_clip import ClipOptions
from scene_compiler import SceneCompiler
from compile_svg import main,_file_identity,_matches_identity
from svg_clip_oracle import decode_shape,descendants,persisted_objects

HAS_GEOMETRY=importlib.util.find_spec('shapely') is not None


def document(subject,clip='<rect x="-100" y="-100" width="500" height="500"/>',extra=''):
    return ('<svg width="400" height="300"><defs><clipPath id="c">'+clip+'</clipPath>'+extra+
            '</defs>'+subject+'</svg>')


def stroke(path,attrs='',fill='none'):
    return '<path id="source" d="'+path+'" fill="'+fill+'" stroke="red" clip-path="url(#c)" '+attrs+'/>'


@unittest.skipUnless(HAS_GEOMETRY,'optional geometry backend')
class StrokeClippingTests(unittest.TestCase):
    def native(self,source,**kwargs):
        scene=import_svg(source,**kwargs);compiled=SceneCompiler().compile(scene)
        nodes=list(descendants(scene['objects'][0]))
        geometries=[decode_shape(compiled.objects[node['id']]) for node in nodes]
        return scene,compiled,nodes,geometries

    def test_line_caps_against_analytic_area_and_extents(self):
        for cap,area,box in (('butt',800,(20,45,100,55)),('square',900,(15,45,105,55)),
                             ('round',800+25*math.pi,(15,45,105,55))):
            with self.subTest(cap=cap):
                scene,_,nodes,geometries=self.native(document(stroke('M20 50H100',
                    'stroke-width="10" stroke-linecap="'+cap+'" stroke-linejoin="bevel"')))
                self.assertAlmostEqual(geometries[0].area,area,delta=1.1)
                for a,b in zip(geometries[0].bounds,box):self.assertAlmostEqual(a,b,delta=.001)
                self.assertIsNone(nodes[0]['style']['stroke']);self.assertEqual(nodes[0]['style']['fill'],'FF0000')

    def test_elbow_joins_and_finite_miter_fallback(self):
        # Two orthogonal rectangles overlap by 25; bevel adds 12.5,
        # miter adds 25, round adds one quarter disk.
        for join,area in (('bevel',987.5),('miter',1000),('round',975+25*math.pi/4)):
            _,_,nodes,geometries=self.native(document(stroke('M20 70H70V20',
                'stroke-width="10" stroke-linejoin="'+join+'"')))
            self.assertAlmostEqual(geometries[0].area,area,delta=.3)
            evidence=nodes[0]['metadata']['stroke_outline']
            self.assertIsNone(evidence['pre_boolean_round_sweep_bound_after_affine'])
        _,_,nodes,geometries=self.native(document(stroke('M20 70H70V20',
            'stroke-width="10" stroke-linejoin="miter" stroke-miterlimit="1"')))
        self.assertAlmostEqual(geometries[0].area,987.5,delta=.001)
        record=nodes[0]['metadata']['svg_clip']['region_provenance'][0]
        self.assertEqual(dict(record['parameters'])['bevel_fallbacks'],1)

    def test_nonuniform_shear_reflection_area_not_average_width(self):
        from shapely.geometry import box
        from shapely.affinity import affine_transform
        for matrix in ('matrix(2 .3 .6 1 5 7)','matrix(-2 .3 .6 1 230 7)'):
            source=document(stroke('M20 50H100','stroke-width="10" transform="'+matrix+'"'))
            _,_,nodes,geometries=self.native(source)
            a=-2 if '-2' in matrix else 2;tx=230 if a<0 else 5
            expected=affine_transform(box(20,45,100,55),(a,.6,.3,1,tx,7))
            self.assertLess(expected.symmetric_difference(geometries[0]).area,.02)
            evidence=nodes[0]['metadata']['stroke_outline']
            self.assertEqual(evidence['local_width'],10)
            self.assertLessEqual(evidence['measured_centerline_bound_after_affine'],.05)
            self.assertLess(evidence['local_centerline_tolerance'],.05)

    def test_fill_then_stroke_independent_alpha_source_identity(self):
        source=document('<g color="#248" stroke="currentColor" stroke-width="10" stroke-opacity=".5"'
            ' stroke-linejoin="bevel"><rect id="plate" x="20" y="20" width="80" height="60"'
            ' fill="rgba(255,0,0,.4)" style="stroke:rgba(0,0,255,.6);fill-opacity:.5" clip-path="url(#c)"/></g>')
        scene,compiled,nodes,geometries=self.native(source)
        group=scene['objects'][0]['children'][0]['children'][0]
        self.assertEqual([n['metadata']['paint_role'] for n in nodes],['fill','stroke'])
        self.assertEqual([n['id'] for n in nodes],[group['id']+'_fill',group['id']+'_stroke'])
        self.assertEqual([n['style']['fill'] for n in nodes],[['FF0000',20],['0000FF',30]])
        self.assertEqual([n['metadata']['source_id'] for n in nodes],['plate','plate'])
        self.assertTrue(all(n['metadata']['semantic_source_scene_id']==group['id'] for n in nodes))
        self.assertEqual([s.name for s in compiled.objects[group['id']].shapes],[n['id'] for n in nodes])
        self.assertGreater(geometries[0].intersection(geometries[1]).area,0)
        for n,alpha in zip(nodes,(20000,30000)):
            shape=compiled.objects[n['id']]
            self.assertEqual(shape._element.xpath('.//a:solidFill/a:srgbClr/a:alpha')[0].get('val'),str(alpha))
            self.assertFalse(shape._element.xpath('.//a:ln/a:solidFill'))

    def test_inherited_defaults_inline_override_and_invisible_stroke_legacy(self):
        scene,_,nodes,_=self.native(document(stroke('M20 20H80','')))
        evidence=nodes[0]['metadata']['stroke_outline'];self.assertEqual(evidence['local_width'],1)
        params=dict(nodes[0]['metadata']['svg_clip']['region_provenance'][0]['parameters'])
        self.assertEqual((params['cap'],params['join'],params['miter_limit']),('butt','miter',4))
        source=document('<g stroke="red" stroke-width="8" stroke-linecap="square" stroke-linejoin="bevel">'
            '<path d="M20 50H100" fill="none" style="stroke-width:12;stroke-linecap:round" clip-path="url(#c)"/></g>')
        _,_,nodes,_=self.native(source)
        p=dict(nodes[0]['metadata']['svg_clip']['region_provenance'][0]['parameters'])
        self.assertEqual((p['width'],p['cap'],p['join']),(12,'round','bevel'))
        for attr in ('stroke-opacity="0"','stroke-width="0"','stroke="transparent"'):
            # Valid transparent stroke does not trigger outlining and keeps old fill ID.
            source=document('<rect width="80" height="80" stroke="red" '+attr+' clip-path="url(#c)"/>')
            if attr.startswith('stroke='):source=source.replace(' stroke="red"','')
            scene=import_svg(source)
            leaf=list(descendants(scene['objects'][0]))[0]
            self.assertNotIn('paint_role',leaf['metadata']);self.assertEqual(leaf['type'],'path')

    def test_closed_stroke_hole_multiple_open_subpaths_and_islands(self):
        _,_,nodes,geometries=self.native(document(stroke('M20 20H100V80H20Z','stroke-width="10"')))
        self.assertEqual(len(geometries[0].interiors),1)
        self.assertAlmostEqual(geometries[0].area,2800,delta=.01)
        _,_,nodes,geometries=self.native(document(stroke('M20 30H100 M20 70H100','stroke-width="10"')))
        self.assertEqual(len(geometries[0].geoms),2)
        self.assertEqual(nodes[0]['metadata']['svg_clip']['islands'],2)
        _,_,nodes,geometries=self.native(document(stroke('M10 50H150','stroke-width="10"'),
            '<rect x="20" width="30" height="100"/><rect x="80" width="30" height="100"/>'))
        self.assertEqual(len(geometries[0].geoms),2)
        self.assertAlmostEqual(geometries[0].area,600,delta=.001)

    def test_bbox_excludes_stroke_and_uses_original_group_geometry(self):
        source=('<svg width="400" height="300"><defs><clipPath id="c" clipPathUnits="objectBoundingBox">'
            '<rect width=".5" height="1"/></clipPath><rect id="p" width="100" height="80"/></defs>'
            '<g clip-path="url(#c)" transform="translate(20 30) scale(2 1)">'
            '<use href="#p" stroke="blue" stroke-width="20"/></g></svg>')
        scene,_,nodes,geometries=self.native(source)
        self.assertAlmostEqual(geometries[0].area,8000,delta=.01)
        self.assertAlmostEqual(geometries[1].area,3200,delta=.01)
        self.assertEqual(nodes[1]['metadata']['svg_clip']['original_geometric_bounds'],[20,30,220,110])
        self.assertEqual(geometries[1].bounds,(20,30,120,110))

    def test_nested_use_xy_clip_and_source_instance_paths(self):
        source=document('<use id="a" href="#g" x="20" y="30" clip-path="url(#c)"/>'
            '<use id="b" href="#g" x="140" y="30" clip-path="url(#c)"/>',
            '<rect x="10" y="0" width="50" height="100"/>',
            '<g id="g" transform="translate(3 4)"><path id="trace" d="M0 40H100" fill="none"'
            ' stroke="red" stroke-width="10"/></g>')
        scene,_,nodes,geometries=self.native(source)
        self.assertEqual(len(nodes),2)
        self.assertAlmostEqual(geometries[0].area,500,delta=.01)
        self.assertEqual(geometries[0].bounds,(30,69,80,79))
        self.assertEqual(geometries[1].bounds,(150,69,200,79))
        self.assertNotEqual(nodes[0]['metadata']['instance_path'],nodes[1]['metadata']['instance_path'])

    def test_empty_roles_keep_surviving_counterpart_and_reasons(self):
        # Clip center: stroke ring disappears but filled interior remains.
        scene,_,nodes,_=self.native(document(stroke('M20 20H100V100H20Z','stroke-width="10"',fill='blue'),
            '<rect x="40" y="40" width="30" height="30"/>'))
        self.assertEqual([n['metadata']['paint_role'] for n in nodes],['fill'])
        self.assertEqual(scene['metadata']['clipping']['omissions'][0]['reason'],'empty stroke clip intersection')
        # Outside the original fill: only the expanded stroke survives.
        scene,_,nodes,_=self.native(document(stroke('M20 20H100V100H20Z','stroke-width="10"',fill='blue'),
            '<rect x="17" y="40" width="2" height="30"/>'))
        self.assertEqual([n['metadata']['paint_role'] for n in nodes],['stroke'])
        self.assertEqual(scene['metadata']['clipping']['omissions'][0]['reason'],'empty fill clip intersection')
        with self.assertRaisesRegex(ValueError,'no drawable'):
            import_svg(document(stroke('M20 50H100'),'<rect x="250" y="200" width="30" height="30"/>'))

    def test_invalid_fills_not_accepted_via_stroke_and_degenerate_strokes(self):
        for path in ('M20 20H80V80','M20 20L80 80L20 80L80 20Z'):
            for fill in ('blue','transparent'):
                with self.assertRaises(ValueError):import_svg(document(stroke(path,fill=fill)))
        _,_,nodes,_=self.native(document(stroke('M20 20H80V80H20Z',fill='transparent')))
        self.assertEqual(nodes[0]['metadata']['paint_role'],'fill')
        self.assertEqual(nodes[0]['style']['fill'],['000000',0])
        for path in ('M20 20','M20 20L20 20','M20 20Z'):
            with self.assertRaisesRegex(ValueError,'degenerate stroke'):
                import_svg(document(stroke(path,'stroke-linecap="round"')))
        for matrix in ('scale(0 1)','scale(1 1e-9)'):
            with self.assertRaisesRegex(ValueError,'invertible|ill-conditioned'):
                import_svg(document(stroke('M20 50H100','transform="'+matrix+'"')))

    def test_conservative_native_collapse_regression_and_subpixel_width(self):
        # Valid smooth geometry may still produce nearly coincident vertices in
        # the current primitive-union outline. No silent simplification/repair.
        source=document(stroke('M20 20C20 100 100 100 100 20',
            'stroke-width="8" stroke-linejoin="round" stroke-linecap="round"'))
        with self.assertRaisesRegex(ValueError,'native precision|minimum feature'):
            import_svg(source)
        with self.assertRaisesRegex(ValueError,'viewport'):
            import_svg(document(stroke('M20 50H100','stroke-width=".00001"')))

    def test_dense_independent_world_outlines_three_classes_two_variants(self):
        from svg_stroke_oracle import compare
        raw=(ROOT/'examples/svg/stroke-clip-science.svg').read_bytes()
        options=ClipOptions(tolerance=.4,stroke_round_tolerance=.4)
        scene=import_svg(raw,clip_options=options);compiled=SceneCompiler().compile(scene)
        records=compare(scene,compiled)
        self.assertEqual(len(records),8);self.assertEqual(len({row['variant'] for row in records}),6)
        self.assertLess(max(row['hausdorff_distance'] for row in records),.3)
        self.assertTrue(any(row['islands_holes']==[1,1] for row in records))
        self.assertTrue(any(row['islands_holes']==[2,0] for row in records))
        cost=scene['metadata']['clipping']['cost']
        self.assertEqual(cost['paint_entities'],8);self.assertEqual(cost['round_vertices'],1608)
        self.assertEqual(cost['stroke_primitive_vertices'],2204)
        self.assertEqual(scene,import_svg(raw,clip_options=options))
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'native.pptx';compiled.canvas.save(target)
            self.assertEqual(records,compare(scene,persisted_objects(target)))
            from audit_pptx import audit
            report=audit(target,require_native=True)
            self.assertEqual(report['errors'],[]);self.assertEqual(report['warnings'],[])

    def test_stroke_at_root_clip_and_expanded_scene_budget(self):
        source='<svg width="400" height="300" clip-path="url(#c)"><defs><clipPath id="c">'
        source+='<rect width="200" height="200"/></clipPath></defs>'
        source+='<path d="M20 20H100" stroke="red" fill="none" transform="scale(1.5 .8)"/></svg>'
        scene=import_svg(source)
        self.assertEqual(list(descendants(scene['objects'][0]))[0]['metadata']['paint_role'],'stroke')
        repeated=document(''.join('<use href="#p" x="'+str(i*20)+'" clip-path="url(#c)"/>' for i in range(8)),
            extra='<rect id="p" width="10" height="10" stroke="red"/>')
        with self.assertRaisesRegex(ValueError,'node budget'):
            import_svg(repeated,max_elements=30)

    def test_all_new_cost_limits_and_round_tolerance_failure(self):
        source=document(stroke('M20 20C20 100 100 100 100 20',
            'stroke-width="10" stroke-linecap="round" stroke-linejoin="round"'))
        for options in (ClipOptions(max_round_vertices=3),ClipOptions(max_transformed_vertices=3),
                        ClipOptions(stroke_round_tolerance=1e-15),ClipOptions(max_points=10),
                        ClipOptions(max_subdivisions=1)):
            with self.subTest(options=options),self.assertRaisesRegex(ValueError,'budget'):
                import_svg(source,clip_options=options)
        with self.assertRaisesRegex(ValueError,'boolean_operations'):
            import_svg(document(stroke('M20 20H100','stroke-width="8"'),
                '<rect width="100" height="100"/><rect x="50" width="100" height="100"/>'),
                clip_options=ClipOptions(max_boolean_operations=1))
        with self.assertRaisesRegex(ValueError,'paint_entities'):
            import_svg(document(stroke('M20 20H100V100H20Z','stroke-width="10"',fill='blue')),
                clip_options=ClipOptions(max_paint_entities=1))

    def test_transaction_failure_and_concurrent_replacement_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory);source=folder/'in.svg';target=folder/'out.pptx';sidecar=target.with_suffix('.scene.json')
            source.write_text(document(stroke('M20 20H100','stroke-width="8" stroke-linecap="round"')))
            with self.assertRaises(ValueError):main(['--svg',str(source),'--output',str(target),'--clip-max-round-vertices','3'])
            self.assertEqual(set(folder.iterdir()),{source})
            import os
            real_link=os.link
            def concurrent(first,second):
                if Path(second)==target:
                    sidecar.unlink();sidecar.write_text('user replacement')
                    raise OSError('second publication fails')
                return real_link(first,second)
            with patch('compile_svg.os.link',side_effect=concurrent),self.assertRaises(OSError):
                main(['--svg',str(source),'--output',str(target)])
            self.assertEqual(sidecar.read_text(),'user replacement');self.assertFalse(target.exists())
            sidecar.unlink()
            main(['--svg',str(source),'--output',str(target),'--stroke-round-tolerance','.02'])
            self.assertTrue(target.is_file());self.assertTrue(sidecar.is_file())


class StrokeValidationTests(unittest.TestCase):
    def test_identity_read_access_time_does_not_imply_user_content_change(self):
        import hashlib
        import os
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'staged.bin';path.write_bytes(b'preserved content')
            snapshot=path.stat()
            os.utime(path,ns=(snapshot.st_atime_ns-86400*1000000000,snapshot.st_mtime_ns))
            real_identity=_file_identity(path)
            self.assertEqual(real_identity[2],hashlib.sha256(b'preserved content').hexdigest())
            info=path.stat();names=('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns','st_atime_ns')
            before=SimpleNamespace(**{name:getattr(info,name) for name in names})
            after=SimpleNamespace(**{**vars(before),'st_atime_ns':before.st_atime_ns+1000000000})
            with patch.object(Path,'lstat',side_effect=[before,after]):
                identity=_file_identity(path)
            self.assertEqual(identity,(info.st_dev,info.st_ino,hashlib.sha256(b'preserved content').hexdigest()))
            for name in ('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns'):
                changed=SimpleNamespace(**{**vars(before),name:getattr(before,name)+1})
                with patch.object(Path,'lstat',side_effect=[before,changed]):
                    with self.subTest(field=name),self.assertRaisesRegex(ValueError,'changed during publication'):
                        _file_identity(path)
            path.write_bytes(b'changed-content!!')
            self.assertFalse(_matches_identity(path,real_identity))

    def test_unsupported_styles_reject_before_geometry_or_compile(self):
        for attr in ('stroke-dasharray="2 2"','stroke-dashoffset="1"','marker-end="url(#m)"',
            'vector-effect="non-scaling-stroke"','paint-order="stroke fill"','stroke="context-stroke"',
            'style="stroke-dasharray:2 2"','stroke-width="NaN"','stroke-miterlimit="inf"'):
            source=document('<path d="M20 20H100" fill="none" stroke="red" '+attr+' clip-path="url(#c)"/>')
            if attr.startswith('stroke='):source=source.replace(' stroke="red"','')
            with patch('svg_clip.stroke_path',side_effect=AssertionError('must reject before geometry')):
                with self.subTest(attr=attr),self.assertRaises(ValueError):import_svg(source)

    def test_options_types_and_gradient_guards(self):
        for kwargs in ({'stroke_round_tolerance':True},{'stroke_round_tolerance':float('inf')},
            {'max_round_vertices':False},{'max_paint_entities':0},{'max_transformed_vertices':1.5}):
            with self.assertRaises(ValueError):ClipOptions(**kwargs)
        gradient='<linearGradient id="p"><stop offset="0" stop-color="black"/><stop offset="1" stop-color="white"/></linearGradient>'
        for paint in ('stroke','fill'):
            source=document('<rect width="80" height="80" '+paint+'="url(#p)" clip-path="url(#c)"/>',extra=gradient)
            for mode in ('strict','native-approximation'):
                with self.assertRaises(ValueError):import_svg(source,gradient_mode=mode)

    def test_unclipped_schema_fixture_and_no_geometry_dependency(self):
        source='<svg width="400" height="300"><path id="p" d="M20 20H100" fill="none" stroke="blue" transform="scale(2)"/></svg>'
        with patch('svg_clip.stroke_path',side_effect=AssertionError('unclipped stroke must stay native')):
            scene=import_svg(source)
        node=scene['objects'][0]['children'][0]
        self.assertEqual(node['id'],'svg_2');self.assertEqual(node['type'],'svg_path')
        self.assertEqual(node['metadata'],{'source_tag':'path','source_id':'p'})
        self.assertEqual(node['style']['line_width'],2)
        self.assertNotIn('clipping',scene['metadata'])


if __name__=='__main__':unittest.main()
