# SPDX-License-Identifier: MIT
"""Prepare existing numerical jobs and their figure inputs, without a desktop."""
import json
import re
import shutil
import unicodedata
from workflow_engine import _digest
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

# Only a complete instruction to prepare the supplied jobs. Never infer a
# scientific model, choose between multiple jobs, or discard extra outputs.
_CONFIG = r"(?:jobs\.json|分析任务(?:配置|清单)|任务(?:配置|清单)|分析配置|配置)"
_ANALYSIS = r"(?:先)?(?:只|仅)?(?:做|进行|运行|执行|计算)?(?:数据|数值)?分析(?:任务)?"
_BOUNDARY = r"(?:先|暂时)?(?:不要|不用|无需|不)(?:画图|绘图|出图|启动origin(?:pro)?|打开origin(?:pro)?|建(?:立)?origin(?:pro)?(?:工程|项目))"
_RESULT = r"(?:分析报告|报告|派生(?:数据)?表|派生数据|建图请求|绘图请求)"
_DELIVERY = rf"(?:先)?(?:只|仅)?(?:输出|保存|生成|导出){_RESULT}(?:(?:和|及|与|、){_RESULT})*"


_PCA_HEADER = r'(?:请)?(?:先)?(?:只|仅)(?:执行|运行|计算)(?:提供的|这份|已有的)?(?:pca|主成分)分析(?:任务)?配置'
_PCA_FIELD = r'(?:得分|主轴系数|载荷|方差解释率|解释方差比)'


def requested_mode(text):
    compact=''.join(unicodedata.normalize('NFKC',text).lower().split())
    return 'pca' if re.match(_PCA_HEADER,compact) else None


def check_modes(text, jobs):
    if requested_mode(text)=='pca' and (not jobs or any(j['mode']!='pca' for j in jobs)):
        raise ValueError('PCA-only request conflicts with the supplied jobs; select a matching PCA configuration')

def intent(text):
    """None = another task; False = scope needs review; True = bound operation."""
    t = ''.join(unicodedata.normalize('NFKC', text).lower().split()).strip('。.!')
    if requested_mode(t):
        tail=re.sub('^'+_PCA_HEADER,'',t,count=1)
        clauses=[v for v in re.split(r'[,;。]',tail) if v]
        report=rf'(?:保留|输出|保存|导出)(?:派生的)?{_PCA_FIELD}(?:(?:、|及|和|与){_PCA_FIELD})*'
        return bool(clauses and any(re.fullmatch(_BOUNDARY,v) for v in clauses)
                    and all(re.fullmatch(_BOUNDARY,v) or re.fullmatch(report,v) for v in clauses))
    if not (re.search(_CONFIG, t) and '分析' in t and
            (re.search(_BOUNDARY, t) or re.search(r'(?:只|仅)(?:做|进行|运行|执行)?(?:数值|数据)?分析', t)
             or re.search(r'(?:只|仅)(?:输出|导出|保存)(?:分析报告|派生)', t))):
        return None
    # One explicit config declaration, optionally separated from its scope.
    base = re.match(rf'(?:请)?(?:根据|依据|按照|按|使用|用|运行|执行)(?:这份|这套|该|提供的|已有的)?{_CONFIG}', t)
    if not base:
        return False
    clauses = [v for v in re.split(r'[,;。]', t[base.end():]) if v]
    allowed = (_ANALYSIS, _BOUNDARY, _DELIVERY)
    return bool(clauses and any(re.fullmatch(_ANALYSIS, v) for v in clauses)
                and all(any(re.fullmatch(p, v) for p in allowed) for v in clauses))


def inputs(config, supplied=()):
    """Enumerate only declared local project tables. Don't follow escaping links."""
    config = Path(config)
    if config.suffix.lower() != '.json' or not config.is_file():
        raise ValueError('Provide one existing analysis jobs JSON')
    if config.stat().st_size > 2_097_152:
        raise ValueError('Analysis jobs configuration exceeds 2 MiB')
    cfg = json.loads(config.read_text('utf-8-sig'))
    if not isinstance(cfg, dict) or 'figures' in cfg or not isinstance(cfg.get('jobs'), list) or not cfg['jobs'] or len(cfg['jobs'])>256:
        raise ValueError('Provide one analysis jobs JSON with 1–256 jobs, not a figures request')
    if set(cfg) & {'learn_from', 'preset', 'style_source', 'font_devices'}:
        raise ValueError('External style resources are not portable analysis inputs; attach them at the plotting step')
    ids = [j.get('id') if isinstance(j,dict) else None for j in cfg['jobs']]
    if any(not isinstance(k,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,60}',k) for k in ids) or len({k.lower() for k in ids})!=len(ids):
        raise ValueError('Analysis jobs require unique short IDs')
    rels = []
    for job in cfg['jobs']:
        if not isinstance(job, dict) or not isinstance(job.get('mode'), str):
            raise ValueError('Each analysis job needs an explicit numerical mode')
        if job['mode'] == 'operando' and 'sources' in job:
            paths = job['sources']
            if 'source' in job or not isinstance(paths,list) or not paths:
                raise ValueError('Use one table or the declared operando source list')
        else:
            if 'sources' in job:
                raise ValueError('Independent source lists require operando mode')
            paths = [job.get('source')]
        if 'reference_matrix' in job:
            ref = job['reference_matrix']
            if job['mode']!='wt_exafs' or not isinstance(ref,dict):
                raise ValueError('Require a declared WT reference matrix')
            paths = [*paths,ref.get('source')]
        for name in paths:
            if not isinstance(name,str) or not name.strip() or '\\' in name:
                raise ValueError('Use relative local project table paths under the jobs directory')
            rel = Path(name)
            if (rel.is_absolute() or PureWindowsPath(name).drive or '..' in rel.parts
                    or any(p.startswith('.') for p in rel.parts)
                    or rel.suffix.lower() not in {'.csv','.tsv','.txt','.xlsx','.chik1','.chik2','.chik3'}):
                raise ValueError('Only local numeric input tables under the jobs directory are supported')
            f=config.parent/rel
            if f.resolve()!=config.parent.resolve()/rel or not f.is_file():
                raise ValueError(f'Missing local table or unsupported symlink: {rel}')
            if rel not in rels:
                rels.append(rel)
            if len(rels)>256:
                raise ValueError('Analysis exceeds 256 different source tables')
        if job["mode"] == "xanes_lcf":
            from xanes_lcf_contract import check_location, settings
            check_location(cfg)
            settings(job)  # never promise an unimplemented preprocessing operation
        if job["mode"] == "rrde":
            from rrde_currents import conditions
            conditions(job, cfg)  # request missing/conflicting declarations before publishing results
    declared = [config.parent/p for p in rels]
    if any(Path(x).resolve() not in {f.resolve() for f in declared} for x in supplied):
        raise ValueError('An attached file is not used by the declared analysis jobs')
    return declared, [{'id':j.get('id'),'mode':j['mode']} for j in cfg['jobs']]


def prepare(config, destination, frozen, *, request=""):
    """Analyze immutable copies, retaining all derived CSVs and build handoff."""
    from origin_analysis import analyze

    config, destination = Path(config).resolve(), Path(destination)
    if destination.exists() or destination.is_symlink() or destination.suffix:
        raise ValueError('Prepare analysis in a new output directory, not a PPTX, OPJU, or single report file')
    tables, jobs = inputs(config)
    check_modes(request,jobs)
    paths = [config,*tables]
    if {p.resolve() for p in paths} != set(frozen):
        raise ValueError('The declared analysis tables must match the frozen workflow inputs')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp);snapshot=stage/'inputs'
        for path in paths:
            f=snapshot/path.relative_to(config.parent)
            f.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,f)
            if _digest(f)!=frozen[path.resolve()]:
                raise ValueError('An analysis input changed after it was bound')
        out=stage/'derived'
        analyze(snapshot/config.name,out)
        request=json.loads((out/'request.json').read_text('utf-8'))
        report=json.loads((out/'analysis.json').read_text('utf-8'))
        panels=[p for fig in request['figures'] for p in fig['panels']]
        if not panels or sorted(report)!=sorted(j['id'].lower() for j in jobs):
            raise ValueError('Incomplete analysis results')
        for p in panels:
            name=p['source']
            if Path(name).name!=name or not (out/name).is_file():
                raise ValueError('Derived figures request has an unbound table')
        if any(_digest(p)!=frozen[p.resolve()] for p in paths):
            raise ValueError('An original analysis input changed before handoff')
        receipt={'analysis':'analysis.json','figure_request':'request.json','jobs':jobs,'panels':[p['id'] for p in panels],
                 'source_sha256':{str(p.relative_to(config.parent)):frozen[p.resolve()] for p in paths},
                 'derived_sha256':{f.name:_digest(f) for f in sorted(out.iterdir())},
                 'host_started':False,'figure_created':False,'scientific_scope':'Results follow the supplied jobs, not an independent confirmation of the model or mechanism.'}
        if any(j["mode"]=="pca" for j in jobs):
            receipt["pca_convention"]="Scores are in each PCA job's derived CSV. components contains the two unrotated principal-axis coefficient vectors in declared feature order, not variable–score correlations; variance_ratio is a fraction, not percent."
        (out/'handoff.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        out.rename(destination)
    return destination/'analysis.json',receipt
