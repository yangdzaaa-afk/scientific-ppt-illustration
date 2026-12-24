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


def test_short_element_alias_does_not_match_inside_unrelated_words():
    palette = {
        'colors': {'Cu': '#123456', 'Ag': '#654321'},
        'entities': [{'id': 'Cu'}, {'id': 'Ag'}],
    }
    inventory = {1: [
        {'shape_id': 1, 'name': 'cushion material', 'text': '', 'metadata': {}},
        {'shape_id': 2, 'name': 'silver catalyst', 'text': '', 'metadata': {}},
    ]}
    result = plan_bindings(inventory, palette, slide=1)
    assert result['bindings'][0]['entity'] == 'Ag'
    assert result['bindings'][0]['select'] == {'shape_id': 2}
    assert result['pending'][0]['shape_id'] == 1


def test_explicit_semantic_identity_is_used_without_stringifying_metadata():
    palette = {'colors': {'Cu': '#123456'}, 'entities': [{'id': 'Cu'}]}
    inventory = {1: [
        {'shape_id': 4, 'name': 'site marker', 'text': '',
         'metadata': {'id': 'copper'}},
    ]}
    result = plan_bindings(inventory, palette, slide=1)
    assert result['bindings'][0]['entity'] == 'Cu'


def test_palette_specific_aliases_are_available_to_automatic_binding():
    palette = {
        'colors': {'sample_alpha': '#123456'},
        'entities': [{'id': 'sample_alpha', 'aliases': ['Alpha-17']}],
    }
    inventory = {1: [
        {'shape_id': 5, 'name': 'Alpha-17 catalyst', 'text': '', 'metadata': {}},
    ]}
    result = plan_bindings(inventory, palette, slide=1)
    assert result['bindings'][0]['entity'] == 'sample_alpha'


def test_conflicting_identity_outside_palette_is_not_ignored():
    palette = {"colors": {"Cu": "#123456"}, "entities": [{"id": "Cu"}]}
    result = plan_bindings({1: [{"name": "Cu", "shape_id": 7, "metadata": {"id": "Ag"}}]}, palette)
    assert not result["bindings"]
    assert result["review"][0]["candidates"] == ["Ag", "Cu"]


def test_alias_string_never_becomes_individual_character_aliases():
    import pytest
    from scientific_entities import extend_registry
    with pytest.raises(ValueError, match="Invalid aliases"):
        extend_registry({"Cu": "catalyst"})
