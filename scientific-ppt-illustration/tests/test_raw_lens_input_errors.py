# SPDX-License-Identifier: MIT
"""A bad raw CSV is a source issue, not a traceback or authority for a native write."""
from hashlib import sha256
from pathlib import Path
import sys
from unittest.mock import patch
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import plan_request,run_request
import route_support

Q="把 XANES 在 5002 至 5007 eV 放大，保留 Origin 原生联动。"
@pytest.mark.parametrize("kind",['axis','value','outside','reversed','single_support'])
def test_original_error_agrees_in_plan_execution_and_nodes(tmp_path,kind):
    src=tmp_path/'raw.csv';out=tmp_path/'blocked.opju';q=Q
    s='Energy (eV),R,S\n5000,.10,.2\n5002,.54,.4\n5004.3,.68,.5\n5007,.74,.8\n5009,.91,.9\n'
    if kind=='axis':s=s.replace('Energy (eV)','Wavelength (nm)')
    if kind=='value':s=s.replace('.68,.5','not-measured,.5')
    if kind=='outside':q=q.replace('5002 至 5007','7000 至 8000')
    if kind=='reversed':q=q.replace('5002 至 5007','5007 至 5002')
    if kind=='single_support':q=q.replace('5002 至 5007','5004 至 5005')
    src.write_text(s);h=sha256(src.read_bytes()).hexdigest()
    with patch.object(route_support,'_read_raw_table',wraps=route_support._read_raw_table) as parse:
        plan=plan_request(q,sources=[src]);state=run_request(q,sources=[src],destination=out,allow_host=True)
        assert parse.call_count==2  # one parse per invocation, not one total file read including freeze
    issue=plan['source_binding']['input_issue'];assert issue and state['status']=='needs_input' and not out.exists()
    assert sha256(src.read_bytes()).hexdigest()==h and plan['source_binding']['state']=='invalid_supplied_input'
    assert plan['route']['support']['missing_inputs']==state['action_registry']['missing_parameters']['route_1_origin_lens']==[issue]
    for nodes in (plan['workflow']['nodes'],state['nodes']):
        assert next(n for n in nodes if n['action']=='route:origin_lens')['metadata']['support']['missing_inputs']==[issue]
