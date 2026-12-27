# SPDX-License-Identifier: MIT
"""The Tauc transform starts with wavelengths in nm and emits eV, not a fitted gap."""
import json
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from origin_analysis import derive
from spectral_inputs import check_tauc_coordinate
from scientific_ppt import run_request

Q='请按这份任务配置对两片薄膜做 Tauc 变换，按采集顺序保留重复波长，输出报告和派生表，不拟合带隙，不启动 Origin。'


@pytest.mark.parametrize('label', ['Wavelength (µm)','Wavelength_um','Wavelength (angstroms)','波长（微米）',
    'Wavenumber (cm⁻¹)','λ [Å]','1/nm','Frequency (THz)','Photon energy (eV)','nm / μm','波长（未知）'])
def test_non_nm_coordinate_is_not_reinterpreted(label):
    with pytest.raises(ValueError,match='Tauc|Confirm'):check_tauc_coordinate(label)


@pytest.mark.parametrize('header',['λ [nm]','Wavelength (nanometres)','波长（纳米）','Channel X','Sensor rev'])
def test_keep_order_two_repeats_and_canonical_values(header):
    job=dict(mode='tauc',wavelength_nm=header,alpha='film A',exponent=2,axes=['Photon energy (eV)','Squared response'])
    a=np.array([[500.,5],[620,10],[500,12],[780,3]])
    graphs,results=derive(job,[header,'film A'],a)
    e=1239.841984/a[:,0]; assert results=={} and len(graphs)==1
    assert np.allclose(graphs[0][2][:,0],e) and np.allclose(graphs[0][2][:,1],(a[:,1]*e)**2)
    for axis in ['Wavelength (nm)','hν (keV)','Frequency','Wavenumber','Photon energy / J']:
        with pytest.raises(ValueError,match='Tauc'):derive(dict(job,axes=[axis,'value']),[header,'film A'],a)


def test_file_role_not_just_csv_or_xlsx_alias(tmp_path):
    import csv
    from openpyxl import Workbook
    nm='Wavelength (nm)';bad='Wavelength (µm)';csv_path=tmp_path/'scan.csv';xlsx=tmp_path/'scan.xlsx'
    dat=[[.51,4,2],[.72,8,5],[.72,7,3]]
    with csv_path.open('w')as f:w=csv.writer(f);w.writerow([bad,'Blue','Green']);w.writerows(dat)
    book=Workbook();ws=book.active;ws.title='Observed';ws.append([bad,'Blue','Green'])
    for row in dat:ws.append(row)
    book.save(xlsx)
    for src in [csv_path,xlsx]:
        jobs=[]
        for i,n in enumerate(['Blue','Green'],2):
            j=dict(mode='tauc',id=n,wavelength_nm=nm,alpha='a',source=src.name,axes=['Energy (eV)','Value'],exponent=2)
            if src==csv_path:j['columns']={nm:bad,'a':n}
            else:j.update(columns={nm:1,'a':i},rows=[2,4],header_row=1,sheet='Observed')
            jobs.append(j)
        config=tmp_path/'jobs.json';config.write_text(json.dumps({'jobs':jobs}));dst=tmp_path/'no'
        state=run_request(Q,sources=[config,src],destination=dst)
        assert state['status']=='needs_input' and not dst.exists()


def test_explicit_lab_request_no_extra_method_or_persuasive_gap(tmp_path):
    src=tmp_path/'scan.csv';src.write_text('wl,Blue,Green\n505,9,3\n715,10,2\n505,8,4\n')
    cfg=tmp_path/'jobs.json'
    jobs=[dict(id=n,mode='tauc',source=src.name,wavelength_nm='wl',alpha=n,exponent=2,
               axes=['Photon energy (eV)','Scaled response']) for n in ('Blue','Green')]
    def run(t,j,out):
        cfg.write_text(json.dumps({'jobs':j}));return run_request(t,sources=[cfg,src],destination=tmp_path/out)
    assert run(Q,jobs,'derived')['status']=='succeeded'
    for extra,j in [('',jobs[:1]),('',[jobs[0],dict(jobs[1],alpha='Blue')]),('，再做带隙拟合。',jobs)]:
        assert run(Q+extra,j,'no')['status']=='needs_input' and not (tmp_path/'no').exists()
