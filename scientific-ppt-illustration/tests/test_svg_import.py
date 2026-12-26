# SPDX-License-Identifier: MIT
"""Document import validates semantic boundaries before native compilation."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import U
from scene_compiler import SceneCompiler
from svg_import import import_svg


def document(content,attributes='width="400" height="300"'):
    return '<svg xmlns="http://www.w3.org/2000/svg" '+attributes+'>'+content+'</svg>'


def leaves(scene):
    def visit(node):
        if node['type']=='group':
            for child in node['children']:yield from visit(child)
        else:yield node
    return list(visit(scene['objects'][0]))


class SvgImportTests(unittest.TestCase):
    def test_defaults_metadata_and_original_group_hierarchy(self):
        source=document('<title>Original geometry</title><desc>Conceptual only</desc>'
            '<g id="module"><path id="outline" d="M10 20H90V80H10Z"/></g>')
        scene=import_svg(source);group=scene['objects'][0]['children'][0];shape=leaves(scene)[0]
        self.assertEqual(group['metadata'],{'source_tag':'g','source_id':'module'})
        self.assertEqual(shape['metadata'],{'source_tag':'path','source_id':'outline'})
        self.assertEqual(shape['style']['fill'],'000000');self.assertIsNone(shape['style']['stroke'])
        self.assertEqual(scene['metadata']['source_sha256'],hashlib.sha256(source.encode()).hexdigest())
        self.assertEqual([x['text'] for x in scene['metadata']['source_text']],['Original geometry','Conceptual only'])
        self.assertEqual(len(SceneCompiler().compile(scene).objects),3)

    def test_viewbox_default_meet_alignment_and_explicit_override(self):
        source=document('<rect x="10" y="20" width="100" height="50"/>',
                        'width="400" height="300" viewBox="10 20 100 50"')
        scene=import_svg(source);compiled=SceneCompiler().compile(scene)
        shape=compiled.objects[leaves(scene)[0]['id']]
        self.assertEqual((shape.left,shape.top,shape.width,shape.height),(0,50*U,400*U,200*U))
        changed=import_svg(source,width=500,height=400)
        node=SceneCompiler().compile(changed).objects[leaves(changed)[0]['id']]
        self.assertEqual((node.left,node.top,node.width,node.height),(0,75*U,500*U,250*U))
        self.assertEqual(import_svg('<svg viewBox="0 0 180 120"><rect width="10" height="10"/></svg>')['page'],
                         {'width':180,'height':120})
        self.assertEqual(import_svg('<svg><rect width="10" height="10"/></svg>')['page'],{'width':300,'height':150})

    def test_nested_transform_order_and_similarity_stroke_width(self):
        source=document('<g transform="translate(30 40) scale(2)">'
            '<g transform="rotate(90)"><rect x="5" y="10" width="20" height="30"'
            ' fill="none" stroke="#369" stroke-width="3"/></g></g>')
        scene=import_svg(source);leaf=leaves(scene)[0];compiled=SceneCompiler().compile(scene)
        shape=compiled.objects[leaf['id']]
        self.assertEqual((shape.left,shape.top,shape.width,shape.height),(-50*U,50*U,60*U,40*U))
        self.assertEqual(leaf['style']['line_width'],6)
        self.assertEqual(int(shape._element.xpath('.//a:ln')[0].get('w')),6*U)

    def test_presentation_inheritance_inline_override_opacity_and_currentcolor(self):
        source=document('<g color="#123" fill="currentColor" fill-opacity=".5" stroke="red"'
            ' stroke-opacity="25%" stroke-width="2px" stroke-linecap="square" stroke-linejoin="bevel">'
            '<rect x="10" y="10" width="40" height="40" style="fill:#abc;fill-opacity:.75"/>'
            '<circle cx="90" cy="30" r="20" color="blue" fill="inherit"/>'
            '<line x1="10" y1="80" x2="100" y2="80" stroke="none"/>'
            '</g>')
        scene=import_svg(source);first,second,third=leaves(scene)
        self.assertEqual(first['style']['fill'],['AABBCC',75])
        self.assertEqual(first['style']['stroke'],['FF0000',25])
        self.assertEqual(second['style']['fill'],['0000FF',50])
        self.assertIsNone(third['style']['stroke'])
        self.assertEqual(first['style']['line_cap'],'square');self.assertEqual(first['style']['line_join'],'bevel')

    def test_local_use_instances_preserve_hierarchy_and_compose_real_coordinates(self):
        source=document('<defs><g id="component" transform="translate(3 4)">'
            '<rect id="body" x="1" y="2" width="10" height="20"/></g></defs>'
            '<use id="left" href="#component" x="10" y="20" transform="scale(2)"/>'
            '<use id="right" xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#component"'
            ' x="40" y="50" transform="translate(5 6)"/>')
        scene=import_svg(source);first,second=scene['objects'][0]['children']
        self.assertEqual([node['type'] for node in (first,first['children'][0],first['children'][0]['children'][0])],
                         ['group','group','svg_path'])
        self.assertEqual(first['metadata']['source_id'],'left')
        self.assertEqual(first['metadata']['reference_source_id'],'component')
        self.assertEqual(first['metadata']['instance_id'],first['id'])
        self.assertEqual(second['metadata']['reference_source_id'],'component')
        instances=[first['children'][0]['children'][0],second['children'][0]['children'][0]]
        self.assertEqual([node['metadata']['source_id'] for node in instances],['body','body'])
        self.assertEqual([node['metadata']['instance_path'] for node in instances],
                         [[first['id']],[second['id']]])
        self.assertEqual(instances[0]['geometry']['matrix'],[2.0,0.0,0.0,2.0,26.0,48.0])
        self.assertEqual(instances[1]['geometry']['matrix'],[1.0,0.0,0.0,1.0,48.0,60.0])
        ids=[node['id'] for node in leaves(scene)]
        self.assertEqual(len(ids),len(set(ids)))
        compiled=SceneCompiler().compile(scene)
        self.assertEqual(len(compiled.objects),7)
        first_shape=compiled.objects[instances[0]['id']]
        second_shape=compiled.objects[instances[1]['id']]
        self.assertEqual((first_shape.left,first_shape.top,first_shape.width,first_shape.height),
                         (28*U,52*U,20*U,40*U))
        self.assertEqual((second_shape.left,second_shape.top,second_shape.width,second_shape.height),
                         (49*U,62*U,10*U,20*U))
        duplicate=import_svg(source)
        self.assertEqual([node['id'] for node in leaves(duplicate)],ids)

    def test_use_style_inherits_from_instance_and_local_source_wins(self):
        source=document('<defs><g id="component">'
            '<rect id="inherited" width="20" height="20"/>'
            '<rect id="local" x="25" width="20" height="20" fill="#abc" style="stroke:#123456"/>'
            '</g></defs>'
            '<use id="green" href="#component" fill="red" style="fill:#0a0;stroke:#000" stroke-width="3"/>'
            '<use id="blue" href="#component" fill="blue" stroke="white" stroke-width="2"/>')
        inherited1,local1,inherited2,local2=leaves(import_svg(source))
        self.assertEqual(inherited1['style']['fill'],'00AA00')
        self.assertEqual(inherited1['style']['stroke'],'000000')
        self.assertEqual(inherited1['style']['line_width'],3)
        self.assertEqual(inherited2['style']['fill'],'0000FF')
        self.assertEqual(inherited2['style']['stroke'],'FFFFFF')
        self.assertEqual(inherited2['style']['line_width'],2)
        self.assertEqual(inherited1['metadata']['source_id'],'inherited')
        self.assertEqual(local1['metadata']['source_id'],'local')
        local_instances=[local1,local2]
        self.assertEqual([shape['style']['fill'] for shape in local_instances],['AABBCC','AABBCC'])
        self.assertEqual([shape['style']['stroke'] for shape in local_instances],['123456','123456'])

    def test_use_rejects_external_dangling_cyclic_and_unsupported_references(self):
        invalid=[
            '<defs><rect id="part" width="20" height="20"/></defs><use href="parts.svg#part"/>',
            '<use href="#missing"/>',
            '<defs><g id="a"><use href="#b"/></g><g id="b"><use href="#a"/></g></defs><use href="#a"/>',
            '<defs><symbol id="part"><rect width="20" height="20"/></symbol></defs><use href="#part"/>',
            '<defs><g id="part" class="component"><rect width="20" height="20"/></g></defs><use href="#part"/>',
            '<defs><g id="part"><clipPath id="clip"/></g></defs><use href="#part"/>',
            '<defs><linearGradient id="gradient"/></defs><rect width="20" height="20"/>',
            '<style>.part { fill: red }</style><rect class="part" width="20" height="20"/>',
            '<defs><g id="part"><rect width="20" height="20" style="clip-path:url(#clip)"/></g></defs><use href="#part"/>',
            '<defs><g id="part"><rect id="same" width="20" height="20"/></g>'
            '<path id="same" d="M0 0L5 5"/></defs><use href="#part"/>',
            '<defs><rect id="part" width="20" height="20"/></defs>'
            '<use href="#part" href="#part"/>',
            '<defs><rect id="part" width="20" height="20"/></defs><use href="https://example.org/a.svg#part"/>',
            '<defs><rect id="part" width="20" height="20"/></defs>'
            '<use xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="parts.svg#part"/>',
            '<defs><rect id="part" width="20" height="20"/></defs>'
            '<use xmlns:xlink="http://www.w3.org/1999/xlink" href="#part" xlink:href="#part"/>',
            '<defs><rect id="part" width="20" height="20"/></defs><use href="#part" x="10%"/>',
            '<defs><rect id="part" width="20" height="20"/></defs><use href="#part" y="2cm"/>',
            '<g><defs><rect id="part" width="20" height="20"/></defs><rect width="2" height="2"/></g>',
        ]
        for content in invalid:
            with self.subTest(content=content),self.assertRaises(ValueError):import_svg(document(content))

    def test_expanded_node_depth_and_path_command_budgets(self):
        repeated=document('<defs><g id="component"><path id="body" d="M0 0L10 0L10 10Z"/></g></defs>'
            '<use href="#component"/><use href="#component"/><use href="#component"/>')
        with self.assertRaisesRegex(ValueError,'expanded node budget'):
            import_svg(repeated,max_elements=8)
        with self.assertRaisesRegex(ValueError,'expanded path command budget'):
            import_svg(repeated,max_path_commands=8)
        nested=document('<defs><g id="outer"><use href="#body"/></g>'
            '<rect id="body" width="20" height="20"/></defs><use href="#outer"/>')
        with self.assertRaisesRegex(ValueError,'depth'):
            import_svg(nested,max_depth=4)
        chain=''.join(f'<g id="g{index}"><use href="#g{index+1}"/></g>' for index in range(600))
        chain+='<g id="g600"><rect id="body" width="20" height="20"/></g>'
        long_chain=document('<defs>'+chain+'</defs><use href="#g0"/>')
        with self.assertRaisesRegex(ValueError,'depth'):
            import_svg(long_chain)

    def test_supported_shape_families_compile_native_and_survive_readback(self):
        source=document('<rect id="round" x="10" y="10" width="70" height="50" rx="8"/>'
            '<ellipse cx="130" cy="40" rx="30" ry="15"/>'
            '<line x1="10" y1="100" x2="90" y2="100" stroke="black"/>'
            '<polyline points="110,100 140,80 170,100" fill="none" stroke="#123456"/>'
            '<polygon points="210 20 250 70 180 70"/>'
            '<circle cx="240" cy="140" r="25"/>')
        scene=import_svg(source);compiled=SceneCompiler().compile(scene)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'import.pptx';compiled.canvas.save(path)
            report=audit(path,require_native=True)
            self.assertFalse(report['errors']);self.assertFalse(report['warnings'])
            self.assertEqual(report['package_image_usage'],{'pictures':0,'picture_fills':0,'blips':0})
            restored=Presentation(path)
            self.assertEqual(len(restored.slides[0].shapes[0].shapes),6)
            self.assertEqual(len(restored.slides[0].shapes[0]._element.xpath('.//a:custGeom')),6)

    def test_nonsimilarity_transforms_are_allowed_for_fills_but_visible_strokes_rejected(self):
        source=document('<rect width="60" height="40" fill="#369" transform="skewX(20)"/>')
        self.assertEqual(len(leaves(import_svg(source))),1)
        for attributes in ('transform="scale(2 1)"','transform="skewX(20)"'):
            with self.subTest(attributes=attributes),self.assertRaisesRegex(ValueError,'transform'):
                import_svg(document('<rect width="60" height="40" stroke="black" '+attributes+'/>'))
        # An invisible stroke does not need its anisotropic width reconstructed.
        scene=import_svg(document('<rect width="60" height="40" stroke="black" stroke-opacity="0" transform="scale(2 1)"/>'))
        self.assertIsNone(leaves(scene)[0]['style']['stroke'])

    def test_unsupported_content_cannot_be_silently_discarded(self):
        contents=['<image href="x.png"/>','<defs/>','<use href="#x"/>',
            '<svg/>','<script/>','<g opacity=".5"><rect width="20" height="20" stroke="red" stroke-width="2"/></g>',
            '<rect width="20" height="20" fill="url(#gradient)"/>',
            '<rect width="20" height="20" fill-rule="positive"/>',
            '<rect width="20" height="20" style="clip-path:url(#clip)"/>',
            '<rect width="20" height="20" onclick="anything"/>',
            '<g>Lost label<rect width="20" height="20"/></g>',
            '<rect width="20" height="20"/>Lost label',
            '<g/>','<rect width="0" height="20"/>',
            '<rect width="20" height="20" style="fill:red !important"/>',
            '<rect width="20" height="20" vector-effect="non-scaling-stroke"/>',
            '<polyline points="0-1 20 30"/>',
            '<foreignObject/>','<x:rect xmlns:x="urn:foreign" width="10" height="10"/>']
        for content in contents:
            with self.subTest(content=content),self.assertRaises(ValueError):import_svg(document(content))

    def test_plain_text_is_imported_as_editable_native_text(self):
        scene=import_svg(document('<text id="label" x="20" y="40" font-size="18" fill="#123456">O2 yield</text>'))
        text=scene['objects'][0]['children'][0]
        self.assertEqual(text['type'],'text')
        self.assertEqual(text['geometry']['text'],'O2 yield')
        self.assertEqual(text['style']['text_color'],'123456')
        self.assertGreater(text['geometry']['width'],0)

    def test_text_font_weight_style_and_none_fill_reach_native_runs(self):
        source=document('<text id="styled" x="20" y="40" font-size="18" font-family="Times New Roman" font-weight="bold" font-style="italic" fill="#123456">Label</text>'
                       '<text id="hidden" x="20" y="80" fill="none">Hidden</text>')
        compiled=SceneCompiler().compile(import_svg(source))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'text.pptx'; compiled.canvas.save(path)
            presentation=Presentation(path)
            runs=[shape.text_frame.paragraphs[0].runs[0] for shape in presentation.slides[0].shapes[0].shapes]
            self.assertEqual(runs[0].font.name,'Times New Roman')
            self.assertTrue(runs[0].font.bold and runs[0].font.italic)
            hidden_xml=presentation.slides[0].shapes[0].shapes[1]._element.xml
            self.assertIn('<a:alpha val="0"',hidden_xml)

    def test_text_requires_plain_content_and_axis_aligned_transform(self):
        scene=import_svg(document('<text x="20" y="40"><tspan font-family="Times New Roman">A</tspan><tspan font-weight="bold" fill="red">B</tspan></text>'))
        self.assertEqual(scene['objects'][0]['children'][0]['geometry']['text'],'AB')
        compiled=SceneCompiler().compile(import_svg(document('<text transform="rotate(10)" x="20" y="40">Label</text>')))
        self.assertAlmostEqual(compiled.source['objects'][0]['children'][0]['style']['text_rotation'],10,places=5)

    def test_inline_spans_preserve_tails_fonts_and_actual_fill_opacity(self):
        scene = import_svg(document(
            '<text id="assay" x="170" y="80" text-anchor="middle" font-size="20" '
            'transform="rotate(30 170 80)">O<tspan fill="rgba(255,0,0,.5)" '
            'fill-opacity="50%" font-family="Times New Roman" font-weight="bold">'
            '₂</tspan> yield</text>'
        ))
        source = scene['objects'][0]['children'][0]
        shape = SceneCompiler().compile(scene).objects[source['id']]
        self.assertEqual(shape.text, 'O2 yield')
        self.assertAlmostEqual(shape.rotation, 30)
        paragraph = shape.text_frame.paragraphs[0]
        self.assertEqual(paragraph.alignment, 2)
        runs = paragraph.runs
        self.assertEqual(runs[1].font.name, 'Times New Roman')
        self.assertEqual(runs[1].font.size.pt, 16)
        self.assertTrue(runs[1].font.bold)
        self.assertEqual(runs[1]._r.xpath('.//a:alpha')[0].get('val'), '25000')
        self.assertEqual(runs[1]._r.xpath('./a:rPr')[0].get('baseline'), '-25000')

    def test_spans_reject_unhandled_positioning_and_keep_input_budget(self):
        with self.assertRaisesRegex(ValueError, 'unsupported attribute dx'):
            import_svg(document('<text><tspan dx="2">Label</tspan></text>'))
        with self.assertRaisesRegex(ValueError, 'element budget'):
            import_svg(document('<text>A<tspan>B</tspan></text>'), max_elements=2)
        with self.assertRaisesRegex(ValueError, 'duplicate id'):
            import_svg(document('<text id="x">A<tspan id="x">B</tspan></text>'))
        with self.assertRaisesRegex(ValueError, 'positive orthogonal'):
            import_svg(document('<text transform="scale(-1 1)">A</text>'))

    def test_xml_entities_processing_instructions_and_malformed_sources_fail(self):
        invalid=['<!DOCTYPE svg [<!ENTITY x "hello">]><svg><title>&x;</title><rect width="10" height="10"/></svg>',
            '<?xml-stylesheet href="style.css"?><svg><rect width="10" height="10"/></svg>',
            '<svg><?unknown data?><rect width="10" height="10"/></svg>',
            '<svg><rect></svg>','<html/>','\ud800',b'\xff',object(),'<svg/>']
        for source in invalid:
            with self.subTest(source=repr(source)),self.assertRaises(ValueError):import_svg(source)

    def test_budgets_duplicate_ids_dimensions_and_viewport_policy(self):
        source=document('<g><rect id="one" width="20" height="20"/></g>')
        with self.assertRaisesRegex(ValueError,'element budget'):import_svg(source,max_elements=2)
        with self.assertRaisesRegex(ValueError,'depth'):import_svg(source,max_depth=1)
        with self.assertRaisesRegex(ValueError,'command budget'):import_svg(source,max_path_commands=4)
        with self.assertRaisesRegex(ValueError,'duplicate id'):
            import_svg(document('<g id="same"><rect id="same" width="20" height="20"/></g>'))
        with self.assertRaisesRegex(ValueError,'1 MB'):import_svg(document(' '*1000000))
        for attributes in ('width="100%" height="200"','width="10cm" height="200"',
            'width="50" height="200"','viewBox="0 0 100"','viewBox="0 0 -100 200"',
            'width="200" height="200" viewBox="0-1 100 200"',
            'width="200" height="200" viewBox="0 0 100 200" preserveAspectRatio="xMidYMid slice"',
            'width="200" height="200" x="10"'):
            with self.subTest(attributes=attributes),self.assertRaises(ValueError):
                import_svg(document('<rect width="20" height="20"/>',attributes))
        for option in ({'max_elements':True},{'max_depth':0},{'max_path_commands':20001},{'width':float('nan')}):
            with self.subTest(option=option),self.assertRaises(ValueError):import_svg(source,**option)

    def test_depth_budget_includes_returned_root_group_and_remains_default_compilable(self):
        leaf='<rect width="20" height="20"/>'
        accepted=document('<g>'*14+leaf+'</g>'*14)
        scene=import_svg(accepted)
        self.assertEqual(len(SceneCompiler().compile(scene).objects),16)
        rejected=document('<g>'*15+leaf+'</g>'*15)
        with self.assertRaisesRegex(ValueError,'depth'):import_svg(rejected)

    def test_unicode_text_and_encoded_bytes_do_not_corrupt_source_identity(self):
        body='<svg width="200" height="200"><rect id="é" width="20" height="20"/></svg>'
        self.assertEqual(leaves(import_svg(body))[0]['metadata']['source_id'],'é')
        declaration='<?xml version="1.0" encoding="ISO-8859-1"?>'
        with self.assertRaisesRegex(ValueError,'encoding declaration'):import_svg(declaration+body)
        self.assertEqual(leaves(import_svg((declaration+body).encode('latin1')))[0]['metadata']['source_id'],'é')
        self.assertEqual(leaves(import_svg('<?xml version="1.0" encoding="UTF-8"?>'+body))[0]['metadata']['source_id'],'é')


if __name__=='__main__':unittest.main()
