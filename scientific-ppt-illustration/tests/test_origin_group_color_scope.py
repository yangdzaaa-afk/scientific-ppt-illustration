# SPDX-License-Identifier: MIT
"""The raw group plan and a selected-member color edit have different scopes."""
import json
import struct
import sys
from hashlib import sha256
from pathlib import Path

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_changes import by_layer,split
from route_support import origin_group_palette_intent
from scientific_ppt import main,plan_request,run_request

BASE='用 Origin 把两条曲线放在同一坐标轴上，做成一个可编辑的组，第一列为 X，其余列为 Y，纵轴为“Signal (mV)”，建好后可以整组换色'
RGB=['#F74D02','#182604']
MEMBER='把已保存的 Origin 工程中这组曲线里的第二条曲线的颜色改为 #298852，其余曲线保持不变。'
WHOLE='把已保存的 Origin 工程中这组曲线的配色依次改为 '+ '、'.join(RGB)+'，保留原始数据和图例。'
NAMES=['PanelData_B','PanelData_C']
SELECT={'graph':'PageA','group_palette':{'datasets':NAMES,'colors':RGB}}
LOCAL={'graph':'PageA','groups':[{'index':0,'datasets':NAMES,'members':[{}, {'color':'#298852'}]}]}


def raw(tmp_path,names=('Tile K','Tile L')):
    rows=[(0,3,9,8),(1,2,7,6),(2,6,4,5)]
    p=tmp_path/'table.csv';p.write_text('Distance (mm),'+','.join(names)+'\n'+''.join(
        ','.join(str(v) for v in row[:len(names)+1])+'\n' for row in rows))
    return p


@pytest.mark.parametrize('explicit_colors',[True,False])
def test_ordinary_group_plan_keeps_numeric_rows_series_order_and_future_intent(tmp_path,capsys,explicit_colors):
    p=raw(tmp_path);pin=sha256(p.read_bytes()).hexdigest()
    q=BASE+('，按源列顺序使用 '+ '、'.join(RGB) if explicit_colors else '')
    main(['--brief','--request',q,'--source',str(p)])
    result=json.loads(capsys.readouterr().out);b=result['source_binding'];v=b['parameters']
    assert b['mode']=='origin_grouped_raw' and result['missing_inputs']==['allow_host']
    assert v['panel']=={'kind':'line','group_curves':'require','axes':['Distance (mm)','Signal (mV)'],**({'colors':RGB} if explicit_colors else {})}
    assert v['declared_series_count']==2 and v['series_in_source_order']==['Tile K','Tile L']
    assert b['source_sha256']==pin and b['table']['numbers_sha256']==sha256(struct.pack('<9d',0,3,9,1,2,7,2,6,4)).hexdigest()
    out=tmp_path/'new.opju';assert run_request(q,sources=[p],destination=out)['status']=='needs_input'
    assert not out.exists() and sha256(p.read_bytes()).hexdigest()==pin


@pytest.mark.parametrize('q,added',[ (BASE,True),(BASE.replace('两条','3条'),False),(BASE+'，再把第二条改为 #298852',False),
    (BASE.replace('可以整组换色','把第二条换色'),False),(BASE+'，再把三条折线合并',False),
    (BASE+'，按源列顺序使用 #123456',False)])
def test_explicit_count_and_additional_operations_do_not_disappear(tmp_path,q,added):
    p=raw(tmp_path,('Tile K','Tile L','Tile M') if added else ('Tile K','Tile L'))
    out=tmp_path/'no.opju';b=plan_request(q,sources=[p]).get('source_binding',{})
    assert b.get('parameters',{}).get('panel',{}).get('group_curves')!='require'
    result=run_request(q,sources=[p],destination=out) # no host in this test
    assert result['status']!='succeeded' and not out.exists()


@pytest.mark.parametrize('q,spec',[(MEMBER,SELECT),(MEMBER,LOCAL),
    (MEMBER.replace('#298852','红色'),SELECT),
    ('在已有 Origin 原生曲线组里，只把“Tile L”的颜色改为 #298852，其他曲线保持不变。',SELECT),
    ('Origin 工程中这组曲线只选第二条曲线，颜色改为 #298852。',{'graph':'PageA','x':{'range':[0,2]}})])
def test_member_only_does_not_execute_previous_palette_or_replace_plot_color(tmp_path,q,spec):
    p=tmp_path/'missing-native-format.opju';p.write_text('Not an Origin project: negative selector fixture only.')
    j=tmp_path/'prior.json';j.write_text(json.dumps(spec));out=tmp_path/'never.opju'
    # The real editor's undo-journal guard is before entering any native workspace.
    # A routing regression would fail there instead of returning needs_input.
    guard=out.with_suffix('.opju.undo.json');guard.write_text('KEEP')
    pins={f:sha256(f.read_bytes()).hexdigest() for f in (p,j,guard)}
    plan=plan_request(q,sources=[p,j]);b=plan['source_binding']
    assert b['state']=='invalid_supplied_input' and '组内一条' in b['input_issue']
    assert b['parameters']=={'selection':'one group member requested; not bound'}
    result=run_request(q,sources=[p,j],destination=out,allow_host=True)
    assert result['status']=='needs_input' and not out.exists() and pins=={f:sha256(f.read_bytes()).hexdigest() for f in pins}


def test_whole_group_and_explicit_configuration_are_separate_controls(tmp_path):
    assert origin_group_palette_intent(WHOLE)=={'colors':RGB}
    assert origin_group_palette_intent('只调整 Origin 工程的坐标范围；注释：“把这组曲线的第二条颜色改为 #298852”。') is None
    v=plan_request(WHOLE)['source_binding'];assert v['parameters']['ordered_colors']==RGB and set(v['missing_inputs'])=={'source','allow_host'}
    expanded=by_layer(split(LOCAL))[0]['plots']
    assert expanded==[{'index':1,'dataset':'PanelData_C','group':NAMES,'color':'#298852'}]


def test_three_actual_members_not_lexical_two_and_unknown_member_only_is_not_bound(tmp_path):
    p=raw(tmp_path,('Tile M','Tile K','Tile L'))
    b=plan_request(BASE.replace('两条','3条'),sources=[p])['source_binding']
    assert b['missing_inputs']==['allow_host'] and b['parameters']['series_in_source_order']==['Tile M','Tile K','Tile L']
    assert b['parameters']['declared_series_count']==3
    b=plan_request(MEMBER)['source_binding']
    assert b['executor']=='not bound' and b['state']=='needs_input'
