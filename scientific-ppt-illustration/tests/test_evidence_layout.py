# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from evidence_layout import plan

def test_evidence_layout_orders_primary_and_keeps_all_panels():
    result = plan([
        {'id':'xrd','role':'characterization','shared_axis':'intensity'},
        {'id':'mechanism','role':'mechanism','paired_with':['performance']},
        {'id':'performance','role':'performance','shared_axis':'activity'},
        {'id':'design','role':'design'},
    ], primary=['mechanism'], columns=2)
    assert [p['id'] for p in result['panels']][:2] == ['mechanism', 'performance']
    assert result['preserves_all_panels']
    assert result['relations'] == [{'source':'mechanism','target':'performance','kind':'paired'}]
    assert result['shared_axes']['intensity'] == ['xrd']

def test_evidence_layout_can_preserve_explicit_order_and_protect_relations():
    result = plan([{'id':'a','role':'other'}, {'id':'b','role':'summary','paired_with':'a'}], preserve_order=True, columns=1)
    assert [p['id'] for p in result['panels']] == ['a','b']
    assert result['column_weights'] == [1.3]
    with pytest.raises(ValueError, match='existing panel IDs'):
        plan([{'id':'a','role':'other','paired_with':['missing']}])
