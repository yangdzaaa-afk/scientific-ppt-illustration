# SPDX-License-Identifier: MIT
"""Bound source channels, data direction, no double log, no rectangular completion."""
import json,sys
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from io import BytesIO
import math
import pytest
from openpyxl import load_workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request
from xdi_native_trace import build,request

Q='把这份 XDI 的样品透射谱 ln(i0/itrans) 画成原生可编辑的 PPT，保留原始的光子能量。'
REC='Plot the archived XDI mutrans column as a native editable PowerPoint slide.'
def scan(p):
    p.write_text('#XDI/1.1\n# Element.symbol: Ni\n# Element.edge: K\n# Column.1: energy keV\n# Column.2: itrans counts\n# Column.3: irefer counts\n# Column.4: i0 counts\n# Column.5: mutrans\n# ///\n#----\n# energy itrans irefer i0 mutrans\n8.41 33 1 11 -.9\n8.392 40 900 20 .23\n8.384 20 130 15 .76\n8.371 32 125 16 .81\n8.35 55 510 55 -.01\n')
def vals(file):
    with ZipFile(file) as z:
        r=load_workbook(BytesIO(z.read(next(n for n in z.namelist() if n.startswith('ppt/embeddings/')))),read_only=True)
        return list(r.active.values)
def test_nonuniform_archived_energy_and_two_distinct_signal_choices(tmp_path):
    f=tmp_path/'scan.xdi';scan(f);pin=sha256(f.read_bytes()).hexdigest()
    for i,(q,expected,indices) in enumerate([(Q,[math.log(11/33),math.log(.5),math.log(.75),math.log(.5),0.],[4,2]),(REC,[-.9,.23,.76,.81,-.01],[5])]):
        bound=plan_request(q,sources=[f])['source_binding']['parameters'];assert bound['selected_columns']==indices
        out=tmp_path/(str(i)+'.pptx');st=run_request(q,sources=[f],destination=out);assert st['status']=='succeeded'
        rows=vals(out);assert rows[0][0]=='Photon energy (keV)' and [t[0] for t in rows[1:]]==[8.41,8.392,8.384,8.371,8.35]
        assert [t[1] for t in rows[1:]]==pytest.approx(expected,abs=1e-14)
    assert sha256(f.read_bytes()).hexdigest()==pin
    f.write_text(f.read_text().replace(' .76',' .85'))
    with pytest.raises(ValueError,match='changed'):build(REC,{f:pin},tmp_path/'out.pptx',bound)
    assert not (tmp_path/'out.pptx').exists()
def test_uncertain_wrong_or_compound_modes_do_not_bind_or_write(tmp_path):
    f=tmp_path/'a.xdi';scan(f);old=f.read_text();out=tmp_path/'none.pptx'
    for q in ('只核对这份 XDI 的 XANES 吸收边，使用透射 ln(i0/itrans)，给我分析报告。','不要'+Q,Q+' 再做峰拟合。',Q.replace('ln(i0/itrans)','ln(itrans/irefer)'),Q.replace('PPT','OPJU')):
        assert request(q) is None
    assert run_request('把这份 XDI 的透射谱画成可编辑的 PPT。',sources=[f],destination=out)['status']=='needs_input'
    assert run_request(Q,sources=[f],destination=out,allow_host=True)['status']=='needs_input'
    for malformed in (old.replace('itrans counts','itrans mA'),old.replace('20 130 15','0 130 15'),old.replace('8.392','8.41'),old.replace('8.35 55','0 55'),old.replace('15 .76','15'),old.replace('mutrans\n# ///','i0 counts\n# ///'),old.replace('# Element.edge: K\n',''),old.replace('# energy itrans irefer i0 mutrans','# energy itrans i0 irefer mutrans')):
        f.write_text(malformed);assert run_request(Q,sources=[f],destination=out)['status']=='needs_input' and not out.exists()
