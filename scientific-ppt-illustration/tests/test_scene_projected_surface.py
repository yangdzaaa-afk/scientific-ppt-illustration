# SPDX-License-Identifier: MIT
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import patch_pptx, read_inventory
from pptx import Presentation
from pptx_primitives import U
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_projected_surface import register_projected_surface_scene


def compiler(**kw):
    return SceneCompiler(registry=register_projected_surface_scene(default_registry(),PreparedGeometry),**kw)


def scene():
    return {'schema_version':1,'page':{'width':250,'height':150},'parameters':{'rx':20},
        'objects':[{'id':'support','type':'projected_surface','metadata':{'role':'illustrative_projection'},
                    'geometry':{'corners':[[48,47],[160,52],[196,82],[26,76]],'radii':['rx',14],
                       'palette':{'neutral':'AEBAB1','tracer':'DA9645','front':'405973'},
                       'rows':[{'sites':['neutral','tracer','neutral']},
                               {'v':.55,'span':[.08,.91],'sites':['tracer','neutral','tracer'],'reverse':True},
                               {'sites':['front','front','front'],'radii':[24,20],'offsets':{'1':[2,-.5]}}],
                       'appearance':{'gloss':True,'light_from':[-1,-1],'rim_fraction':.015}}}]}


class ProjectedSurfaceTests(TestCase):
    def test_projected_center_and_order_survive_reopen_subgroups_are_targetable(self):
        s=scene();before=deepcopy(s);compiled=compiler().compile(s)
        self.assertEqual(s,before)
        prep=compiler().prepare(s)[3][0].geometry
        self.assertEqual(prep.shape_count,1+3+3*9)
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/'before.pptx';dst=src.with_name('after.pptx')
            compiled.canvas.save(src)
            with ZipFile(src) as z:self.assertFalse(any(n.startswith('ppt/media/') for n in z.namelist()))
            deck=Presentation(src);top=deck.slides[0].shapes[0]
            self.assertEqual([g.name for g in top.shapes],[f'support/row-{i}' for i in range(1,4)])
            self.assertEqual([g.name.rsplit('/',1)[-1] for g in top.shapes[1].shapes],['site-3','site-2','site-1'])
            last=top.shapes[2].shapes[1]
            self.assertAlmostEqual((last.left+last.width/2)/U,113)
            self.assertAlmostEqual((last.top+last.height/2)/U,78.5)
            original=src.read_bytes()
            patch_pptx(src,dst,[{'slide':1,'within_semantic_id':'support/row-3/site-2',
                                'role':'body','gradient_stops':[{'index':2,'rgb':'AABBCC'}]}])
            result=Presentation(dst).slides[0].shapes[0]
            for i in (0,1):self.assertEqual(top.shapes[i]._element.xml,result.shapes[i]._element.xml)
            self.assertEqual(last.shapes[-1]._element.xml,result.shapes[2].shapes[1].shapes[-1]._element.xml)
            self.assertEqual(result.shapes[2].shapes[1].shapes[0]._element.xpath('.//a:gs[2]/a:srgbClr')[0].get('val'),'AABBCC')
            self.assertEqual(original,src.read_bytes())
            inv=read_inventory(dst)['slides'][0]['shapes']
            self.assertEqual(sum(n.get('metadata',{}).get('palette_key')=='tracer' and n['metadata'].get('role')=='projected_site' for n in inv),3)

    def test_bulk_palette_changes_only_diffuse_layer_of_three_sites(self):
        c=compiler().compile(scene())
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/'source.pptx';dst=src.with_name('edited.pptx');c.canvas.save(src)
            patch_pptx(src,dst,[{'slide':1,'batch_edit':{'select':{'within_semantic_id':'support',
                'role':'body','metadata':{'palette_key':'tracer'}},'expected':3,
                'set':{'gradient_stops':[{'index':4,'rgb':'990055'}]}}}])
            a=Presentation(src).slides[0].shapes[0];b=Presentation(dst).slides[0].shapes[0];changes=[]
            for row,updated in zip(a.shapes,b.shapes,strict=True):
                for site,edited in zip(row.shapes,updated.shapes,strict=True):
                    self.assertEqual(site.shapes[1]._element.xml,edited.shapes[1]._element.xml)
                    if site.shapes[0]._element.xml != edited.shapes[0]._element.xml:
                        changes.append(site.name)
                        self.assertEqual(edited.shapes[0]._element.xpath('.//a:gs[4]/a:srgbClr')[0].get('val'),'990055')
            self.assertCountEqual(changes,['support/row-1/site-2','support/row-2/site-1','support/row-2/site-3'])

    def test_measured_spans_one_row_with_transform_and_asymmetric_silhouette(self):
        s=scene();obj=s['objects'][0];obj['transform']={'translate':[10,5],'scale':2}
        g=obj['geometry'];del g['corners']
        g['rows']=[{'start':[10,20],'end':[55,23],'sites':['neutral','front'],'radii':[8,4]}]
        g['appearance']['gloss']=False
        prepared=compiler().prepare(s)[3][0].geometry
        self.assertEqual(prepared.bounds,(14,37,136,59))
        self.assertEqual(prepared.shape_count,1+1+2*2)
        self.assertEqual(len(compiler().compile(s).objects['support'].shapes[0].shapes),2)

    def test_invalid_projection_palette_budget_and_implicit_edits_fail_before_drawing(self):
        cases=[lambda g:g.update(corners=[[0,0],[100,100],[0,100],[100,0]]),
               lambda g:g.update(palette={'neutral':'01234Z'}),lambda g:g['rows'][0].update(sites=['bad','tracer']),
               lambda g:g['rows'][0].update(reverse=1),lambda g:g['rows'][1].update(v=2),
               lambda g:g['rows'][0].update(start=[0,0]),lambda g:g['rows'][0].update(offsets={'10':[1,0]}),
               lambda g:g.update(radii=[0,1]),lambda g:g['appearance'].update(unknown=0),
               lambda g:g['rows'][0].update(sites=['neutral']),lambda g:g.update(rows=g['rows']*500)]
        for mut in cases:
            v=scene();mut(v['objects'][0]['geometry'])
            with self.subTest(fn=mut),patch('scene_compiler.Canvas') as Canvas,self.assertRaises(ValueError):
                try:compiler().compile(v)
                finally:Canvas.assert_not_called()
        with patch('scene_compiler.Canvas') as Canvas,self.assertRaisesRegex(ValueError,'budget'):
            try:compiler(max_shapes=30).compile(scene())
            finally:Canvas.assert_not_called()


def test_rendered_front_row_occludes_back_row_and_reversing_order_reverses_overlap(tmp_path):
    import shutil,subprocess,pytest
    soffice=shutil.which('soffice') or shutil.which('libreoffice')
    if not soffice:pytest.skip('LibreOffice rendering host unavailable')
    np=pytest.importorskip('numpy');fitz=pytest.importorskip('fitz')
    rows=[{'start':[65,60],'end':[125,60],'sites':['red','red']},
          {'start':[70,63],'end':[130,63],'sites':['blue','blue']}]
    files=[]
    for name,order in [('blue',rows),('red',list(reversed(rows)))]:
        obj={'id':'slab','type':'projected_surface','geometry':{'rows':order,'radii':[24,21],
             'palette':{'red':'AA2222','blue':'2244AA'},'appearance':{'gloss':False}}}
        path=tmp_path/(name+'.pptx')
        compiler().compile({'schema_version':1,'page':{'width':200,'height':120},'objects':[obj]}).canvas.save(path)
        files.append(path)
    subprocess.run([soffice,'-env:UserInstallation='+(tmp_path/'profile').as_uri(),'--headless','--convert-to','pdf',
                    '--outdir',str(tmp_path),*map(str,files)],check=True,timeout=90,capture_output=True)
    def pixel(key):
        with fitz.open(tmp_path/(key+'.pdf')) as pdf:
            p=pdf[0];pix=p.get_pixmap(matrix=fitz.Matrix(200/p.rect.width,120/p.rect.height),alpha=False)
            a=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
            return a[60:64,65:69].mean(axis=(0,1))
    front,back=pixel('blue'),pixel('red')
    assert front[2]>front[0]+70 and back[0]>back[2]+70
