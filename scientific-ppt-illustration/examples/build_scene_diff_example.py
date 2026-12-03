# SPDX-License-Identifier: MIT
"""Reproduce overwrite-risk analysis with file-level simulated manual edits.

Reuses the conceptual microfluidic scene. No PowerPoint process is used.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_pptx import audit
from edit_native import N, _shapes, patch_pptx
from scene_compiler import SceneCompiler
from scene_diff import main as diff_main, write_report


def _simulate_geometry_copy(source, destination, *, duplicate=False):
    with ZipFile(source) as archive:
        infos = archive.infolist()
        members = {info.filename: archive.read(info.filename) for info in infos}
        comment = archive.comment
    part = 'ppt/slides/slide1.xml'
    root = E.fromstring(members[part])
    objects = {row['metadata']['scene_id']: node for row, node in _shapes(root)
               if row['metadata'].get('scene_id')}
    if duplicate:
        copy = deepcopy(objects['upper-outlet'])
        copy.find('p:nvSpPr/p:cNvPr', N).set('id', '9000')
        objects['upper-outlet'].getparent().append(copy)
    else:
        point = objects['channel'].find('.//a:cubicBezTo/a:pt', N)
        point.set('y', str(int(point.get('y')) + 1000))
        extent = objects['chip-cover'].find('p:spPr/a:xfrm/a:ext', N)
        extent.set('cx', str(int(extent.get('cx')) - 18000))
    members[part] = E.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
    with destination.open('xb') as handle, ZipFile(handle, 'w') as archive:
        archive.comment = comment
        for info in infos:
            archive.writestr(info, members[info.filename])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', required=True, type=Path)
    args = parser.parse_args(argv)
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    source_scene = ROOT / 'examples/scenes/microfluidic-splitter.json'
    original = json.loads(source_scene.read_text())
    revised = deepcopy(original)
    revised['parameters']['chip_w'] = 820
    compiled = SceneCompiler().compile(original)
    baseline = out / 'baseline.pptx'
    compiled.canvas.save(baseline)
    baseline_hash = hashlib.sha256(baseline.read_bytes()).hexdigest()
    write_report(out / 'baseline.scene.json', compiled.record())
    write_report(out / 'revised.scene-ir.json', revised)
    intermediate = out / 'manual-properties.pptx'
    # Existing local editor supplies safe fill/text/move edits; local path and
    # size overrides below simulate edits outside that editor's supported set.
    patch_pptx(baseline, intermediate, [
        {'slide': 1, 'shape_id': compiled.objects['inlet-label'].shape_id,
         'move_mm': [-2, 1], 'text': 'Feed (user edit)'},
        {'slide': 1, 'shape_id': compiled.objects['upper-outlet'].shape_id, 'fill_rgb': 'CC8855'},
    ], expected_sha256=baseline_hash)
    edited = out / 'user-edited.pptx'
    _simulate_geometry_copy(intermediate, edited)
    duplicate = out / 'ambiguous-edited.pptx'
    _simulate_geometry_copy(edited, duplicate, duplicate=True)
    args_common = ['--base-scene', str(out / 'baseline.scene.json'),
                   '--revised-scene', str(out / 'revised.scene-ir.json'),
                   '--source-pptx', str(baseline), '--expected-source-sha256', baseline_hash]
    reports = {}
    for name, scope, pptx in (('full-scene', 'full_scene', edited),
                              ('affected-objects', 'affected_objects', edited),
                              ('ambiguous', 'affected_objects', duplicate)):
        reports[name] = diff_main(['analyze', *args_common, '--edited-pptx', str(pptx),
                                  '--scope', scope, '--report', str(out / (name + '.report.json'))])
    full_ids = {row['scene_id'] for row in reports['full-scene']['overwrite_risks']}
    bounded_ids = {row['scene_id'] for row in reports['affected-objects']['overwrite_risks']}
    if full_ids != {'inlet-label', 'upper-outlet', 'channel', 'chip-cover'}:
        raise AssertionError(full_ids)
    if bounded_ids != {'upper-outlet', 'channel', 'chip-cover'}:
        raise AssertionError(bounded_ids)
    if reports['ambiguous']['unresolved_identity_ids'] != ['upper-outlet']:
        raise AssertionError(reports['ambiguous']['unresolved_identity_ids'])
    if hashlib.sha256(baseline.read_bytes()).hexdigest() != baseline_hash:
        raise AssertionError('baseline was modified')
    audits = {}
    for pptx in (baseline, intermediate, edited, duplicate):
        result = audit(pptx, require_native=True)
        if result['errors'] or result['warnings']:
            raise ValueError(result)
        with ZipFile(pptx) as package:
            if package.testzip() is not None:
                raise AssertionError('ZIP integrity failure')
            for name in package.namelist():
                if name.endswith(('.xml', '.rels')):
                    E.fromstring(package.read(name))
        audits[pptx.name] = {'errors': 0, 'warnings': 0, 'xml_parts_parse': True, 'zip_integrity': True}
    manifest = {
        'schema_version': 1, 'source_scene': str(source_scene), 'baseline_sha256': baseline_hash,
        'simulation': 'File-level XML edits and edit_native patches; not PowerPoint UI edits',
        'actual_affected_ids': reports['full-scene']['scene_diff']['affected_ids'],
        'full_scene_overwrite_ids': sorted(full_ids), 'affected_objects_overwrite_ids': sorted(bounded_ids),
        'group_replacement_collateral': ['upper-outlet'],
        'manual_change_outside_bounded_scope': ['inlet-label'],
        'local_geometry_override': ['channel'], 'size_override': ['chip-cover'],
        'ambiguous_identity': ['upper-outlet'], 'audits': audits,
        'powerpoint_render': 'not_run', 'powerpoint_edit': 'not_run', 'powerpoint_save_reopen': 'not_run',
        'objects_for_powerpoint_check': ['chip', 'channel', 'chip-cover', 'upper-outlet', 'inlet-label'],
    }
    write_report(out / 'integration-manifest.json', manifest)
    print('File-level scene diff example verified: ' + str(out))
    return manifest


if __name__ == '__main__':
    main()
