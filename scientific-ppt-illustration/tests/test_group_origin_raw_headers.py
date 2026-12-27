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


def test_group_build_is_current_action_not_a_later_palette_password(tmp_path):
    src=save(tmp_path/'other.csv',[('time (s)','A','B'),(0,2,4),(1,3,1)])
    core='用 Origin 把两条曲线放在同一坐标轴上，做成一个可编辑的组，第一列为 X，其余列为 Y，纵轴为“counts”'
    forms=[core+'。',core+'，建好后可以一起换色。',
           '第一列是 X，后面两列是 Y。用 Origin 把两条谱画在一个框里，纵轴为“counts”，回去改颜色的时候我想一组一起换，不要逐条点。']
    control=plan_request(core+'，建好后可以整组换色。',sources=src)['source_binding']
    for q in forms:
        bound=plan_request(q,sources=src)['source_binding']
        assert bound['parameters']==control['parameters'] and bound['table']==control['table']
        dst=tmp_path/'not-yet.opju'
        r=run_request(q,sources=src,destination=dst)
        assert r['status']=='needs_input' and not dst.exists()
        assert list(r['action_registry']['missing_parameters'].values())==[['allow_host']]
    blocked=[(forms[-1].replace('后面两列','后面三列'),[src]),(core+'，并拟合每条曲线。',[src]),
             (core.replace('第一列为 X，其余列为 Y，',''),[src]),
             (core+'。',[src,src]),(forms[-1].replace('不要逐条点','再把第一条线改成红色'),[src])]
    for i,(q,paths) in enumerate(blocked):
        with patch('origin_figures.build') as host:
            dst=tmp_path/f'refused-{i}.opju';r=run_request(q,sources=paths,destination=dst,allow_host=True)
        assert not host.called and not dst.exists() and r['status']!='succeeded'
    existing=tmp_path/'existing.opju';existing.write_bytes(b'saved host fixture')
    old=plan_request('在已有 Origin 工程修改曲线的配色。',sources=existing)
    assert old['route']['route']!='scientific_data_plot' and old['route'].get('source_context')!='attached_common_x_group_creation'


def test_reader_dependency_is_not_host_authorization(tmp_path,monkeypatch):
    import importlib.util
    import route_support as rs
    import origin_figures
    source=save(tmp_path/'owned.csv',[('Elapsed (s)','A','B'),(0,3,8),(2,6,9)])
    absent=ModuleNotFoundError("No module named 'numpy'",name='numpy')
    def failed(*args,**kwargs):
        raise absent
    original=importlib.util.find_spec
    monkeypatch.setattr(rs,'_grouped_raw_request',failed)
    monkeypatch.setattr(importlib.util,'find_spec',lambda name,*a,**kw:None if name=='numpy' else original(name,*a,**kw))
    q='用 Origin 把两条曲线放在同一坐标轴上，做成一个可编辑的组，第一列为 X，其余列为 Y，纵轴为“counts”。'
    plan=plan_request(q,sources=[source])['source_binding']
    assert plan['dependency']['modules']==['numpy'] and not plan['dependency']['source_bound'] and 'table' not in plan
    assert 'allow_host' not in plan['missing_inputs']
    dest=tmp_path/'not-written.opju'
    with patch.object(origin_figures,'build') as host:
        state=run_request(q,sources=[source],destination=dest,allow_host=True)
    assert state['status']=='needs_input' and state['dependency']==plan['dependency'] and not host.called and not dest.exists()

    # Corrupt/ambiguous local profile must not produce unverified instructions.
    monkeypatch.setattr(rs,'__file__',str(tmp_path/'scripts'/'route_support.py'))
    monkeypatch.setattr(importlib.util,'find_spec',lambda *_:None)
    (tmp_path/'requirements-origin.txt').write_text('numpy>=1\nnumpy<3\n')
    with pytest.raises(ModuleNotFoundError) as caught:rs.grouped_raw_request(q,tmp_path/'x.xlsx')
    assert caught.value is absent


@pytest.mark.parametrize('module',['origin_internal_typo','numpy.internal_typo','numpy'])
def test_reader_preserves_unknown_or_installed_import_errors(tmp_path,monkeypatch,module):
    import route_support as rs
    err=ModuleNotFoundError(f"No module named '{module}'",name=module)
    def broken(*a,**kw):raise err
    monkeypatch.setattr(rs,'_grouped_raw_request',broken)
    # NumPy is genuinely present in the full env; a broken internal import is not installation advice.
    with pytest.raises(ModuleNotFoundError) as caught:rs.grouped_raw_request('example',tmp_path/'x.csv')
    assert caught.value is err
