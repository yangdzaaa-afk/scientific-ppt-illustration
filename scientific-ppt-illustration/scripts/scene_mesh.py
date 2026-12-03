# SPDX-License-Identifier: MIT
"""Explicit bounded JSON meshes adapted to the existing spatial renderer.

Vertices and camera distances stay in model space. Scene transforms act on
the camera's projected origin/scale and on seam width, never on model depth.
No filenames, generators, imports or callbacks are accepted in JSON.
"""
from dataclasses import dataclass
from spatial_geometry import Camera,Mesh,MeshLayer,PreparedMeshScene,prepare_mesh_scene,emit_mesh_scene


MAX_LAYERS=32
MAX_VERTICES=100000
MAX_FACES=100000
MAX_FACE_VERTICES=256
MAX_INDICES=400000
MAX_SHAPES=5000
MAX_PATH_COMMANDS=20000
MODEL_LIMIT=1e9


@dataclass(frozen=True)
class PreparedProcessedMeshScene(PreparedMeshScene):
    """Only explicit processing adds immutable per-layer provenance reports."""
    processing_reports: tuple = ()


def _keys(value,allowed,required,label):
    if not isinstance(value,dict) or set(value)-set(allowed) or set(required)-set(value):
        raise ValueError(label+' has unknown or missing fields')


def _array(value,length,label):
    if not isinstance(value,list) or len(value)!=length:
        raise ValueError(label+f' must contain {length} values')
    return value


def _budget(value,context,ceiling,label):
    value=context.numeric(value)
    if value!=int(value) or not 1<=value<=ceiling:
        raise ValueError(label+f' must be an integer in [1,{ceiling}]')
    return int(value)


def _process(vertices,faces,specification,context):
    from mesh_processing import MeshData,ProcessingLimits,process_mesh
    _keys(specification,('clean','simplify','merge_coplanar','max_work','face_materials'),(), 'mesh processing')
    work=_budget(specification.get('max_work',10000000),context,10000000,'processing max_work')
    options={}
    schemas={
        'clean':(('weld_exact','remove_duplicate_faces','compact_unused','repair_winding'),()),
        'simplify':(('target_faces','max_error','sharp_angle_degrees','max_normal_change_degrees','min_area_ratio','protected_vertices','max_attempts'),('target_faces','max_error')),
        'merge_coplanar':(('plane_tolerance','normal_tolerance_degrees','max_merges'),())}
    for stage,(allowed,required) in schemas.items():
        if stage not in specification:continue
        raw=specification[stage];_keys(raw,allowed,required,'processing '+stage)
        options[stage]={}
        for key,value in raw.items():
            if stage=='clean':
                if type(value) is not bool:raise ValueError('mesh cleanup switches must be bool')
                options[stage][key]=value
            elif key=='protected_vertices':
                if not isinstance(value,list):raise ValueError('protected_vertices must be an index array')
                options[stage][key]=tuple(value)
            elif key in ('target_faces','max_attempts','max_merges'):
                options[stage][key]=_budget(value,context,100000,'processing '+key)
            else:options[stage][key]=context.numeric(value)
    tags=specification.get('face_materials',[])
    if not isinstance(tags,list):raise ValueError('processing face_materials must be an array')
    return process_mesh(MeshData(vertices,faces,tuple(tags)),limits=ProcessingLimits(max_work=work),**options)


def prepare_scene_mesh(geometry,context):
    """Return the kernel's immutable prepared scene; no Canvas is created."""
    _keys(geometry,('layers','camera','light','ambient','cull_backfaces','seam_width',
                   'max_layers','max_vertices','max_faces','max_shapes','max_path_commands'),
          ('layers',),'mesh_scene geometry')
    budgets={key:_budget(geometry.get(key,limit),context,limit,key) for key,limit in (
        ('max_layers',MAX_LAYERS),('max_vertices',MAX_VERTICES),('max_faces',MAX_FACES),
        ('max_shapes',MAX_SHAPES),('max_path_commands',MAX_PATH_COMMANDS))}
    raw_layers=geometry['layers']
    if not isinstance(raw_layers,list) or not 1<=len(raw_layers)<=budgets['max_layers']:
        raise ValueError('mesh_scene requires a bounded nonempty layers array')
    # Bound all input work before evaluating coordinates or constructing Mesh.
    vertex_count=face_count=index_count=0
    for layer in raw_layers:
        _keys(layer,('name','vertices','faces','fill','processing'),('name','vertices','faces'),'mesh layer')
        if not isinstance(layer['name'],str) or not 1<=len(layer['name'])<=128:
            raise ValueError('mesh layer name must contain 1..128 characters')
        vertices,faces=layer['vertices'],layer['faces']
        if not isinstance(vertices,list) or not vertices or not isinstance(faces,list) or not faces:
            raise ValueError('mesh vertices and faces must be nonempty arrays')
        vertex_count+=len(vertices);face_count+=len(faces)
        if vertex_count>budgets['max_vertices'] or face_count>budgets['max_faces']:
            raise ValueError('mesh_scene exceeds input vertex or face budget')
        for face in faces:
            if not isinstance(face,list) or not 3<=len(face)<=MAX_FACE_VERTICES:
                raise ValueError('mesh face must contain 3..256 vertex indices')
            index_count+=len(face)
            if index_count>MAX_INDICES:raise ValueError('mesh_scene exceeds input index budget')
            if any(type(index) is not int or not 0<=index<len(vertices) for index in face):
                raise ValueError('mesh face indices must be in-range JSON integers')

    style=context.style or {}
    if style.get('stroke') is not None:
        raise ValueError('mesh_scene uses same-color seams; style.stroke must be null')
    layers=[];reports=[]
    for layer in raw_layers:
        vertices=[]
        for raw in layer['vertices']:
            point=tuple(context.numeric(value) for value in _array(raw,3,'mesh vertex'))
            if any(abs(value)>MODEL_LIMIT for value in point):
                raise ValueError('mesh vertex exceeds model coordinate range +/-1e9')
            vertices.append(point)
        faces=tuple(map(tuple,layer['faces']))
        if 'processing' in layer:
            result=_process(tuple(vertices),faces,layer['processing'],context)
            vertices,faces=result.data.vertices,result.data.faces;reports.append((layer['name'],result))
        # MeshLayer enforces opaque RGB/XML labels; kernel checks uniqueness.
        layers.append(MeshLayer(layer['name'],Mesh(tuple(vertices),faces),
                                layer.get('fill',style.get('fill','A8BBC6'))))

    raw_camera=geometry.get('camera',{})
    _keys(raw_camera,('projection','azimuth','elevation','origin','scale','focal_distance','near'),
          (),'mesh camera')
    settings={key:context.numeric(raw_camera[key]) for key in (
        'azimuth','elevation','focal_distance','near') if key in raw_camera}
    settings['projection']=raw_camera.get('projection','orthographic')
    settings['origin']=context.point(*_array(raw_camera.get('origin',[0,0]),2,'camera origin'))
    settings['scale']=context.numeric(raw_camera.get('scale',1))*context.scale
    light=tuple(context.numeric(value) for value in _array(geometry.get('light',[-1,1,2]),3,'light'))
    prepared=prepare_mesh_scene(layers,Camera(**settings),light=light,
        ambient=context.numeric(geometry.get('ambient',.35)),
        cull_backfaces=geometry.get('cull_backfaces',True),
        seam_width=context.numeric(geometry.get('seam_width',.4))*context.scale,
        max_layers=budgets['max_layers'],max_faces=budgets['max_faces'],
        max_shapes=min(budgets['max_shapes'],context.max_shapes),
        max_path_commands=min(budgets['max_path_commands'],context.max_path_commands))
    return (PreparedProcessedMeshScene(prepared.faces,prepared.bounds,prepared.seam_width,tuple(reports))
            if reports else prepared)


def register_mesh_scene(registry,prepared_geometry):
    """Register without a compiler import; keep legacy adapter constructors."""
    def prepare(geometry,context):
        payload=prepare_scene_mesh(geometry,context)
        return prepared_geometry(payload,payload.bounds,payload.path_commands,payload.shape_count)

    return registry.register('mesh_scene',prepare,
        lambda canvas,name,payload,style:emit_mesh_scene(canvas,name,payload))
