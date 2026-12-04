# SPDX-License-Identifier: MIT
"""Synthetic raster controls validate the exported-image measurement itself."""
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


@unittest.skipUnless(HAS_GEOMETRY,'native seam profile masks require optional Shapely')
class RenderedSeamMeasurementTests(unittest.TestCase):
    def fixture(self,folder,shift=0,inset=0,label='Fixed parameters',t_junction=False):
        from pptx_primitives import Canvas
        from PIL import Image
        import numpy as np
        canvas=Canvas(100,100)
        def rectangle(name,x0,y0,x1,y1):
            canvas.path(name,(('M',x0,y0),('L',x1,y0),('L',x1,y1),('L',x0,y1),('Z',)),'789EAE')
        rectangle('Body / lateral-underlay 0',10+shift,10,90+shift,90)
        rectangle('Body / shared-field-left 1',10+shift+inset,10+inset,50+shift,90-inset)
        if t_junction:
            rectangle('Body / shared-field-right-top 2',50+shift,10,90+shift,50)
            rectangle('Body / shared-field-right-bottom 3',50+shift,50,90+shift,90)
        else:rectangle('Body / shared-field-right 2',50+shift,10+inset,90+shift-inset,90-inset)
        canvas.text('Parameters',label,1,1,80,6,4)
        path=folder/f'shape-{shift}-{inset}-{label}-{t_junction}.pptx';canvas.save(path)
        clean=np.zeros((100,100,3),dtype=np.uint8)
        for x in range(100):clean[:,x]=110+x//2
        dirty=clean.copy();dirty[:,49:51]=40
        Image.fromarray(clean).save(folder/'clean.png');Image.fromarray(dirty).save(folder/'seam.png')
        return path

    def test_isolated_native_edge_profiles_detect_inserted_raster_seam(self):
        from measure_shared_color_pixels import compare
        with TemporaryDirectory() as temp:
            folder=Path(temp);pptx=self.fixture(folder)
            record=compare(pptx,pptx,folder/'seam.png',folder/'clean.png')
            self.assertEqual(record['partition_edges_A'],1)
            self.assertGreater(record['isolated_sample_count'],0)
            self.assertGreater(record['A']['p95'],40)
            self.assertLess(record['B']['p95'],1)
            self.assertGreater(record['isolated_p95_reduction_fraction'],.95)
            same=compare(pptx,pptx,folder/'clean.png',folder/'clean.png')
            self.assertEqual(same['A'],same['B'])

    def test_same_page_size_does_not_hide_changed_outer_geometry(self):
        from measure_shared_color_pixels import compare
        with TemporaryDirectory() as temp:
            folder=Path(temp);a=self.fixture(folder);b=self.fixture(folder,1)
            with self.assertRaisesRegex(ValueError,'outer geometry'):
                compare(a,b,folder/'clean.png',folder/'clean.png')

    def test_same_underlay_does_not_admit_shrunken_fields_or_changed_text(self):
        from measure_shared_color_pixels import compare
        with TemporaryDirectory() as temp:
            folder=Path(temp);a=self.fixture(folder);smaller=self.fixture(folder,inset=10)
            with self.assertRaisesRegex(ValueError,'field coverage'):
                compare(a,smaller,folder/'seam.png',folder/'clean.png')
            changed=self.fixture(folder,label='Changed parameters')
            with self.assertRaisesRegex(ValueError,'non-target'):
                compare(a,changed,folder/'seam.png',folder/'clean.png')

    def test_t_junction_counts_long_split_boundary_and_detects_its_raster_seam(self):
        from measure_shared_color_pixels import compare
        from PIL import Image
        import numpy as np
        with TemporaryDirectory() as temp:
            folder=Path(temp);pptx=self.fixture(folder,t_junction=True)
            # A has only the shorter right-hand horizontal seam. B retains the
            # longer vertical seam that complete-endpoint matching used to omit.
            clean=np.asarray(Image.open(folder/'clean.png')).copy()
            horizontal=clean.copy();horizontal[49:51,50:90]=40
            vertical=clean.copy();vertical[10:90,49:51]=40
            Image.fromarray(horizontal).save(folder/'horizontal.png')
            Image.fromarray(vertical).save(folder/'vertical.png')
            record=compare(pptx,pptx,folder/'horizontal.png',folder/'vertical.png')
            self.assertGreaterEqual(record['partition_edges_A'],3)
            self.assertGreater(record['B']['p95'],40)
            self.assertLess(record['p95_reduction_fraction'],.2)


if __name__=='__main__':unittest.main()
