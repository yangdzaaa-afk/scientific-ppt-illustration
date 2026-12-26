# SPDX-License-Identifier: MIT
import json
import sys
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import pytest
from PIL import Image, ImageDraw

np=pytest.importorskip('numpy');pytest.importorskip('scipy');pytest.importorskip('skimage')
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from reference_visible_polygons import extract, propose, selected_plan
from reference_reconstruction import build,reconstruction_handoff


def fixture(tmp,variant='positive'):
    output=tmp/'reference.png';im=Image.new('RGB',(320,240),'#F7F5EB');d=ImageDraw.Draw(im)
    if variant=='positive':
        d.polygon([(32,59),(237,59),(237,157),(180,157),(180,134),(32,134)],fill='#477E8C')
        d.polygon([(99,32),(120,32),(152,194),(121,194)],fill='#BD7C5B')
        d.polygon([(202,175),(279,175),(264,206),(208,212)],fill='#9B935F')
    elif variant=='hole':
        d.rectangle((40,40,240,190),fill='#432C34');d.ellipse((104,80,145,122),fill='#F7F5EB')
    elif variant=='thin':
        for i in range(20):d.line((40,25+i*7,281,25+i*7),fill='black',width=2)
    elif variant=='circle':d.ellipse((55,51,218,206),fill='#432C34')
    elif variant=='shaded':
        a=np.asarray(im).copy();xx,yy=np.meshgrid(np.arange(230),np.arange(145));a[40:185,45:275]=np.stack([xx,yy,xx//2+yy//2],axis=-1);im=Image.fromarray(a)
    elif variant=='border':d.rectangle((0,0,150,130),fill='#432C34')
    elif variant=='tiny':d.rectangle((40,40,42,43),fill='black')
    im.save(output);return output


def test_png_only_proposes_measured_concave_and_separate_fragments_no_pptx(tmp_path):
    src=fixture(tmp_path);out=tmp_path/'review';expected=sha256(src.read_bytes()).hexdigest()
    receipt=propose(src,out);r=json.loads((out/'candidates.json').read_text())
    assert receipt['status']=='review_required' and not receipt['pptx_written'] and len(json.dumps(receipt))<1100
    assert not list(out.glob('*.pptx')) and 'scene_ir' not in r and r['sha256']==expected
    assert r['covered_nonpaper_fraction']>.96 and len(r['candidates'])==4
    same=[row for row in r['candidates'] if row['rgb']=='477E8C'];assert len(same)==2
    assert any(len(row['polygon_px'])>4 for row in same) and all(row['mask_self_iou']>.97 for row in same)
    assert all(len(row['polygon_px'])<=12 for row in r['candidates'])
    # A rear continuation behind the occluder must not be silently filled.
    from PIL import ImageDraw
    for row in same:
        mask=Image.new('L',(320,240),0);ImageDraw.Draw(mask).polygon([tuple(p)for p in row['polygon_px']],fill=255)
        assert mask.getpixel((117,93))==0
    assert (out/'review.png').is_file() and sha256(src.read_bytes()).hexdigest()==expected
    handoff=reconstruction_handoff(src,'复刻装置');assert 'visible-polygons' in handoff['other_scientific_input_guides']['visible_flat_polygons']


def test_selected_actual_plan_built_native_no_hidden_ir_or_media(tmp_path):
    src=fixture(tmp_path);out=tmp_path/'review';r=propose(src,out);raw=out/'candidates.json';chosen=json.loads(raw.read_bytes())['candidates'][0]
    plan=tmp_path/'selected.json';q=selected_plan(src,raw,r['candidate_sha256'],{chosen['id']:'夹具可见面'},plan)
    assert q['manual_vertices']==0
    spec=json.loads(plan.read_text());scene=spec['scene_ir']
    assert len(scene['objects'])==2 and scene['objects'][0]['id']=='ReferencePaper'
    native=scene['objects'][1]['children'];assert len(native)==1 and native[0]['id']=='夹具可见面'
    assert [row[1:]for row in native[0]['geometry']['commands'][:-1]]==chosen['polygon_px']
    dest=tmp_path/'bundle';f=build(plan,dest);assert f['delivery_mode']=='Native'
    with ZipFile(dest/'figure.pptx')as z:
        slide=z.read('ppt/slides/slide1.xml');assert b'<p:pic>' not in slide and not any(n.startswith('ppt/media/')for n in z.namelist())
        assert '夹具可见面'.encode() in slide and b'gradFill' not in slide
    assert f['quality_gate']['reference_visual_comparison']=='not_run'


@pytest.mark.parametrize('variant',['hole','thin','circle','shaded','border','tiny'])
def test_non_identifiable_or_unrepresentable_shapes_fail_closed(tmp_path,variant):
    p=fixture(tmp_path,variant);q=extract(p);assert not q['candidates'] and q['status']=='no_candidates' and q['reason']


@pytest.mark.parametrize('mistake',['id','duplicate','empty','reserved','tampered','changed_png','wrong_hash','dest_exists'])
def test_selection_fails_closed_without_overwriting_source_or_destination(tmp_path,mistake):
    src=fixture(tmp_path);directory=tmp_path/'review';receipt=propose(src,directory);report=directory/'candidates.json';r=json.loads(report.read_text())
    names={'F001':'A','F002':'B'};expect=receipt['candidate_sha256'];o=tmp_path/'plan.json'
    if mistake=='id':names={'Z999':'False'}
    if mistake=='duplicate':names['F002']='A'
    if mistake=='empty':names={}
    if mistake=='reserved':names['F001']='ReferencePaper'
    if mistake=='wrong_hash':expect='0'*64
    if mistake=='tampered':
        r['candidates'][0]['polygon_px'][0][0]+=1.0;report.write_text(json.dumps(r));expect=sha256(report.read_bytes()).hexdigest()
    if mistake=='changed_png':
        im=Image.open(src);im.putpixel((1,1),(3,5,8));im.save(src)
    if mistake=='dest_exists':o.write_bytes(b'keep')
    with pytest.raises(ValueError):selected_plan(src,report,expect,names,o)
    assert o.read_bytes()==b'keep' if mistake=='dest_exists' else not o.exists()


def test_candidate_output_cannot_replace_existing(tmp_path):
    src=fixture(tmp_path);out=tmp_path/'review';out.mkdir();(out/'keep').write_bytes(b'keep')
    with pytest.raises(ValueError):propose(src,out)
    assert (out/'keep').read_bytes()==b'keep' and not (out/'candidates.json').exists()


def test_reject_non_png_files(tmp_path):
    file=tmp_path/'wrong.jpg';Image.new('RGB',(120,120),'white').save(file)
    with pytest.raises(ValueError,match='PNG'):extract(file)


def test_two_notches_preserve_the_visible_face_without_guessing_hidden_ink(tmp_path):
    src=tmp_path/"cut.png"
    im=Image.new("RGB",(430,220),"white")
    draw=ImageDraw.Draw(im)
    draw.rectangle((30,20,400,190),fill="#426278")
    for x in (95,265):
        draw.polygon([(x,200),(x,105),(x+20,83),(x+51,83),(x+30,105),(x+30,200)],fill="white")
    im.save(src)
    r=extract(src)
    assert len(r["candidates"]) == 2 and r["covered_nonpaper_fraction"]==1
    assert all(c["mask_self_iou"]>=.97 and c["partition"]=="visible_fragment" for c in r["candidates"])
