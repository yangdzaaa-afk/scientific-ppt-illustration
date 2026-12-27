# SPDX-License-Identifier: MIT
"""Read-only, source-bound discovery for the existing plain Scene IR edit action."""
from pathlib import Path


def _stored_members(directory, scene_sha):
    # load_bundle() must run on execution: it recompiles the model for an
    # independent native comparison. Do not call it or claim that proof here.
    from scene_baseline import _read_json, _envelope, _file_hash, version_state, POLICY, MAX_BUNDLE_BYTES
    path = Path(directory)
    manifest = path / 'manifest.json'
    if manifest.is_symlink():
        raise ValueError('Unsafe retained bundle manifest')
    record = _read_json(manifest, limit=24_000_000)
    data = record.get('payload') if isinstance(record, dict) else None
    if (not isinstance(data, dict) or type(record.get('schema_version')) is not int
            or record != _envelope(data) or data.get('policy') != POLICY):
        raise ValueError('Retained bundle manifest envelope/hash is invalid')
    files = data.get('files')
    needed = {'scene.json', 'baseline.pptx', 'origin.scene.json', 'origin.pptx', 'acceptance.json',
              'source-comparison.json', 'lineage.json'}
    if not isinstance(files, dict) or len(files)>2048 or not needed<=files.keys():
        raise ValueError('Incomplete retained bundle: supply its original complete directory')
    total=0
    for name, digest in files.items():
        rel = Path(name); member = path/rel
        if (not rel.parts or rel.is_absolute() or '..' in rel.parts or rel.as_posix()!=name
                or name=='manifest.json' or any((path/Path(*rel.parts[:i])).is_symlink() for i in range(1,len(rel.parts)+1))
                or not member.is_file()):
            raise ValueError('Missing or unsafe retained bundle member: '+name)
        total += member.stat().st_size
        if total>MAX_BUNDLE_BYTES or digest!=_file_hash(member):
            raise ValueError('Retained bundle member hash/size conflict: '+name)
    present={p.relative_to(path).as_posix() for p in path.rglob('*') if p.is_file() or p.is_symlink()}
    if present!=set(files)|{'manifest.json'} or files['scene.json']!=scene_sha:
        raise ValueError('Retained bundle file set or selected scene does not match the manifest')
    if data.get('versions')!=version_state():
        raise ValueError('Stale retained bundle runtime; inspect migration first')
    overrides=data.get('overrides')
    if not isinstance(overrides, dict) or type(data.get('revision')) is not int:
        raise ValueError('Invalid retained bundle declarations')
    return {'kind':'declared_retained_bundle','check':'member_hashes_and_runtime_only',
            'bundle_sha256':record['bundle_sha256'],'retained_pptx_sha256':files['baseline.pptx'],
            'declared_revision':data['revision'],'member_count':len(files),'stored_override_ids':sorted(overrides),
            'pending':'Full source comparison, acceptance and lineage replay occur on execution; not permission to regenerate.'}


def describe_raw(path, request, args, digest):
    from scene_workflow import _apply_ops, _find, _hash, read_request_source, retained_bundle_path
    frames=[]
    scene, spec, preview, source_sha = read_request_source(path, request, digest, motion_frames=frames)
    if spec is None:
        if isinstance(scene, dict) and 'scene' in scene:
            return None  # This is the independent structured-spec route, not a plain IR.
        raise ValueError('Supply plain Scene IR or an explicit scene workflow JSON spec')
    revised=_apply_ops(scene,spec['ops'])  # Same finite source-property checks as execution, without compiling.
    ids=dict.fromkeys(op['id'] for op in spec['ops'])
    if spec.get('resolve'):
        ids.update((c['scene_id'],None) for c in spec['resolve']['choices'] if 'scene_id' in c)
    targets=[{'id':i,'type':_find(scene,i).get('type')} for i in ids]
    params={'operations':spec['ops'],'targets':targets,
            'finalization':'request_acceptance' if 'accept' in spec else 'preview_without_acceptance' if preview else 'guarded_candidate'}
    if frames:params['page_space_moves']=frames
    bound=[op for op in spec['ops'] if op['op']=='move' and 'layout' in _find(scene,op['id'])]
    if bound:
        if spec.get('resolve') is not None:raise ValueError('For a layout-bound label, review conflict choices separately')
        identity=bound[0]['id']
        params['authored_label_layout']={'id':identity,'before':_find(scene,identity)['layout'],
              'after':_find(revised,identity)['layout'],'meaning':'Keep the declared target and sites; change only the literal source offset, subject to native and accepted-baseline guards.'}
    if 'resolve' in spec:
        params['resolution_choices']=spec['resolve']['choices']
    receipt={'source_kind':'plain_scene_ir','native_base':'compile_from_source_only','source_sha256':source_sha,'parameters':params,
             'delivery_boundary':'Input and intent only; no candidate or acceptance. A new directory is required for execution; native operation, conflict and review guards are not pre-approved.'}
    retained=retained_bundle_path(path,path.parent,spec)
    if retained is not None:
        info=_stored_members(retained,source_sha)
        receipt['native_base']='declared_retained_deck'
        receipt['guarded_inputs']={'retained_source':info}
        if 'accept' in spec and info['stored_override_ids']:
            receipt['guarded_inputs']['acceptance_boundary']='Saving a new baseline does not automatically approve retained manual overrides; a fresh content-bound review may be required.'
    elif path.name=='scene.json' and (path.parent/'baseline.pptx').is_file() and not args.get('baseline_pptx'):
        receipt['guarded_inputs']={'nearby_deck':'A nearby baseline.pptx is not a verified retained bundle. Execution with Scene IR alone does not use this deck or its manual edits.'}
    if args.get('baseline_pptx') and args.get('edited_pptx'):
        base,edited=Path(args['baseline_pptx']),Path(args['edited_pptx'])
        if any(p.suffix.lower()!='.pptx' or not p.is_file() for p in (base,edited)):
            raise ValueError('Supply the original baseline and actual edited PPTX files in that order')
        base_sha,edit_sha=_hash(base),_hash(edited)
        if retained and base_sha!=receipt['guarded_inputs']['retained_source']['retained_pptx_sha256']:
            raise ValueError('Supplied baseline PPTX is not the retained native source')
        receipt['native_base']='supplied_native_pair'
        receipt.setdefault('guarded_inputs',{})['manual_pair']={'baseline_sha256':base_sha,'edited_sha256':edit_sha,
            'check':'File digests only; native changes and review tokens have not been evaluated or accepted'}
    elif 'resolve' in spec and not args.get('edited_pptx'):
        receipt['missing_inputs']=['original baseline and actual edited PPTX for a conflict decision']
    return receipt
