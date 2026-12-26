# SPDX-License-Identifier: MIT
"""Source field, coordinate axes and units must refer to the actual displayed IFD, not nearby numbers."""
from pathlib import Path
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile
import json,sys
import pytest
from lxml import etree as E
from PIL import Image,TiffImagePlugin
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from ome_pixel_size import read_pitch
from raw_micrograph import raw_plan
from scientific_ppt import run_request,_brief_result
NS='http://www.openmicroscopy.org/Schemas/OME/2016-06'
D={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
Q='保留显微原图为图片，添加 50 nm 可编辑比例尺和 ROI [20,15,64,43] 区域框与局部放大图，生成 PPT'
R='保留显微原图，只做 ROI [20,15,64,43] 局部放大图，不要比例尺'
def src(folder,kind='ok',xy=None):
    rgb=kind in ('rgb','other-channels');w,h=168,117
    ratio={'PhysicalSizeX':'.002','PhysicalSizeXUnit':'µm','PhysicalSizeY':'2','PhysicalSizeYUnit':'nm'} if xy is None else xy
    r=E.Element('{'+NS+'}OME',nsmap={None:NS});sub=lambda e,k,**a:E.SubElement(e,'{'+NS+'}'+k,**a)
    im=sub(r,'Image',ID='Image:09');p=sub(im,'Pixels',ID='Pixels:3',DimensionOrder='XYZCT',Type='uint8',SizeX=str(w),SizeY=str(h),SizeC='3' if rgb else '1',SizeZ='1',SizeT='1',**ratio)
    c=sub(p,'Channel',ID='Channel:0:0',SamplesPerPixel='3' if rgb else '1');td=sub(p,'TiffData')
    if kind=='stack':p.set('SizeZ','3')
    if kind=='width':p.set('SizeX',str(w-1))
    if kind=='other-channels':c.set('SamplesPerPixel','1');sub(p,'Channel',ID='Channel:0:1')
    if kind=='two-images':sub(r,'Image',ID='Image:1')
    if kind=='wrong-ifd':td.set('IFD','1')
    if kind=='external':sub(td,'UUID',FileName='separate.tif').text='urn:uuid:af948501-0011-4901-a256-5c4d8a2c48ab'
    if kind=='metadata-only':sub(p,'MetadataOnly')
    if kind=='stage-only':sub(p,'Plane',TheZ='0',TheT='0',TheC='0',PositionX='600',PositionXUnit='nm')
    desc=E.tostring(r,encoding='utf-8',xml_declaration=True);tags=TiffImagePlugin.ImageFileDirectory_v2();tags.tagtype[270]=2;tags[270]=desc
    if kind=='reduced':tags[254]=1
    # Multiple visible landmarks: never use display DPI as calibration.
    img=Image.new('RGB' if rgb else 'L',(w,h),(80,90,105) if rgb else 183)
    img.paste((24,140,55) if rgb else 37,(14,10,83,50));f=folder/(kind+'.ome.tif');img.save(f,tiffinfo=tags,dpi=(300,150));return f,desc

@pytest.mark.parametrize('kind,xy,step,us',[('ok',None,2.,'explicit'),('rgb',{'PhysicalSizeX':'.0125','PhysicalSizeY':'.0125'},12.5,'OME 2016-06 default')])
def test_saved_pixels_native_bar_geometry_and_targeted_edit(tmp_path,kind,xy,step,us):
    f,desc=src(tmp_path,kind,xy);original=f.read_bytes();out=tmp_path/'built';q=Q if kind=='ok' else Q.replace('50 nm','0.25 µm')
    state=run_request(q,sources=f,destination=out);assert state['status']=='succeeded' and original==f.read_bytes()
    report=_brief_result(state)['result']['metadata']['report'];data=report['calibration']
    assert (data['kind'],data['step_nm'],data['physical_xy']['X']['unit_source'],data['description_sha256'])==('OME_XML_2016_06',step,us,sha256(desc).hexdigest())
    deck=out/'microscopy.pptx'
    with ZipFile(deck) as z:
        media=[n for n in z.namelist() if n.startswith('ppt/media/')];assert len(media)==1
        with Image.open(f) as a,Image.open(BytesIO(z.read(media[0]))) as b:assert a.convert('RGB').tobytes()==b.convert('RGB').tobytes()
        r=E.fromstring(z.read('ppt/slides/slide1.xml'))
    groups=r.xpath('.//p:grpSp[p:pic]',namespaces=D);assert len(groups)==2
    for g in groups:
        pic=g.find('p:pic',D);crop=pic.find('p:blipFill/a:srcRect',D);width=168 if crop is None else 168*(1-(int(crop.get('l','0'))+int(crop.get('r','0')))/100000)
        bar,=g.xpath('./p:sp[p:nvSpPr/p:cNvPr[@name="Calibrated bar"]]',namespaces=D)
        label,=g.xpath('./p:sp[p:nvSpPr/p:cNvPr[@name="Calibration"]]/p:txBody/a:p/a:r/a:t/text()',namespaces=D)
        v,u=label.split();display_nm=float(v)*{'µm':1000,'nm':1,'pm':.001}[u]
        ext=lambda n:int(n.find('p:spPr/a:xfrm/a:ext',D).get('cx'))
        assert abs(width*step*ext(bar)/ext(pic)-display_nm)<.003
    output=tmp_path/'edited.pptx';assert run_request('把显微图总览的比例尺改为 25 nm',sources=deck,destination=output)['status']=='succeeded'
    with ZipFile(deck) as a,ZipFile(output) as b:assert all(a.read(k)==b.read(k) for k in a.namelist() if k!='ppt/slides/slide1.xml')

@pytest.mark.parametrize('kind',['width','stack','other-channels','two-images','wrong-ifd','external','metadata-only','reduced'])
def test_no_other_image_plane_or_channel_supplies_a_physical_length(tmp_path,kind):
    f,_=src(tmp_path,kind);before=f.read_bytes();target=tmp_path/'no'
    assert run_request(Q+'，每像素 2 nm',sources=f,destination=target)['status']!='succeeded' and not target.exists()
    assert f.read_bytes()==before

@pytest.mark.parametrize('axes',[{'PhysicalSizeX':'2','PhysicalSizeXUnit':'nm'},
    {'PhysicalSizeX':'2','PhysicalSizeXUnit':'nm','PhysicalSizeY':'2.001','PhysicalSizeYUnit':'nm'},
    {'PhysicalSizeX':'0','PhysicalSizeY':'0'}, {'PhysicalSizeX':'NaN','PhysicalSizeY':'NaN'},
    {'PhysicalSizeX':'3','PhysicalSizeY':'3','PhysicalSizeXUnit':'pixel'}])
def test_unverified_pitch_is_not_overridden_but_unscaled_roi_can_be_retained(tmp_path,axes):
    f,_=src(tmp_path,xy=axes)
    with pytest.raises(ValueError,match='OME-TIFF'):raw_plan(Q+'，每像素 2 nm',f)
    roi=raw_plan(R,f);assert roi['calibration'] is None and 'OME-TIFF' in roi['calibration_warning'] and not roi['bar_requested']
    with pytest.raises(ValueError,match='OME-TIFF'):raw_plan(R+'，每像素 2 nm',f)

def test_no_z_position_dpi_or_case_folding_and_no_contradictory_external_pitch(tmp_path):
    f,_=src(tmp_path,'stage-only',{'PhysicalSizeZ':'125','PhysicalSizeZUnit':'nm'})
    assert raw_plan(Q,f)['missing'] and raw_plan(Q+'，每像素 2 nm',f)['calibration']['kind']=='explicit_request'
    f,_=src(tmp_path)
    for extra in ('，每像素 4 nm','，每像素 2.001 nm'):
        with pytest.raises(ValueError,match='conflict'):raw_plan(Q+extra,f)
    side=tmp_path/'cal.json';side.write_text(json.dumps({'source_sha256':sha256(f.read_bytes()).hexdigest(),'pixel_size':4,'unit':'nm','calibration_source':'different scale'}))
    with pytest.raises(ValueError,match='disagree'):raw_plan(Q,f,side)

def test_keep_original_micrograph_phrase_and_explicit_refusal(tmp_path):
    f,_=src(tmp_path)
    assert raw_plan('保留原始显微图为图片，添加 50 nm 可编辑比例尺',f)['bar_nm']==50
    assert raw_plan('不要保留原始显微图为图片，添加 50 nm 可编辑比例尺',f)['missing']
