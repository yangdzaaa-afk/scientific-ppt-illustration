# SPDX-License-Identifier: MIT
"""Fresh synthetic observations, not vendor-acquired spectra or lab files."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from omnic_primary import read
from scientific_ppt import plan_request,run_request

Q='把这份 SPA 的主谱画成原生可编辑的 PPT。'
EN='Plot the primary spectrum from this SPA file as an editable PowerPoint chart.'
SIGNALS=[3.5,.25,4.75,-.625]
def sample(keys=(2,102,3,103),*,xkind=1,ykind=17,offset=78000):
    b=bytearray(offset+2000);b[:18]=b'Spectral Data File'
    struct.pack_into('<H',b,294,len(keys))
    header=528
    for i,k in enumerate(keys):
        ptr,size=(header,140) if k==2 else (offset+20*i,16)
        struct.pack_into('<BxII',b,304+16*i,k,ptr,size)
        if k!=2:struct.pack_into('<4f',b,ptr,*(SIGNALS if k==3 else [51,52,53,54]))
    struct.pack_into('<I',b,header+4,len(SIGNALS));b[header+8]=xkind;b[header+12]=ykind
    struct.pack_into('<ff',b,header+16,2310,810)
    return b

def test_nonadjacent_directory_identity_and_labels(tmp_path):
    f=tmp_path/'heldout.spa'
    for keys,yk,label in [((2,103,3,102),17,'Absorbance'),((3,2),16,'Transmittance (%)'),((2,3),15,'Single beam')]:
        raw=sample(keys,ykind=yk);f.write_bytes(raw);m,rows=read(f)
        assert rows==list(zip([2310,1810,1310,810],SIGNALS))
        assert m['y_label']==label and m['primary_record_index0']==keys.index(3)
        assert m['source_sha256']==hashlib.sha256(raw).hexdigest()
        p=m['primary_byte_offset'];assert p>65535
        assert m['primary_sha256']==hashlib.sha256(raw[p:p+16]).hexdigest()
        assert m['ignored_associated_ifgs']==sum(k in (102,103) for k in keys)

@pytest.mark.parametrize('modifier',[
 lambda b:sample((2,102,103)),lambda b:sample((2,3,3)),lambda b:sample((2,2,3)),
 lambda b:sample(xkind=2),lambda b:sample(xkind=3),lambda b:sample(ykind=22),
 lambda b:sample(ykind=23),lambda b:b[:500],
 lambda b:patch(b,532,'<I',5),lambda b:patch(b,544,'<ff',810,2310),
 lambda b:patch(b,304+32+2,'<I',528),lambda b:patch(b,78040,'<f',float('nan')),
 lambda b:patch(b,294,'<H',600),lambda b:patch(b,304+32+6,'<I',12),
 lambda b:patch(b,304+2,'<I',16),lambda b:b'Wavenumber,Absorbance\n1200,2\n'
])
def test_unsupported_data_not_substituted(tmp_path,modifier):
    f=tmp_path/'input.spa';f.write_bytes(modifier(sample()))
    with pytest.raises(ValueError):read(f)
    assert plan_request(Q,sources=[f])['source_binding']['state']=='needs_input'
    dest=tmp_path/'out.pptx';out=run_request(Q,sources=[f],destination=dest)
    assert out['status']=='needs_input' and not dest.exists()

def patch(b,pos,fmt,*nums):
    struct.pack_into(fmt,b,pos,*nums);return b

def test_native_deck_xlsx_cache_provenance_local_edit(tmp_path):
    from pptx import Presentation
    from openpyxl import load_workbook
    f=tmp_path/'input.spa';raw=sample();f.write_bytes(raw)
    deck=tmp_path/'result.pptx'
    p=plan_request(EN,sources=[f]);assert p['source_binding']['state']=='bound_not_executed'
    a=run_request(Q,sources=[f],destination=deck);assert a['status']=='succeeded'
    with ZipFile(deck)as z:
        assert not any(n.startswith('ppt/media/') for n in z.namelist())
        wb=load_workbook(BytesIO(z.read(next(n for n in z.namelist()if n.startswith('ppt/embeddings/')))))
        assert list(wb.active.values)==[('Wavenumber (cm⁻¹)','Absorbance'),*zip([2310,1810,1310,810],SIGNALS)]
        wb.close()
    shapes=[s for s in Presentation(deck).slides[0].shapes if s.has_chart];assert len(shapes)==1
    receipt=json.loads(shapes[0]._element.xpath('./p:nvGraphicFramePr/p:cNvPr')[0].get('descr'))
    assert receipt['primary_key']==3 and receipt['source_sha256']==hashlib.sha256(raw).hexdigest()
    assert 'file' not in receipt and shapes[0].chart.category_axis.reverse_order
    destination=tmp_path/'recolor.pptx'
    assert run_request('只把“Absorbance”的曲线颜色改为#7A409B。',sources=[deck],destination=destination)['status']=='succeeded'
    with ZipFile(deck)as orig,ZipFile(destination)as edit:
        assert set(orig.namelist())==set(edit.namelist())
        assert [n for n in orig.namelist()if orig.read(n)!=edit.read(n)]==['ppt/charts/chart1.xml']
    assert f.read_bytes()==raw

def test_multiple_and_unrequested_operations_do_not_publish(tmp_path):
    a=tmp_path/'a.spa';b=tmp_path/'b.spa'
    a.write_bytes(sample());b.write_bytes(sample(ykind=15))
    for i,(q,files,kwargs)in enumerate([(Q,[a,b],{}),(Q+' 然后平滑并标峰。',[a],{}),(Q,[a],{'allow_host':True})]):
        dest=tmp_path/f'{i}.pptx';st=run_request(q,sources=files,destination=dest,**kwargs)
        assert st['status']!='succeeded' and not dest.exists()
