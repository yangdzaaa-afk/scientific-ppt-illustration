# SPDX-License-Identifier: MIT
"""One SceneCompiler composes shared worlds, materials and complete routing ink."""
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
try:
    import shapely
    HAS_GEOMETRY=True
except ImportError:
    HAS_GEOMETRY=False


@unittest.skipUnless(HAS_GEOMETRY,'integrated region and route example requires optional Shapely')
class IntegratedFigureTests(unittest.TestCase):
    def build(self,inputs,folder):
        from build_integrated_scientific_figure import registry,build_scene,add_annotations,integration_oracle
        from scene_compiler import SceneCompiler
        compiler=SceneCompiler(registry())
        source=add_annotations(build_scene(inputs),compiler)
        prepared=compiler.prepare(source)[3]
        compiled=compiler.compile(source)
        path=folder/'figure.pptx';compiled.canvas.save(path)
        evidence=integration_oracle(path,inputs,source,prepared)
        return path,source,prepared,compiled,evidence

    def test_world_parameter_changes_reach_surface_material_sites_walls_and_routes(self):
        from build_integrated_scientific_figure import design_inputs
        inputs=design_inputs();other=deepcopy(inputs)
        other['tube'].update(length=6.6,radius_start=.55,radius_end=.72)
        other['platform']['half_length']=4.2;other['grain_pitch']=96
        other['camera'].update(azimuth=22,elevation=30)
        with TemporaryDirectory() as temp:
            base=Path(temp);a=base/'a';b=base/'b';a.mkdir();b.mkdir()
            first=self.build(inputs,a);second=self.build(other,b)
            self.assertNotEqual(first[1],second[1])
            for record in (first,second):
                path,source,nodes,compiled,evidence=record
                self.assertEqual(evidence['actual_curve_arrows_checked'],2)
                self.assertEqual(evidence['actual_labels_checked'],4)
                self.assertGreater(evidence['spatial_walls_checked'],0)
                self.assertLess(evidence['shared_world_support_native_error_px'],.003)
                self.assertLess(evidence['mapped_site_error_px'],.001)
                self.assertEqual(evidence['native_text_overlap'],'none')
                self.assertEqual(len([n for n in nodes if n.kind=='visual_region']),1)
                self.assertEqual(len([n for n in nodes if n.kind=='analytic_scaffold']),1)
                self.assertEqual(len([n for n in nodes if n.kind=='mesh_scene']),1)
                params=next(row for row in source['objects'] if row['id']=='annotations')['geometry']['forbidden']
                self.assertIn('frame-geometry-parameters',{row['id'] for row in params})
            a_nodes={n.identity:n for n in first[2]};b_nodes={n.identity:n for n in second[2]}
            self.assertNotEqual(a_nodes['support'].geometry.payload.region.polygons,b_nodes['support'].geometry.payload.region.polygons)
            self.assertNotEqual(a_nodes['scaffold'].geometry.payload.sites,b_nodes['scaffold'].geometry.payload.sites)

    def test_saved_output_oracle_rejects_moved_support_deleted_wall_or_end_cap(self):
        from build_integrated_scientific_figure import design_inputs,integration_oracle
        from pptx import Presentation
        inputs=design_inputs()
        with TemporaryDirectory() as temp:
            folder=Path(temp);path,source,nodes,compiled,_=self.build(inputs,folder)
            for mode in ('move-support','delete-wall','delete-cap','move-cap','move-underlay'):
                document=Presentation(path)
                if mode=='move-support':
                    shape=next(s for s in document.slides[0].shapes if s.name=='support')
                    shape.top+=10160
                else:
                    root='support-walls' if mode=='delete-wall' else 'scaffold'
                    parent=next(s for s in document.slides[0].shapes if s.name==root)
                    def leaves(shapes):
                        for item in shapes:
                            if hasattr(item,'shapes'):yield from leaves(item.shapes)
                            else:yield item
                    role='lateral-underlay' if mode=='move-underlay' else 'near-end-face'
                    leaf=next(s for s in leaves(parent.shapes) if mode=='delete-wall' or role in s.name)
                    if mode.startswith('move-'):leaf.top+=10160
                    else:leaf._element.getparent().remove(leaf._element)
                output=folder/(mode+'.pptx');document.save(output)
                with self.assertRaises((AssertionError,KeyError),msg=mode):
                    integration_oracle(output,inputs,source,nodes)


if __name__=='__main__':unittest.main()
