from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from semantic_bindings import plan_bindings


def test_unique_alias_binding_and_ambiguous_review():
    palette = {
        'colors': {'Cu': '#123456', 'Ag': '#654321'},
        'entities': [{'id': 'Cu'}, {'id': 'Ag'}],
    }
    inventory = {1: [
        {'shape_id': 7, 'name': 'Cu catalyst', 'text': '', 'semantic_id': '', 'metadata': {}},
        {'shape_id': 8, 'name': 'Cu Ag comparison', 'text': '', 'semantic_id': '', 'metadata': {}},
        {'shape_id': 9, 'name': 'unrelated', 'text': '', 'semantic_id': '', 'metadata': {}},
    ]}
    result = plan_bindings(inventory, palette, slide=1)
    assert result['bindings'][0]['entity'] == 'Cu'
    assert result['review'][0]['reason'] == 'ambiguous_entity_match'
    assert result['pending'][0]['reason'] == 'no_entity_alias_match'
