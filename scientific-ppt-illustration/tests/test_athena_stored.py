"""Wholly synthetic Athena projects; no external software or user research data."""
import csv,gzip,json,hashlib,sys
from pathlib import Path
import pytest
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from scientific_ppt import plan_request,run_request
from athena_stored import project_data,run,EXPANDED

INV='列出这份 Athena PRJ 的谱组和通道'
GET='从 Athena PRJ 导出组 bbbbb 的 x 和 i0 为 CSV'
H='# Athena project file -- Demeter version 0.9.26'
x=['-1.005','0.000','0.000','-0.2500'];y=['1.3e-3','0.04','-0.023','3.7'];i0=['600','580','570','549']
def payload():
    return {'_____header1':H,'aaaaa':{'args':{'label':'shared','datatype':'chi','fft_kw':'3'},'x':['1','2'],'y':['0.3','0.4']},
            'bbbbb':{'args':{'label':'shared','datatype':'xmu','is_nor':'1','bkg_eshift':'2.03','is_kev':'1'},'x':x,'y':y,'i0':i0,'signal':['100','230','-50','9']},
            '_____order':['bbbbb','aaaaa'],'_____journal':['project comment intentionally not promoted to evidence']}
def legacy():
    a=lambda vals:'('+','.join("'"+v+"'" for v in vals)+');'
    return '\n'.join([H,"$old_group = 'bbbbb';","@args = ('label','shared','is_xmu',1,'is_nor','1','bkg_eshift','2.03','titles',['first','second']);",
                       '@x = '+a(x),'@y = '+a(y),'@i0 = '+a(i0),'@signal = '+a(['100','230','-50','9']),'[record]  # saved',
                       "$old_group = 'aaaaa';","@args = ('label','shared','is_chi',1,'fft_kw','3');",'@x = '+a(['1','2']),'@y = '+a(['0.3','0.4']),'[record]',"@journal = ();",'1;'])
@pytest.mark.parametrize('old',[True,False])
@pytest.mark.parametrize('gz',[True,False])
def test_select_from_original_group_in_declared_order(tmp_path,old,gz):
    p=tmp_path/'input.prj';raw=(legacy() if old else json.dumps(payload())).encode();p.write_bytes(gzip.compress(raw) if gz else raw);sha=hashlib.sha256(p.read_bytes()).hexdigest()
    b=plan_request(INV,sources=[p])['source_binding'];assert b['mode']=='athena_stored' and b['source_sha256']==sha
    assert [g['id'] for g in b['parameters']['groups']]==['bbbbb','aaaaa'] and b['parameters']['groups'][0]['saved_parameters']['bkg_eshift']=='2.03'
    state=run_request(INV,sources=[p]);assert state['status']=='succeeded',state
    d=tmp_path/'saved';t=run_request(GET,sources=[p],destination=d);assert t['status']=='succeeded',t
    rows=list(csv.reader((d/'selected.csv').read_text().splitlines()));assert rows==[['x','i0'],*map(list,zip(x,i0))]
    rec=json.loads((d/'source.json').read_text());assert rec['group']['id']=='bbbbb' and rec['group']['points']==4 and 'units' in rec['group']
    assert rec['group']['label']=='shared' and rec['group']['locations']['i0']==('record 1, line 6, @i0' if old else '/bbbbb/i0')
    assert rec['source_sha256']==sha and hashlib.sha256(p.read_bytes()).hexdigest()==sha and rec['selected_csv_sha256']==hashlib.sha256((d/'selected.csv').read_bytes()).hexdigest()
@pytest.mark.parametrize('bad', ['wrong_order','repeated','length','nonfinite','duplicate key','code','incomplete','framing','overflow'])
def test_reject_or_inquire_before_output(tmp_path,bad):
    obj=payload()
    if bad=='wrong_order':obj['_____order']=['bbbbb','missing']
    elif bad=='repeated':obj['_____order']=['aaaaa','aaaaa']
    elif bad=='length':obj['bbbbb']['i0']=['1']
    elif bad=='nonfinite':obj['bbbbb']['i0'][1]='inf'
    raw=json.dumps(obj)
    if bad=='duplicate key':raw=raw.replace('"i0":','"i0":["0"],"i0":')
    if bad=='code':raw=legacy().replace("'600'","unrecognized_expression")
    if bad=='incomplete':raw=legacy().rsplit('[record]',1)[0]
    raw=raw.encode()
    if bad=='framing':raw=gzip.compress(raw)+gzip.compress(b'{}')
    if bad=='overflow':raw=gzip.compress(b' '*(EXPANDED+10))
    p=tmp_path/'x.prj';p.write_bytes(raw);d=tmp_path/'out';s=run_request(GET,sources=[p],destination=d);assert s['status']=='needs_input' and not d.exists()
def test_labels_or_missing_channels_not_a_selection(tmp_path):
    p=tmp_path/'x.prj';p.write_text(json.dumps(payload()));d=tmp_path/'new'
    for q in [GET.replace('bbbbb','shared'),GET.replace('bbbbb','aaaaa'),GET.replace('组 bbbbb','各组'),GET+'，再归一化']:
        state=run_request(q,sources=[p],destination=d);assert state['status']=='needs_input' and not d.exists()
    assert run_request(INV,sources=[p,p],destination=d)['status']=='needs_input' and not d.exists()
    with pytest.raises(ValueError):run(p,'wrong',{'delivery':'inventory'},None)
