# SPDX-License-Identifier: MIT
"""Paint grammar and encoded parameter checks; no rendered equivalence claim."""
from contextlib import redirect_stdout
from functools import partial
from io import StringIO
from pathlib import Path
from math import cos,radians,sin,sqrt
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import U
from compile_svg import main as compile_svg_main
from scene_compiler import SceneCompiler
from svg_import import import_svg as strict_import_svg
from svg_paint import GradientRegistry,parse_color,sample_stops

# Existing parameter tests exercise the explicit approximate encoding mode.
import_svg=partial(strict_import_svg,gradient_mode='native-approximation')


def document(content,attrs='width="400" height="200"'):
    return '<svg xmlns="http://www.w3.org/2000/svg" '+attrs+'>'+content+'</svg>'


def leaves(scene):
    def walk(node):
        if node['type']=='group':
            for child in node['children']:yield from walk(child)
        else:yield node
    return list(walk(scene['objects'][0]))


def apply(matrix,point):
    a,b,c,d,e,f=matrix;x,y=point
    return a*x+c*y+e,b*x+d*y+f


def field_value(evidence,point):
    a,b,offset=evidence['field'];return a*point[0]+b*point[1]+offset


def native_linear_rgba(shape,point):
    """Evaluate encoded parameters under a hypothetical SVG sRGB model.

    Actual PowerPoint rendering uses a different, uncalibrated interpolation.
    This verifies parameter serialization only, never screen-space color.
    """
    fill=shape._element.xpath('./p:spPr/a:gradFill')[0]
    linear=fill.xpath('./a:lin')[0]
    if linear.get('scaled')!='0':raise AssertionError('test expects absolute native angle')
    angle=radians(int(linear.get('ang'))/60000);dx,dy=cos(angle),sin(angle)
    x,y,w,h=(value/U for value in (shape.left,shape.top,shape.width,shape.height))
    projections=[dx*px+dy*py for px,py in ((x,y),(x+w,y),(x,y+h),(x+w,y+h))]
    fraction=(dx*point[0]+dy*point[1]-min(projections))/(max(projections)-min(projections))
    stops=[]
    for stop in fill.xpath('./a:gsLst/a:gs'):
        color=stop.xpath('./a:srgbClr')[0];hex_color=color.get('val')
        alpha=color.xpath('./a:alpha')
        stops.append((int(stop.get('pos'))/100000,
            [int(hex_color[i:i+2],16) for i in (0,2,4)]+
            [int(alpha[0].get('val'))/100000 if alpha else 1]))
    if fraction<stops[0][0]:return stops[0][1]
    for left,right in zip(stops,stops[1:]):
        if fraction<right[0]:
            ratio=(fraction-left[0])/(right[0]-left[0])
            return [a+(b-a)*ratio for a,b in zip(left[1],right[1])]
    return stops[-1][1]


class SvgPaintTests(unittest.TestCase):
    def test_cross_kind_gradient_may_borrow_a_local_literal_stop_table_only(self):
        stops=('<stop style="stop-color:#126270;stop-opacity:.4"/><stop offset="1" '
               'stop-color="#e4ab65" stop-opacity="1"/>')
        for host,donor,attrs in [('linearGradient','radialGradient','x1="100%" x2="0%"'),
                                ('radialGradient','linearGradient','r="70.71067811865475%"')]:
            def source(d='',a='',s=stops,own=''):
                return document(f'<defs>{a}<{donor} id="p" {d}>{s}</{donor}>'
                    f'<{host} id="field" {attrs} href="#p">{own}</{host}></defs>'
                    '<rect width="90" height="90" fill="url(#field)"/>')
            direct=document(f'<defs><{host} id="field" {attrs}>{stops}</{host}></defs>'
                            '<rect width="90" height="90" fill="url(#field)"/>')
            self.assertEqual(leaves(import_svg(source()))[0]['style'],leaves(import_svg(direct))[0]['style'])
            with self.assertRaisesRegex(ValueError,'strict mode'):strict_import_svg(source())
            for denied in (source(d='gradientTransform="translate(1)"'),
                 source(d='href="#other"',a=f'<{donor} id="other">{stops}</{donor}>'),
                 source(s=stops.replace('stop-color:#126270','stop-color:currentColor')),
                 source(s=stops.replace('stop-opacity:.4','stop-opacity:inherit')),
                 source(s=stops.replace(' stop-opacity="1"','')),source(own=stops)):
                with self.subTest(host=host,denied=denied),self.assertRaisesRegex(ValueError,'cross-type'):
                    import_svg(denied)
    def test_quantized_redundant_pad_color_coalesces_but_distinct_paint_rejects(self):
        from svg_paint import _remap
        stops=[[0,'97A9B1',.99737501],[1,'97A9B1',0]]
        # A tiny padded extension of a real author gradient produces two
        # identical transparent endpoint colors at the same native lattice.
        for hi in (1.000000397456,1.0000001):
            result=_remap(stops,0,hi,1)
            self.assertEqual(result[-1],[100.0,'97A9B1',0.0])
            self.assertEqual(len(result),2)
        for middle in ([.9999996,'FF0000',1],[.9999996,'97A9B1',.001]):
            with self.subTest(middle=middle),self.assertRaisesRegex(ValueError,'collapse'):
                _remap([stops[0],middle,stops[1]],0,1,1)
    def test_strict_default_rejects_gradients_and_preserves_solid_import(self):
        for definition,geometry in [
            ('<linearGradient id="g"><stop/><stop offset="1" stop-color="white"/></linearGradient>',
             '<rect width="100" height="50" fill="url(#g)"/>'),
            ('<radialGradient id="g" r="70.71067811865475%"><stop/><stop offset="1" stop-color="white"/></radialGradient>',
             '<circle cx="50" cy="50" r="50" fill="url(#g)"/>')]:
            source=document('<defs>'+definition+'</defs>'+geometry)
            with self.subTest(definition=definition),self.assertRaisesRegex(ValueError,'strict mode'):
                strict_import_svg(source)
            scene=import_svg(source);metadata=leaves(scene)[0]['metadata']['paint_gradient']
            self.assertEqual(metadata['mode'],'native-approximation')
            self.assertEqual(metadata['rendered_svg_equivalence'],'not established')
            self.assertIsNone(metadata['rendered_error_bound'])
            self.assertIn('not calibrated',metadata['native_interpolation'])
        solid=document('<rect width="100" height="50" fill="rgba(10,20,30,.5)" fill-opacity=".4"/>')
        self.assertEqual(leaves(strict_import_svg(solid)),leaves(import_svg(solid)))
        self.assertEqual(leaves(strict_import_svg(solid))[0]['style']['fill'],['0A141E',20])
        for mode in ('native','approximate',None,False):
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,'gradient_mode'):
                strict_import_svg(solid,gradient_mode=mode)

    def test_cli_requires_explicit_approximation_before_writing_gradient_output(self):
        source_text=document('<defs><linearGradient id="g"><stop/><stop offset="1" stop-color="white"/>'
            '</linearGradient></defs><rect width="100" height="50" fill="url(#g)"/>')
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'gradient.svg';target=Path(directory)/'output.pptx'
            source.write_text(source_text)
            with self.assertRaisesRegex(ValueError,'strict mode'):
                compile_svg_main(['--svg',str(source),'--output',str(target)])
            self.assertFalse(target.exists());self.assertFalse(target.with_suffix('.scene.json').exists())
            output=StringIO()
            with redirect_stdout(output):
                compile_svg_main(['--svg',str(source),'--output',str(target),
                                  '--gradient-mode','native-approximation'])
            self.assertTrue(target.exists())
            self.assertIn('native-approximation',output.getvalue())
            self.assertIn('not calibrated',output.getvalue())
            self.assertIn('native-approximation',target.with_suffix('.scene.json').read_text())

    def test_color_grammar_and_composed_alpha_preserve_existing_values(self):
        for text,rgb in [('#369','336699'),('#123456','123456'),('red','FF0000'),
                         ('rgb(255, 0, 127)','FF007F'),('rgb(100%, 0%, 50%)','FF0080'),
                         ('rgba(10,20,30,.25)','0A141E'),('rgba(0%, 100%, 50%, 25%)','00FF80')]:
            with self.subTest(color=text):self.assertEqual(parse_color(text)[0],rgb)
        self.assertEqual(parse_color('rgba(1, 2, 3, 25%)'),('010203',.25))
        self.assertEqual(parse_color('currentColor','blue'),('0000FF',1))
        self.assertEqual(parse_color('transparent'),('000000',0))
        self.assertEqual(parse_color('#abc'),('AABBCC',1))
        invalid=['rgb(256,0,0)','rgb(-1,0,0)','rgb(50%,0,0)','rgb(10%,20,30)',
                 'rgb(1 2 3)','rgba(0,0,0,1.01)','rgba(0,0,0,-.1)','rgb(nan,0,0)',
                 'rgb(inf,0,0)','hsl(0,100%,50%)','rebeccapurple','url(#x)','none']
        for text in invalid:
            with self.subTest(color=text),self.assertRaises(ValueError):parse_color(text)
        source=document('<rect width="100" height="50" fill="rgba(100%,0%,0%,50%)" fill-opacity="50%"/>')
        self.assertEqual(leaves(import_svg(source))[0]['style']['fill'],['FF0000',25])
        invisible_stroke=document('<rect width="60" height="40" stroke="rgba(20,30,40,0)"'
            ' transform="scale(2 1)"/>')
        self.assertIsNone(leaves(import_svg(invisible_stroke))[0]['style']['stroke'])

    def test_linear_user_space_gradient_maps_non_square_transformed_curve(self):
        source=document('<defs><linearGradient id="field" gradientUnits="userSpaceOnUse"'
            ' x1="0" y1="40" x2="100" y2="40">'
            '<stop offset="0" stop-color="rgba(255,0,0,.5)" stop-opacity="50%"/>'
            '<stop offset="100%" stop-color="rgb(0%,0%,100%)" stop-opacity="80%"/>'
            '</linearGradient></defs><g transform="translate(20 10) scale(2 1)">'
            '<path id="concentration-boundary" d="M0 0 C25 0 75 80 100 80 L100 0 Z"'
            ' fill="url(#field)" fill-opacity="50%" stroke="none"/></g>',
            'width="400" height="200" viewBox="0 0 200 100"')
        scene=import_svg(source);shape=leaves(scene)[0]
        evidence=shape['metadata']['paint_gradient']
        self.assertEqual(evidence['gradient_type'],'linearGradient')
        self.assertEqual(evidence['native_fill_box'],[40.0,20.0,400.0,160.0])
        self.assertEqual(evidence['native_parameter_range'],[0.0,1.0])
        self.assertAlmostEqual(field_value(evidence,(240,100)),.5,places=12)
        self.assertAlmostEqual(field_value(evidence,(440,100)),1,places=12)
        self.assertEqual(shape['style']['fill']['angle'],0)
        stops=shape['style']['fill']['stops']
        self.assertEqual(stops,[[0.0,'FF0000',12.5],[100.0,'0000FF',40.0]])
        midpoint=sample_stops([[0,'FF0000',.125],[1,'0000FF',.4]],field_value(evidence,(240,100)))
        self.assertEqual([round(channel) for channel in midpoint[:3]],[128,0,128])
        self.assertAlmostEqual(midpoint[3],.2625,places=12)
        compiled=SceneCompiler().compile(scene)
        native=compiled.objects[shape['id']]
        self.assertEqual((native.left,native.top,native.width,native.height),(40*U,20*U,400*U,160*U))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'linear.pptx';compiled.canvas.save(path)
            report=audit(path,require_native=True)
            self.assertFalse(report['errors']);self.assertFalse(report['warnings'])
            self.assertEqual(report['package_image_usage'],{'pictures':0,'picture_fills':0,'blips':0})
            shape_xml=Presentation(path).slides[0].shapes[0]._element.xpath('.//a:gradFill')
            self.assertEqual(len(shape_xml),1)
            rows=shape_xml[0].xpath('./a:gsLst/a:gs')
            self.assertEqual([int(row.get('pos')) for row in rows],[0,100000])
            self.assertEqual(rows[0].xpath('./a:srgbClr/a:alpha')[0].get('val'),'12500')

    def test_object_bbox_gradient_covector_tracks_affine_geometry_not_an_angle_guess(self):
        source=document('<defs><linearGradient id="bbox"><stop stop-color="#102030"/>'
            '<stop offset="1" stop-color="#F0E0D0"/></linearGradient></defs>'
            '<g transform="matrix(1.5 .2 .4 .8 30 10)"><path id="curve"'
            ' d="M0 0 C10 0 90 60 100 60 Z" fill="url(#bbox)"/></g>')
        shape=leaves(import_svg(source))[0];evidence=shape['metadata']['paint_gradient']
        matrix=(1.5,.2,.4,.8,30,10)
        for local,t in [((0,0),0),((50,20),.5),((100,60),1)]:
            self.assertAlmostEqual(field_value(evidence,apply(matrix,local)),t,places=10)
        self.assertNotAlmostEqual(shape['style']['fill']['angle'],0,places=3)
        mapped=shape['style']['fill']['stops']
        self.assertEqual([row[1] for row in mapped],['102030','102030','F0E0D0','F0E0D0'])

    def test_user_space_percentage_coordinates_follow_negative_viewbox_origin(self):
        source=document('<defs><linearGradient id="view" gradientUnits="userSpaceOnUse"'
            ' x1="0%" y1="50%" x2="100%" y2="50%">'
            '<stop stop-color="#000000"/><stop offset="1" stop-color="#FFFFFF"/>'
            '</linearGradient></defs><path id="view-curve" d="M-50 -15 C-10 -30 10 30 50 15 L50 25 L-50 25Z"'
            ' fill="url(#view)"/>',
            'width="400" height="200" viewBox="-50 -25 100 50"')
        shape=leaves(import_svg(source))[0];evidence=shape['metadata']['paint_gradient']
        self.assertAlmostEqual(field_value(evidence,(0,100)),0,places=12)
        self.assertAlmostEqual(field_value(evidence,(400,100)),1,places=12)
        self.assertEqual(evidence['native_parameter_range'],[0,1])

    def test_radial_gradient_maps_center_to_native_circle_path_and_alpha(self):
        source=document('<defs><radialGradient id="radial" gradientUnits="userSpaceOnUse"'
            ' cx="50" cy="50" r="70.71067811865475"><stop offset="0" stop-color="#FF8800" stop-opacity=".4"/>'
            '<stop offset="1" stop-color="#FFFFFF" stop-opacity="1"/></radialGradient></defs>'
            '<g transform="translate(20 10) scale(2)"><circle id="pore" cx="50" cy="50" r="50" fill="url(#radial)"/></g>')
        shape=leaves(import_svg(source))[0];evidence=shape['metadata']['paint_gradient']
        self.assertEqual(shape['style']['fill']['path'],'circle')
        self.assertEqual(shape['style']['fill']['focus'],[.5,.5])
        self.assertEqual(evidence['center'],[120,110])
        self.assertAlmostEqual(evidence['native_circle_radius'],sqrt(200**2+200**2)/2,places=9)
        self.assertEqual(evidence['native_parameter_range'],[0,1])
        self.assertEqual(shape['style']['fill']['stops'],[[0.0,'FF8800',40],[100.0,'FFFFFF',100]])
        compiled=SceneCompiler().compile(import_svg(source))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'radial.pptx';compiled.canvas.save(path)
            native=Presentation(path).slides[0].shapes[0]._element.xpath('.//a:gradFill')[0]
            self.assertEqual(native.xpath('./a:path')[0].get('path'),'circle')
            focus=native.xpath('./a:path/a:fillToRect')[0]
            self.assertEqual([focus.get(key) for key in ('l','t','r','b')],['50000','50000','50000','50000'])

    def test_radial_rejects_non_square_bbox_and_nonuniform_elliptical_fields(self):
        # Both examples used to pass the x-radius check while their y field
        # differed by a factor of two from the native circumscribing circle.
        cases=[
            ('objectBoundingBox','55.90169943749474%',
             '<rect width="200" height="100" fill="url(#radial)"/>',''),
            ('userSpaceOnUse','55.90169943749474',
             '<rect width="100" height="100" fill="url(#radial)" transform="scale(2 1)"/>',
             'cx="50" cy="50"'),
        ]
        for units,radius,geometry,attributes in cases:
            with self.subTest(units=units):
                source=document('<defs><radialGradient id="radial" gradientUnits="'+units+'" r="'+radius+'" '+attributes+'>'
                    '<stop stop-color="black"/><stop offset="1" stop-color="white"/>'
                    '</radialGradient></defs>'+geometry,'width="200" height="100"')
                with self.assertRaisesRegex(ValueError,'circular'):
                    import_svg(source)

    def test_radial_accepts_circular_field_on_rectangle_and_compensated_transform(self):
        # A non-square native shape is valid when the paint field itself is
        # circular; compensate a nonuniform geometry transform in paint space.
        cases=[
            ('cx="100" cy="50" r="111.80339887498948"','',
             '<rect width="200" height="100" fill="url(#radial)"/>'),
            ('cx="100" cy="50" r="111.80339887498948"','',
             '<rect width="200" height="100" fill="url(#radial)" transform="translate(200 0) scale(-1 1)"/>'),
            ('cx="50" cy="50" r="111.80339887498948"','gradientTransform="translate(25 0) scale(.5 1)"',
             '<rect width="100" height="100" fill="url(#radial)" transform="scale(2 1)"/>'),
        ]
        for attributes,transform,geometry in cases:
            with self.subTest(attributes=attributes,transform=transform):
                source=document('<defs><radialGradient id="radial" gradientUnits="userSpaceOnUse" '+attributes+' '+transform+'>'
                    '<stop stop-color="black"/><stop offset="1" stop-color="white"/>'
                    '</radialGradient></defs>'+geometry,'width="200" height="100"')
                shape=leaves(import_svg(source))[0]
                evidence=shape['metadata']['paint_gradient']
                qxx,qxy,qyy=evidence['radial_metric']
                self.assertAlmostEqual(qxx,.00008,places=14)
                self.assertAlmostEqual(qyy,.00008,places=14)
                self.assertAlmostEqual(qxy,0,places=14)
                self.assertAlmostEqual(50*sqrt(qyy),.4472135954999579,places=12)
                self.assertEqual(shape['style']['fill']['path'],'circle')

    def test_radial_rejects_nonfinite_or_numerically_singular_metric(self):
        for radius in ('1e-300','1e-160'):
            with self.subTest(radius=radius),self.assertRaisesRegex(ValueError,'positive definite'):
                import_svg(document('<defs><radialGradient id="g" r="'+radius+'">'
                    '<stop/><stop offset="1"/></radialGradient></defs>'
                    '<circle cx="50" cy="50" r="40" fill="url(#g)"/>'))

    def test_linear_encoded_stops_alpha_and_reflections_match_forward_coordinates(self):
        cases=[
            ('translate(200 15) scale(-1 1)','',lambda t:(200-100*t,35)),
            ('matrix(1.5 .2 .4 .8 30 10)','',lambda t:(150*t+38,20*t+26)),
            ('translate(30 10)','translate(100 0) scale(-1 1)',lambda t:(130-100*t,30)),
            ('matrix(0 -2 -1 0 150 220)','',lambda t:(130,220-200*t)),
        ]
        for geometry_transform,paint_transform,forward in cases:
            with self.subTest(geometry=geometry_transform,paint=paint_transform):
                source=document('<defs><linearGradient id="field" gradientUnits="userSpaceOnUse"'
                    ' x1="0" y1="0" x2="100" y2="0" gradientTransform="'+paint_transform+'">'
                    '<stop offset="0" stop-color="rgba(255,0,0,.8)" stop-opacity=".5"/>'
                    '<stop offset=".4" stop-color="rgba(0,255,0,.4)" stop-opacity=".5"/>'
                    '<stop offset="1" stop-color="rgba(0,0,255,.6)"/>'
                    '</linearGradient></defs><path d="M0 0H100V60H0Z" transform="'+geometry_transform+'"'
                    ' fill="url(#field)" fill-opacity=".5"/>','width="400" height="300"')
                scene=import_svg(source);leaf=leaves(scene)[0]
                native=SceneCompiler().compile(scene).objects[leaf['id']]
                for t,expected in [(.2,(127.5,127.5,0,.15)),(.7,(0,127.5,127.5,.20))]:
                    point=forward(t)
                    self.assertAlmostEqual(field_value(leaf['metadata']['paint_gradient'],point),t,places=11)
                    rgba=native_linear_rgba(native,point)
                    for actual,wanted in zip(rgba[:3],expected[:3]):self.assertAlmostEqual(actual,wanted,delta=.003)
                    self.assertAlmostEqual(rgba[3],expected[3],delta=.00001)

    def test_linear_clipped_encoded_stops_preserve_source_model_under_reflection(self):
        # Source [0,100] occupies the middle half of the 200 px shape. Source
        # endpoint clipping therefore has two pad regions in native coordinates.
        source=document('<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="50" x2="150">'
            '<stop stop-color="rgba(255,0,0,.4)"/><stop offset="1" stop-color="rgba(0,0,255,.8)"/>'
            '</linearGradient></defs><rect width="200" height="60" transform="translate(300 0) scale(-1 1)"'
            ' fill="url(#g)" fill-opacity=".5"/>')
        scene=import_svg(source);leaf=leaves(scene)[0]
        native=SceneCompiler().compile(scene).objects[leaf['id']]
        self.assertEqual([row[0] for row in leaf['style']['fill']['stops']],[0,25,75,100])
        for source_x,expected in [(25,(255,0,0,.2)),(100,(127.5,0,127.5,.3)),(175,(0,0,255,.4))]:
            rgba=native_linear_rgba(native,(300-source_x,30))
            for actual,wanted in zip(rgba,expected):self.assertAlmostEqual(actual,wanted,places=8)

    def test_gradient_href_inheritance_rejects_cycles_missing_targets_and_type_changes(self):
        source=document('<defs><linearGradient id="base" x1="10%" x2="90%">'
            '<stop offset="0" stop-color="#010203"/><stop offset="1" stop-color="#A0B0C0"/>'
            '</linearGradient><linearGradient id="child" href="#base" gradientTransform="translate(0 0)"/>'
            '</defs><path d="M0 0H100V50H0Z" fill="url(#child)"/>')
        shape=leaves(import_svg(source))[0]
        self.assertEqual(shape['metadata']['paint_gradient']['source_id'],'child')
        self.assertEqual([row[1] for row in shape['style']['fill']['stops']],
                         ['010203','010203','A0B0C0','A0B0C0'])
        invalid=[
            '<defs><linearGradient id="a" href="#missing"><stop stop-color="red"/><stop offset="1" stop-color="blue"/></linearGradient></defs><rect width="40" height="20" fill="url(#a)"/>',
            '<defs><linearGradient id="a" href="#b"/><linearGradient id="b" href="#a"/></defs><rect width="40" height="20" fill="url(#a)"/>',
            '<defs><linearGradient id="a" href="#b"/><radialGradient id="b"><stop/><stop offset="1"/></radialGradient></defs><rect width="40" height="20" fill="url(#a)"/>',
            '<defs><linearGradient id="one"><stop/></linearGradient></defs><rect width="40" height="20" fill="url(#one)"/>',
            '<defs><linearGradient id="a" href="gradients.svg#b"><stop/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#a)"/>',
            '<defs><linearGradient id="a"><stop/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#missing)"/>',
        ]
        for content in invalid:
            with self.subTest(content=content),self.assertRaises(ValueError):import_svg(document(content))

    def test_unsupported_gradient_geometry_and_color_semantics_fail_closed(self):
        invalid=[
            '<defs><linearGradient id="g" spreadMethod="reflect"><stop/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#g)"/>',
            '<defs><linearGradient id="g" gradientUnits="objectBoundingBox" x1="0px"><stop/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#g)"/>',
            '<defs><linearGradient id="g" gradientTransform="scale(1 0)"><stop/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#g)"/>',
            '<defs><linearGradient id="g"><stop offset="-.1"/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#g)"/>',
            '<defs><linearGradient id="g"><stop offset=".8"/><stop offset=".2"/></linearGradient></defs><rect width="40" height="20" fill="url(#g)"/>',
            '<defs><radialGradient id="g" fx="20%" fy="50%"><stop/><stop offset="1"/></radialGradient></defs><circle cx="50" cy="50" r="30" fill="url(#g)"/>',
            '<defs><radialGradient id="default"><stop/><stop offset="1"/></radialGradient></defs><circle cx="50" cy="50" r="28" fill="url(#default)"/>',
            '<defs><radialGradient id="g" gradientUnits="userSpaceOnUse" cx="50" cy="50" r="45"><stop/><stop offset="1"/></radialGradient></defs><ellipse cx="50" cy="50" rx="40" ry="20" fill="url(#g)"/>',
            '<defs><linearGradient id="g"><stop stop-color="hsl(0,100%,50%)"/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#g)"/>',
            '<defs><linearGradient id="g" color-interpolation="linearRGB"><stop/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#g)"/>',
            '<defs><linearGradient id="g"><stop/><stop offset="1"/></linearGradient></defs><path d="M0 0L40 20" stroke="url(#g)" fill="none"/>',
            '<defs><linearGradient id="g"><stop/><stop offset="1"/></linearGradient></defs><rect width="40" height="20" fill="url(#g) red"/>',
        ]
        for content in invalid:
            with self.subTest(content=content),self.assertRaises(ValueError):import_svg(document(content))

    def test_stops_inherit_current_color_apply_alpha_and_preserve_transparent_rgb(self):
        source=document('<defs><linearGradient id="alpha">'
            '<stop offset="0" stop-color="currentColor" stop-opacity=".2"/>'
            '<stop offset="1" stop-color="rgba(100%,50%,0%,.5)"/></linearGradient></defs>'
            '<rect width="100" height="50" fill="url(#alpha)" fill-opacity="25%"/>',
            'width="400" height="200" color="#204060"')
        fill=leaves(import_svg(source))[0]['style']['fill']
        self.assertEqual(fill['stops'],[[0.0,'204060',5.0],[100.0,'FF8000',12.5]])
        self.assertEqual(sample_stops([[0,'FF0000',0],[1,'0000FF',1]],.5),[127.5,0,127.5,.5])

    def test_invalid_gradient_fails_before_output_files_are_created(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory);source=folder/'invalid.svg';target=folder/'result.pptx'
            source.write_text(document('<defs><linearGradient id="broken" href="#missing"/>'
                '</defs><rect width="40" height="20" fill="url(#broken)"/>'))
            with self.assertRaisesRegex(ValueError,'missing gradient'):
                compile_svg_main(['--svg',str(source),'--output',str(target)])
            self.assertFalse(target.exists())
            self.assertFalse(target.with_suffix('.scene.json').exists())


if __name__=='__main__':unittest.main()
