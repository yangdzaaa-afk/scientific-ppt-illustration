# SPDX-License-Identifier: MIT
"""Identical topology, different source treatment; dark metal is not permission to polish it."""
import json
from hashlib import sha256
from pathlib import Path
import shutil, sys

import pytest
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx import Presentation
from reference_reconstruction import build,plan,reconstruction_handoff
from scientific_ppt import run_request
from reference_style import bind_enhancement_request


def source(folder,look):
    flat=(66,119,147);im=Image.new('RGB',(240,150),'white');draw=ImageDraw.Draw(im)
    draw.rectangle((174,66,211,80), fill=(83,87,92))
    bounds=(44,29,135,120)
    if look=='outline':draw.ellipse(bounds,fill='white',outline=(38,42,47),width=4)
    elif look=='flat':draw.ellipse(bounds,fill=flat)
    else:
        # Synthetic known material for evaluation only; local colours are
        # source facts, not scientific identity inferred from pixels.
        for y in range(29,121):
            for x in range(44,136):
                u=(x-89.5)/46;v=(y-74.5)/46;r=u*u+v*v
                if r>1:continue
                if look=='mild':vals=[c+13*u+7*v for c in flat]
                else:
                    from math import exp,sqrt
                    zz=sqrt(1-r);lighting=max(0,-.42*u-.55*v+.71*zz)
                    glint=exp(-((u+.35)**2+(v+.4)**2)/.018)
                    vals=[c*(.48+.58*lighting)+glint*155 for c in flat]
                im.putpixel((x,y),tuple(max(0,min(255,round(c))) for c in vals))
    path=folder/(look+'.png');im.save(path);return path


def recipe(folder,path,policy=None,kind='legacy',appearance='auto'):
    spec={'source':path.name,'sha256':sha256(path.read_bytes()).hexdigest(),'delivery_mode':'Native','width_mm':120,'visual_review':False}
    if policy is not None:spec['style_policy']=policy
    if kind=='legacy':
        spec['objects']=[{'id':'metal','kind':'sphere','role':'metal','fill':'427793','box_px':[44,29,92,92],'appearance':appearance},
                         {'id':'scale','kind':'rect','box_px':[174,66,38,15],'fill':'53575C'}]
    else:
        del spec['width_mm']
        spec['scene_ir']={'schema_version':1,'page':{'width':240,'height':150},'objects':[
            {'id':'metal','type':'group','children':[
                {'id':'observed-body','type':'sphere_material','geometry':{'frame':{'center':[90,75],'radius':46},
                 'material':{'material':'ceramic','base_rgb':'356278','roughness':.15,'specular_strength':.26,'edge_darkening':.81},
                 'appearance':{'kind':'projected_gloss','light_from':[-.65,-.76],'gloss':False}}},
                {'id':'observed-primary-glint','type':'ellipse','geometry':{'x':63.5,'y':46.1,'width':20,'height':20},
                 'style':{'fill':{'path':'circle','focus':[.5,.5],'stops':[[0,'FFFFFF',89],[30,'FFFFFF',70],[68,'FFFFFF',20],[100,'FFFFFF',0]]},'stroke':None}}]},
            {'id':'scale','type':'rect','geometry':{'x':174,'y':66,'width':38,'height':15},'style':{'fill':'53575C'}}]}
    dest=folder/(path.stem+'-'+kind+'.json');dest.write_text(json.dumps(spec));return dest


@pytest.mark.parametrize('look,expected',[('flat','flat'),('outline','source_outline'),('mild','source_linear_shading')])
def test_preserve_measured_paint_not_role_or_generic_polish(tmp_path,look,expected):
    path=source(tmp_path,look);cfg=recipe(tmp_path,path)
    original=cfg.read_bytes(),path.read_bytes()
    target=tmp_path/'output'
    state=run_request('忠实按参考图重绘可编辑 PPT',sources=[path,cfg],destination=target)
    assert state['status']=='succeeded',state
    report=json.loads((target/'reconstruction.json').read_text())
    assert report['style_policy']['mode']=='preserve'
    assert report['scene']['materials'][0]['appearance']==expected
    counts=report['native_style_gate']['native_paint_counts']
    assert counts==({'gradFill':1} if look=='mild' else {})
    shape=Presentation(target/'figure.pptx').slides[0].shapes[0]
    if look=='outline':assert shape._element.xpath('./p:spPr/a:ln/a:solidFill/a:srgbClr')[0].get('val')=='262A2F'
    if look=='flat':assert shape._element.xpath('./p:spPr/a:solidFill/a:srgbClr')[0].get('val')=='427793'
    if look=='mild':assert shape._element.xpath('./p:spPr/a:gradFill/a:lin')
    assert original==(cfg.read_bytes(),path.read_bytes())


def test_contrary_glossy_scene_cannot_style_a_plain_source_but_observed_gloss_remains_available(tmp_path):
    flat=source(tmp_path,'flat');cfg=recipe(tmp_path,flat,kind='advanced')
    with pytest.raises(ValueError,match='Preserve reference style'):build(cfg,tmp_path/'must-not-publish')
    assert not (tmp_path/'must-not-publish').exists()
    gloss=source(tmp_path,'gloss');cfg2=recipe(tmp_path,gloss,{'source_look':'shaded'},kind='advanced')
    result=build(cfg2,tmp_path/'matched')
    assert result['style_policy']['mode']=='preserve'
    assert result['native_style_gate']['native_paint_counts'].get('gradFill',0)>=2
    assert result['delivery_boundary']['reference_image_used'] is False
    assert len(Presentation(tmp_path/'matched/figure.pptx').slides[0].shapes[0].shapes)==2
    assert not any('rim reflection' in s.name for s in Presentation(tmp_path/'matched/figure.pptx').slides[0].shapes[0].shapes)
    packet=reconstruction_handoff(flat,'重绘参考图，不要增加质感')
    assert packet['style_policy']['plain_native_guard']
    assert 'stroke' in packet['capability_handoffs'][0]['parameters']
    assert not any('appearance.kind=projected_gloss' in r['parameters'] for r in packet['capability_handoffs'])
    assert packet['optional_for_changed_style_or_separate_data']


def test_enhancement_requires_actual_instruction_and_never_inherits_previous_request(tmp_path):
    path=source(tmp_path,'flat')
    with pytest.raises(ValueError,match='requested style change'):plan(recipe(tmp_path,path,{'mode':'enhance'}))
    quote='添加柔和的金属高光'
    cfg=recipe(tmp_path,path,{'mode':'enhance','requested_change':quote},kind='advanced')
    state=run_request('按参考图重绘可编辑PPT，保持原样',sources=[path,cfg],destination=tmp_path/'wrong')
    assert state['status']!='succeeded' and not (tmp_path/'wrong').exists()
    for text in ('不要'+quote,'不要高光，只要普通线稿','重绘可编辑 PPT'):
        with pytest.raises(ValueError):bind_enhancement_request({'mode':'enhance','requested_change':quote},text)
    good=run_request('按参考图重绘可编辑 PPT，'+quote,sources=[path,cfg],destination=tmp_path/'enhanced')
    assert good['status']=='succeeded',good
    result=json.loads((tmp_path/'enhanced/reconstruction.json').read_text())
    assert result['style_policy']['mode']=='enhance' and result['native_style_gate']['native_paint_counts']['gradFill']>=2


def test_sparse_shading_is_not_overruled_by_majority_white(tmp_path):
    im=Image.new('RGB',(800,500),'white')
    for i in range(32):im.putpixel((30+i,30),(i*5,50,70))
    src=tmp_path/'mixed.png';im.save(src)
    assert not reconstruction_handoff(src)['style_policy']['plain_native_guard']


def test_visually_verify_preserved_flat_outline_and_gentle_ramp_against_same_shape_enhanced(tmp_path):
    from visual_pdf_host import render_pdfs

    np=pytest.importorskip('numpy');fitz=pytest.importorskip('fitz')
    files=[];sources={}
    for look in ('outline','flat','mild','gloss'):
        src=source(tmp_path,look);sources[look]=np.asarray(Image.open(src),dtype=float)
        cfg=recipe(tmp_path,src,kind='advanced' if look=='gloss' else 'legacy')
        build(cfg,tmp_path/(look+'-out'));f=tmp_path/(look+'.pptx')
        shutil.copyfile(tmp_path/(look+'-out')/'figure.pptx',f);files.append(f)
    # Control: identical source and geometry, explicit redesign unrelated to
    # whether the material label happens to be metal.
    cfg=recipe(tmp_path,tmp_path/'flat.png',{'mode':'enhance','requested_change':'Add metallic highlights'},kind='advanced')
    build(cfg,tmp_path/'control-out');control=tmp_path/'control.pptx';shutil.copyfile(tmp_path/'control-out/figure.pptx',control)
    render_pdfs(tmp_path, [*files, control])
    metrics={}
    def pixels(name):
        with fitz.open(tmp_path/(name+'.pdf')) as pdf:
            p=pdf[0];pix=p.get_pixmap(matrix=fitz.Matrix(240/p.rect.width,150/p.rect.height),alpha=False)
            im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize((240,150),Image.Resampling.LANCZOS)
            return np.asarray(im,dtype=float)
    yy,xx=np.indices((150,240));core=((xx-89.5)/46)**2+((yy-74.5)/46)**2<.55
    for look in sources:
        pix=pixels(look);metrics[look]=float(np.abs(pix-sources[look])[core].mean())
    assert max(metrics['outline'],metrics['flat'])<1
    assert metrics['mild']<3
    flat=pixels('flat');glossy=pixels('control')
    assert np.abs(glossy-flat)[core].mean()>9 and glossy[core].std(axis=0).mean()>6
    assert np.abs(pixels('outline')-sources['outline'])[25:125,40:140].mean()<10


def test_thin_ink_stroke_cannot_authorize_unrequested_gradient(tmp_path):
    from reference_style import source_style
    im = Image.new('RGB', (160, 100), 'white')
    draw = ImageDraw.Draw(im)
    draw.rectangle((20, 30, 80, 60), fill='black')
    for x in range(81, 88):
        for y in (40, 41):
            im.putpixel((x, y), (10*(x-80)+y-40,)*3)
    src = tmp_path/'flat.png'
    im.save(src)
    assert source_style(src)['antialias_only_palette']
    config = tmp_path/'plan.json'
    config.write_text(json.dumps({
        'source': src.name, 'sha256': sha256(src.read_bytes()).hexdigest(),
        'width_mm': 100, 'objects': [
            {'id': 'block', 'kind': 'rect', 'box_px': [20, 30, 61, 31],
             'fill': {'stops': [[0, 'FFFFFF', 100], [100, '000000', 100]]}}
        ]
    }))
    result = run_request('按参考图重绘可编辑PPT，保持原样', sources=[src, config],
                         destination=tmp_path/'wrong')
    assert 'gradFill' in str(result) and not (tmp_path/'wrong').exists()
    # A different hue or a separate ramp cannot be dismissed as text.
    im.putpixel((86, 40), (40, 100, 70))
    im.save(src)
    assert not source_style(src)['plain_native_guard']
    im.putpixel((86, 40), (60,)*3)
    for x in range(84, 88):
        im.putpixel((x, 52), (20*(x-80),)*3)
    im.save(src)
    assert not source_style(src)['plain_native_guard']


def test_antialiased_art_and_tiny_genuine_gradient_do_not_share_a_classifier(tmp_path):
    from reference_style import source_style
    big=Image.new('RGB',(960,600),'white');draw=ImageDraw.Draw(big)
    draw.ellipse((176,116,540,480),fill=(66,119,147))
    im=big.resize((240,150),Image.Resampling.BOX)
    p=tmp_path/'edges.png';im.save(p);a=source_style(p)
    assert a['exact_palette_size_if_at_most_8'] is None and a['antialias_only_palette'] and a['plain_native_guard']
    for y in range(20,29):
        for x in range(190,205):im.putpixel((x,y),(10+(x-190)*7,48+(y-20)*8,81))
    im.save(p);a=source_style(p)
    assert not a['antialias_only_palette'] and not a['plain_native_guard']


def test_gentle_or_flat_scene_group_cannot_smuggle_nested_gloss(tmp_path):
    src=source(tmp_path,'mild')
    f=recipe(tmp_path,src,{'source_look':'light_shading'},kind='advanced')
    with pytest.raises(ValueError,match='Preserve reference style'):plan(f)
    s=json.loads(f.read_text());s['style_policy']={'source_look':'mixed'}
    child=s['scene_ir']['objects'][0]
    s['scene_ir']['objects'][0]={'id':'panel','type':'group','metadata':{'reference_look':'flat'},'children':[child]}
    f.write_text(json.dumps(s))
    with pytest.raises(ValueError,match='Preserve reference style'):build(f,tmp_path/'mixed-invalid')
    assert not (tmp_path/'mixed-invalid').exists()


def test_auto_surface_preserves_flat_cells_without_flattening_a_genuinely_shaded_cell(tmp_path):
    from figure_reconstruction import describe
    im=Image.new('RGB',(200,150),'white');draw=ImageDraw.Draw(im)
    centers=[(44,42),(145,42),(44,100),(145,100)]
    for i,(x,y) in enumerate(centers):draw.ellipse((x-15,y-15,x+15,y+15),fill=['#227788','#EE9944'][i%2])
    # Unrelated graded legend gives this image more than eight colours. It
    # does not authorize glossy particles at the four separate flat sites.
    for i in range(50):draw.line((20+i,136,20+i,142),fill=(30+i*3,70,110))
    path=tmp_path/'surface-source.png';im.save(path)
    spec={'source':path.name,'sha256':describe(path.read_bytes())['sha256'],'width_mm':100,
          'objects':[{'id':'patch','kind':'surface','corners_px':[[44,42],[145,42],[145,100],[44,100]],
                      'diameters_px':[30,30],'colors':[['227788','EE9944'],['227788','EE9944']],'appearance':'auto'}]}
    req=tmp_path/'surface-plan.json';req.write_text(json.dumps(spec));res=build(req,tmp_path/'flat-cells')
    assert res['native_style_gate']['native_paint_counts']=={}
    for y in range(30,54):
        for x in range(32,56):
            if (x-44)**2+(y-42)**2<140:im.putpixel((x,y),(50+2*(x-32),115+(y-30),133))
    im.save(path);spec['sha256']=describe(path.read_bytes())['sha256'];req.write_text(json.dumps(spec))
    with pytest.raises(ValueError,match='do not automatically flatten or polish'):build(req,tmp_path/'must-review')
    assert not (tmp_path/'must-review').exists()


def test_bare_flat_image_does_not_silently_ignore_an_explicit_change_of_finish(tmp_path):
    p=source(tmp_path,'flat')
    matched=reconstruction_handoff(p,'按参考图重绘，保留原图已有的高光')
    assert 'review_enhancement_request' not in matched
    enhanced=run_request('按参考图重绘可编辑 PPT，添加柔和的金属高光',sources=[p],destination=tmp_path/'raw')
    assert enhanced['status']=='needs_input' and not (tmp_path/'raw').exists()
    packet=enhanced['reference_inspection']
    assert packet['review_enhancement_request']=={'mode':'enhance','requested_change':'添加柔和的金属高光'}
    assert any('appearance.kind=projected_gloss' in r['parameters'] for r in packet['capability_handoffs'])
