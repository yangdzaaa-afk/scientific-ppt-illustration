# SPDX-License-Identifier: MIT
"""A source-bound local photo is a picture, not a native chart or a reason to disable split checks."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from io import BytesIO
import sys
import pytest
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
from pptx.dml.color import RGBColor
from lxml import etree as E
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from audit_pptx import validate_delivery_mode
from native_panel_photo import request as request_photo
Q='把两个 PPT 合成一页 1×2 文章 Figure，按顺序加 a–b 标签。'
PHOTO='保留原始照片像素，含一个原生数据图表。'
def make(tmp,kind='normal'):
 files=[]
 for i in (0,1):
  p=Presentation();p.slide_width=Mm(60);p.slide_height=Mm(40);s=p.slides.add_slide(p.slide_layouts[6])
  if i==0:
   x,y,w,h=(0,0,60,40) if kind=='full' else (5,5,40,20)
   if kind=='pure':
    b=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(5),Mm(5),Mm(40),Mm(18));b.name='schematic'
   else:
    buf=BytesIO();Image.new('RGB',(120,80) if kind=='full' else (100,50),'#557EA0').save(buf,format='PNG');pic=s.shapes.add_picture(buf,Mm(x),Mm(y),Mm(w),Mm(h));pic.name='source frame'
    if kind=='rotated':pic.rotation=8
    if kind=='nested':s.shapes.add_group_shape([pic])
    if kind=='stretch':pic.crop_left=.15
    if kind=='second':buf.seek(0);s.shapes.add_picture(buf,Mm(45),Mm(5),Mm(12),Mm(6))
    if kind=='unknown':E.SubElement(pic._element.find('{http://schemas.openxmlformats.org/presentationml/2006/main}spPr'),'{http://schemas.openxmlformats.org/drawingml/2006/main}scene3d')
   if kind!='image-only':
    b=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(10),Mm(10 if kind!='outside' else 32),Mm(9),Mm(.8));b.name='calibration';b.fill.solid();b.fill.fore_color.rgb=RGBColor.from_string('FFFFFF')
  elif kind=='no-chart':
   s.shapes.add_textbox(Mm(4),Mm(5),Mm(54),Mm(20)).text='not a native chart'
  else:
   data=CategoryChartData();data.categories=['Short','Long'];data.add_series('A',[2,5]);s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Mm(3),Mm(2),Mm(54),Mm(35),data)
  out=tmp/('part-'+str(i)+'.pptx');p.save(out);files.append(out)
 return files

def test_one_photo_remains_individually_selectable_with_real_chart_and_local_edit(tmp_path):
 donors=make(tmp_path);hashes=[sha256(p.read_bytes()).hexdigest()for p in donors];dest=tmp_path/'arranged.pptx'
 state=run_request(Q+PHOTO,sources=donors,destination=dest);assert state['status']=='succeeded'
 r=state['artifacts']['result_1']['metadata']['report'];im=r['preserved_source_photo'];assert r['delivery_mode']=='Hybrid' and im['panel']=='a' and im['source_native_overlays']==['calibration']
 assert not validate_delivery_mode(dest,'Hybrid',require_split=True)['errors']
 s=Presentation(dest).slides[0];assert sum(sh.has_chart for sh in s.shapes)==1
 photo=next(sh for sh in s.shapes if sh.name=='panel-a.source frame');assert sha256(photo.image.blob).hexdigest()==im['image_sha256']
 before=Presentation(donors[1]).slides[0].shapes[0].chart
 assert before.part.chart_workbook.xlsx_part.blob==next(sh.chart for sh in s.shapes if sh.has_chart).part.chart_workbook.xlsx_part.blob
 edited=tmp_path/'edit.pptx';assert run_request('只把面板 a 中名为“calibration”的形状填充改为 #455C3A。',sources=[dest],destination=edited)['status']=='succeeded'
 with ZipFile(dest) as a,ZipFile(edited) as b:
  assert a.namelist()==b.namelist() and [n for n in a.namelist() if a.read(n)!=b.read(n)]==['ppt/slides/slide1.xml']
 assert [sha256(p.read_bytes()).hexdigest()for p in donors]==hashes

@pytest.mark.parametrize('kind',["image-only","outside","full","rotated","nested","second","stretch","unknown","no-chart"])
def test_ineligible_or_non_native_sources_not_substituted(tmp_path,kind):
 dest=tmp_path/'no.pptx'
 state=run_request(Q+PHOTO,sources=make(tmp_path,kind),destination=dest)
 assert state['status']!='succeeded' and not dest.exists()

@pytest.mark.parametrize('suffix',["","不要保留原始照片像素。","图题为“保留原始照片像素”。",PHOTO+'必须是纯原生。','保留原始照片像素，需要两张原生数据图。'])
def test_declared_native_or_missing_source_chart_is_not_downgraded(tmp_path,suffix):
 out=tmp_path/'no.pptx';s=run_request(Q+suffix,sources=make(tmp_path),destination=out)
 assert s['status']!='succeeded' and not out.exists()

def test_pure_native_grid_still_has_no_picture_or_hybrid_receipt(tmp_path):
 dst=tmp_path/'native.pptx';s=run_request(Q,sources=make(tmp_path,'pure'),destination=dst);assert s['status']=='succeeded'
 r=s['artifacts']['result_1']['metadata']['report'];assert r['delivery_mode']=='Native' and 'preserved_source_photo' not in r
 assert not validate_delivery_mode(dst,'Native',require_split=True)['errors']

def test_connector_linked_across_photo_is_not_broken_by_hoist(tmp_path):
 from pptx.enum.shapes import MSO_CONNECTOR
 donors=make(tmp_path);p=Presentation(donors[0]);s=p.slides[0]
 pic,bar=list(s.shapes)
 c=s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(10),Mm(8),Mm(11),Mm(10))
 c.begin_connect(pic,0);c.end_connect(bar,0);p.save(donors[0])
 out=tmp_path/'no.pptx';state=run_request(Q+PHOTO,sources=donors,destination=out);assert state['status']!='succeeded' and not out.exists()

def test_file_or_title_literals_do_not_change_mode_and_complete_chart_count_bound():
 from native_panel_photo import requested_charts
 assert request_photo('图题为“保留原始照片像素”。') is None
 assert requested_charts('保留原始照片像素，两张原生数据图。')==2
 assert requested_charts('十二张数据图')==12
 with pytest.raises(ValueError):requested_charts('两张数据图和3张数据图')
