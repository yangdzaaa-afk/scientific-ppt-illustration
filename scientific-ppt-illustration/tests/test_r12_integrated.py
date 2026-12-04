# SPDX-License-Identifier: MIT
"""Real module composition/source contracts and saved-native negative probes."""
from dataclasses import asdict
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'),str(ROOT/'examples')]
HAS_SHAPELY = importlib.util.find_spec('shapely') is not None


class ImportProtocol(unittest.TestCase):
    def test_example_entry_points_import_without_geometry_execution(self):
        import r12_integrated_cases
        import build_r12_integrated_benchmark
        self.assertEqual(len(r12_integrated_cases.cases()),2)
        self.assertTrue(callable(build_r12_integrated_benchmark.build))


@unittest.skipUnless(HAS_SHAPELY,'installed optional geometry interpreter required')
class IntegratedNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from r12_integrated_cases import cases,prepare_world,prepare_structure,annotations
        from build_r12_integrated_benchmark import draw_page
        from pptx_primitives import Canvas
        cls.temporary = tempfile.TemporaryDirectory(); cls.directory = Path(cls.temporary.name)
        cls.prepared = []
        for case in cases():
            world = prepare_world(case); structure = prepare_structure(case)
            scene,node,registry,face = annotations(case,world,structure)
            canvas = Canvas(1400,850); draw_page(canvas,case,world,structure,node,registry)
            path = cls.directory/(case['id']+'.pptx'); canvas.save(path)
            cls.prepared.append((case,world,structure,node,path))

    @classmethod
    def tearDownClass(cls): cls.temporary.cleanup()

    def test_source_world_mesh_shadow_and_continuous_adapters(self):
        for case,world,structure,node,path in self.prepared:
            with self.subTest(case=case['id']):
                hollow = world['hollow']
                self.assertEqual(asdict(hollow.geometry.mesh),world['source']['hollow_shadow_mesh'])
                self.assertEqual(asdict(world['feed_mesh']),world['source']['feed_shadow_mesh'])
                self.assertEqual(world['sweep'].options.mode,'interior-cover')
                self.assertEqual(len({row[1] for row in hollow.source.stations}),1)
                self.assertEqual(len({row[2] for row in hollow.source.stations[1:]}),1)
                self.assertEqual(hollow.source.center[1]+hollow.source.stations[0][0],0.)
                self.assertEqual(len(case['holes_uv']),1)
                self.assertTrue(all(edge.band for edge in node.geometry.payload.edges))

    def test_hoh_source_retained_independent_view_and_full_band_source_identities(self):
        from structure_data import read_xyz
        original = read_xyz(ROOT/'examples/data/r11-water.xyz',bonds_path=ROOT/'examples/data/r11-water-bonds.json',length_unit='angstrom')
        for case,world,structure,node,path in self.prepared:
            self.assertEqual(tuple((a.element,a.position) for a in structure['plan'].structure.atoms),
                tuple((a.element,a.position) for a in original.atoms))
            self.assertEqual(tuple((b.a,b.b,b.order) for b in structure['plan'].structure.bonds),
                tuple((b.a,b.b,b.order) for b in original.bonds))
            self.assertEqual(len(structure['plan'].cylinders),2)
            self.assertIn('Independent local angstrom',structure['record']['scope'])
            edge = node.geometry.payload.edges[0]
            self.assertEqual(edge.source_id,'world:bent-feed')
            self.assertEqual(edge.target_id,world['hollow'].source.source_id)
            self.assertGreater(max(edge.band.widths),min(edge.band.widths)*1.5)
            self.assertIn('label:parameters',{o.source_id for o in edge.band.spec.obstacles})

    def test_both_saved_pages_have_all_component_and_full_ink_oracles(self):
        from build_r12_integrated_benchmark import independent_figure_oracle,component_oracles
        from audit_pptx import audit
        for case,world,structure,node,path in self.prepared:
            with self.subTest(case=case['id']):
                figure = independent_figure_oracle(path,case,world,structure,node.geometry.payload)
                modules = component_oracles(path,case,world,structure,node.geometry.payload)
                self.assertEqual(figure['shadow_receiver_or_hole_leakage_px2'],0.)
                self.assertEqual(figure['text_body_intersections'],0)
                self.assertEqual(figure['leader_body_text_band_intersections'],0)
                self.assertGreater(figure['whole_band_body_gap_px'],5.)
                self.assertGreater(figure['whole_band_text_gap_px'],3.)
                self.assertEqual(modules['cylinder_bonds']['wrong_samples'],0)
                self.assertTrue(modules['curved_field']['objects'][0]['original_native_outer_contour_equal'])
                report = audit(path,require_native=True)
                self.assertEqual((report['errors'],report['warnings'],report['media_files']),([],[],[]))

    def test_saved_text_tamper_and_complete_band_move_are_independently_detected(self):
        from pptx import Presentation
        from pptx_primitives import U
        from build_r12_integrated_benchmark import independent_figure_oracle
        case,world,structure,node,path = self.prepared[0]
        presentation = Presentation(path)
        annotations = next(s for s in presentation.slides[0].shapes if s.name=='Annotations')
        labels = next(s for s in annotations.shapes if s.name=='Annotations/labels')
        parameter = next(s for s in labels.shapes if s.name.endswith('label:parameters'))
        parameter.text = 'Invented parameter'
        changed = self.directory/'tampered-text.pptx'; presentation.save(changed)
        with self.assertRaisesRegex(AssertionError,'text/source/parameters'):
            independent_figure_oracle(changed,case,world,structure,node.geometry.payload)
        presentation = Presentation(path)
        annotations = next(s for s in presentation.slides[0].shapes if s.name=='Annotations')
        band = next(s for s in annotations.shapes if s.name.endswith('/band'))
        band.left = round(665*U); band.top = round(445*U)
        changed = self.directory/'tampered-band.pptx'; presentation.save(changed)
        with self.assertRaisesRegex(AssertionError,'arrow clearance'):
            independent_figure_oracle(changed,case,world,structure,node.geometry.payload)


if __name__=='__main__': unittest.main()
