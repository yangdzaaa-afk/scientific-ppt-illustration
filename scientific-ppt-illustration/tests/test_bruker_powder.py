# SPDX-License-Identifier: MIT
"""Synthetic single-range measurements and deliberately inconsistent format fields."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
from zipfile import ZipFile
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from bruker_powder import read
from scientific_ppt import run_request,plan_request

Q='把这份 Bruker RAW 的 XRD 原始扫描画成原生可编辑 PPT。'
EN='Plot this Bruker RAW diffraction scan as an editable PowerPoint chart.'
Y=[101.,24.,29.125,78.,32.,19.]
def put(b,pos,fmt,*v):
    struct.pack_into('<'+fmt,b,pos,*v);return b

def v3(y=Y,mode=0,start=23.75,step=.125,extra=True):
    x=bytearray(1016);x[:8]=b'RAW1.01\0';put(x,8,'II',1,1);put(x,712,'II',304,len(y))
    put(x,720,'dd',start/2,start);put(x,880,'I',0);put(x,888,'d',step);put(x,908,'I',mode)
    put(x,960,'III',0,4,40 if extra else 0)
    if extra:x.extend(struct.pack('<II32x',110,40))
    return x+struct.pack(f'<{len(y)}f',*y)

def v4(y=Y,mode='Locked Coupled',start=31.,step=-.25,stride=4,drives=None):
    if drives is None:drives=[('Theta',start/2),('2Theta',start)]
    g=struct.pack('<II28x',10,36);r=bytearray(160);put(r,0,'I',160)
    r[32:56]=mode.encode().ljust(24,b'\0');put(r,72,'ddI',start,step,len(y));put(r,136,'II',stride,64*len(drives))
    chunks=[]
    for name,x in drives:
        c=bytearray(64);put(c,0,'II',50,64);c[12:36]=name.encode().ljust(24,b'\0');put(c,56,'d',x);chunks.append(c)
    return bytearray(b'RAW4.00\0'+bytes(53)+g+r+b''.join(chunks)+b''.join(struct.pack('<f',v)+bytes([0x55])*(stride-4) for v in y))

@pytest.mark.parametrize('raw,expected,source_kind,extra',[
    (v3(),[23.75+i*.125 for i in range(6)],'RAW1.01',0),
    (v3(mode=2,step=-.125,extra=False),[23.75-i*.125 for i in range(6)],'RAW1.01',0),
    (v4(),[31-i*.25 for i in range(6)],'RAW4.00',0),
    (v4(stride=8,drives=[('2Theta',31),('2Theta',31)]),[31-i*.25 for i in range(6)],'RAW4.00',4),
])
def test_source_order_axis_and_record_byte_mapping(tmp_path,raw,expected,source_kind,extra):
    f=tmp_path/'one.raw';f.write_bytes(raw)
    f.with_suffix('.xy').write_text('2theta Intensity\n1 854\n2 920\n')
    info,rows=read(f)
    assert info['source_sha256']==sha256(raw).hexdigest() and info['version']==source_kind
    assert rows==list(zip(expected,Y))
    assert info['uninterpreted_bytes_per_record']==extra and info['x_label']=='2θ (°)'
    p=info['primary_byte_offset'];assert info['data_range_sha256']==sha256(raw[p:]).hexdigest()
    assert [struct.unpack_from('<f',raw,p+i*info['record_bytes'])[0] for i in range(6)]==Y

@pytest.mark.parametrize('raw',[
    v3()[:-4],v4()+b'\0\0\0\0',put(v3(),12,'I',2),put(v3(),8,'I',3),v3(mode=3),
    put(v3(),960,'I',1),put(v3(),964,'I',12),put(v3(),1016,'I',300),v4(mode='Rocking Curve'),
    v4(drives=[]),v4(drives=[('Theta',15.5)]),v4(drives=[('2Theta',31),('2Theta',31.1)]),
    v4(stride=12),put(v4(),65,'I',2),v3(step=0),v4(y=[0,1,float('nan'),2,3]),
    b'RAW2\0'+bytes(1700),b'Bruker RAW\n2theta counts\n1 5\n2 3\n',
])
def test_not_a_valid_single_pattern(tmp_path,raw):
    f=tmp_path/'one.raw';f.write_bytes(raw);f.with_suffix('.xy').write_text('2theta intensity\n1 80\n2 120\n')
    with pytest.raises(ValueError):read(f)
    assert plan_request(Q,sources=[f])['source_binding']['state']=='needs_input'
    d=tmp_path/'out.pptx';assert run_request(Q,sources=[f],destination=d)['status']=='needs_input' and not d.exists()

@pytest.mark.parametrize('raw,xx,rev',[(v3(),[23.75+i*.125 for i in range(6)],False),(v4(),[31-i*.25 for i in range(6)],True)])
def test_natural_presentation_and_single_series_edit(tmp_path,raw,xx,rev):
    from pptx import Presentation
    from openpyxl import load_workbook
    f=tmp_path/'obs.raw';f.write_bytes(raw);d=tmp_path/'scan.pptx'
    assert plan_request(EN,sources=[f])['source_binding']['state']=='bound_not_executed'
    assert run_request(Q,sources=[f],destination=d)['status']=='succeeded'
    with ZipFile(d) as z:
        assert not any(n.startswith('ppt/media/')for n in z.namelist())
        w=load_workbook(BytesIO(z.read(next(n for n in z.namelist()if n.startswith('ppt/embeddings/')))))
        assert list(w.active.values)==[('2θ (°)','Intensity (source units unspecified)'),*zip(xx,Y)];w.close()
    chart,=[s for s in Presentation(d).slides[0].shapes if s.has_chart]
    receipt=json.loads(chart._element.xpath('./p:nvGraphicFramePr/p:cNvPr')[0].get('descr'))
    assert receipt['source_sha256']==sha256(raw).hexdigest() and 'file'not in receipt and chart.chart.category_axis.reverse_order==rev
    e=tmp_path/'color.pptx';assert run_request('只把“Intensity (source units unspecified)”的曲线颜色改为#3D775C。',sources=[d],destination=e)['status']=='succeeded'
    with ZipFile(e) as edit,ZipFile(d) as orig:assert [n for n in orig.namelist() if orig.read(n)!=edit.read(n)]==['ppt/charts/chart1.xml']
    assert f.read_bytes()==raw

def test_do_not_guess_multisource_or_combine_analysis(tmp_path):
    files=[tmp_path/'one.raw',tmp_path/'another.raw'];files[0].write_bytes(v3());files[1].write_bytes(v4())
    for i,(req,src,extra)in enumerate([(Q,files,{}),(Q+'同时标出所有物相。',files[:1],{}),(Q,files[:1],{'allow_host':True})]):
        d=tmp_path/f'{i}.pptx';r=run_request(req,sources=src,destination=d,**extra)
        assert r['status']!='succeeded' and not d.exists()


def _range_text(name=b'PSD_DISCRIM', value=b'0.125;0.375', reserved=0):
    return struct.pack('<III24s',10,36+len(value),reserved,name)+value

def _insert_range_sections(raw,*sections):
    r=61+36
    data=b''.join(sections)
    item=bytearray(raw)
    put(item,r+140,'I',struct.unpack_from('<I',raw,r+140)[0]+len(data))
    return item[:r+160]+data+item[r+160:]

@pytest.mark.parametrize('stride,setting',[(4,b'0.125;0.375'),(8,b'1.0;3.25')])
def test_range_discriminator_is_not_a_numeric_data_channel(tmp_path,stride,setting):
    from openpyxl import load_workbook
    src=tmp_path/'s.raw';d=tmp_path/'d.pptx'
    bare=v4(stride=stride);src.write_bytes(bare);prior,rows=read(src)
    local=_range_text(value=setting);wrapped=_insert_range_sections(bare,local)
    src.write_bytes(wrapped);info,with_setting=read(src)
    assert rows==with_setting and prior['data_range_sha256']==info['data_range_sha256']
    assert prior['source_sha256']!=info['source_sha256'] and 'range_psd_discriminator' not in prior
    field=info['range_psd_discriminator']
    assert wrapped[field['byte_offset']:field['byte_offset']+field['byte_count']]==local
    assert info['primary_byte_offset']-prior['primary_byte_offset']==len(local)
    assert info['uninterpreted_bytes_per_record']==stride-4
    assert run_request(Q,sources=[src],destination=d)['status']=='succeeded'
    with ZipFile(d) as z:
        w=load_workbook(BytesIO(z.read(next(n for n in z.namelist() if n.startswith('ppt/embeddings/')))))
        assert list(w.active.values)==[(info['x_label'],info['y_label']),*rows];w.close()

@pytest.mark.parametrize('sections',[
    [_range_text(name=b'OPTICS_V5')],[_range_text(name=b'PSD_DISCRIM\x00X')],
    [_range_text(reserved=1)],[_range_text(),_range_text()],[_range_text(value=b'0.6;0.5')],
    [_range_text(value=b'1.0;1.0')],[_range_text(value=b'0.1;nan')],[_range_text(value=b'0.1;0.5\x00')],
    [_range_text(value=b'0.1; 0.5')],[_range_text(value=b'0.1;3e2')],[_range_text(value=b'0.1;0.4;1.0')],
    [struct.pack('<II',777,8)], [struct.pack('<II',40,8)]*513,
])
def test_unrecognized_or_ambiguous_range_field_produces_no_curve(tmp_path,sections):
    src=tmp_path/'s.raw';src.write_bytes(_insert_range_sections(v4(),*sections))
    src.with_suffix('.xy').write_text('2theta Y\n1 7\n2 8\n')
    d=tmp_path/'d.pptx'; plan=run_request(Q,sources=[src],destination=d)
    assert plan['status']=='needs_input' and not d.exists()
