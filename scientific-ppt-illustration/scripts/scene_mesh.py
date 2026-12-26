# SPDX-License-Identifier: MIT
"""Explicit bounded JSON meshes adapted to the existing spatial renderer.

Vertices and camera distances stay in model space. Scene transforms act on
the camera's projected origin/scale and on seam width, never on model depth.
No filenames, generators, imports or callbacks are accepted in JSON.
"""
from dataclasses import dataclass,fields
import json
from spatial_geometry import Camera,Mesh,MeshLayer,PreparedMeshScene,prepare_mesh_scene,emit_mesh_scene
from mesh_visibility import PreparedOpaqueScene,VisibilityBudget,VisibilityTolerance,prepare_opaque_scene,emit_opaque_scene


MAX_LAYERS=32
MAX_VERTICES=100000
MAX_FACES=100000
MAX_FACE_VERTICES=256
MAX_INDICES=400000
MAX_SHAPES=5000
MAX_PATH_COMMANDS=20000
MODEL_LIMIT=1e9
MAX_VISIBILITY_REPORT_BYTES=16000000
OPAQUE_TOLERANCE_KEYS=('depth','area_px2','normal','min_feature_px','overlay_grid_px')
OPAQUE_BUDGET_KEYS=('max_layers','max_faces','max_vertices','max_indices','max_face_vertices',
    'max_pair_tests','max_collision_tests','max_edge_face_tests','max_work_vertices',
    'max_output_vertices','max_shapes','max_path_commands')


@dataclass(frozen=True)
class PreparedProcessedMeshScene(PreparedMeshScene):
    """Only explicit processing adds immutable per-layer provenance reports."""
    processing_reports: tuple = ()


@dataclass(frozen=True)
class PreparedOpaqueMeshScene(PreparedOpaqueScene):
    """Known Scene IR payload: model processing + resolved visibility context."""
    processing_reports: tuple = ()
    visibility_options_json: str = '{}'
    page_transform: tuple = (0,0,1)

    def scene_evidence(self):
        return {'visibility_options':json.loads(self.visibility_options_json),
                'visibility_report':self.record(),
                'processing_reports':[{'name':name,'report':result.record()} for name,result in self.processing_reports]}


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


def resolve_opaque_visibility(raw,context,mesh_budgets):
    """Strict explicit options; only documented numeric slots use expressions.

    Page transforms scale edge width. Depth, tolerance and overlay precision
    remain in their declared model/page units; root layout only moves origin.
    """
    _keys(raw,('mode','edge_mode','edge_color','edge_width','depth_clip','sharp_angle_degrees','tolerance','budget'),
          ('mode',),'opaque_visibility')
    if raw['mode']!='local_depth':raise ValueError('opaque_visibility mode must be literal local_depth')
    edge_mode=raw.get('edge_mode','features')
    if edge_mode not in ('none','features','all'):raise ValueError('opaque_visibility edge_mode must be literal none/features/all')
    from spatial_geometry import _scene_rgb
    color=_scene_rgb(raw.get('edge_color','344B58'))
    edge_width=context.numeric(raw.get('edge_width',.6))*context.scale
    angle=context.numeric(raw.get('sharp_angle_degrees',30))
    if not 0<=edge_width<=10 or not 0<=angle<=180:raise ValueError('opaque_visibility edge style is out of range')
    clip=raw.get('depth_clip')
    if 'depth_clip' in raw:
        clip=tuple(context.numeric(v) for v in _array(clip,2,'opaque depth_clip'))
        if clip[0]>=clip[1]:raise ValueError('opaque depth_clip far must be below near')
    tolerance_raw=raw.get('tolerance',{})
    _keys(tolerance_raw,OPAQUE_TOLERANCE_KEYS,(),'opaque tolerance')
    tolerance=VisibilityTolerance(**{key:context.numeric(v) for key,v in tolerance_raw.items()})
    budget_raw=raw.get('budget',{});default_budget=VisibilityBudget()
    _keys(budget_raw,OPAQUE_BUDGET_KEYS,(),'opaque budget')
    values={key:_budget(budget_raw.get(key,getattr(default_budget,key)),context,
                        getattr(default_budget,key),'opaque '+key) for key in OPAQUE_BUDGET_KEYS}
    for key,limit in (('max_layers',mesh_budgets['max_layers']),('max_faces',mesh_budgets['max_faces']),
                      ('max_vertices',mesh_budgets['max_vertices']),('max_shapes',min(mesh_budgets['max_shapes'],context.max_shapes)),
                      ('max_path_commands',min(mesh_budgets['max_path_commands'],context.max_path_commands)),
                      ('max_indices',MAX_INDICES),('max_face_vertices',MAX_FACE_VERTICES)):
        values[key]=min(values[key],limit)
    return {'edge_mode':edge_mode,'edge_color':color,'edge_width':edge_width,'sharp_angle_degrees':angle,
            'depth_clip':clip,'tolerance':tolerance,'budget':VisibilityBudget(**values)}


def opaque_options_record(options):
    from dataclasses import asdict
    return {key:asdict(value) if key in ('tolerance','budget') else value for key,value in options.items()}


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


def _profiled_shell_layers(raw, context, limit):
    """Parameter bridge to porous_shell; keep projection, paint and provenance in mesh_scene."""
    from porous_shell import porous_shell, shell_layers
    _keys(raw,('stations','start_deg','sweep_deg','segments','colors'),
          ('stations','start_deg','sweep_deg','segments','colors'),'porous_shell')
    stations=raw['stations']
    if not isinstance(stations,list) or not 2<=len(stations)<=6:
        raise ValueError('porous_shell needs 2..6 common height/radius stations')
    def numeric(value):
        if isinstance(value,bool):raise ValueError('porous_shell rejects boolean dimensions or angles')
        result=context.numeric(value)
        if not -MODEL_LIMIT<=result<=MODEL_LIMIT:raise ValueError('porous_shell model value exceeds range')
        return result
    rows=[]
    for station in stations:
        keys=('height','inner_radius','outer_radius')
        _keys(station,keys,keys,'porous_shell station')
        rows.append(tuple(numeric(station[k]) for k in keys))
    start=numeric(raw['start_deg']);sweep=numeric(raw['sweep_deg'])
    if not -360<=start<=360 or not 0<sweep<=360:
        raise ValueError('porous_shell requires start in [-360,360], retained sweep in (0,360]')
    segments=numeric(raw['segments'])
    if segments!=int(segments) or not 3<=segments<=120:raise ValueError('porous_shell segments must be integer 3..120')
    segments=int(segments)
    colors=raw['colors']
    _keys(colors,('exterior','lumen','section'),('exterior','lumen','section'),'porous_shell colors')
    # shell_layers shares one immutable vertex tuple across the three roles;
    # the ordinary explicit-layer budget counts it three times. Check before
    # constructing the derived mesh or expanding the JSON-shaped arrays.
    vertices=3*2*len(rows)*(segments+(sweep<360))
    faces=2*len(rows)*segments+(2*(len(rows)-1) if sweep<360 else 0)
    if (limit.max_layers<3 or vertices>limit.max_vertices or faces>limit.max_faces
            or 4*faces>limit.max_indices or limit.max_face_vertices<4):
        raise ValueError('porous_shell exceeds declared opaque mesh input budget')
    mesh=porous_shell(rows,segments=segments,start_deg=start,sweep_deg=sweep)
    layers=shell_layers(mesh,outer=colors['exterior'],inner=colors['lumen'],section=colors['section'])
    return [dict(name=layer.name,vertices=[list(p) for p in layer.mesh.vertices],
                 faces=[list(f) for f in layer.mesh.faces],fill=layer.fill) for layer in layers]


def mesh_source_layers(geometry,context,budgets):
    if 'porous_shell' not in geometry:return geometry['layers']
    if 'opaque_visibility' not in geometry or geometry.get('cull_backfaces',True) is not True:
        raise ValueError('porous_shell requires explicit opaque local-depth visibility and backface culling')
    options=resolve_opaque_visibility(geometry['opaque_visibility'],context,budgets)
    return _profiled_shell_layers(geometry['porous_shell'],context,options['budget'])


def prepare_scene_mesh(geometry,context):
    """Return the kernel's immutable prepared scene; no Canvas is created."""
    _keys(geometry,('layers','porous_shell','camera','light','ambient','cull_backfaces','seam_width',
                   'max_layers','max_vertices','max_faces','max_shapes','max_path_commands','opaque_visibility','depth_order'),
          (),'mesh_scene geometry')
    if ('layers' in geometry)==('porous_shell' in geometry):
        raise ValueError('mesh_scene requires exactly one source: layers or porous_shell')
    budgets={key:_budget(geometry.get(key,limit),context,limit,key) for key,limit in (
        ('max_layers',MAX_LAYERS),('max_vertices',MAX_VERTICES),('max_faces',MAX_FACES),
        ('max_shapes',MAX_SHAPES),('max_path_commands',MAX_PATH_COMMANDS))}
    raw_layers=mesh_source_layers(geometry,context,budgets)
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
    checked = None
    if 'depth_order' in geometry:
        mode = geometry['depth_order']
        legacy_faces = mode == 'culled_whole_face_overlap'
        if (mode not in ('whole_face_overlap','culled_whole_face_overlap') or 'opaque_visibility' in geometry or reports
                or (legacy_faces and geometry.get('cull_backfaces',True) is not True)
                or (not legacy_faces and context.numeric(geometry.get('seam_width',0)) != 0)):
            raise ValueError('Incompatible whole-face depth mode, processing, culling or seams')
        options = resolve_opaque_visibility({'mode':'local_depth','edge_mode':'none'},context,budgets)
        checked = prepare_opaque_scene(layers, Camera(**settings), light=light,
            ambient=context.numeric(geometry.get('ambient',.35)), cull_backfaces=geometry.get('cull_backfaces',True),
            whole_faces=True, **options)
        if not legacy_faces:
            return checked
    if 'opaque_visibility' in geometry:
        options=resolve_opaque_visibility(geometry['opaque_visibility'],context,budgets)
        camera=Camera(**settings)
        if camera.projection!='orthographic':raise ValueError('opaque_visibility requires orthographic Camera')
        # seam_width belongs to the legacy painter; selecting the opaque mode
        # never implicitly enables its same-color outline approximation.
        if 'seam_width' in geometry and context.numeric(geometry['seam_width'])!=0:
            raise ValueError('opaque_visibility requires absent or zero seam_width')
        prepared=prepare_opaque_scene(layers,camera,light=light,ambient=context.numeric(geometry.get('ambient',.35)),
            cull_backfaces=geometry.get('cull_backfaces',True),**options)
        payload=PreparedOpaqueMeshScene(**{field.name:getattr(prepared,field.name) for field in fields(PreparedOpaqueScene)},
            processing_reports=tuple(reports),visibility_options_json=json.dumps(opaque_options_record(options),sort_keys=True,allow_nan=False),
            page_transform=(*context.translation,context.scale))
        encoded=json.dumps(payload.scene_evidence(),allow_nan=False,ensure_ascii=False)
        if len(encoded.encode())>MAX_VISIBILITY_REPORT_BYTES:raise ValueError('opaque_visibility evidence exceeds 16 MB budget')
        return payload
    prepared=prepare_mesh_scene(layers,Camera(**settings),light=light,
        ambient=context.numeric(geometry.get('ambient',.35)),
        cull_backfaces=geometry.get('cull_backfaces',True),
        seam_width=context.numeric(geometry.get('seam_width',.4))*context.scale,
        max_layers=budgets['max_layers'],max_faces=budgets['max_faces'],
        max_shapes=min(budgets['max_shapes'],context.max_shapes),
        max_path_commands=min(budgets['max_path_commands'],context.max_path_commands))
    if checked is not None:
        # Reorder *only* the original native paths, identifiers and materials;
        # changing their geometry or dropping a different near-edge face would
        # invalidate the correspondence with the visibility proof.
        by_source = {(f[1],f[2]):f for f in prepared.faces}
        order = [(f[1],f[2]) for f in checked.faces]
        if set(order) != set(by_source) or len(order) != len(by_source):
            raise ValueError('Depth verification and native painter disagree on the set of front faces')
        return PreparedMeshScene(tuple(by_source[k] for k in order),prepared.bounds,prepared.seam_width)
    return (PreparedProcessedMeshScene(prepared.faces,prepared.bounds,prepared.seam_width,tuple(reports))
            if reports else prepared)


def register_mesh_scene(registry,prepared_geometry):
    """Register without a compiler import; keep legacy adapter constructors."""
    def prepare(geometry,context):
        payload=prepare_scene_mesh(geometry,context)
        return prepared_geometry(payload,payload.bounds,payload.path_commands,payload.shape_count)

    def emit(canvas,name,payload,style):
        if type(payload) is PreparedOpaqueMeshScene:return emit_opaque_scene(canvas,name,payload)
        if type(payload) not in (PreparedMeshScene,PreparedProcessedMeshScene):
            raise ValueError('mesh_scene emitter requires an exact built-in payload class')
        return emit_mesh_scene(canvas,name,payload)

    return registry.register('mesh_scene',prepare,emit)
