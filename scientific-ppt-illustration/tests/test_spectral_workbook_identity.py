# SPDX-License-Identifier: MIT
"""The active Excel tab and first worksheet are not sample or phase declarations."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

from openpyxl import Workbook
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from origin_spectra import main as spectrum_cli, read_xy
from route_support import _read_raw_table
from scientific_ppt import run_request,plan_request
from xrd_pipeline import _read_scan

Q='从 XRD 原始数据自动寻峰，按内置参考卡片标注候选晶面，候选物相为 LaB6，使用 Cu Kα 双线，生成 Origin 工程'


def workbook(path,active='second',single=False):
    b=Workbook();b.remove(b.active)
    for name in (['first'] if single else ['first','second']):
        w=b.create_sheet(name);w.append(['2theta (deg)','Intensity (counts)'])
        for i in range(6):w.append([25+i, (3 if name=='first' else 7)*i+2])
    b.active=b.sheetnames.index(active);b.save(path);b.close()
    return path


@pytest.mark.parametrize('active',['first','second'])
def test_no_view_dependent_specimen_identity_or_host_call(tmp_path,active):
    f=workbook(tmp_path/'two.xlsx',active);org=f.read_bytes();out=tmp_path/'no.opju'
    for reader in (read_xy,_read_raw_table,_read_scan):
        with pytest.raises(ValueError,match='多工作表'):reader(f)
    assert '多工作表' in str(plan_request(Q,sources=f)['source_binding']['missing_inputs'])
    with patch('origin_figures.build') as host:
        state=run_request(Q,sources=f,destination=out,allow_host=True)
    assert state['status']=='needs_input' and not host.called and not out.exists() and f.read_bytes()==org


def test_authorized_sheet_is_exact_and_independent_of_active_tab(tmp_path):
    f=workbook(tmp_path/'mix.xlsx','first')
    assert list(read_xy(f,sheet='second')[1])==[2,9,16,23,30,37]
    assert list(read_xy(f,sheet='first')[1])==[2,5,8,11,14,17]
    with pytest.raises(ValueError,match='Unknown worksheet'):read_xy(f,sheet='SECOND')
    p=workbook(tmp_path/'one.xlsx','first',True)
    assert _read_raw_table(p)['columns'][1]==[2,5,8,11,14,17]
    assert list(read_xy(p)[1])==[2,5,8,11,14,17] and list(_read_scan(p)[1])==[2,5,8,11,14,17]


def test_selector_refuses_other_inputs_and_mismatched_spec_before_writing(tmp_path):
    f=workbook(tmp_path/'many.xlsx','second')
    spec=tmp_path/'selection.json'; spec.write_text(json.dumps({'sheet':'first'}))
    csv=tmp_path/'number.csv';csv.write_text('2theta_deg,counts\n20,3\n21,2\n')
    out=tmp_path/'no.json'
    for args, why in (([str(f)],'多工作表'),([str(f),'--sheet','absent'],'Unknown worksheet'),
                      ([str(f),'--sheet','second','--spec',str(spec)],'must agree'),
                      ([str(csv),'--sheet','first'],'requires an XLSX')):
        with pytest.raises(ValueError,match=why):spectrum_cli(['identify',*args,'--output',str(out)])
        assert not out.exists()
