# SPDX-License-Identifier: MIT
"""Two separately bound instrument requests, never a shared scientific axis or host."""
from pathlib import Path
import os
import re
from tempfile import TemporaryDirectory

ZH='把下面两幅图并排做成一页原生可编辑 PPT，不启动 Origin。'
EN='Place the two panels side by side in one editable native PowerPoint slide without starting Origin.'
HELP='No host. Bind the entire requested quantity for each original file and its panel position; do not silently discard extra operations or assume both measure one sample. Use the reviewed two-panel request in references/tabular-native-slide.md.'
KINDS={'.raw':'bruker_raw_scan','.spa':'spa_primary','.xdi':'xdi_single_transmission'}

def _parts(q):
    q=q.strip()
    for lead,left,right in ((ZH,'左图','右图'),(EN,'Left panel','Right panel')):
        if not q.startswith(lead):continue
        m=re.fullmatch(r'\s*'+left+r'\s*[:：]\s*([^；;\r\n]{1,400})\s*(?:[；;]|\n)\s*'+right+r'\s*[:：]\s*([^；;\r\n]{1,400})\s*',q[len(lead):])
        return [v.strip() for v in m.groups()] if m else None
    return None

def intent(q,paths):
    if not isinstance(q,str) or len(q)>1200:return False
    if q.strip().startswith((ZH,EN)):return True
    if len(paths)!=2 or len({Path(p).suffix.lower() for p in paths}&KINDS.keys())!=2:return False
    from route_support import unquoted_text
    q=unquoted_text(q).casefold()
    if not (re.search(r'原生|可编辑|editable|native',q) and re.search(r'powerpoint|pptx?',q) and re.search(r'并排|左右两图|1\s*[×x]\s*2|side[ -]by[ -]side',q)):return False
    # This only directs uncertainty to a read-only handoff, never grants execution.
    return any(re.fullmatch(r'(?:不要|不(?:需要|用)?|禁止|无需)\s*(?:使用|打开|启动|调用)?\s*origin(?:pro)?|(?:do not|don.t|without|no)\s+(?:(?:start(?:ing)?|us(?:e|ing)|open(?:ing)?)\s+)?origin(?:pro)?',s.strip())
               for s in re.split(r'[、，,。；;.!?\n]',q))

def inspect(q,paths):
    from tabular_slide import inspect as single
    paths=list(map(Path,paths));suffixes=[p.suffix.lower() for p in paths]
    scope={'mode':'independent_native_instrument_pair','files':[p.name for p in paths],'host_started':False}
    if len(paths)!=2 or len(set(suffixes)&KINDS.keys())!=2 or len({p.name for p in paths})!=2:return scope,HELP
    parts=_parts(q)
    if not parts:
        scope['pending']=[{'file':p.name,'source_format_hint':s,'confirm':'original trace or declared channel and left/right role'} for p,s in zip(paths,suffixes)]
        return scope,HELP
    panels=[]
    for pos,clause in zip(('left','right'),parts):
        # Only an adapter whose complete existing single-source request accepts the wording can read that source.
        matches=[];errors=[]
        for p in paths:
            info,err=single(clause,[p],KINDS[p.suffix.lower()])
            if err:errors.append(err)
            else:matches.append({'position':pos,'source':p.name,'single_request':clause,'instrument_binding':info})
        if len(matches)!=1:return scope,HELP+' '+pos+': '+' | '.join(errors)
        panels.append(matches[0])
    if panels[0]['source']==panels[1]['source']:return scope,'Each of the two supplied files must be used exactly once. '+HELP
    return {**scope,'panels':panels,'grid':[1,2]},None

def build(q,frozen,dest,expected):
    from tabular_slide import build as build_one
    from native_panel_grid import build_grid
    from workflow_engine import _digest
    paths=list(frozen);dest=Path(dest)
    if not _parts(q) or dest.suffix.lower()!='.pptx' or dest.exists() or dest.is_symlink():raise ValueError(HELP)
    if expected.get('mode')!='independent_native_instrument_pair' or len(paths)!=2:raise ValueError(HELP)
    by_name={p.name:p for p in paths};spec=expected['panels'];clauses=_parts(q)
    if len(by_name)!=2 or len(spec)!=2 or {s['source'] for s in spec}!=set(by_name):raise ValueError(HELP)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as td:
        folder=Path(td);donors=[]
        for i,(rec,clause) in enumerate(zip(spec,clauses,strict=True)):
            src=by_name[rec['source']];info=rec['instrument_binding']
            if (rec['single_request']!=clause or rec['position']!=('left','right')[i] or
                    info.get('source_sha256')!=frozen[src]):raise ValueError('Reviewed source binding changed')
            donor=folder/('panel-'+str(i+1)+'.pptx')
            build_one(clause,{src:frozen[src]},donor,info);donors.append(donor)
        result=folder/'combined.pptx'
        grid=build_grid(donors,result,{'rows':1,'columns':2,'labels':True,'uppercase':False,'width_mm':300.},
                        {p:_digest(p) for p in donors})
        if any(_digest(p)!=h for p,h in frozen.items()):raise ValueError('Original instrument file changed during assembly')
        os.link(result,dest)
    return dest,dict(expected,assembly=grid,visual_validation='not_run',powerpoint_validation='not_run')
