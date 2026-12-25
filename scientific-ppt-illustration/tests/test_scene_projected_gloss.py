# SPDX-License-Identifier: MIT
"""Native fixed-view sphere material profile, not a physical 3D reconstruction."""
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx import Presentation
from pptx_primitives import U
from edit_native import patch_pptx
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_sphere_material import register_sphere_material_scene
from sphere_material import SphereBudget

def scene():
    return {'schema_version':1,'page':{'width':320,'height':200},'parameters':{'a':.6,'r':30,'power':-.7},
            'objects':[{'type':'group','id':'layer','transform':{'translate':[8,4],'scale':1.5},'children':[
                {'type':'sphere_material','id':'atom','geometry':{
                    'frame':{'center':[65,55],'radius':'r'},
                    'material':{'material':'metal','base_rgb':'A9443D','opacity':80},
                    'appearance':{'kind':'projected_gloss','aspect_y':'a','light_from':['power',-1],
                                  'rim_fraction':.02,'shadow':True}}}]}]}

def compiler(budget=SphereBudget()):
    return SceneCompiler(registry=register_sphere_material_scene(default_registry(),PreparedGeometry,budget=budget))

class ProjectedGlossTests(TestCase):
    def test_native_elliptical_group_geometry_lighting_and_opacity_survive_reopen(self):
        value=scene();orig=deepcopy(value);c=compiler()
        prepared=c.prepare(value)[3][0].children[0].geometry
        self.assertEqual(prepared.shape_count,3)
        self.assertEqual(prepared.bounds,(60.5,59.5,150.5,113.5))
        result=c.compile(value)
        self.assertEqual(value,orig)
        with TemporaryDirectory() as tmp:
            target=Path(tmp)/'figure.pptx';result.canvas.save(target)
            with ZipFile(target) as z:self.assertFalse(any(s.startswith('ppt/media/') for s in z.namelist()))
            atom=Presentation(target).slides[0].shapes[0].shapes[0]
            body,glint=list(atom.shapes)
            self.assertEqual(atom.name,'atom')
            self.assertEqual([s.name for s in atom.shapes],['atom / sphere','atom / reflection'])
            self.assertEqual(body._element.xpath('.//a:prstGeom')[0].get('prst'),'ellipse')
            self.assertAlmostEqual(body.width/U,90);self.assertAlmostEqual(body.height/U,54)
            self.assertEqual(body._element.xpath('.//a:path')[0].get('path'),'circle')
            stops=body._element.xpath('./p:spPr/a:gradFill/a:gsLst/a:gs')
            self.assertEqual(len(stops),6)
            self.assertTrue(all(s.xpath('.//a:alpha')[0].get('val')=='80000' for s in stops))
            self.assertEqual(glint._element.xpath('.//a:gs[last()]//a:alpha')[0].get('val'),'0')
            self.assertTrue(body._element.xpath('.//a:outerShdw'))
            self.assertEqual(body._element.xpath('./p:spPr/a:ln')[0].get('w'),str(round(45*.02*U)))

    def test_light_reverses_reflection_and_focus_not_silhouette_and_no_gloss_has_no_reflection(self):
        value=scene();geo=value['objects'][0]['children'][0]['geometry']
        def read(light):
            geo['appearance']['light_from']=light
            shapes=compiler().compile(value).objects['atom'].shapes;body,glint=shapes
            f=body._element.xpath('.//a:fillToRect')[0]
            return (body.left,body.top,body.width,body.height),(glint.left+glint.width/2,glint.top+glint.height/2),tuple(int(f.get(k)) for k in ('l','t'))
        neg=read([-1,-1]);pos=read([1,1]);self.assertEqual(neg[0],pos[0])
        self.assertTrue(all(a<b for a,b in zip(neg[1],pos[1])))
        self.assertTrue(all(a<b for a,b in zip(neg[2],pos[2])))
        geo['appearance'].update(gloss=False,shadow=False)
        atom=compiler().compile(value).objects['atom']
        self.assertEqual(len(atom.shapes),1);self.assertFalse(atom.shapes[0]._element.xpath('.//a:outerShdw'))

    def test_optional_rim_is_editable_within_stable_semantic_group(self):
        value=scene();g=value['objects'][0]['children'][0]['geometry']
        g['appearance'].update(rim_light_from=[1,-1],rim_light_opacity=.7)
        c=compiler();prepared=c.prepare(value)[3][0].children[0].geometry
        self.assertEqual((prepared.shape_count,prepared.path_commands),(4,4))
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/'initial.pptx';dst=src.with_name('revision.pptx')
            c.compile(value).canvas.save(src)
            original=src.read_bytes()
            patch_pptx(src,dst,[{'slide':1,'within_semantic_id':'atom','role':'rim_reflection',
                                'gradient_stops':[{'index':1,'rgb':'F0EFF1'}]}])
            before=Presentation(src).slides[0].shapes[0].shapes[0]
            after=Presentation(dst).slides[0].shapes[0].shapes[0]
            self.assertEqual(original,src.read_bytes())
            self.assertEqual(len(after.shapes),3)
            self.assertEqual(after.shapes[-1]._element.xpath('.//a:gs[1]/a:srgbClr')[0].get('val'),'F0EFF1')
            for i in (0,1):self.assertEqual(before.shapes[i]._element.xml,after.shapes[i]._element.xml)
        for key,val in [('rim_light_from',[0,0]),('rim_light_opacity',5)]:
            v=deepcopy(value);v['objects'][0]['children'][0]['geometry']['appearance'][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):compiler().compile(v)

    def test_invalid_plans_reject_before_canvas_and_take_no_legacy_world_fields(self):
        for bucket,vals in (('appearance',{'aspect_y':.01}),('appearance',{'light_from':[0,0]}),
                            ('appearance',{'light_from':[1]}),('appearance',{'gloss':'false'}),
                            ('appearance',{'rim_fraction':.3}),('appearance',{'typo':1}),
                            ('frame',{'screen_right':[1,0,0]}),('material',{'light_direction':[1,1,1]}),
                            ('material',{'base_rgb':'notRGB'})):
            v=scene();v['objects'][0]['children'][0]['geometry'][bucket].update(vals)
            with self.subTest(bucket=bucket,vals=vals),patch('scene_compiler.Canvas') as canvas:
                with self.assertRaises(ValueError):compiler().compile(v)
                canvas.assert_not_called()
        for budget in (SphereBudget(max_shapes=2),SphereBudget(max_stops=8)):
            with self.subTest(budget=budget),self.assertRaisesRegex(ValueError,'budget'):compiler(budget).compile(scene())

    def test_matched_material_controls_affect_body_glint_and_outline(self):
        v=scene();m=v['objects'][0]['children'][0]['geometry']['material']
        def properties():
            body,glint=compiler().compile(v).objects['atom'].shapes
            return body._element.xpath('.//a:gs[1]/a:srgbClr')[0].get('val'),glint.width,body._element.xpath('./p:spPr/a:ln/a:solidFill/a:srgbClr')[0].get('val')
        m.update(roughness=.1,specular_strength=.9,edge_darkening=.1);p=properties()
        m.update(roughness=.9,specular_strength=.1,edge_darkening=.9);q=properties()
        self.assertNotEqual(p[0],q[0]);self.assertGreater(q[1],p[1]);self.assertNotEqual(p[2],q[2])


def test_rendered_light_reversal_moves_bright_region_inside_same_projected_silhouette(tmp_path):
    """Rendered evidence is on LibreOffice; this is not a PowerPoint 3-D test."""
    import shutil, subprocess, pytest
    soffice=shutil.which('soffice') or shutil.which('libreoffice')
    if not soffice:pytest.skip('LibreOffice rendering host unavailable')
    fitz=pytest.importorskip('fitz');np=pytest.importorskip('numpy')
    objects=[]
    for i,(cx,dx) in enumerate([(65,-1),(185,1)]):
        objects.append({'id':f'site-{i}','type':'sphere_material','geometry':{
            'frame':{'center':[cx,65],'radius':40},'material':{'material':'ceramic','base_rgb':'975050'},
            'appearance':{'kind':'projected_gloss','light_from':[dx,0],'aspect_y':.65}}})
    src={'schema_version':1,'page':{'width':250,'height':130},'objects':objects}
    deck=tmp_path/'lights.pptx';compiler().compile(src).canvas.save(deck)
    subprocess.run([soffice,'-env:UserInstallation='+(tmp_path/'profile').as_uri(),'--headless',
                    '--convert-to','pdf','--outdir',str(tmp_path),str(deck)],
                   capture_output=True,check=True,timeout=90)
    with fitz.open(tmp_path/'lights.pdf') as doc:
        page=doc[0];pix=page.get_pixmap(matrix=fitz.Matrix(250/page.rect.width,130/page.rect.height),alpha=False)
        a=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
    xx,yy=np.meshgrid(np.arange(-40,41),np.arange(-26,27))
    # Exclude antialiased outer edges and assess actual light placement, not
    # the declared focus or a count of XML gradient stops.
    mask=(xx/39)**2+(yy/25)**2 < .85
    def center(cx):
        tile=a[65-26:65+27,cx-40:cx+41].mean(axis=2)
        bright=mask & (tile>=np.quantile(tile[mask],.90))
        return xx[bright].mean(),yy[bright].mean()
    left,right=center(65),center(185)
    assert left[0]<-10 and right[0]>10 and abs(right[1]-left[1])<3
    for cx in (65,185):
        assert (a[34,cx]>245).all() and (a[65,cx]<240).all()
