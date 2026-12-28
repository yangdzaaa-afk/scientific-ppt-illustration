# SPDX-License-Identifier: MIT
"""Synthetic export, not private acquisition data or a universal CHI binary definition."""
from hashlib import sha256
from pathlib import Path
import csv,sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from instrument_origin import _project, matches
from instrument_xy import read
from scientific_ppt import run_request, plan_request

Q='用 Origin 绘制 CHI LSV 的电位-电流曲线。'
ROWS=[['+0.714','+1.35e-4','-0.018'],['0.6550','+9.3e-5','-0.015'],['0.6550','-5.5e-6','-0.014'],['0.561','-4.16e-5','-0.019']]
def src(d, delim=',', names=('Potential/V','Current/A','Charge/C'), rows=ROWS, ext='txt'):
    p=d/('fixture.'+ext)
    p.write_text('\n'.join(['Sep. 08, 2026 03:23:45','Linear Sweep Voltammetry','Instrument Model: CHI760E',
        'Note: synthetic export only','Init E (V) = 0.85','Final E (V) = 0.42','Scan Rate (V/s) = 0.031','',
        delim.join(names),*(delim.join(r) for r in rows)])+'\n')
    return p

@pytest.mark.parametrize('delim,ext',[(',','txt'),('\t','txt'),(',','csv')])
def test_named_axes_charge_rows_settings_and_no_sort(tmp_path,delim,ext):
    p=src(tmp_path,delim,ext=ext);before=p.read_bytes()
    h,r,rec=read(p,expected_method='LSV')
    assert h==['Potential (V)','Current (A)','Charge (C)'] and r==ROWS
    assert rec['data_lines']==[10,13] and rec['header_line']==9 and rec['method_line']==2 and rec['model_line']==3
    assert rec['source_sha256']==sha256(before).hexdigest() and rec['columns'][2]=={'role':'charge','unit':'C','header':'Charge/C'}
    assert rec['reported_settings']['Init E (V)']['source_value']=='0.85' and r[0][0]=='+0.714'
    assert rec['unplotted_source_columns']==['Charge/C'] and rec['source_timestamp']['timezone']=='not declared'
    w=tmp_path/'work';w.mkdir();info,normal,checked=_project(p,[],Q,w)
    assert list(csv.reader((w/'acquired.csv').read_text().splitlines()))==[h,*ROWS]
    assert info['instrument']['selected_columns']=={'x':0,'y':1} and info['instrument']['binary_pair'].startswith('not assessed')
    assert info['instrument']['normalized_table_sha256']==sha256((w/'acquired.csv').read_bytes()).hexdigest()
    from origin_native import table
    import json
    panel=json.loads(normal.read_text())['figures'][0]['panels'][0];_,vals=table(w/'acquired.csv',panel)
    assert vals.tolist()==[[float(s[0]),float(s[1])] for s in ROWS]
    assert plan_request(Q,sources=p)['source_binding']['missing_inputs']==['allow_host']
    assert p.read_bytes()==before

def test_named_columns_not_positions_and_no_invented_q(tmp_path):
    x=src(tmp_path,names=['Current/A','Potential/V'],rows=[[r[1],r[0]] for r in ROWS])
    w=tmp_path/'p';w.mkdir();info,_,_=_project(x,[],Q,w)
    assert info['instrument']['selected_columns']=={'x':1,'y':0}
    assert info['instrument']['unplotted_source_columns']==[] and len(info['instrument']['columns'])==2
    assert not any(k in info['instrument'] for k in ('derived_charge','derived_time','reference_offset'))

@pytest.mark.parametrize('old,new',[
 ('Charge/C','Current/A'),('Charge/C','Charge/Cm'),('Potential/V','Potential'),('Current/A','Current/mV'),
 ('Linear Sweep Voltammetry','Cyclic Voltammetry'),('Note: synthetic export only','Data Source: Simulation'),
 ('Init E (V) = 0.85','Init E (V) = 0.85\nInit E (V) = 0.85'),('Instrument Model: CHI760E',''),
 ('+9.3e-5','NaN'),('0.6550,-5.5e-6,-0.014','Potential/V, Current/A, Charge/C'),
 ('0.561,-4.16e-5,-0.019','0.561,-4.16e-5'),('0.561,-4.16e-5,-0.019','0.561 -4.16e-5 -0.019')])
def test_bad_input_fails_closed(tmp_path,old,new):
    p=src(tmp_path);s=p.read_text();assert old in s;p.write_text(s.replace(old,new))
    with pytest.raises(ValueError):read(p,expected_method='LSV')

def test_wrong_units_role_or_binary_pair_never_fills_an_axis(tmp_path):
    p=src(tmp_path);b=p.with_suffix('.bin');b.write_bytes(b'not an instrument binary')
    for paths in ([p,b],[b,p],[b],[p,p]):
        out=tmp_path/'not.opju'
        result=run_request(Q,sources=paths,destination=out)
        assert result['status']=='needs_input' and not out.exists()
        if b in paths:assert 'Convert to Text' in str(result['action_registry']['missing_parameters'])
    for q in (Q.replace('LSV','CV'),Q.replace('电位-电流','实测电位'),Q.replace('电位-电流','电荷 Q'),Q.replace('电位-电流','Q vs potential'),Q.replace('电位-电流','电位平移 0.1 V 后的电流')):
        assert plan_request(q,sources=p)['source_binding']['state']=='invalid_supplied_input'
    with pytest.raises(ValueError,match='binary'):read(b)
    with pytest.raises(ValueError,match='mapping'):read(p,{'columns':[]})
    ordinary=tmp_path/'ordinary.csv';ordinary.write_text('Potential (V),Current (A)\n0.1,0.2\n0.2,0.3\n')
    assert not matches(ordinary) and not matches(b)


def test_export_blank_after_header_and_trailing_blanks_preserve_physical_map(tmp_path):
    p=src(tmp_path)
    p.write_text(p.read_text().replace('Current/A,Charge/C\n','Current/A,Charge/C\n\n')+'\n')
    _,rows,rec=read(p);assert rows==ROWS and rec['header_line']==9 and rec['data_lines']==[11,14]
    p.write_text(p.read_text().replace('0.6550,-5.5e-6','\n0.6550,-5.5e-6'))
    with pytest.raises(ValueError,match='source line'):read(p)


def test_standard_lsv_name_is_not_a_y_transform_and_no_charge_substitution(tmp_path):
    # The shared Y-role checker must validate what follows the carrier request,
    # rather than mistake the name "potential–current curve" for a calculated current.
    p=src(tmp_path,names=('Charge/C','Potential/V','Current/A'),rows=[[q,e,i] for e,i,q in ROWS])
    before=p.read_bytes()
    base='用 Origin 绘制这份 CHI LSV 的电位-电流曲线，交付原生 OPJU。'
    for suffix in ('','不取反，保留原序。','Do not negate the current.','横轴用 mV。'):
        b=plan_request(base+suffix,sources=p)['source_binding']
        assert b['missing_inputs']==['allow_host'] and b['parameters']['instrument']['selected_columns']=={'x':1,'y':2}
        assert b['parameters']['instrument']['unplotted_source_columns']==['Charge/C']
    for title,expected in [('Plot only the absolute current.','source'),('取电流的相反数作图。','source'),
                           ('Plot the cumulative sum of current.','source'),('纵坐标用电流的累计和。','source'),
                           ('Reverse the current axis display direction.','display'),('只反转电流坐标轴的显示方向。','display')]:
        b=plan_request(base+title,sources=p)['source_binding']
        assert b['state']=='invalid_supplied_input' and expected in b['input_issue'].lower()
    assert p.read_bytes()==before


def test_optional_empty_results_section_preserves_measurements_and_source_lines(tmp_path):
    original=src(tmp_path);headers,rows,plain=read(original,expected_method='LSV')
    assert 'results_heading_line' not in plain
    marked=tmp_path/'marked.txt';marked.write_text(original.read_text().replace('Potential/V,','Results:\n\nPotential/V,'))
    h,r,rec=read(marked,expected_method='LSV')
    assert (h,r)==(headers,rows) and r==ROWS
    assert rec['results_heading_line']==9 and rec['header_line']==11 and rec['data_lines']==[12,15]
    assert rec['columns']==plain['columns'] and rec['reported_settings']==plain['reported_settings']
    assert rec['source_sha256']==sha256(marked.read_bytes()).hexdigest()!=plain['source_sha256']
    w=tmp_path/'projection';w.mkdir();info,_,_=_project(marked,[],Q,w)
    assert info['instrument']['selected_columns']=={'x':0,'y':1} and info['instrument']['unplotted_source_columns']==['Charge/C']
    assert list(csv.reader((w/'acquired.csv').read_text().splitlines()))==[headers,*ROWS]


def test_results_is_one_exact_empty_section_not_a_skip_until_numeric_switch(tmp_path):
    p=src(tmp_path);s=p.read_text();marker='Results:\n';line='Potential/V,Current/A,Charge/C'
    for bad in [
        s.replace('Linear Sweep Voltammetry',marker+'Linear Sweep Voltammetry'),
        s.replace('Instrument Model',marker+'Instrument Model'),s.replace(line,marker+marker+line),
        s.replace(line,'Results: peak list\n'+line),s.replace(line,'Other:\n'+line),
        s.replace(line,marker+'PeakPotential = 0.1\n'+line),s.replace(line,marker+'Note: report follows\n'+line),
        s.replace(line,marker+'Segment 1:\n'+line),s.replace(line,marker+'x,y\n1,2\n'+line),
        s.replace(line,marker+'0.01,0.02\n'+line),s.replace(line,marker+'Current,Potential\n'+line),
        s.replace(line,line+'\n'+marker),s+'\n'+marker+line+'\n1,2,3\n2,3,4\n',
        s.split(line)[0]+marker,s.split(line)[0]+marker+line+'\n0.1,0.2,0.3\n']:
        p.write_text(bad)
        with pytest.raises(ValueError):read(p,expected_method='LSV')


@pytest.mark.parametrize('number',['0','12','007'])
def test_optional_single_results_channel_is_source_metadata_not_a_column(tmp_path,number):
    p=src(tmp_path,delim='\t',names=('Charge/C','Potential/V','Current/A'),rows=[[q,e,i] for e,i,q in ROWS])
    source=p.read_text().replace('Charge/C\t','Results:\n\nChannel '+number+':\n\nCharge/C\t')
    p.write_text(source);before=p.read_bytes();w=tmp_path/'projection';w.mkdir()
    info,_,_=_project(p,[],Q,w);rec=info['instrument']
    assert rec['results_heading_line']==9 and rec['declared_result_channel']=={'number_text':number,'line':11}
    assert rec['header_line']==13 and rec['data_lines']==[14,17] and rec['selected_columns']=={'x':1,'y':2}
    assert rec['source_sha256']==sha256(before).hexdigest() and p.read_bytes()==before
    assert list(csv.reader((w/'acquired.csv').read_text().splitlines()))[1:]==[[q,e,i] for e,i,q in ROWS]


def test_channel_is_neither_free_metadata_nor_a_second_trace(tmp_path):
    p=src(tmp_path);s=p.read_text();table='Potential/V,Current/A,Charge/C\n';decl='Channel 0:'
    for prefix in [decl,'Results: filled\n'+decl,'Results:\n'+decl+'\n'+decl,
                   'Results:\n'+decl+'\nChannel 4:','Results:\nChannel 1: finite',
                   'Results:\nChannel one:','Results:\n'+decl+'\nResult = 0.1',
                   'Results:\n'+decl+'\n0,2,3','Results:\nOther section:\n'+decl]:
        p.write_text(s.replace(table,prefix+'\n'+table))
        with pytest.raises(ValueError):read(p,expected_method='LSV')
    valid=s.replace(table,'Results:\n'+decl+'\n'+table)
    for bad in [valid+decl+'\n'+table+'0,1,2\n1,2,3\n',valid.split(decl)[0]+decl+'\n']:
        p.write_text(bad)
        with pytest.raises(ValueError):read(p,expected_method='LSV')


def test_explicit_channel_selection_must_refer_to_the_one_recorded_source_label(tmp_path):
    p=src(tmp_path);without=p.read_text();with_id=without.replace('Potential/V,','Results:\nChannel 0:\nPotential/V,')
    w=tmp_path/'empty';w.mkdir()
    for source,bad in [(with_id,['只画通道 7。','Plot channel 7 only.','不要用通道 0。','通道 0, 7。','Channel 0, -1.',
                                 'Plot channel 0.5.','Plot channel 0 and 3.','Channel 0; Channel 2.']),
                       (without,['只画通道 0。','Plot channel 7 only.'])]:
        p.write_text(source);before=p.read_bytes()
        for extra in bad:
            binding=plan_request(Q+extra,sources=p)['source_binding']
            assert binding['state']=='invalid_supplied_input' and 'allow_host' not in str(binding['missing_inputs'])
            with pytest.raises(ValueError):_project(p,[],Q+extra,w)
            assert p.read_bytes()==before and not list(w.iterdir())
    p.write_text(with_id)
    for extra in ('','只画通道 0。','Plot channel 0 only.'):
        binding=plan_request(Q+extra,sources=p)['source_binding']
        assert binding['missing_inputs']==['allow_host'] and binding['parameters']['instrument']['declared_result_channel']['number_text']=='0'
