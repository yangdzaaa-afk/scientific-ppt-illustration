# SPDX-License-Identifier: MIT
"""The SVG CLI checks format and existing files before writing outputs."""
from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from compile_svg import main
from audit_pptx import audit

class CompileSvgTests(unittest.TestCase):
    def test_native_cli_sidecar_and_existing_output_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'input.svg';target=root/'result.pptx'
            source.write_text('<svg width="300" height="150"><rect x="20" y="30" width="80" height="60" fill="#123456"/></svg>')
            main(['--svg',str(source),'--validate-only'])
            self.assertFalse(target.exists())
            main(['--svg',str(source),'--output',str(target)])
            original=target.read_bytes();self.assertTrue(target.with_suffix('.scene.json').exists())
            self.assertFalse(audit(target,require_native=True)['errors'])
            with self.assertRaises(FileExistsError):main(['--svg',str(source),'--output',str(target)])
            self.assertEqual(target.read_bytes(),original)

    def test_unsupported_source_does_not_create_pptx(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'bad.svg';target=root/'result.pptx'
            source.write_text('<svg width="300" height="150"><image href="external.png"/></svg>')
            with self.assertRaises(ValueError):main(['--svg',str(source),'--output',str(target)])
            self.assertFalse(target.exists());self.assertFalse(target.with_suffix('.scene.json').exists())

if __name__=='__main__':unittest.main()
