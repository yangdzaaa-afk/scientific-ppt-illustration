# SPDX-License-Identifier: MIT
import csv, json, sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_analysis import read_source, analyze

def case(root, rows=None, name='data.csv'):
    f=root/name
    with f.open('w',encoding='utf-8',newline='') as h:
        w=csv.writer(h)
        w.writerow(['Sample ID','X V','Y mA','Other','Z'])
        w.writerows(rows or [['one\nline',.4,2,8,6],['two',.1,-1,'',2],['three',.3,3,'',3]])
    return f

def job(path):
    return {'id':'Scan','mode':'stability','source':path.name,'columns':{'potential':'X V','current':'Y mA'},
            'x':'potential','series':['current'],'axes':['Potential (V)','Total current (mA)'],
            'titles':{'current':'Total current (mA)'}}

def commit_jobs(root,jobs,tag='out'):
    f=root/(tag+'.json');f.write_text(json.dumps({'jobs':jobs}))
    analyze(f,root/tag);return json.loads((root/tag/'analysis.json').read_text())

def test_only_declared_numeric_columns_preserve_order_without_touching_source(tmp_path):
    p=case(tmp_path);raw=p.read_bytes();j=job(p)
    names,a=read_source(p,j);assert names==['potential','current']
    assert a.tolist()==[[.4,2],[.1,-1],[.3,3]]
    r=commit_jobs(tmp_path,[j])['scan'];assert p.read_bytes()==raw
    assert r['input_projection']=={'columns':j['columns'],'header_record':1,'first_record':2,'last_record':4,
        'order':'original CSV record order','rows':3,'missing':'reject'}
    assert np.loadtxt(tmp_path/'out'/'Scan_p1.csv',delimiter=',',skiprows=1).tolist()==a.tolist()
    with pytest.raises(ValueError):read_source(p,{k:v for k,v in j.items()if k!='columns'})

def test_projection_from_semicolon_and_select_rows_counts_records_not_lines(tmp_path):
    p=tmp_path/'m.txt';p.write_text('Study title\nID;Potential; Signal \n"split\nrecord";.1;8\nA;.2;12\nB;.3;33\nC;.4;\n',encoding='utf-8-sig')
    j=job(p)|{'delimiter':';','header_row':2,'rows':[4,5],'columns':['Potential','Signal']}
    names,a=read_source(p,j);assert names==['Potential','Signal'] and a.tolist()==[[.2,12],[.3,33]]
    with pytest.raises(ValueError,match='record 6'):read_source(p,{k:v for k,v in j.items()if k!='rows'})
    with pytest.raises(ValueError,match='must exist'):read_source(p,j|{'rows':[7,8]})

@pytest.mark.parametrize('value',['','NaN','inf','instrument error','--'])
def test_selected_value_errors_do_not_drop_entire_rows(tmp_path,value):
    p=case(tmp_path,[['A',.1,1,'',0],['B',.2,value,'',0],['C',.3,3,'',0]])
    with pytest.raises(ValueError,match="'Y mA' at record 3"):commit_jobs(tmp_path,[job(p)])
    assert not (tmp_path/'out').exists()

@pytest.mark.parametrize('selector',[{},[],['no such header'],['X V','X V'],{'a':'X V','b':' X V '},
    {'a':'X V',' a ':'Y mA'},['X V',2],{'a':2},True])
def test_unbound_or_duplicated_selectors_reject(tmp_path,selector):
    p=case(tmp_path)
    with pytest.raises(ValueError):read_source(p,job(p)|{'columns':selector})

def test_invalid_rows_and_header_even_on_consecutive_cache_hit(tmp_path):
    p=case(tmp_path);j=job(p)|{'header_row':1,'rows':[2,4]}
    for i,change in enumerate(({'rows':[2.0,4]}, {'header_row':True},{'sheet':None},{'missing':'drop'},{'rows':None},{'rows':[2,8]},{'rows':[1,4]})):
        with pytest.raises(ValueError):commit_jobs(tmp_path,[j,j|{'id':'Next'}|change],tag=f'bad{i}')
        assert not (tmp_path/f'bad{i}').exists()

def test_column_order_and_cache_are_semantic_and_data_not_mutated(tmp_path):
    p=case(tmp_path);j=job(p);k=j|{'id':'Second','columns':{'current':'Z','potential':'X V'}}
    r=commit_jobs(tmp_path,[j,k,k|{'id':'Third','rows':[3,4]}])
    def arr(n):return np.loadtxt(tmp_path/'out'/(n+'_p1.csv'),delimiter=',',skiprows=1)
    assert arr('Scan')[:,1].tolist()==[2,-1,3]
    assert arr('Second')[:,1].tolist()==[6,2,3]
    assert arr('Third').tolist()==[[.1,2],[.3,3]]
    assert r['third']['input_projection']['first_record']==3 and r['third']['input_projection']['last_record']==4

def test_quoted_header_and_ambiguous_source_header(tmp_path):
    p=tmp_path/'q.csv';p.write_text('Sample,"Current,mA", X ,X\nA,1,2,3\nB,2,3,4\n')
    assert read_source(p,{'mode':'stability','columns':['Current,mA']})[1].tolist()==[[1],[2]]
    with pytest.raises(ValueError,match='ambiguous'):read_source(p,{'mode':'stability','columns':['X']})

def test_malformed_record_or_opting_outside_contract(tmp_path):
    p=case(tmp_path,[['A',.1,1,'',0],['B',.2,2],['C',.3,3,'',0]]);j=job(p)
    with pytest.raises(ValueError,match='field count'):read_source(p,j)
    with pytest.raises(ValueError,match='SISSO'):read_source(p,j|{'mode':'sisso'})
    with pytest.raises(ValueError,match='columns'):read_source(p,{'mode':'stability','rows':[2,3]})
    with pytest.raises(ValueError,match='operando'):commit_jobs(tmp_path,[j|{'mode':'operando','sources':[p.name]}])
    with pytest.raises(ValueError,match='Demeter'):read_source(p.with_suffix('.chik1'),j)

def test_xlsx_selection_unchanged(tmp_path):
    from openpyxl import Workbook
    p=tmp_path/'src.xlsx';wb=Workbook();ws=wb.active;ws.title='A';ws.append(['Sample','X','Y']);ws.append(['foo',1,3]);ws.append(['bar',2,7]);wb.save(p)
    name,a=read_source(p,{'mode':'stability','sheet':'A','rows':[2,3],'columns':{'x':2,'y':3}})
    assert name==['x','y'] and a.tolist()==[[1.,3.],[2.,7.]]


def test_ignored_null_interval_cannot_reuse_a_complete_numeric_table(tmp_path):
    p=tmp_path/'plain.csv';p.write_text('X,Y\n1,3\n2,4\n3,2\n')
    j={'id':'First','mode':'stability','source':p.name,'x':'X','series':['Y'],
       'axes':['X','Y'],'titles':{'Y':'Y'}}
    with pytest.raises(ValueError,match='columns'):
        commit_jobs(tmp_path,[j,j|{'id':'Second','rows':None}])
    assert not (tmp_path/'out').exists()
