# SPDX-License-Identifier: MIT
"""Move one task-copy native shape/group and independently reopen in PowerPoint."""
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
from native_connections import connection_sites


def _state(text):
    lines=text.strip().splitlines()
    if len(lines)!=7:raise ValueError('Unexpected native response')
    return {'version':lines[0],'slides':int(lines[1]),'top_level_shapes':int(lines[2]),
            'bounds_pt':list(map(float,lines[3:]))}


def verify(source,out_dir,shape_name,slide=1):
    source=Path(source).resolve();out=Path(out_dir).resolve()
    if out.exists():raise FileExistsError(out)
    document=Presentation(source)
    if isinstance(slide,bool) or not isinstance(slide,int) or not 1<=slide<=len(document.slides):
        raise ValueError('slide index out of range')
    matches=[shape for shape in document.slides[slide-1].shapes if shape.name==shape_name]
    if len(matches)!=1 or matches[0]._element.tag.rsplit('}',1)[-1] not in ('sp','grpSp'):
        raise ValueError('expected one named native top-level shape/group')
    digest=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
    source_hash=digest(source)
    stage=_default_stage_root()/'pages';stage.mkdir(parents=True,exist_ok=True)
    if out==stage or out.is_relative_to(stage) or stage.is_relative_to(out):raise ValueError('output overlaps native staging')
    out.mkdir(parents=True)
    token=uuid.uuid4().hex;paths=[stage/f'scene-{kind}-{token}.pptx' for kind in ('read','move','saved')]
    baseline,task,saved=paths;report={'source_sha256':source_hash,'shape':shape_name,'slide':slide,
          'method':'PowerPoint native document API move (+12,+8 pt), save and independent reopen','ui_dragging':'not performed'}
    def call(path,mode,saved_path=''):
        _open_task_copy('/usr/bin/osascript',path)
        result=subprocess.run(['/usr/bin/osascript',str(Path(__file__).with_suffix('.applescript')),
               mode,str(path),str(saved_path),path.name,str(slide),shape_name],
               check=True,capture_output=True,text=True,timeout=105)
        return _state(result.stdout)
    try:
        shutil.copy2(source,baseline);before=call(baseline,'read')
        shutil.copy2(source,task);after=call(task,'edit',saved);reopened=call(saved,'read')
        expected=[before['bounds_pt'][0]+12,before['bounds_pt'][1]+8,*before['bounds_pt'][2:]]
        if any(abs(a-b)>.05 for a,b in zip(expected,after['bounds_pt'])):raise ValueError('native move differs')
        if after!=reopened or before['top_level_shapes']!=after['top_level_shapes']:raise ValueError('native state differs on reopen')
        result=audit(saved,require_native=True)
        if result['errors'] or result['warnings']:raise ValueError('saved-file audit failed')
        persisted=Presentation(saved)
        target=next(x for x in persisted.slides[slide-1].shapes if x.name==shape_name)
        if len(target._element.xpath('.//p:sp'))!=len(matches[0]._element.xpath('.//p:sp')):
            raise ValueError('group child count changed')
        # A move probe can also qualify real attached 2D connectors. Check the
        # saved automatic endpoint geometry against each current native site.
        slide_shapes=list(persisted.slides[slide-1].shapes)
        by_id={shape.shape_id:shape for shape in slide_shapes};connections_checked=0
        for edge in slide_shapes:
            if edge._element.tag.rsplit('}',1)[-1]!='cxnSp':continue
            expected=[]
            for tag in ('stCxn','endCxn'):
                refs=edge._element.xpath('.//a:'+tag)
                if len(refs)!=1:raise ValueError('connector must retain both endpoint relations')
                ref=refs[0];endpoint=by_id[int(ref.get('id'))]
                expected.append(connection_sites(endpoint)[int(ref.get('idx'))])
            actual=((edge.begin_x,edge.begin_y),(edge.end_x,edge.end_y))
            if any(abs(a-b)>635 for p,q in zip(actual,expected) for a,b in zip(p,q)):
                raise ValueError('attached connector did not follow native move')
            connections_checked+=1
        if digest(source)!=source_hash:raise ValueError('source changed')
        shutil.copy2(saved,out/'native-moved.pptx')
        report.update(status='pass',before=before,after=after,reopened=reopened,
                      source_unchanged=True,output_sha256=digest(saved),audit_errors=0,audit_warnings=0,
                      native_attached_connectors_checked=connections_checked)
        for path in paths:path.unlink(missing_ok=True)
    except Exception as error:
        report.update(status='fail',error=str(error),retained_stage=[str(x) for x in paths])
    (out/'native-edit.json').write_text(json.dumps(report,indent=2)+'\n')
    if report['status']!='pass':raise RuntimeError(report)
    print('Native move/save/reopen passed: '+shape_name)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('pptx',type=Path)
    parser.add_argument('--out-dir',type=Path,required=True);parser.add_argument('--shape',required=True)
    parser.add_argument('--slide',type=int,default=1);args=parser.parse_args()
    verify(args.pptx,args.out_dir,args.shape,args.slide)


if __name__=='__main__':main()
