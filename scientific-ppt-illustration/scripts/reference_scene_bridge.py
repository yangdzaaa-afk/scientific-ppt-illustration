# SPDX-License-Identifier: MIT
"""Source-bound reference reconstruction using the existing advanced Scene IR.

An agent-reviewed scene is explicit screen-space geometry, not an automatic
inference of atomic structure or optical materials from the reference pixels.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit_pptx import validate_delivery_mode
from edit_native import EMU_PER_MM, read_inventory
from figure_reconstruction import _box, compare_regions
from pptx_primitives import U
from scene_compiler import Parameters


def plan_scene_reference(request, spec):
    from reference_reconstruction import inspect_reference
    from scene_registry import extended_registry, scene_font_faces

    request = Path(request)
    allowed = {'source','sha256','scene_ir','width_mm','region_px','review_regions',
               'delivery_mode','require_split','embed_reference','visual_review','style_policy','portable_spheres','face_paint','line_profiles','shared_opaque_depth','required_labels'}
    if set(spec)-allowed or not isinstance(spec.get('source'),str) or not isinstance(spec.get('scene_ir'),dict):
        raise ValueError('Scene IR reference plan needs source, sha256 and one explicit scene_ir; do not mix legacy objects or composition')
    if spec.get('embed_reference'):
        raise ValueError('A Scene IR reference workflow retains the reference as provenance, not an embedded image')
    image = (request.parent/spec['source']).resolve(strict=True)
    inspected = inspect_reference(image)
    if spec.get('sha256') != inspected['sha256']:
        raise ValueError('Reference hash changed')
    from reference_style import source_style
    style_policy=source_style(image,spec.get('style_policy'))
    scene = spec['scene_ir']
    if scene.get('schema_version') != 1 or not isinstance(scene.get('page'),dict) or not isinstance(scene.get('objects'),list) or not scene['objects']:
        raise ValueError('Provide actual Scene IR schema_version 1, page and objects')
    portable=spec.get("portable_spheres",False)
    if type(portable) is not bool:raise ValueError("portable_spheres must be boolean")
    if portable:
        if spec["delivery_mode"]!="Native":raise ValueError("Portable reference spheres require Native delivery")
        from sphere_portable import declared_scene
        owners=declared_scene(scene)
        # These emit coordinated gradients even for a ball_stick owner: a
        # visibly plain preserve-policy source already excludes this issuance.
        if style_policy["plain_native_guard"]:
            raise ValueError("Preserve reference style: portable sphere lighting is not present in a flat/line-art source")
    params = Parameters(scene.get('parameters',{}))
    page = tuple(params.numeric(scene['page'][key]) for key in ('width','height'))
    if any(not 90 <= x <= 5040 for x in page):
        raise ValueError('Scene IR page dimensions outside 90..5040 logical px')
    full = [0,0,*inspected['size_px']]
    region = _box(spec.get('region_px',full),full)
    if abs(page[0]*region[3]/(page[1]*region[2])-1) > .01:
        raise ValueError('Scene IR page aspect must match the declared reference region')
    width_mm = page[0]*U/EMU_PER_MM
    if 'width_mm' in spec and abs(params.numeric(spec['width_mm'])-width_mm) > .05:
        raise ValueError('Set the Scene IR page width to the requested physical width; do not silently rescale the drawing')
    regions=spec.get('review_regions') or (inspected['scene_candidates']['review_regions'] if region==full else {})
    if not isinstance(regions,dict):raise ValueError('review_regions must map names to source boxes')
    for block in regions.values():_box(block,region)
    faces=scene_font_faces(scene) or {}
    registry=extended_registry(fonts=faces)
    used=set(); identities=[]; text_ids=set()
    def visit(nodes,depth=0,inherited=None):
        if depth>16:raise ValueError('Scene IR nesting depth exceeds budget')
        for node in nodes:
            if not isinstance(node,dict) or not isinstance(node.get('id'),str) or not isinstance(node.get('type'),str):
                raise ValueError('Every Scene IR object needs an id and type')
            kind=node['type'];used.add(kind);identities.append(node['id'])
            if kind=='text':text_ids.add(node['id'])
            from reference_style import check_reviewed_scene_look
            local=style_policy if inherited is None else inherited
            check_reviewed_scene_look(node,local)
            local_look=(node.get('metadata') or {}).get('reference_look',local['source_look'])
            subtree={**local,'source_look':local_look,
                     'plain_native_guard':local['plain_native_guard'] or (local['mode']=='preserve' and local_look in ('line_art','flat'))}
            if kind=='group':
                if not isinstance(node.get('children'),list):raise ValueError('Scene IR group needs children')
                visit(node['children'],depth+1,subtree)
            elif kind not in registry.kinds:
                raise ValueError('Scene generator not registered: '+kind)
    visit(scene['objects'])
    if len(identities)!=len(set(identities)):raise ValueError('Duplicate Scene IR object IDs')
    if spec['delivery_mode']=='Native' and any(k.startswith('rendered_') for k in used):
        raise ValueError('Rendered Scene IR nodes require explicit Hybrid mode')
    face_declaration = {}
    if 'required_labels' in spec:
        from figure_reconstruction import checked_label_map
        labels=checked_label_map(spec['required_labels'],scene=True)
        if spec['delivery_mode']!='Native' or not set(labels)<=text_ids:
            raise ValueError('Each required label must identify a declared Native Scene IR text object')
        face_declaration['required_labels']=dict(labels)

    if 'shared_opaque_depth' in spec:
        from reference_shared_depth import declaration
        face_declaration['shared_opaque_depth']=declaration(spec)
    if 'face_paint' in spec:
        from reference_face_paint import declaration
        face_declaration['face_paint'] = declaration(spec,style_policy)
    if 'line_profiles' in spec:
        from reference_line_profiles import declaration
        face_declaration['line_profiles'] = declaration(spec,style_policy)
    return {'workflow':'reference_figure_reconstruction','backend':'scene_ir','style_policy':style_policy,**face_declaration,
            'source':spec['source'],'source_sha256':inspected['sha256'],'region_px':region,'review_regions':regions,
            'size_px':inspected['size_px'],'width_mm':width_mm,'delivery_mode':spec['delivery_mode'],
            'selected_generator_kinds':sorted(used),'available_generator_kinds':sorted(registry.kinds),
            **({'portable_spheres':True, 'declared_sphere_owners':owners} if portable else {}),
            'scene_candidates':inspected['scene_candidates'],'object_count':len(identities),'object_ids':identities,
            'review_required':['Compare actual image with candidate render; explicit scene is not a scientific structure inference'],
            'next_edit':{'source':'scene.source.json','entry':'scripts/scene_workflow.py or scripts/scientific_ppt.py scene_workflow',
                         'native_patches':'scripts/edit_native.py semantic_id or within_semantic_id'}}


def build_scene_reference(request, output, spec, *, expected_plan_sha256=None, required_groups=None):
    from scene_delivery import compile_scene_ir

    request,output=Path(request),Path(output)
    if output.exists() or output.is_symlink():raise FileExistsError(output)
    portable=spec.get("portable_spheres") is True
    shared="shared_opaque_depth" in spec
    label_contract='required_labels' in spec
    if portable or shared or label_contract:
        # A stored plan digest must refer to the actual authored file, not a
        # caller-supplied replacement dict. Only missing host-review defaults may differ.
        from reference_reconstruction import _normalise_request
        data=request.read_bytes()
        reviewed_sha=sha256(data).hexdigest()
        if expected_plan_sha256 is not None and reviewed_sha!=expected_plan_sha256:
            raise ValueError("Reviewed reference plan changed")
        authored=json.loads(data.decode("utf-8-sig"))
        if not isinstance(authored,dict):raise ValueError("Reviewed reference plan is not a JSON object")
        if "visual_review" not in authored:authored["visual_review"]=spec["visual_review"]
        def encoded(value):
            return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
        if encoded(_normalise_request(authored))!=encoded(spec):
            raise ValueError(("Portable reference issuance" if portable else "Shared-depth issuance")+" needs the exact reviewed plan, not replacement scene data")
    planned=plan_scene_reference(request,spec)
    source=(request.parent/spec['source']).resolve(strict=True)
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as folder:
        stage=Path(folder)/'result';stage.mkdir()
        scene=spec['scene_ir']; paint_receipt={}
        if shared:
            from reference_shared_depth import resolve
            scene,depth_record=resolve(spec)
            audit=stage/'shared-depth.audit.json';audit.write_text(json.dumps(depth_record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
            (stage/'shared-depth.reviewed-plan.json').write_bytes(data)
            paint_receipt['shared_opaque_depth']={**planned['shared_opaque_depth'],'visible_members':depth_record['visible_members'],
                'fully_hidden_members':depth_record['fully_hidden_members'],'visible_faces':len(depth_record['visible_faces']),
                'audit':audit.name,'audit_sha256':sha256(audit.read_bytes()).hexdigest(),'reviewed_plan':'shared-depth.reviewed-plan.json',
                'reviewed_plan_sha256':reviewed_sha}
        if 'face_paint' in spec:
            from reference_face_paint import resolve
            scene, measured=resolve(source,scene,planned['region_px'],planned['style_policy'])
            measured['reference_sha256']=planned['source_sha256']
            measured['authored_scene_sha256']=sha256(json.dumps(spec['scene_ir'],sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
            audit=stage/'face-paint.audit.json'
            audit.write_text(json.dumps(measured,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            paint_receipt={'face_paint':{**planned['face_paint'],'changed_faces':sum(
                row['decision']!='kept' for row in measured['faces']),
                'audit':audit.name,'audit_sha256':sha256(audit.read_bytes()).hexdigest()}}
            radial_ids=[r['id'] for r in measured['faces'] if r['decision']=='centered_radial']
            if radial_ids:paint_receipt['face_paint'].update(centered_radial_count=len(radial_ids),radial_id_examples=radial_ids[:4])
            unresolved=[r['id'] for r in measured['faces'] if r.get('reason')=='unresolved_ellipse_tone_or_detail']
            if unresolved:paint_receipt['face_paint'].update(unresolved_ellipse_count=len(unresolved),unresolved_id_examples=unresolved[:4])
        if 'line_profiles' in spec:
            from reference_line_profiles import resolve
            scene, measured=resolve(source,scene,planned['region_px'],spec['line_profiles'])
            audit=stage/'line-profiles.audit.json'
            measured['reference_sha256']=planned['source_sha256']
            measured['authored_scene_sha256']=sha256(json.dumps(spec['scene_ir'],sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
            audit.write_text(json.dumps(measured,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            paint_receipt['line_profiles']={**planned['line_profiles'],'adjusted_strokes':sum(
                row['decision']=='measured' for row in measured['strokes']),
                'audit':audit.name,'audit_sha256':sha256(audit.read_bytes()).hexdigest()}
        deck,compiled=compile_scene_ir(scene,stage/'compiled',**({'portable_spheres':True} if portable else {}))
        figure=stage/'figure.pptx';deck.rename(figure)
        for name in ('scene.record.json','scene.sidecar.json'):
            member=stage/'compiled'/name
            if member.exists():member.rename(stage/name)
        (stage/'compiled').rmdir()
        (stage/'scene.source.json').write_text(json.dumps(scene,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        from reference_style import inspect_native_paint
        native_paint=inspect_native_paint(figure,planned['style_policy'])
        mode=spec['delivery_mode']
        gate=validate_delivery_mode(figure,mode,require_split=bool(spec['require_split']))
        if gate['errors']:raise ValueError('Invalid scene reconstruction: '+str(gate['errors']))
        # Never allow the reference bitmap itself to become a delivered object.
        with ZipFile(figure) as z:
            if any(sha256(z.read(name)).hexdigest()==planned['source_sha256'] for name in z.namelist() if name.startswith('ppt/media/')):
                raise ValueError('Reference image may not be embedded as a delivered component')
        if required_groups:
            from reference_group_contract import verify_saved
            paint_receipt['verified_native_groups']=verify_saved(figure,required_groups)
        index=read_inventory(figure)
        rows=[r for slide in index['slides'] for r in slide['shapes']]
        if shared:
            from reference_shared_depth import verify_saved
            verify_saved(rows,depth_record)
        pictures=[r['name'] for r in rows if r['type']=='pic']
        review=None;comparison=None
        if spec.get('visual_review'):
            from powerpoint_visual_review import review as review_powerpoint
            review=review_powerpoint(figure,stage/'review')
            preview=stage/'review/page-1.png'
            if preview.is_file():comparison=compare_regions(source,preview,planned['region_px'],planned['review_regions'])
            # Stored links should resolve to the published bundle, not a deleted staging folder.
            if review.get('output_dir'):review['output_dir']='review'
            if review.get('file'):review['file']='figure.pptx'
        report={**planned,**paint_receipt,'native_style_gate':native_paint,'sha256':planned['source_sha256'],'scene_source_sha256':compiled['source_sha256'], 'registry_fonts':compiled['registry_fonts'],
                'figure_sha256':sha256(figure.read_bytes()).hexdigest(),'delivery_status':'draft_pending_visual_review',
                'delivery_boundary':{'mode':mode,'native_objects':sum(r['type'] in ('sp','grpSp','cxnSp') for r in rows),
                                     'rendered_components':pictures,'reference_image_used':False},
                'rendered_components':pictures,'reference_image_used':False,
                'native_editability':{'semantic_scene_objects':compiled['object_count'],'source_scene':'scene.source.json'},
                'split_editable':not pictures and len(rows)>1,'powerpoint_validation':review.get('powerpoint_reopen','not_run') if review else 'not_run',
                'powerpoint_review':review,'scene_objects':compiled['objects'],'objects':[],
                'quality_gate':{'semantic_decomposition':'explicit_scene_ir_plan','reference_visual_comparison':'measured' if comparison else 'not_run',
                                'region_differences':comparison,'label_feedback':{'status':'not_run'},
                                'visual_risks':[{'risk':'review_3d_and_layout','check':'Visual likeness, material, occlusion and scientific semantics need actual reference comparison'}],
                                'scientific_fidelity':'requires_human_review'},
                'scene_source':'scene.source.json','scene_record':'scene.record.json',
                'scene_sidecar':'scene.sidecar.json' if (stage/'scene.sidecar.json').exists() else None}
        if "scene_review" in compiled:
            report.update(scene_review=compiled["scene_review"], review_required=True)
        if "path_review" in compiled:
            report.update(path_review=compiled["path_review"], review_required=True)
        if "view_review" in compiled:
            report.update(view_review=compiled["view_review"], review_required=True)
        if label_contract:
            if sha256(request.read_bytes()).hexdigest()!=reviewed_sha:raise ValueError('Required-label reviewed plan changed during build')
            report['reviewed_plan_sha256']=reviewed_sha
            from figure_reconstruction import verify_saved_label_rows
            report['quality_gate']['native_labels']=verify_saved_label_rows(
                index['slides'][0]['shapes'],spec['required_labels'],compiled['source_sha256'],scene=True)
        if shared:
            if sha256(request.read_bytes()).hexdigest()!=reviewed_sha:raise ValueError('Shared-depth reviewed plan changed during build')
            report['native_editability']['shared_mesh_visibility']='Visible faces stay within their original named member groups. Fully hidden faces remain in the reviewed 3D model only.'
            report['next_edit']['mesh_reprojection']='For a move or camera/depth change use shared-depth.reviewed-plan.json and the original PNG. scene.source.json contains only the visible paths for this camera.'
        if portable:
            if sha256(request.read_bytes()).hexdigest()!=reviewed_sha:
                raise ValueError("Reviewed reference plan changed during build")
            report.update(reviewed_plan_sha256=reviewed_sha,portable_sphere_issuance=compiled["portable_sphere_issuance"])
            report["native_editability"]["portable_sphere_scope"]="Embedded plans bind the authored scene. This bundle links the raster and reviewed plan hashes to this exact figure; no coordinates are inferred from pixels."
            report["next_edit"]["portable_sphere"]="Use figure.pptx and an explicit slide plus sphere name, or molecule and atom number; see references/portable-native-spheres.md."
        (stage/'reconstruction.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        if sha256(source.read_bytes()).hexdigest()!=planned['source_sha256']:raise ValueError('Reference source changed during build')
        if output.exists() or output.is_symlink():raise FileExistsError(output)
        stage.rename(output)
    return report
