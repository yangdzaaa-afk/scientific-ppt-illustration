# SPDX-License-Identifier: MIT
"""Probe automatic native connector following, then independently reopen.

Only eight-page build_general_geometry_benchmark fixtures are accepted. No UI,
PowerPoint restart or unrelated presentation is addressed. Visual inspection
is separate from this runner.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from pptx import Presentation
from audit_pptx import audit
from render_powerpoint import _default_stage_root,_open_task_copy


def state(text):
    lines=text.strip().splitlines()
    if len(lines)!=8:raise ValueError('Unexpected native state response: '+repr(lines))
    result={'powerpoint_version':lines[0],'slides':int(lines[1]),
            'target_position_pt':list(map(float,lines[2:4])),
            'connector_bounds_pt':list(map(float,lines[4:8]))}
    return result


def verify(source,destination):
    source=Path(source).resolve();destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError(destination)
    document=Presentation(source)
    if len(document.slides)!=8:raise ValueError('Expected eight-page general-geometry benchmark')
    shapes={s.name:s for s in document.slides[5].shapes}
    if not {'Source','Target','Dynamic transfer','Target caption'}<=shapes.keys():
        raise ValueError('Expected named native connection fixture')
    destination.mkdir(parents=True)
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    source_hash=digest(source)
    stage=_default_stage_root()/'pages';stage.mkdir(parents=True,exist_ok=True)
    run_id=uuid.uuid4().hex
    baseline=stage/f'general-read-{run_id}.pptx'
    task=stage/f'general-edit-{run_id}.pptx'
    saved=stage/f'general-saved-{run_id}.pptx'
    probe=Path(__file__).with_suffix('.applescript')
    report={'source_sha256':source_hash,'source':source.name,'ui_operation':'not performed',
            'method':'native AppleScript target move, automatic attachment follow, save and independent reopen'}
    def call(path,mode,saved_path=''):
        _open_task_copy('/usr/bin/osascript',path)
        result=subprocess.run(['/usr/bin/osascript',str(probe),mode,str(path),str(saved_path),path.name],
                              capture_output=True,text=True,timeout=105,check=True)
        return state(result.stdout)
    try:
        shutil.copy2(source,baseline);before=call(baseline,'read')
        shutil.copy2(source,task);after=call(task,'edit',saved)
        reopened=call(saved,'read')
        expected=[before['target_position_pt'][0]+24,before['target_position_pt'][1]+30]
        if any(abs(a-b)>.02 for a,b in zip(after['target_position_pt'],expected)):
            raise ValueError('Target move did not apply')
        # This straight connector starts at Source's right-center and ends at
        # Target's left-center. Confirm actual native geometry follows the move.
        start=(shapes['Source'].left+shapes['Source'].width)/12700,(shapes['Source'].top+shapes['Source'].height/2)/12700
        end=expected[0],expected[1]+shapes['Target'].height/25400
        bounds=[min(start[0],end[0]),min(start[1],end[1]),abs(end[0]-start[0]),abs(end[1]-start[1])]
        if any(abs(a-b)>.05 for a,b in zip(after['connector_bounds_pt'],bounds)):
            raise ValueError('Native connector did not automatically follow the target: '+repr(after))
        if after!=reopened:raise ValueError('Native saved/reopened state differs')
        output=destination/'native-moved-target.pptx';shutil.copy2(saved,output)
        persisted={s.name:s for s in Presentation(output).slides[5].shapes}
        saved_edge=persisted['Dynamic transfer']
        for tag,name in (('stCxn','Source'),('endCxn','Target')):
            references=saved_edge._element.xpath('.//a:'+tag)
            if len(references)!=1 or references[0].get('id')!=str(persisted[name].shape_id):
                raise ValueError('Native attached endpoint reference was not preserved')
        audit_report=audit(output,require_native=True)
        if audit_report['errors'] or audit_report['warnings']:raise ValueError('Saved output audit failed')
        if digest(source)!=source_hash:raise ValueError('Source changed')
        report.update(status='pass',before=before,after=after,reopened=reopened,
                      source_unchanged=True,output_sha256=digest(output),audit_errors=0,audit_warnings=0,
                      saved_endpoint_references='pass',
                      native_connector_format_read='not available for this straight line through Mac AppleScript; relationship checked in saved OOXML')
        for path in (baseline,task,saved):path.unlink(missing_ok=True)
    except Exception as error:
        report.update(status='fail',error=str(error),stderr=getattr(error,'stderr',None),
                      retained_stage=[str(p) for p in (baseline,task,saved)])
    (destination/'native-follow-verification.json').write_text(json.dumps(report,indent=2)+'\n')
    if report['status']!='pass':raise RuntimeError(report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('pptx',type=Path)
    parser.add_argument('--out-dir',type=Path,required=True);args=parser.parse_args()
    report=verify(args.pptx,args.out_dir)
    print('Native automatic connector follow, save/reopen: '+report['status'])


if __name__=='__main__':main()
