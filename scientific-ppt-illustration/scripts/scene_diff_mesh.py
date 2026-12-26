# SPDX-License-Identifier: MIT
"""Explicit comparison adapter for the built-in ``mesh_scene`` payload.

The adapter consumes every PreparedMeshScene field and the complete JSON
geometry. Model-space declarations are kept separate from the paths/styles
actually emitted. It does not recover a 3-D model from PowerPoint geometry.
"""
from copy import deepcopy
from dataclasses import asdict
import json
from math import isfinite

from mesh_processing import MeshPipelineResult
from scene_mesh import (MAX_LAYERS, MAX_VERTICES, MAX_FACES, MAX_SHAPES, MAX_PATH_COMMANDS,
                        PreparedProcessedMeshScene,PreparedOpaqueMeshScene,prepare_scene_mesh,mesh_source_layers,_process,
                        OPAQUE_TOLERANCE_KEYS,OPAQUE_BUDGET_KEYS)
from spatial_geometry import Camera, Mesh, MeshLayer, PreparedMeshScene


class MeshSceneComparisonAdapter:
    """Built-in comparison protocol: numeric_slots() and snapshot().

    snapshot() returns JSON-ready ``geometry`` and ``style`` describing emitted
    output, and ``details`` containing source/resolved/prepared evidence. The
    compiler remains responsible for prepare_mesh_scene validation/projection;
    this adapter refuses other payload classes rather than guessing at them.
    Only adapters explicitly selected by scene_diff are accepted.
    """
    protocol = 'builtin.mesh_scene/v1'

    @staticmethod
    def numeric_slots(geometry):
        """Enumerate validated expression slots; names/RGB/enums/indices are literal."""
        camera = geometry.get('camera', {})
        layers = geometry.get('layers', [])
        shell = geometry.get('porous_shell', {})
        return [
            [layer['vertices'] for layer in layers],
            {k:shell[k] for k in ('stations','segments','start_deg','sweep_deg') if k in shell},
            {key: value for key, value in camera.items() if key != 'projection'},
            {key: geometry[key] for key in ('light', 'ambient', 'seam_width',
             'max_layers', 'max_vertices', 'max_faces', 'max_shapes', 'max_path_commands')
             if key in geometry},
            [{stage: {key: value for key, value in options.items() if key != 'protected_vertices'}
              for stage, options in layer.get('processing', {}).items()
              if stage in ('simplify', 'merge_coplanar')}
             for layer in layers],
            [layer['processing']['max_work'] for layer in layers
             if 'max_work' in layer.get('processing', {})],
            {key:value for key,value in geometry.get('opaque_visibility',{}).items()
             if key in ('edge_width','depth_clip','sharp_angle_degrees')},
            {key:value for key,value in geometry.get('opaque_visibility',{}).get('tolerance',{}).items()
             if key in OPAQUE_TOLERANCE_KEYS},
            {key:value for key,value in geometry.get('opaque_visibility',{}).get('budget',{}).items()
             if key in OPAQUE_BUDGET_KEYS},
        ]

    def snapshot(self, raw_geometry, node, parameters, compiler):
        payload = node.geometry.payload
        opaque=type(payload) is PreparedOpaqueMeshScene
        if type(payload) not in (PreparedMeshScene, PreparedProcessedMeshScene,PreparedOpaqueMeshScene):
            raise ValueError('mesh_scene comparison requires the built-in PreparedMeshScene payload')
        if opaque!=('opaque_visibility' in raw_geometry):
            raise ValueError('mesh_scene payload class does not match visibility mode')
        if (type(payload.faces) is not tuple or type(payload.bounds) is not tuple
                or len(payload.bounds) != 4 or not payload.faces):
            raise ValueError('invalid built-in mesh_scene prepared payload')
        if tuple(node.geometry.bounds) != payload.bounds:
            raise ValueError('mesh_scene prepared bounds do not match payload')

        from scene_compiler import PreparationContext
        model_context=PreparationContext(parameters,(0,0),1)
        budgets = {key: int(parameters.numeric(raw_geometry.get(key, value))) for key, value in (
            ('max_layers', MAX_LAYERS), ('max_vertices', MAX_VERTICES), ('max_faces', MAX_FACES),
            ('max_shapes', MAX_SHAPES), ('max_path_commands', MAX_PATH_COMMANDS))}
        budgets['max_shapes'] = min(budgets['max_shapes'], compiler.max_shapes)
        budgets['max_path_commands'] = min(budgets['max_path_commands'], compiler.max_path_commands)
        source_layers=mesh_source_layers(raw_geometry,model_context,budgets)
        reports = payload.processing_reports if type(payload) in (PreparedProcessedMeshScene,PreparedOpaqueMeshScene) else ()
        expected_processed = [raw['name'] for raw in source_layers if 'processing' in raw]
        if (type(reports) is not tuple or [row[0] for row in reports if type(row) is tuple and len(row) == 2]
                != expected_processed or (type(payload) is PreparedProcessedMeshScene and not reports)
                or any(type(row) is not tuple or len(row) != 2 or type(row[1]) is not MeshPipelineResult
                       for row in reports)):
            raise ValueError('mesh_scene processing reports do not match explicitly processed layers')
        processed_by_name = dict(reports)
        model_layers, processed_layers, layer_styles = [], [], []
        for raw in source_layers:
            vertices = tuple(tuple(parameters.numeric(v) for v in point) for point in raw['vertices'])
            faces = tuple(map(tuple, raw['faces']))
            # Raw polygons can be valid processing inputs even when Mesh's
            # first-three-vertices normal is degenerate; validate the emitted
            # model after the explicitly requested processing, not before it.
            result = processed_by_name.get(raw['name'])
            if result is not None and result!=_process(vertices,faces,raw['processing'],model_context):
                raise ValueError('mesh_scene processing report/input mismatch')
            mesh = result.data.to_mesh() if result is not None else Mesh(vertices, faces)
            layer = MeshLayer(raw['name'], mesh, raw.get('fill', node.style['fill']))
            model_layers.append({'name': layer.name, 'vertices': [list(p) for p in vertices],
                                 'faces': [list(face) for face in faces]})
            processed_layers.append({'name': layer.name, 'vertices': [list(p) for p in mesh.vertices],
                                     'faces': [list(face) for face in mesh.faces],
                                     'face_materials': list(result.data.face_materials) if result else []})
            layer_styles.append({'name': layer.name, 'fill': layer.fill})

        raw_camera = raw_geometry.get('camera', {})
        camera = Camera(**{key: (raw_camera[key] if key == 'projection' else
                                 tuple(parameters.numeric(v) for v in raw_camera[key]) if key == 'origin'
                                 else parameters.numeric(raw_camera[key])) for key in raw_camera})
        camera_record = {key: getattr(camera, key) for key in
                         ('projection', 'azimuth', 'elevation', 'origin', 'scale', 'focal_distance', 'near')}
        camera_record['origin'] = list(camera.origin)
        options = {'light': [parameters.numeric(v) for v in raw_geometry.get('light', [-1, 1, 2])],
                   'ambient': parameters.numeric(raw_geometry.get('ambient', .35)),
                   'cull_backfaces': raw_geometry.get('cull_backfaces', True),
                   'seam_width': parameters.numeric(raw_geometry.get('seam_width', 0 if raw_geometry.get('depth_order')=='whole_face_overlap' else .4))}
        if 'depth_order' in raw_geometry:
            options['depth_order'] = raw_geometry['depth_order']
        if opaque:
            # The known wrapper retains the actual final PreparationContext.
            # Replaying the trusted built-in checks raw/report/depth evidence,
            # source indices and costs without accepting arbitrary subclasses.
            transform=payload.page_transform
            if (type(transform) is not tuple or len(transform)!=3 or
                    any(type(v) not in (int,float) or not isfinite(v) for v in transform) or transform[2]<=0):
                raise ValueError('opaque mesh preparation context is invalid')
            expected=prepare_scene_mesh(raw_geometry,PreparationContext(parameters,transform[:2],transform[2],
                node.style,compiler.max_shapes,compiler.max_path_commands))
            if type(expected) is not PreparedOpaqueMeshScene or expected!=payload:
                raise ValueError('opaque mesh visibility report/input or prepared payload mismatch')
            if (type(node.geometry.shape_count) is not int or type(node.geometry.path_commands) is not int or
                    node.geometry.shape_count!=expected.shape_count or node.geometry.path_commands!=expected.path_commands):
                raise ValueError('mesh_scene declared preparation cost does not match payload')
            geometry,styles,prepared_faces=[],[],[]
            for region in payload.visible_regions:
                layer,index=region.source
                if layer not in {row['name'] for row in processed_layers} or type(index) is not int:
                    raise ValueError('opaque mesh source face is invalid')
                geometry.append({'kind':'visible_face_region','layer':layer,'face_index':index,
                                 'commands':[list(command) for command in region.commands]})
                styles.append({'kind':'visible_face_region','fill':region.fill,'stroke':None})
            for edge in payload.edges:
                if not edge.commands:continue
                geometry.append({'kind':'visible_source_edge','source':list(edge.source),
                    'commands':[list(command) for command in edge.commands],'categories':list(edge.categories),
                    'incident_faces':[list(source) for source in edge.incident_faces]})
                styles.append({'kind':'visible_source_edge','stroke':payload.edge_color,'width':payload.edge_width,'fill':None})
            for index,boundary in enumerate(payload.generated_boundaries):
                geometry.append({'kind':boundary.kind,'role':boundary.role,'ordinal':index,
                    'commands':[list(command) for command in boundary.commands]})
                styles.append({'kind':boundary.kind,'stroke':payload.edge_color,'width':payload.edge_width,'fill':None})
            for depth,layer,index,commands,fill in payload.faces:
                prepared_faces.append({'depth':depth,'layer':layer,'face_index':index,
                    'commands':[list(command) for command in commands],'shaded_rgb':fill})
            return {'geometry':geometry,'style':{'objects':styles},'details':{
                'comparison_schema':'builtin.mesh_scene/output-v2','protocol':self.protocol,
                'mode':'opaque_local_depth','raw_geometry':deepcopy(raw_geometry),
                'resolved_geometry':model_layers,'processed_geometry':processed_layers,
                'processing_reports':[{'name':name,'report':asdict(result)} for name,result in reports],
                'camera':camera_record,'layer_styles':layer_styles,'options':options,'budgets':budgets,
                'visibility_options':json.loads(payload.visibility_options_json),
                'visibility_report':payload.record(),'prepared_faces':prepared_faces,
                'preparation_cost':{'shape_count':payload.shape_count,'path_commands':payload.path_commands}}}

        projected, styles, prepared_faces = [], [], []
        layer_sizes = {layer['name']: len(layer['faces']) for layer in processed_layers}
        for face in payload.faces:
            if type(face) is not tuple or len(face) != 5:
                raise ValueError('invalid built-in mesh_scene prepared face')
            depth, layer, index, commands, fill = face
            if (type(depth) not in (int, float) or not isfinite(depth)
                    or layer not in layer_sizes or type(index) is not int
                    or not 0 <= index < layer_sizes[layer] or type(commands) is not tuple
                    or len(commands) < 4):
                raise ValueError('invalid built-in mesh_scene prepared face fields')
            for position, command in enumerate(commands):
                expected = 'M' if position == 0 else 'Z' if position == len(commands) - 1 else 'L'
                if (type(command) is not tuple or not command or command[0] != expected
                        or len(command) != (1 if expected == 'Z' else 3)
                        or any(type(v) not in (int, float) or not isfinite(v) for v in command[1:])):
                    raise ValueError('invalid built-in mesh_scene prepared path')
            if (type(fill) is not str or len(fill) != 6
                    or any(character not in '0123456789ABCDEF' for character in fill)):
                raise ValueError('mesh_scene prepared fill is not canonical RGB')
            projected.append({'layer': layer, 'face_index': index,
                              'commands': [list(command) for command in commands]})
            styles.append({'layer': layer, 'face_index': index, 'fill': fill})
            prepared_faces.append({'depth': depth, **deepcopy(projected[-1]), 'shaded_rgb': fill})
        if (node.geometry.shape_count != payload.shape_count
                or node.geometry.path_commands != payload.path_commands):
            raise ValueError('mesh_scene declared preparation cost does not match payload')
        if (type(payload.seam_width) not in (int, float) or not isfinite(payload.seam_width)
                or not 0 <= payload.seam_width <= .5):
            raise ValueError('invalid built-in mesh_scene prepared seam width')

        processing_details = ({'processed_geometry': processed_layers,
                               'processing_reports': [{'name': name, 'report': asdict(result)}
                                                      for name, result in reports]} if reports else {})
        return {'geometry': projected, 'style': {'faces': styles, 'seam_width': payload.seam_width},
                'details': {'protocol': 'builtin.mesh_scene/processed-v1' if reports else self.protocol,
                            'comparison_schema':'builtin.mesh_scene/output-v2','mode':raw_geometry.get('depth_order','centroid'),
                            'raw_geometry': deepcopy(raw_geometry), **processing_details,
                            'resolved_geometry': model_layers, 'camera': camera_record,
                            'layer_styles': layer_styles, 'options': options, 'budgets': budgets,
                            'prepared_faces': prepared_faces,
                            'preparation_cost': {'shape_count': payload.shape_count,
                                                 'path_commands': payload.path_commands}}}


MESH_SCENE_COMPARISON = MeshSceneComparisonAdapter()
