# SPDX-License-Identifier: MIT
"""Behavioral mesh comparison coverage, without PowerPoint or raster output."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_diff import _scene_snapshot, diff_scenes
from scene_diff_mesh import MESH_SCENE_COMPARISON
from scene_mesh import PreparedProcessedMeshScene
from spatial_geometry import PreparedMeshScene


def mesh_scene():
    return {'schema_version': 1, 'page': {'width': 800, 'height': 500},
            'parameters': {'width': 10, 'copy_width': 10, 'gain': 2, 'gap': 12, 'unused': 5},
            'style': {'fill': 'AABBCC', 'stroke': None},
            'objects': [{'id': 'surface', 'type': 'mesh_scene', 'geometry': {
                'layers': [{'name': 'Patch / a literal label',
                            'vertices': [[0, 0, 0], ['width', 0, 0], [0, 10, 0]],
                            'faces': [[0, 1, 2]]}],
                'camera': {'azimuth': 0, 'elevation': 0, 'origin': [100, 200], 'scale': 2},
                'ambient': 1, 'seam_width': .1}}]}


def snapshot(source):
    return _scene_snapshot(source, SceneCompiler())['nodes']['surface']


def change(report, identity='surface'):
    return next(row for row in report['changes'] if row['scene_id'] == identity)


class MeshSceneDiffTests(unittest.TestCase):
    def test_processed_mesh_keeps_raw_resolved_processed_and_mapping_evidence(self):
        source = json.loads((ROOT / 'examples' / 'scenes' / 'mesh-processing.json').read_text())
        before = deepcopy(source)
        self.assertEqual(diff_scenes(source, source)['changes'], [])
        node = _scene_snapshot(source, SceneCompiler())['nodes']['processed-sheet']
        evidence = node['builtin_comparison']
        self.assertEqual(evidence['protocol'], 'builtin.mesh_scene/processed-v1')
        self.assertEqual(evidence['raw_geometry'], source['objects'][0]['geometry'])
        resolved, processed = evidence['resolved_geometry'][0], evidence['processed_geometry'][0]
        self.assertEqual(resolved['vertices'][-1], [9, 9, 9])
        self.assertEqual(len(resolved['faces']), 9)
        self.assertLess(len(processed['faces']), len(resolved['faces']))
        report = evidence['processing_reports'][0]['report']
        self.assertEqual(report['vertex_map'][9], report['vertex_map'][0])
        self.assertIsNone(report['vertex_map'][10])
        self.assertEqual(report['face_map'][8], report['face_map'][0])
        self.assertEqual(report['data']['faces'], tuple(tuple(face) for face in processed['faces']))
        self.assertEqual(len(report['stages'][0]['data']['faces']), 8)
        self.assertEqual(report['stages'][1]['data']['faces'], report['data']['faces'])
        payload = SceneCompiler().prepare(source)[3][0].geometry.payload
        self.assertEqual(evidence['preparation_cost'],
                         {'shape_count': payload.shape_count, 'path_commands': payload.path_commands})
        self.assertEqual([face['commands'] for face in evidence['prepared_faces']],
                         [[list(command) for command in face[3]] for face in payload.faces])
        json.dumps(node, allow_nan=False)
        self.assertEqual(source, before)

    def test_processing_dependencies_exclude_indices_labels_and_cleanup_switches(self):
        source = mesh_scene()
        source['parameters'].update(tolerance=1e-10, same_tolerance=1e-10,
                                    material=1, attempts=100, work=1000000, targets=1)
        layer = source['objects'][0]['geometry']['layers'][0]
        layer['processing'] = {'max_work': 'work', 'face_materials': ['material'],
                               'clean': {'weld_exact': True},
                               'simplify': {'target_faces': 'targets', 'max_error': 'tolerance',
                                            'max_attempts': 'attempts', 'protected_vertices': [0]},
                               'merge_coplanar': {'plane_tolerance': 'tolerance'}}
        node = snapshot(source)
        self.assertEqual(node['parameters'], ['attempts', 'targets', 'tolerance', 'width', 'work'])
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['layers'][0]['processing']['merge_coplanar']['plane_tolerance'] = 'same_tolerance'
        report = diff_scenes(source, revised)
        self.assertEqual(report['affected_ids'], [])
        self.assertIn('parameter_dependencies', change(report)['categories'])
        revised = deepcopy(source)
        revised['parameters']['tolerance'] *= 2
        report = diff_scenes(source, revised)
        self.assertEqual(report['affected_ids'], [])
        self.assertEqual(report['dependency_candidates'], ['surface'])
        self.assertIn('builtin_processing_reports', change(report)['categories'])
        revised = deepcopy(source)
        revised['parameters']['material'] += 1
        self.assertEqual(diff_scenes(source, revised)['changes'], [])

    def test_processed_mesh_parent_and_layout_use_final_paths_without_transforming_model(self):
        source = mesh_scene()
        source['objects'][0]['geometry']['layers'][0]['processing'] = {'clean': {'weld_exact': True}}
        source['objects'][0]['layout'] = {'target': 'base', 'self_anchor': 'left',
                                          'target_anchor': 'right', 'offset': ['gap', 0]}
        source['objects'].append({'id': 'base', 'type': 'rect',
                                  'geometry': {'x': 300, 'y': 100, 'width': 80, 'height': 60}})
        revised = deepcopy(source)
        revised['objects'][1]['geometry']['width'] += 25
        old, new = snapshot(source), snapshot(revised)
        self.assertEqual(new['geometry'][0]['commands'][0][1] - old['geometry'][0]['commands'][0][1], 25)
        for field in ('resolved_geometry', 'processed_geometry', 'processing_reports'):
            self.assertEqual(old['builtin_comparison'][field], new['builtin_comparison'][field])
        self.assertEqual(diff_scenes(source, revised)['affected_ids'], ['base', 'surface'])

    def test_processing_cleanup_accepts_raw_degeneracy_and_uses_processed_face_indices(self):
        source = mesh_scene()
        layer = source['objects'][0]['geometry']['layers'][0]
        layer['vertices'] = [[0, 0, 0], [1, 0, 0], [2, 0, 0], [2, 2, 0],
                             [0, 2, 0], [4, 0, 0], [4, 2, 0]]
        layer['faces'] = [[0, 1, 2, 3, 4], [2, 5, 6, 3]]
        layer['processing'] = {'merge_coplanar': {}}
        node = snapshot(source)
        self.assertEqual(len(node['builtin_comparison']['resolved_geometry'][0]['faces']), 2)
        self.assertEqual(len(node['builtin_comparison']['processed_geometry'][0]['faces']), 1)
        self.assertEqual(list(node['builtin_comparison']['processing_reports'][0]['report']['face_map']), [0, 0])
        # A merge changes output cost; its evidence must not use the raw face indices.
        source = json.loads((ROOT / 'examples' / 'scenes' / 'mesh-processing.json').read_text())
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['layers'][0]['processing'].pop('merge_coplanar')
        report = diff_scenes(source, revised)
        self.assertEqual(report['affected_ids'], ['processed-sheet'])
        self.assertIn('preparation_cost', change(report, 'processed-sheet')['effective_changes'])

    def test_unknown_prepared_subclasses_and_mismatched_processing_reports_are_refused(self):
        class UnknownPrepared(PreparedMeshScene):
            pass
        compiler = SceneCompiler()
        source, parameters, _, nodes, _ = compiler.prepare(mesh_scene())
        node = nodes[0]
        unknown = UnknownPrepared(node.geometry.payload.faces, node.geometry.bounds, .1)
        altered = replace(node, geometry=replace(node.geometry, payload=unknown))
        with self.assertRaisesRegex(ValueError, 'built-in PreparedMeshScene payload'):
            MESH_SCENE_COMPARISON.snapshot(source['objects'][0]['geometry'], altered, parameters, compiler)
        empty_processed = PreparedProcessedMeshScene(node.geometry.payload.faces, node.geometry.bounds, .1)
        altered = replace(node, geometry=replace(node.geometry, payload=empty_processed))
        with self.assertRaisesRegex(ValueError, 'processing reports'):
            MESH_SCENE_COMPARISON.snapshot(source['objects'][0]['geometry'], altered, parameters, compiler)

    def test_ir_compiled_record_and_payload_are_explicit_and_not_emitted(self):
        source = mesh_scene()
        before = deepcopy(source)
        compiled = SceneCompiler().compile(source)
        with patch.object(SceneCompiler, 'compile', side_effect=AssertionError('prepare only')):
            self.assertEqual(diff_scenes(source, compiled.record())['changes'], [])
            self.assertEqual(diff_scenes(compiled, source)['affected_ids'], [])
        node = snapshot(source)
        self.assertTrue({'type', 'geometry', 'style', 'bounds', 'native3d', 'metadata',
                         'hierarchy', 'parameters'} <= set(node))
        evidence = node['builtin_comparison']
        self.assertEqual(evidence['protocol'], 'builtin.mesh_scene/v1')
        self.assertEqual(evidence['raw_geometry'], source['objects'][0]['geometry'])
        self.assertEqual(evidence['preparation_cost'], {'shape_count': 2, 'path_commands': 4})
        self.assertEqual(evidence['prepared_faces'][0]['commands'],
                         [['M', 100, 200], ['L', 120, 200], ['L', 100, 180], ['Z']])
        json.dumps(node, allow_nan=False)
        self.assertEqual(source, before)

    def test_resolved_vertices_camera_and_anchor_dependencies_change_actual_output(self):
        source = mesh_scene()
        source['objects'].append({'id': 'caption', 'type': 'text',
                                  'geometry': {'x': 0, 'y': 0, 'width': 100, 'height': 20, 'text': 'caption'},
                                  'layout': {'target': 'surface', 'self_anchor': 'left',
                                             'target_anchor': 'right', 'offset': ['gap', 0]}})
        revised = deepcopy(source)
        revised['parameters']['width'] = 15
        report = diff_scenes(source, revised)
        self.assertEqual(report['affected_ids'], ['caption', 'surface'])
        self.assertIn('builtin_resolved_geometry', change(report)['categories'])
        self.assertTrue(any(row == {'object': 'caption', 'depends_on': 'surface', 'kind': 'layout'}
                            for row in report['dependency_edges']))
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['camera']['azimuth'] = 15
        self.assertIn('builtin_camera', change(diff_scenes(source, revised))['categories'])
        self.assertIn('surface', diff_scenes(source, revised)['affected_ids'])

    def test_layer_names_colors_projection_and_indices_are_never_parameter_references(self):
        source = mesh_scene()
        source['parameters'].update(AABBCC=99, orthographic=3)
        source['objects'][0]['geometry']['layers'][0]['name'] = 'width'
        source['objects'][0]['geometry']['camera']['projection'] = 'orthographic'
        node = snapshot(source)
        self.assertEqual(node['parameters'], ['width'])
        revised = deepcopy(source)
        revised['parameters'].update(AABBCC=100, orthographic=4, unused=7)
        self.assertEqual(diff_scenes(source, revised)['changes'], [])

    def test_same_value_expression_changes_are_declared_with_transitive_dependencies(self):
        source = mesh_scene()
        source['parameters']['width'] = 'gain * 5'
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['layers'][0]['vertices'][1][0] = 'copy_width'
        report = diff_scenes(source, revised)
        row = change(report)
        self.assertEqual(row['parameters_before'], ['gain', 'width'])
        self.assertEqual(row['parameters_after'], ['copy_width'])
        self.assertIn('parameter_dependencies', row['categories'])
        self.assertIn('builtin_raw_geometry', row['categories'])
        self.assertEqual(report['affected_ids'], [])

    def test_inactive_camera_depth_and_hidden_source_changes_remain_visible(self):
        source = mesh_scene()
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['camera']['focal_distance'] = 800
        report = diff_scenes(source, revised)
        self.assertIn('builtin_camera', change(report)['categories'])
        self.assertEqual(report['affected_ids'], [])
        # Unreferenced model vertex is retained as source geometry evidence.
        source['objects'][0]['geometry']['layers'][0]['vertices'].append([20, 20, 2])
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['layers'][0]['vertices'][-1][2] = 8
        report = diff_scenes(source, revised)
        self.assertIn('builtin_resolved_geometry', change(report)['categories'])
        self.assertEqual(report['affected_ids'], [])

    def test_prepared_depth_changes_without_order_or_path_changes_are_declared_only(self):
        source = mesh_scene()
        revised = deepcopy(source)
        for vertex in revised['objects'][0]['geometry']['layers'][0]['vertices']:
            vertex[2] = 5
        report = diff_scenes(source, revised)
        self.assertIn('builtin_prepared_faces', change(report)['categories'])
        self.assertEqual(report['affected_ids'], [])
        self.assertNotEqual(snapshot(source)['builtin_comparison']['prepared_faces'][0]['depth'],
                            snapshot(revised)['builtin_comparison']['prepared_faces'][0]['depth'])

    def test_layer_style_override_and_unused_generic_style_do_not_expand_impact(self):
        source = mesh_scene()
        explicit = deepcopy(source['objects'][0]['geometry']['layers'][0])
        explicit['name'], explicit['fill'] = 'Explicit', '#123456'
        for vertex in explicit['vertices']:
            vertex[2] = 2
        source['objects'][0]['geometry']['layers'].append(explicit)
        revised = deepcopy(source)
        revised['style']['fill'] = 'DDCCBB'
        report = diff_scenes(source, revised)
        self.assertEqual(report['affected_ids'], ['surface'])
        before, after = snapshot(source)['style']['faces'], snapshot(revised)['style']['faces']
        self.assertEqual(before[1], after[1])
        self.assertNotEqual(before[0]['fill'], after[0]['fill'])
        revised = deepcopy(source)
        revised['style'].update(line_width=8, font_size=24, text_color='123456')
        self.assertEqual(diff_scenes(source, revised)['affected_ids'], [])
        for layer in source['objects'][0]['geometry']['layers']:
            layer['fill'] = 'ABCDEF'
        revised = deepcopy(source)
        revised['style']['fill'] = '998877'
        self.assertEqual(diff_scenes(source, revised)['changes'], [])

    def test_lighting_seams_and_layer_names_are_compared_with_emitted_properties(self):
        source = mesh_scene()
        for key, value in (('ambient', .2), ('seam_width', .2), ('light', [0, 0, -1])):
            revised = deepcopy(source)
            revised['objects'][0]['geometry'][key] = value
            if key == 'light':
                source['objects'][0]['geometry']['ambient'] = .2
                revised['objects'][0]['geometry']['ambient'] = .2
            self.assertIn('surface', diff_scenes(source, revised)['affected_ids'])
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['layers'][0]['name'] = 'Revised layer'
        self.assertIn('geometry', change(diff_scenes(source, revised))['effective_changes'])

    def test_budget_changes_and_exact_face_path_costs_are_separate(self):
        source = mesh_scene()
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['max_path_commands'] = 5
        report = diff_scenes(source, revised)
        self.assertIn('builtin_budgets', change(report)['categories'])
        self.assertEqual(report['affected_ids'], [])
        revised = deepcopy(source)
        layer = revised['objects'][0]['geometry']['layers'][0]
        layer['vertices'].append([10, 10, 0])
        layer['faces'] = [[0, 1, 3, 2]]
        report = diff_scenes(source, revised)
        self.assertIn('preparation_cost', change(report)['effective_changes'])
        self.assertEqual(snapshot(revised)['builtin_comparison']['preparation_cost'],
                         {'shape_count': 2, 'path_commands': 5})

    def test_near_clipping_changes_are_compared_after_kernel_preparation(self):
        source = mesh_scene()
        geometry = source['objects'][0]['geometry']
        geometry['layers'][0]['vertices'] = [[0, 0, 10], [10, 0, 18], [0, 10, 10]]
        geometry['camera'].update(projection='perspective', focal_distance=20, near=1)
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['camera']['near'] = 5
        report = diff_scenes(source, revised)
        self.assertEqual(report['affected_ids'], ['surface'])
        self.assertIn('preparation_cost', change(report)['effective_changes'])
        self.assertEqual(snapshot(source)['builtin_comparison']['preparation_cost']['path_commands'], 4)
        self.assertEqual(snapshot(revised)['builtin_comparison']['preparation_cost']['path_commands'], 5)
        compiled = SceneCompiler().prepare(revised)[3][0].geometry.payload
        self.assertEqual(snapshot(revised)['builtin_comparison']['prepared_faces'][0]['commands'],
                         [list(command) for command in compiled.faces[0][3]])

    def test_cross_layer_sort_order_and_backface_culling_are_compared(self):
        source = mesh_scene()
        first = source['objects'][0]['geometry']['layers'][0]
        second = deepcopy(first)
        second.update(name='Second', fill='667788')
        for vertex in second['vertices']:
            vertex[2] = 2
        source['objects'][0]['geometry']['layers'].append(second)
        revised = deepcopy(source)
        for vertex in revised['objects'][0]['geometry']['layers'][0]['vertices']:
            vertex[2] = 3
        report = diff_scenes(source, revised)
        self.assertIn('surface', report['affected_ids'])
        self.assertEqual([face['layer'] for face in snapshot(source)['geometry']],
                         ['Patch / a literal label', 'Second'])
        self.assertEqual([face['layer'] for face in snapshot(revised)['geometry']],
                         ['Second', 'Patch / a literal label'])
        # A reverse-wound face is a validated input face but emits no path.
        source = mesh_scene()
        hidden = deepcopy(source['objects'][0]['geometry']['layers'][0])
        hidden.update(name='Backface', faces=[[0, 2, 1]])
        source['objects'][0]['geometry']['layers'].append(hidden)
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['layers'][1]['vertices'][1][0] = 20
        self.assertEqual(diff_scenes(source, revised)['affected_ids'], [])
        self.assertIn('builtin_resolved_geometry', change(diff_scenes(source, revised))['categories'])

    def test_nested_transforms_and_layout_second_prepare_use_final_paths(self):
        source = mesh_scene()
        mesh = source['objects'][0]
        mesh['transform'] = {'translate': [4, 5], 'scale': .5}
        source['objects'] = [{'id': 'assembly', 'type': 'group',
                              'transform': {'translate': [10, 20], 'scale': 'gain'},
                              'children': [mesh]}]
        revised = deepcopy(source)
        revised['parameters']['gain'] = 3
        report = diff_scenes(source, revised)
        self.assertEqual(report['affected_ids'], ['assembly', 'surface'])
        self.assertEqual(report['replacement_ids'], ['assembly', 'surface'])
        self.assertIn('gain', change(report)['parameters_before'])
        source = mesh_scene()
        source['objects'][0]['layout'] = {'target': 'base', 'self_anchor': 'left',
                                          'target_anchor': 'right', 'offset': ['gap', 0]}
        source['objects'].append({'id': 'base', 'type': 'rect',
                                  'geometry': {'x': 300, 'y': 100, 'width': 80, 'height': 60}})
        revised = deepcopy(source)
        revised['objects'][-1]['geometry']['width'] = 100
        before, after = snapshot(source), snapshot(revised)
        self.assertEqual(after['geometry'][0]['commands'][0][1] - before['geometry'][0]['commands'][0][1], 20)
        self.assertEqual(before['builtin_comparison']['camera'], after['builtin_comparison']['camera'])
        self.assertEqual(diff_scenes(source, revised)['affected_ids'], ['base', 'surface'])

    def test_existing_mesh_examples_are_composable_and_still_reject_opaque_extensions(self):
        for name, parameter, value in (('mesh-polyhedra.json', 'separation', 4.8),
                                        ('mesh-surface-patches.json', 'depth_gap', 1.3)):
            source = json.loads((ROOT / 'examples' / 'scenes' / name).read_text())
            revised = deepcopy(source)
            revised['parameters'][parameter] = value
            report = diff_scenes(source, revised)
            self.assertTrue(report['affected_ids'])
            self.assertEqual(diff_scenes(source, source)['changes'], [])
        registry = default_registry()
        registry.register('opaque', lambda g, c: PreparedGeometry({'arbitrary': 1}, (0, 0, 20, 20)),
                          lambda *args: None)
        source = mesh_scene()
        source['objects'].append({'id': 'external', 'type': 'opaque'})
        with self.assertRaisesRegex(ValueError, 'built-in geometry adapter'):
            diff_scenes(source, source, compiler=SceneCompiler(registry))

    def test_prepared_payload_type_and_cost_mismatch_are_explicitly_rejected(self):
        compiler = SceneCompiler()
        source, parameters, _, nodes, _ = compiler.prepare(mesh_scene())
        node = nodes[0]
        for payload in ({'faces': []}, object()):
            altered = replace(node, geometry=replace(node.geometry, payload=payload))
            with self.assertRaisesRegex(ValueError, 'PreparedMeshScene payload'):
                MESH_SCENE_COMPARISON.snapshot(source['objects'][0]['geometry'], altered, parameters, compiler)
        altered = replace(node, geometry=replace(node.geometry, path_commands=8))
        with self.assertRaisesRegex(ValueError, 'preparation cost'):
            MESH_SCENE_COMPARISON.snapshot(source['objects'][0]['geometry'], altered, parameters, compiler)
        malformed = PreparedMeshScene(((0, 'Patch / a literal label', 0, (('Q', 0, 0),), 'FFFFFF'),),
                                     node.geometry.bounds, .1)
        altered = replace(node, geometry=replace(node.geometry, payload=malformed))
        with self.assertRaisesRegex(ValueError, 'prepared face fields'):
            MESH_SCENE_COMPARISON.snapshot(source['objects'][0]['geometry'], altered, parameters, compiler)


if __name__ == '__main__':
    unittest.main()
