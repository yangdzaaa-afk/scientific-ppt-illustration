# SPDX-License-Identifier: MIT
from io import BytesIO
from pathlib import Path
from struct import unpack_from
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from build_chemdraw_ole import build, MOLECULES
from check_chemdraw import changes, inspect_presentation
from chemdraw_ole import add_chemdraw, inspect_storage, prepare_chemdraw
from chemdraw_preview import stroke_quad, stroke_segments
from chemdraw_storage import CDX_HEADER, drawing_storage

try:
    import olefile
    from rdkit import Chem
    supported = getattr(Chem, 'HasChemDrawCDXSupport', lambda: False)()
except ImportError:
    supported = False


class StorageTests(unittest.TestCase):
    def test_preview_stroke_keeps_bond_endpoints(self):
        quad = stroke_quad((10, 20), (30, 20), 2)
        self.assertEqual(quad, ((10, 22), (30, 22), (30, 18), (10, 18)))
        self.assertEqual(min(p[0] for p in quad), 10)
        self.assertEqual(max(p[0] for p in quad), 30)
        self.assertEqual(stroke_segments('M 1,2 L 3,4 M 5,6 L 7,8'),
                         [((1, 2), (3, 4)), ((5, 6), (7, 8))])

    def test_reject_wrapped_or_unbounded_sources(self):
        for data in (b'<CDXML/>', CDX_HEADER, CDX_HEADER + bytes(2**20)):
            with self.assertRaises(ValueError):
                drawing_storage(data)

    @unittest.skipUnless('olefile' in globals(), 'requires olefile')
    def test_allocation_transitions(self):
        for size in (63, 64, 65, 4095, 4096, 4097, 65537, 2**20):
            cdx = CDX_HEADER + bytes((k % 251 for k in range(size-len(CDX_HEADER))))
            with olefile.OleFileIO(BytesIO(drawing_storage(cdx)),
                                  raise_defects=olefile.DEFECT_INCORRECT) as obj:
                self.assertEqual(obj.root.clsid, '41BA6D21-A02E-11CE-8FD9-0020AFD1F20C')
                self.assertEqual(obj.openstream('CONTENTS').read(), cdx)
                self.assertIn(b'ChemDraw.Document.6.0\0', obj.openstream('\x01CompObj').read())
                self.assertEqual(len(obj.listdir()), 4)
                self.assertFalse(obj.parsing_issues)


@unittest.skipUnless(supported, 'requires ChemDraw-enabled RDKit and olefile')
class DrawingTests(unittest.TestCase):
    def test_six_independent_objects(self):
        data = build()
        ids = Presentation(BytesIO(data)).slides[0]._element.xpath('.//p:cNvPr/@id')
        self.assertEqual(len(ids), len(set(ids)))
        found = inspect_presentation(BytesIO(data))
        self.assertEqual([row['smiles'] for row in found.values()], [s for _, s in MOLECULES])
        self.assertEqual(len(set(row['preview_sha256'] for row in found.values())), 6)
        with ZipFile(BytesIO(data)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len([n for n in z.namelist() if n.startswith('ppt/embeddings/')]), 6)
            self.assertEqual(len([n for n in z.namelist() if n.startswith('ppt/media/')]), 6)
            for n in z.namelist():
                if n.endswith('.rels'):
                    self.assertNotIn(b'TargetMode="External"', z.read(n))
                if n.startswith('ppt/media/'):
                    self.assertTrue(n.endswith('.emf'))
                    emf = z.read(n)
                    size, count = unpack_from('<II', emf, 48)
                    self.assertEqual(size, len(emf))
                    cursor = 0
                    for _ in range(count):
                        kind, length = unpack_from('<II', emf, cursor)
                        self.assertIn(kind, {1, 5, 14, 19, 27, 37, 54, 59, 60, 61, 62})
                        self.assertGreaterEqual(length, 8)
                        cursor += length
                    self.assertEqual((kind, cursor), (14, size))

    def test_mini_and_regular_actual_drawings(self):
        for smiles in ('C'*110, 'C/C=C/C', 'C/C=C\\C', 'n1ccccc1'):
            plan = prepare_chemdraw(smiles)
            self.assertEqual(inspect_storage(plan.storage)['smiles'], plan.smiles)

    def test_fail_before_modifying_slide(self):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        before = slide._element.xml, tuple(slide.part.rels)
        for bad in ('', 'CCO name', 'C.C', '*C', '[CH3]', '[CH3:1]C', 'C'*129):
            with self.assertRaises(ValueError):
                add_chemdraw(slide, 'probe', bad, (5, 5, 100, 75))
        with patch('chemdraw_ole.cdx_identity', return_value='CC'):
            with self.assertRaisesRegex(ValueError, 'identity'):
                add_chemdraw(slide, 'probe', 'CO', (5, 5, 100, 75))
        self.assertEqual(before, (slide._element.xml, tuple(slide.part.rels)))

    def test_corrupted_control_stream(self):
        obj = prepare_chemdraw('CCO').storage
        with self.assertRaisesRegex(ValueError, 'CompObj'):
            inspect_storage(obj.replace(b'ChemDraw.Document', b'ChemDraw.Xocument'))

    def test_changed_structure_and_preview_reported_separately(self):
        def report(smiles):
            p = Presentation()
            slide = p.slides.add_slide(p.slide_layouts[6])
            add_chemdraw(slide, 'first', smiles, (30, 20, 100, 80))
            add_chemdraw(slide, 'second', 'CCO', (200, 20, 100, 80))
            buf = BytesIO()
            p.save(buf)
            return inspect_presentation(buf, edited=True)
        delta = changes(report('CCO'), report('CCN'))
        self.assertEqual(set(delta['1/first']), {'smiles', 'cdx_sha256', 'preview_sha256'})
        self.assertEqual(delta['1/second'], [])

    def test_alternate_content_and_conflicting_branches(self):
        from copy import deepcopy
        from lxml import etree
        from pptx.oxml.ns import qn
        prs = Presentation(BytesIO(build()))
        frame = prs.slides[0].shapes[0]._element
        ole = frame.xpath('.//p:oleObj')[0]
        ns = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
        alt = etree.Element(ns+'AlternateContent')
        ole.getparent().replace(ole, alt)
        other = deepcopy(ole)
        other.remove(other.find(qn('p:pic')))
        etree.SubElement(alt, ns+'Choice', Requires='v').append(other)
        etree.SubElement(alt, ns+'Fallback').append(ole)
        buf = BytesIO()
        prs.save(buf)
        self.assertEqual(len(inspect_presentation(buf)), 6)
        other.set(qn('r:id'), 'rId100')
        buf = BytesIO()
        prs.save(buf)
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            inspect_presentation(buf)
