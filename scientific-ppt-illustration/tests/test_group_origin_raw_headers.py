# SPDX-License-Identifier: MIT
"""Preserve measured first rows and true series identities before an Origin OLE job."""
import csv
import hashlib
import struct
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from origin_native import table
from scientific_ppt import plan_request,run_request

Q = '用 Origin 在同一图层绘制原生分组折线，第一列为 X，其余列为 Y，纵轴为“吸收”，组内批量换色，并作为可编辑 Origin 对象嵌入新建 PPT，保留原始数据和图例'


def save(path, rows):
    if path.suffix=='.xlsx':
        book=Workbook()
        for row in rows:book.active.append(row)
        book.save(path);book.close()
    else:
        with path.open('w',newline='',encoding='utf8') as f:csv.writer(f,delimiter='\t' if path.suffix=='.tsv' else ',').writerows(rows)
    return path


@pytest.mark.parametrize('ext',['.csv','.tsv','.xlsx'])
def test_no_numeric_first_point_is_published_as_axis_or_series_name(tmp_path,ext):
    # All four first values distinct; ordinary "unique headers" cannot detect this.
    raw=save(tmp_path/('raw'+ext), [[7010.25,.025,.125,.115],[7011.,.050,.15,.14],[7012.,.150,.21,.20]])
    before=raw.read_bytes()
    with pytest.raises(ValueError,match='首个实测点'):table(raw,{'kind':'line','group_curves':'require'})
    b=plan_request(Q,sources=raw)['source_binding'];assert '首个实测点' in str(b['missing_inputs']) and 'table' not in b
    out=tmp_path/'new'
    with patch('origin_figures.build') as host:
        r=run_request(Q,sources=raw,destination=out,allow_host=True)
    assert not host.called and r['status']=='needs_input' and not out.exists() and raw.read_bytes()==before


@pytest.mark.parametrize('ext',['.csv','.xlsx'])
def test_named_coordinate_and_zero_numeric_condition_labels_keep_all_values(tmp_path,ext):
    rows=[(7010.25,.025,.125,.115),(7011.,.050,.15,.14),(7012.,.150,.21,.20)]
    raw=save(tmp_path/('data'+ext), [('Energy (eV)',0,30,100),*rows])
    b=plan_request(Q,sources=raw)['source_binding']
    assert b['table']=={'columns':['Energy (eV)','0','30','100'],'rows':3,
                        'numbers_sha256':hashlib.sha256(b''.join(struct.pack('<4d',*r) for r in rows)).hexdigest()}
    assert b['parameters']['series_in_source_order']==['0','30','100'] and b['missing_inputs']==['allow_host']
    assert b['parameters']['delivery']=='embedded_origin_bundle'


def test_whitespace_series_is_not_an_original_legend(tmp_path):
    src=save(tmp_path/'blank.csv',[('Energy (eV)','  ','C'),(1,2,3),(2,3,4),(3,4,5)])
    assert '非空表头' in str(plan_request(Q,sources=src)['source_binding']['missing_inputs'])
