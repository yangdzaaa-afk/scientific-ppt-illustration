# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from lxml import etree as ET
from pptx.util import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import Canvas
from audit_pptx import audit
from native_scripts import A, W, M, SPACE, check_document, normalize_runs


class NativeScripts(unittest.TestCase):
    def test_formula_nominal_size_and_charge(self):
        c = Canvas()
        box = c.formula_text('ion', 'SO_4^{2-}', 10, 10, 120, 40, size=18)
        runs = box.text_frame.paragraphs[0].runs
        self.assertEqual([r.font.size for r in runs], [Pt(18)]*3)
        self.assertEqual(box._element.xpath('.//a:rPr/@baseline'), ['-25000', '30000'])

    def test_shared_text_path(self):
        c = Canvas()
        box = c.text('units', '¹³CO₂   jₘₐₓ / mA cm⁻²', 5, 5, 500, 50)
        self.assertEqual(box.text, '13CO2   jmax / mA cm−2')
        self.assertEqual(box._element.xpath('.//a:rPr/@baseline'),
                         ['30000', '-25000', '-25000', '30000'])
        self.assertEqual(len(c.slide.shapes), 1)

    def test_existing_table_keeps_nominal_size_color_and_original(self):
        with TemporaryDirectory() as tmp:
            source, out = Path(tmp)/'input.pptx', Path(tmp)/'fixed.pptx'
            c = Canvas()
            cell = c.slide.shapes.add_table(1, 1, 0, 0, Pt(100), Pt(50)).table.cell(0, 0)
            run = cell.text_frame.paragraphs[0].add_run()
            run.font.name, run.font.size, run.font.italic = 'Arial', Pt(17), True
            run.text = 'cm⁻²'
            c.presentation.save(source)
            old = source.read_bytes()
            self.assertTrue(audit(source)['errors'])
            self.assertTrue(check_document(source, out))
            self.assertFalse(check_document(out))
            self.assertFalse(audit(out)['errors'])
            self.assertEqual(source.read_bytes(), old)
            with self.assertRaises(FileExistsError):
                check_document(source, source)
            with ZipFile(out) as z:
                root = ET.fromstring(z.read('ppt/slides/slide1.xml'))
                props, = [p for p in root.iter(A+'rPr') if 'baseline' in p.attrib]
                self.assertEqual((props.get('sz'), props.get('i'), props.get('baseline')),
                                 ('1700', '1', '30000'))
                self.assertEqual(props.find(A+'latin').get('typeface'), 'Arial')
            c.save(Path(tmp)/'auto.pptx')
            self.assertFalse(check_document(Path(tmp)/'auto.pptx'))

    def test_word_hyperlink_break_space_and_omml(self):
        root = ET.fromstring(f'''<w:p xmlns:w="{W[1:-1]}" xmlns:m="{M[1:-1]}">
          <w:hyperlink w:anchor="lab"><w:r><w:rPr><w:b/><w:color w:val="ABCDEF"/>
          <w:sz w:val="26"/><w:lang w:val="en-US"/></w:rPr>
          <w:t>SO₄²⁻ ions</w:t><w:br/><w:t>cm³</w:t></w:r></w:hyperlink>
          <m:oMath><m:r><m:t>x</m:t></m:r></m:oMath></w:p>'''.encode())
        before = ET.tostring(root[-1])
        self.assertEqual(normalize_runs(root), 1)
        self.assertEqual(normalize_runs(root), 0)
        self.assertEqual(ET.tostring(root[-1]), before)
        self.assertEqual(len(list(root.iter(W+'br'))), 1)
        self.assertEqual([t.text for t in root.iter(W+'t')], ['SO','4','2−',' ions','cm','3'])
        self.assertEqual([a.get(W+'val') for a in root.iter(W+'vertAlign')],
                         ['subscript','superscript','superscript'])
        self.assertEqual(list(root.iter(W+'t'))[3].get(SPACE), 'preserve')
        for prop in root.iter(W+'rPr'):
            self.assertEqual(prop.find(W+'color').get(W+'val'), 'ABCDEF')
            self.assertEqual(prop.find(W+'sz').get(W+'val'), '26')
            self.assertEqual(prop[-1].tag, W+'lang')

    def test_equation_not_flattened_or_published(self):
        with TemporaryDirectory() as tmp:
            src, out = Path(tmp)/'source.docx', Path(tmp)/'fixed.docx'
            with ZipFile(src, 'w') as z:
                z.writestr('word/document.xml',f'<m:oMath xmlns:m="{M[1:-1]}"><m:r><m:t>x²</m:t></m:r></m:oMath>')
            with self.assertRaisesRegex(ValueError,'native editor'):
                check_document(src, out)
            self.assertFalse(out.exists())
