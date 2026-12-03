# SPDX-License-Identifier: MIT
"""Pure bounded anchor layout, dependency resolution, and immutable results."""
import copy
from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from scene_layout import resolve_layout


def resolve(boxes, bindings=None, owners=None, **options):
    return resolve_layout(boxes, owners or {key: key for key in boxes},
                          bindings or {}, float, **options)


class SceneLayoutTests(unittest.TestCase):
    def test_forward_reference_resolves_without_reordering_objects(self):
        boxes = {'source': (0, 10, 20, 30), 'target': (100, 50, 140, 90)}
        result = resolve(boxes, {'source': {'target': 'target', 'self_anchor': 'left',
                                          'target_anchor': 'right', 'offset': [5, -2]}})
        self.assertEqual(tuple(result.translations), ('source', 'target'))
        self.assertEqual(tuple(result.bounds), tuple(boxes))
        self.assertEqual(result.translations['source'], (145, 48))
        self.assertEqual(result.bounds['source'], (145, 58, 165, 78))
        self.assertEqual(result.dependencies, {'source': ('target',), 'target': ()})

    def test_nested_target_chain_moves_every_owned_object_exactly_once(self):
        boxes = {'a': (0, 0, 20, 20), 'a_child': (2, 4, 10, 12),
                 'b': (100, 100, 160, 180), 'b_nested': (120, 130, 140, 150),
                 'b_leaf': (124, 134, 128, 138), 'c': (300, 200, 320, 220)}
        owners = {'a': 'a', 'a_child': 'a', 'b': 'b', 'b_nested': 'b',
                  'b_leaf': 'b', 'c': 'c'}
        bindings = {'a': {'target': 'b_leaf'},
                    'b': {'target': 'c', 'self_anchor': 'top_left',
                          'target_anchor': 'bottom_right', 'offset': [5, 6]}}
        result = resolve(boxes, bindings, owners)
        self.assertEqual(result.translations['b'], (225, 126))
        self.assertEqual(result.translations['a'], (341, 252))
        self.assertEqual(result.bounds['b_leaf'], (349, 260, 353, 264))
        self.assertEqual(result.bounds['a_child'], (343, 256, 351, 264))
        self.assertEqual(result.anchors['a']['center'], result.anchors['b_leaf']['center'])

    def test_all_nine_anchors_use_declared_bounds(self):
        result = resolve({'box': (10, 20, 50, 80)})
        self.assertEqual(result.anchors['box'], {
            'center': (30, 50), 'left': (10, 50), 'right': (50, 50),
            'top': (30, 20), 'bottom': (30, 80), 'top_left': (10, 20),
            'top_right': (50, 20), 'bottom_left': (10, 80), 'bottom_right': (50, 80),
        })

    def test_parameter_offsets_are_global_pixels_and_defaults_are_center(self):
        boxes = {'a': (100, 100, 180, 140), 'b': (300, 200, 320, 220)}
        calls = []
        def numeric(value):
            calls.append(value)
            return {'dx': 1.25, 'dy': -2.5}[value]
        result = resolve_layout(boxes, {'a': 'a', 'b': 'b'},
                                {'a': {'target': 'b', 'offset': ['dx', 'dy']}}, numeric)
        self.assertEqual(calls, ['dx', 'dy'])
        self.assertEqual(result.anchors['a']['center'], (311.25, 207.5))
        default = resolve(boxes, {'a': {'target': 'b'}})
        self.assertEqual(default.anchors['a']['center'], default.anchors['b']['center'])

    def test_cycles_and_self_descendant_targets_are_rejected(self):
        boxes = {'a': (0, 0, 20, 20), 'child': (2, 2, 10, 10),
                 'b': (100, 100, 120, 120), 'b_child': (102, 102, 110, 110)}
        owners = {'a': 'a', 'child': 'a', 'b': 'b', 'b_child': 'b'}
        for bindings in ({'a': {'target': 'a'}}, {'a': {'target': 'child'}},
                         {'a': {'target': 'b_child'}, 'b': {'target': 'child'}}):
            with self.subTest(bindings=bindings), self.assertRaises(ValueError):
                resolve(boxes, bindings, owners)

    def test_only_known_roots_may_bind_and_targets_and_owners_must_exist(self):
        boxes = {'a': (0, 0, 20, 20), 'child': (2, 2, 10, 10),
                 'b': (100, 100, 120, 120)}
        owners = {'a': 'a', 'child': 'a', 'b': 'b'}
        for bindings in ({'child': {'target': 'b'}}, {'missing': {'target': 'b'}},
                         {'a': {'target': 'missing'}}):
            with self.subTest(bindings=bindings), self.assertRaises(ValueError):
                resolve(boxes, bindings, owners)
        for invalid in ({'a': 'a', 'child': 'missing', 'b': 'b'},
                        {'a': 'a', 'child': 'a', 'b': 'child'},
                        {'a': 'a', 'child': 'a'},
                        {**owners, 'extra': 'a'}):
            with self.subTest(owners=invalid), self.assertRaises(ValueError):
                resolve_layout(boxes, invalid, {}, float)

    def test_binding_fields_anchor_names_and_offsets_are_strict(self):
        boxes = {'a': (0, 0, 20, 20), 'b': (100, 100, 120, 120)}
        for binding in ({}, {'target': 'b', 'extra': True}, {'target': []},
                        {'target': 'b', 'self_anchor': 'middle'},
                        {'target': 'b', 'target_anchor': []},
                        {'target': 'b', 'offset': [1]},
                        {'target': 'b', 'offset': (1, 2)},
                        {'target': 'b', 'offset': [0, float('nan')]},
                        {'target': 'b', 'offset': [0, float('inf')]}):
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                resolve(boxes, {'a': binding})
        with self.assertRaises(ValueError):
            resolve_layout(boxes, {'a': 'a', 'b': 'b'},
                           {'a': {'target': 'b'}}, lambda value: True)

    def test_bounds_must_be_finite_positive_representable_rectangles(self):
        for box in ((0, 0, 0, 10), (0, 0, 10, -1), (0, 0, 1e-8, 10),
                    (0, 0, float('inf'), 10), (False, 0, 10, 10),
                    (0, 0, 1e308, 10), (-2e9, 0, 2e9, 10),
                    (0, 0, 10), 'box'):
            with self.subTest(box=box), self.assertRaises(ValueError):
                resolve({'a': box})

    def test_translations_validate_all_shifted_descendant_bounds(self):
        boxes = {'a': (0, 0, 10, 10), 'outside': (2.6e9, 0, 2.6e9 + 10, 10),
                 'b': (2e8, 0, 2e8 + 10, 10)}
        owners = {'a': 'a', 'outside': 'a', 'b': 'b'}
        with self.assertRaisesRegex(ValueError, 'coordinate range'):
            resolve(boxes, {'a': {'target': 'b'}}, owners)
        boxes = {'a': (0, 0, 10, 10), 'b': (20, 0, 30, 10), 'c': (40, 0, 50, 10)}
        with self.assertRaisesRegex(ValueError, 'finite'):
            resolve(boxes, {'a': {'target': 'b', 'offset': [1e308, 0]},
                            'b': {'target': 'c', 'offset': [1e308, 0]}})

    def test_dependency_depth_budget_is_iterative_and_independent_of_order(self):
        boxes = {f'r{i}': (i * 20, 0, i * 20 + 10, 10) for i in range(66)}
        bindings = {f'r{i}': {'target': f'r{i + 1}'} for i in range(65)}
        for source in (boxes, dict(reversed(tuple(boxes.items())))):
            with self.assertRaisesRegex(ValueError, 'depth'):
                resolve(source, bindings)
            result = resolve(source, bindings, max_depth=65)
            self.assertEqual(result.bounds['r0'], result.bounds['r65'])
            self.assertEqual(tuple(result.translations), tuple(source))
        for budget in (True, 0, -1, 1.5):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                resolve({'a': (0, 0, 10, 10)}, max_depth=budget)

    def test_long_accepted_chain_does_not_depend_on_python_recursion_limit(self):
        boxes = {f'r{i}': (i * 20, 0, i * 20 + 10, 10) for i in range(1100)}
        bindings = {f'r{i}': {'target': f'r{i + 1}'} for i in range(1099)}
        result = resolve(boxes, bindings, max_depth=1099)
        self.assertEqual(result.bounds['r0'], result.bounds['r1099'])

    def test_result_is_frozen_and_inputs_are_unchanged(self):
        boxes = {'a': [0, 0, 10, 10], 'b': [20, 0, 30, 10]}
        owners = {'a': 'a', 'b': 'b'}
        bindings = {'a': {'target': 'b', 'offset': [1, 2]}}
        before = copy.deepcopy((boxes, owners, bindings))
        result = resolve(boxes, bindings, owners)
        self.assertEqual((boxes, owners, bindings), before)
        with self.assertRaises(FrozenInstanceError):
            result.bounds = {}
        for mapping in (result.translations, result.dependencies, result.bounds, result.anchors):
            with self.assertRaises(TypeError):
                mapping['new'] = ()
        with self.assertRaises(TypeError):
            result.anchors['a']['center'] = (0, 0)


if __name__ == '__main__':
    unittest.main()
