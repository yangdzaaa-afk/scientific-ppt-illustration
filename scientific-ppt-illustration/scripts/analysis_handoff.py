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
_PRODUCTS = rf"(?:输出|保存|生成|导出){_RESULT}(?:(?:和|及|与|、){_RESULT})*"
_DELIVERY = rf"(?:先)?(?:只|仅)?{_PRODUCTS}"


_PCA_HEADER = r'(?:请)?(?:先)?(?:只|仅)(?:执行|运行|计算)(?:提供的|这份|已有的)?(?:pca|主成分)分析(?:任务)?配置'
_WT_HEADER = r'(?:请)?(?:先)?(?:只|仅)(?:执行|运行|计算)(?:提供的|这份|已有的)?(?:wt[-‐‑]?exafs(?:小波)?|exafs小波(?:变换)?)分析(?:任务)?配置'
_WT_FIELD = r'(?:报告|派生矩阵|幅值矩阵|派生表|数值报告)'
_PCA_FIELD = r'(?:得分|主轴系数|载荷|方差解释率|解释方差比)'


_CAL_HEADER=r"(?:请)?(?:先)?(?:只|仅)(?:执行|运行|计算)(?:提供的|这份|已有的)?(?:(?:线性)?(?:色谱)?(?:外标(?:校准)?|标准曲线|标曲|校准曲线)|线性校准)(?:分析)?(?:任务)?配置"
_CAL_FIELD=r"(?:报告|分析报告|派生表|校准表|绘图请求)"
_CAL_CI=r"(?:保留|报告|使用|输出)([0-9]{1,2}(?:\.[0-9]+)?)%斜率置信区间"
_CAL_MODEL=r"(?:不加权|非加权ols|自由截距|不外推)"

_LCF_HEADER=r"(?:请)?(?:先)?(?:只|仅)(?:执行|运行|计算)(?:提供的|这份|已有的)?xanes(?:lcf|线性组合拟合)(?:分析|任务)?配置"
_LCF_FIELD=r"(?:报告|分析报告|派生表|拟合表|残差表|绘图请求)"
_LCF_UNIT=r"(?:保留|保持)原始(?:能量)?(?:单位)?(kev|ev)"
_LCF_AS_IS=r"(?:不对齐|不归一化|不平移能量|不换算能量单位)"

_XPS_HEADER = r"(?:请)?(?:先)?(?:只|仅)(?:执行|运行|核查)(?:提供的|这份|已有的)?xps(?:实测)?峰位(?:对比|比较)(?:任务)?配置"
_XPS_FIELD = r"(?:实测峰位|峰位对比表|报告|派生表|绘图请求)"
_XPS_NO_SHIFT = r"(?:不平移(?:结合能|能量)|保持原始结合能不变|不(?:再(?:次)?|重复)(?:荷电|电荷)?校正(?:结合能|能量)?)"
_XPS_CORRECTED = r"(?:使用|保留)已(?:荷电|电荷)?校正的?结合能(?:列)?"

_REPLICATE_HEADER = (r"(?:请)?(?:先)?(?:(?:只|仅)(?:执行|运行|计算)(?:提供的|这份|已有的)?重复测量(?:分析)?(?:任务)?配置"
                     r"|(?:根据|按照|按|用)(?:这份|该|提供的)?"+_CONFIG+r"(?=[,;。](?:计算|报告|输出)重复测量均值))")
_REPLICATE_CI = r"(?:计算|报告|输出)(?:重复测量)?均值(?:和|及|与)([0-9]{1,2}(?:\.[0-9]+)?)%(?:双侧)?逐点置信区间"
_REPLICATE_HALF = r"(?:用|以)(?:原生y)?误差棒表示(?:区间)?半宽"


# The ordered, CSV-only form is narrower than a request for a waterfall figure.
_WATERFALL_HEADER=(r"(?:请)?(?:按(?:照)?|根据)(?:这份|该|提供的)?"+_CONFIG+
                   r"(?:把|将)?xrd(?:各条|各组)?(?:曲线|谱线)按(?:给定|指定|配置)顺序(?:做|作|进行)(?:纵向)?错位叠谱")
_WATERFALL_DATA=r"(?:只|仅)(?:给(?:出)?|输出|导出)(?:偏移(?:后(?:的)?)?数据(?:表)?|偏移表)"
WATERFALL_BOUNDARY="Only one ordered display-offset CSV; raw X values unchanged. No figure request, report file, Origin, PPT or phase analysis."

def _waterfall_binding(cfg):
    from sys import float_info
    if set(cfg)!={"jobs"} or len(cfg["jobs"])!=1:
        raise ValueError("Offset-data-only requires exactly one xrd_waterfall job; do not mix jobs or figure settings")
    j=cfg["jobs"][0]
    fields={"id","mode","source","x","series","offset","delimiter","encoding","header_row","sheet","rows","columns","missing"}
    if not isinstance(j,dict) or j.get("mode")!="xrd_waterfall" or set(j)-fields:
        raise ValueError("Declare one xrd_waterfall job with source-column bindings only; no figure options or other transformations")
    name=j.get("source")
    if not isinstance(name,str) or Path(name).suffix.lower() not in {".csv",".tsv",".txt",".xlsx"}:
        raise ValueError("Name one delimited table or explicit XLSX worksheet for the offset calculation")
    workbook=Path(name).suffix.lower()==".xlsx"
    if workbook and (not isinstance(j.get("sheet"),str) or not j["sheet"].strip()):
        raise ValueError("A workbook needs its exact sheet name; no default worksheet selection")
    if (not workbook and "sheet" in j) or (workbook and {"delimiter","encoding"}.intersection(j)):
        raise ValueError("Table reader settings must match the declared source type")
    if "rows" in j and "columns" not in j:
        raise ValueError("Bind a selected row interval together with its exact source columns")
    if j.get("missing","reject")!="reject":
        raise ValueError("No missing-data imputation or dropping is supported")
    x,ys,step=j.get("x"),j.get("series"),j.get("offset")
    if (not isinstance(x,str) or not x.strip() or not isinstance(ys,list) or not 2<=len(ys)<=64
            or not all(isinstance(v,str) and v.strip() for v in ys) or len(set(ys))!=len(ys) or x in ys or "X" in ys
            or type(step) not in (int,float) or not 0<step<=float_info.max/(len(ys)-1)):
        raise ValueError("Bind one X column, 2–64 distinct ordered intensity columns and a positive finite offset")
    selection={k:j[k] for k in ("sheet","columns","rows","header_row") if k in j}
    return {"x_field":x,"series":ys,"step":step,"delivery":"offset_csv_only",
            **({"source_selection":selection} if selection else {})}

_TAUC_HEADER=(r"(?:请)?(?:按|按照|根据)(?:这份|该|提供的)?"+_CONFIG+
              r"(?:对(?:(两|[1-9][0-9]{0,2})(?:片薄膜|个样品))?)?(?:做|执行|计算)tauc变换")
_TAUC_KEEP=r"(?:按(?:原始|采集)顺序保留重复波长|不(?:拟合|估算|报告)带隙)"

def requested_mode(text):
    compact=''.join(unicodedata.normalize('NFKC',text).lower().split())
    if re.match(_WATERFALL_HEADER,compact) and re.search(_WATERFALL_DATA,compact):return "xrd_waterfall"
    if re.match(_TAUC_HEADER,compact):return "tauc"
    if re.match(_REPLICATE_HEADER,compact):return "replicate_ci"
    if re.match(_CAL_HEADER,compact):return "calibration"
    if re.match(_LCF_HEADER,compact):return 'xanes_lcf'
    if re.match(_XPS_HEADER,compact):return 'xps_peak_track'
    if re.match(r'(?:请)?(?:只|仅)执行这份exafs傅里叶变换配置',compact):return 'exafs_ft'
    if re.match(_WT_HEADER,compact):return 'wt_exafs'
    return 'pca' if re.match(_PCA_HEADER,compact) else None


def check_modes(text, jobs):
    mode=requested_mode(text)
    if mode=="tauc":
        compact="".join(unicodedata.normalize("NFKC",text).lower().split())
        count=re.match(_TAUC_HEADER,compact)[1]
        if not jobs or any(j["mode"]!="tauc" for j in jobs):
            raise ValueError("Tauc-only preparation cannot mix in another calculation")
        if count and (len(jobs)!=int("2" if count=="两" else count) or
                      len({json.dumps(j["tauc_signal_binding"]) for j in jobs})!=len(jobs)):
            raise ValueError("Requested specimen count differs from distinct configured Tauc signal bindings")
    if mode=="replicate_ci":
        from decimal import Decimal
        compact="".join(unicodedata.normalize("NFKC",text).lower().split())
        levels=re.findall(_REPLICATE_CI,compact)
        if len(levels)!=1 or not jobs or any(j["mode"]!="replicate_ci" for j in jobs):
            raise ValueError("只执行配置中声明的重复测量均值逐点区间；不选择、混入其他方法或默认区间水平。")
        level=Decimal(levels[0])/100
        if not 0 < level < 1 or any(type(j.get("pointwise_confidence")) not in (int,float)
                or not 0 < j["pointwise_confidence"] < 1 or Decimal(str(j["pointwise_confidence"])) != level for j in jobs):
            raise ValueError("所说的逐点置信水平与配置不符；不改用其他水平或区间。")
    if mode=="calibration":
        from decimal import Decimal
        if not jobs or any(j["mode"]!="calibration" or not j.get("calibration_contract") for j in jobs):
            raise ValueError("An external-standard calibration-only request cannot execute unrelated analysis jobs")
        compact="".join(unicodedata.normalize("NFKC",text).lower().split())
        levels={Decimal(v)/100 for v in re.findall(_CAL_CI,compact)}
        if len(levels)>1 or levels and any(Decimal(str(j["calibration_contract"]["slope_confidence"])) not in levels for j in jobs):
            raise ValueError("The requested slope confidence level conflicts with the calibration configuration; no substitute interval")
    if mode=="xanes_lcf":
        if not jobs or any(j["mode"]!="xanes_lcf" or not j.get("lcf_source") for j in jobs):
            raise ValueError("XANES LCF-only request cannot execute another or unbound method")
        units=set(re.findall(_LCF_UNIT,"".join(unicodedata.normalize("NFKC",text).lower().split())))
        if len(units)>1 or units and any((j["lcf_source"]["energy_unit"] or "").lower() not in units for j in jobs):
            raise ValueError("Requested original XANES LCF energy unit conflicts with the bound data; no rescaling or fitting performed")
    if mode=="xps_peak_track":
        if not jobs or any(not j.get("xps_peak_track") for j in jobs):
            raise ValueError("XPS 峰位对比仅执行匹配的实测结合能 peak_track 任务，不能混入其他任务")
        compact="".join(unicodedata.normalize("NFKC",text).split())
        if re.search(_XPS_CORRECTED,compact) and any(j["xps_peak_track"].get("source_state")!="already_corrected" for j in jobs):
            raise ValueError("请求点名已校正结合能；所选列或声明没有可核实的已校正状态。")
        if re.search(_XPS_NO_SHIFT,''.join(unicodedata.normalize("NFKC",text).split())) and any(j["xps_peak_track"]["nonzero_offsets"] for j in jobs):
            raise ValueError("请求明确不平移结合能，但配置有非零偏移；未执行")
    if mode=="exafs_ft":
        from exafs_fourier import requested
        scope=requested(text)
        if not scope or not jobs or any(j.get("ft_contract")!=scope or j["mode"]!="exafs_ft" for j in jobs):
            raise ValueError("The requested k-grid, weights, taper, FFT or convention conflicts with the declared Fourier job")
    if mode=='wt_exafs' and (not jobs or any(j['mode']!='wt_exafs' for j in jobs)):
        raise ValueError('WT-EXAFS-only request needs a matching configuration; other analysis jobs will not be mixed in')
    if mode=='pca' and (not jobs or any(j['mode']!='pca' for j in jobs)):
        raise ValueError('PCA-only request conflicts with the supplied jobs; select a matching PCA configuration')

def intent(text):
    """None = another task; False = scope needs review; True = bound operation."""
    t = ''.join(unicodedata.normalize('NFKC', text).lower().split()).strip('。.!')
    if mode:=requested_mode(t):
        if mode=="exafs_ft":
            from exafs_fourier import requested
            return requested(text) is not None
        if mode=="xrd_waterfall":
            tail=t[re.match(_WATERFALL_HEADER,t).end():]
            clauses=[v for v in re.split(r"[,;。]",tail) if v]
            return (sum(bool(re.fullmatch(_WATERFALL_DATA,v)) for v in clauses)==1
                    and any(re.fullmatch(_BOUNDARY,v) for v in clauses)
                    and all(re.fullmatch(_WATERFALL_DATA,v) or re.fullmatch(_BOUNDARY,v) for v in clauses))
        if mode=="replicate_ci":
            tail=re.sub("^"+_REPLICATE_HEADER,"",t,count=1)
            clauses=[v for v in re.split(r"[,;。]",tail) if v]
            return (sum(bool(re.fullmatch(_REPLICATE_CI,v)) for v in clauses)==1
                    and any(re.fullmatch(_BOUNDARY,v) for v in clauses)
                    and all(any(re.fullmatch(p,v) for p in (_REPLICATE_CI,_REPLICATE_HALF,_PRODUCTS,_BOUNDARY)) for v in clauses))
        header,field={"tauc":(_TAUC_HEADER,r"(?:分析报告|报告|派生表|绘图请求)"),"calibration":(_CAL_HEADER,_CAL_FIELD),"xanes_lcf":(_LCF_HEADER,_LCF_FIELD),"wt_exafs":(_WT_HEADER,_WT_FIELD),"pca":(_PCA_HEADER,_PCA_FIELD),
                      "xps_peak_track":(_XPS_HEADER,_XPS_FIELD)}[mode]
        tail=re.sub('^'+header,'',t,count=1)
        clauses=[v for v in re.split(r'[,;。]',tail) if v]
        report=rf'(?:保留|输出|保存|导出)(?:派生的)?{field}(?:(?:、|及|和|与){field})*'
        return bool(clauses and any(re.fullmatch(_BOUNDARY,v) for v in clauses)
                    and all(re.fullmatch(_BOUNDARY,v) or re.fullmatch(report,v) or mode=="tauc" and re.fullmatch(_TAUC_KEEP,v) or mode=="xps_peak_track" and (re.fullmatch(_XPS_NO_SHIFT,v) or re.fullmatch(_XPS_CORRECTED,v))
                            or mode=="calibration" and (re.fullmatch(_CAL_CI,v) or re.fullmatch(_CAL_MODEL,v))
                            or mode=="xanes_lcf" and (re.fullmatch(_LCF_UNIT,v) or re.fullmatch(_LCF_AS_IS,v)) for v in clauses))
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


def check_job_selection(job, source):
    if "where" in job:
        raise ValueError("Analysis jobs do not implement where filters; never pool rows under a declared condition")
    if str(source).lower().endswith(".xlsx") and "rows" in job and "columns" not in job:
        raise ValueError("Use explicit named columns to apply an XLSX row interval")


def check_selection(cfg):
    """Do not echo unknown row filters or pool a requested XLSX row subset."""
    if "where" in cfg:
        raise ValueError("Analysis jobs do not implement global where filters")
    for job in cfg.get("jobs",()):
        if isinstance(job,dict):
            check_job_selection(job,job.get("source",""))


def inputs(config, supplied=(), *, bind_wt=False, request=""):
    """Enumerate declared local inputs; binding for the live CLI also checks WT scientific options."""
    config = Path(config)
    if config.suffix.lower() != '.json' or not config.is_file():
        raise ValueError('Provide one existing analysis jobs JSON')
    if config.stat().st_size > 2_097_152:
        raise ValueError('Analysis jobs configuration exceeds 2 MiB')
    cfg = json.loads(config.read_text('utf-8-sig'))
    if not isinstance(cfg, dict) or 'figures' in cfg or not isinstance(cfg.get('jobs'), list) or not cfg['jobs'] or len(cfg['jobs'])>256:
        raise ValueError('Provide one analysis jobs JSON with 1–256 jobs, not a figures request')
    check_selection(cfg)
    waterfall=_waterfall_binding(cfg) if requested_mode(request)=="xrd_waterfall" else None
    if set(cfg) & {'learn_from', 'preset', 'style_source', 'font_devices'}:
        raise ValueError('External style resources are not portable analysis inputs; attach them at the plotting step')
    ids = [j.get('id') if isinstance(j,dict) else None for j in cfg['jobs']]
    if any(not isinstance(k,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,60}',k) for k in ids) or len({k.lower() for k in ids})!=len(ids):
        raise ValueError('Analysis jobs require unique short IDs')
    rels = []
    wt = {};fourier={}
    xps = {}
    lcf = {}
    calibrations = {}
    tauc = {}
    replicate_levels = {}
    for job in cfg['jobs']:
        if not isinstance(job, dict) or not isinstance(job.get('mode'), str):
            raise ValueError('Each analysis job needs an explicit numerical mode')
        if job['mode']=='replicate_ci':
            level=job.get("confidence")
            if type(level) in (int,float) and 0 < level < 1:
                replicate_levels[job["id"]]=level
        if job['mode']=='exafs_ft':
            from exafs_fourier import settings as fourier_settings
            fourier[job['id']]=fourier_settings(job,cfg)
        if bind_wt and job['mode'] == 'wt_exafs':
            from wt_exafs_contract import settings, location
            location(cfg)
            declared = settings(job)
            wt[job["id"]] = {"source":job.get("source"), **declared,
                             "input_weight":job.get("input_weight",0), "target_weight":job.get("kweight"),
                             "kernel":job.get("kernel","cauchy"), "r_grid":job.get("r_grid"),
                             "state":"declared; actual k spacing and included samples not yet checked"}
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
        if job["mode"]=="tauc":
            from spectral_inputs import tauc_inputs
            tauc[job["id"]]=tauc_inputs(job,config.parent/job["source"])
        from dos_coordinates import location as dos_location
        dos_location(job,cfg)
        from mott_coordinates import location as mott_location
        mott_location(job,cfg)
        if job["mode"]=="mott":
            from mott_coordinates import settings,source_headers
            settings(job,source_headers(job,config.parent/job["source"]))
        if job["mode"] in ("dos","pdos"):
            from dos_coordinates import headers,settings as dos_settings
            dos_settings(job,headers(job,config.parent/job["source"]))
        if "xps_energy" in cfg or "xps_energy" in job and job["mode"]!="peak_track":
            raise ValueError("xps_energy belongs only to the individual XPS peak_track job")
        if job["mode"]=="peak_track":
            from xps_peak_track import AMBIGUOUS, candidate, source_job, settings
            selected=source_job(job,config.parent/job['source'])
            if candidate(selected):
                from xps_energy_provenance import STATE_KEYS
                if (AMBIGUOUS|STATE_KEYS).intersection(cfg):
                    raise ValueError("Bind the source reference and energy operations on the individual XPS job")
                c=settings(selected)
                xps[job["id"]]={"source_state":c["source_state"],"window_basis":c["window_basis"],"nonzero_offsets":any(c["offsets_eV"].values())}
        if job["mode"]=="calibration":
            from calibration_contract import settings as calibration_settings
            calibrations[job["id"]]=calibration_settings(job,cfg)
        if job["mode"] == "xanes_lcf":
            from xanes_lcf_contract import check_location, settings, source_job
            check_location(cfg)
            scope=settings(source_job(job,config.parent/job["source"]))  # same coordinate gate as the solver
            lcf[job["id"]]={k:scope[k] for k in ("source_energy_column","energy_unit","display_axis_unit","requested_window")}
        if job["mode"] in ("eis_fit","drt"):
            from eis_units import UNIT_KEYS, conditions, positional_headers
            if UNIT_KEYS.intersection(cfg):
                raise ValueError('Specify EIS input units on the particular EIS or DRT job, not globally')
            conditions(job, positional_headers(job, config.parent/job['source']))
        if job["mode"] == "rrde":
            from rrde_currents import conditions
            from eis_units import positional_headers
            from rrde_potential import conditions as potential
            headers=positional_headers(job, config.parent/job['source'], technique='RRDE')
            conditions(job, cfg, headers=headers)
            potential(job, cfg, headers=headers)
    declared = [config.parent/p for p in rels]
    if any(Path(x).resolve() not in {f.resolve() for f in declared} for x in supplied):
        raise ValueError('An attached file is not used by the declared analysis jobs')
    return declared, [{'id':j['id'],'mode':j['mode'], **({'waterfall':waterfall} if waterfall else {}), **({'tauc_signal_binding':tauc[j['id']]} if j['id'] in tauc else {}), **({'pointwise_confidence':replicate_levels[j['id']]} if j['id'] in replicate_levels else {}), **({'ft_contract':fourier[j['id']]} if j['id'] in fourier else {}), **({'wt_declaration':wt[j['id']]} if j['id'] in wt else {}), **({'xps_peak_track':xps[j['id']]} if j['id'] in xps else {}), **({'lcf_source':lcf[j['id']]} if j['id'] in lcf else {}), **({'calibration_contract':calibrations[j['id']]} if j['id'] in calibrations else {})} for j in cfg['jobs']]


def peak_fit_summary(jobs, report):
    """Propagate measured rank and existing warnings, never infer experimental resolution."""
    rows = []
    for job in jobs:
        if job['mode'] != 'peaks':
            continue
        result = report[job['id'].lower()]['results']
        area = result['area_identifiability']
        row = {'job': job['id'], 'sampled_area_rank': area['sampled_area_rank'],
               'free_area_directions': area['free_area_directions'],
               'optimizer_rank': result['rank'], 'optimizer_free': result['free']}
        if result.get('warning'):
            row['warning'] = result['warning']
        rows.append(row)
    if rows:
        return {'practical_separation': 'not_assessed', 'jobs': rows, 'job_count': len(rows),
                'warning_count': sum('warning' in row for row in rows)}


def brief_peak_fit(summary):
    """The full handoff lists all fits. Prioritize actual warnings in bounded examples."""
    rows = summary['jobs']
    if len(rows) <= 4:
        return summary
    examples = sorted(rows, key=lambda row: 'warning' not in row)[:4]
    return {**summary, 'jobs': examples, 'additional_jobs': len(rows)-len(examples),
            'additional_warnings': summary['warning_count']-sum('warning' in row for row in examples),
            'details': 'handoff.json lists every job; analysis.json contains detailed fit diagnostics.'}


def prepare(config, destination, frozen, *, request=""):
    """Analyze immutable copies, retaining all derived CSVs and build handoff."""
    from origin_analysis import analyze

    config, destination = Path(config).resolve(), Path(destination)
    if destination.exists() or destination.is_symlink() or destination.suffix:
        raise ValueError('Prepare analysis in a new output directory, not a PPTX, OPJU, or single report file')
    data_only=requested_mode(request)=="xrd_waterfall"
    if data_only and intent(request) is not True:
        raise ValueError("Only the explicitly requested offset table is supported; no partial follow-up")
    tables, jobs = inputs(config,bind_wt=True,request=request)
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
        if data_only:
            # analyze() is the same established numerical engine. Its temporary
            # graph metadata and analysis.json are not part of this delivery.
            job,=jobs;panel,=panels; binding=job["waterfall"];name=job["id"]+".csv"
            offsets=report[job["id"].lower()]["results"]["vertical_offsets"]
            if (panel["source"]!=name or list(offsets)!=binding["series"] or
                    [c["y"] for c in panel["curves"]]!=binding["series"]):
                raise ValueError("Calculated waterfall columns do not match the declared order")
            delivery=stage/"offsets";delivery.mkdir();(out/name).rename(delivery/name)
            receipt={"delivery":"offset_csv_only","table":name,"x_field":binding["x_field"],
                     **({"source_selection":binding["source_selection"]} if "source_selection" in binding else {}),
                     "ordered_offsets":list(offsets.items()),"source_sha256":{p.relative_to(config.parent).as_posix():frozen[p] for p in paths},
                     "table_sha256":_digest(delivery/name),"host_started":False,"figure_created":False,
                     "scientific_scope":WATERFALL_BOUNDARY}
            from cli_runtime import publish_new_directory
            publish_new_directory(delivery,destination)
            return destination/name,receipt
        wt_checks = []
        for job in jobs:
            if job["mode"] in ("dos","pdos"):
                d=report[job["id"].lower()]["results"]["dos_coordinates"]
                job["dos_coordinates"]={k:d[k] for k in ("source_unit","plot_unit","plot_reference","fermi_supplied","fermi_in_source_units","explicit_conversion")}
            if job["mode"] in ("eis_fit","drt"):
                c=report[job["id"].lower()]["results"]["impedance_components"]
                job["eis_components"]={k:c[k] for k in ("source_imaginary","independent_source_sign","nyquist_ordinate","residual_imaginary")}
            if job["mode"]=="mott":
                r=report[job["id"].lower()]["results"];m=r["mott_coordinates"]
                job["mott"]={"x_intercept":r["x_intercept"],"x_intercept_unit":r["x_intercept_unit"],"reference":m["plot_reference"],
                    "extrapolated":r["x_intercept_extrapolated"],"source_form":m["input_form"],"plot_capacitance_basis":m["plot_basis_unit"],"plot_ordinate":m["axes"][1],"frequency_Hz":m["frequency"]["Hz"],
                    "interpretation":"OLS zero crossing only; no physical flat-band or carrier-density estimate"}
            if job["mode"] == "cdl":
                fit = report[job["id"].lower()]["results"]
                contract = fit["cdl_unit_contract"]
                job["cdl"] = {"cdl_F_cm2":fit["cdl_F_cm2"],
                              **{k:contract[k] for k in ("plot_x_unit","plot_y_unit","slope_to_F_cm2","area_basis")}}
                if "ecsa_cm2" in fit:job["cdl"]["ecsa_cm2"] = fit["ecsa_cm2"]
            if requests := report[job['id'].lower()].get('group_requests'):
                job['group_requests'] = requests
            if job["mode"] in ("nmr","chromatogram"):
                result = report[job["id"].lower()]["results"]
                if peak := result.get("integration"):
                    job["peak_windows"] = {"baseline":peak["baseline"],"regions":len(peak["regions"]),
                        "insufficiently_sampled":sum(v["status"]!="sampled" for v in peak["regions"].values()),
                        "quantitation":result.get("quantitation_status","not_requested")}
            if job["mode"] == "correlation_2d":
                axes = report[job["id"].lower()]["results"].get("asynchronous_axes")
                if axes:
                    job["asynchronous_matrix"] = {"panel": job["id"]+"_async",
                        "x_column_argument": axes["x_argument"], "y_row_argument": axes["y_argument"]}
            if job["mode"] == "arrhenius":
                result = report[job["id"].lower()]["results"]
                c = result["arrhenius_conditions"]
                job["arrhenius"] = {"Ea_kJ_mol": result["Ea_kJ_mol"], **{k: c[k] for k in
                    ("input_temperature_unit", "reciprocal_temperature_scale", "rate_logarithm")}}
            if job['mode']=='wt_exafs':
                observed=report[job['id'].lower()]['results']
                source=job.pop('wt_declaration')['source']
                job['wt_grid']={'source':source, **{k:observed[k] for k in (
                    'k_unit','k_unit_basis','r_unit','source_k_column','source_chi_column','requested_k_range','used_k_range',
                    'output_k_range','delta_k','source_samples','input_samples','output_columns',
                    'input_weight','target_weight','applied_weight','resampled','phase_corrected')}}
                if comp := observed.get("comparison"):
                    wt_checks.append({"job":job["id"], "check":"reference_matrix",
                        "status":comp["condition_check"]["status"], "rmse":comp["rmse"], "max_abs_error":comp["max_abs_error"]})
                scale = observed.get("scale", {})
                if check := scale.get("condition_check"):
                    wt_checks.append({"job":job["id"], "check":"scale_group", "status":check["status"],
                                      "normalization":scale["normalization"], "mode":scale["mode"]})
            if job["mode"] == "tga":
                dtg = report[job["id"].lower()]["results"].get("dtg_conditions")
                if dtg:
                    job["dtg"] = {"panel":job["id"]+"_dtg", **{k:dtg[k] for k in
                        ("quantity","coordinate_field","display_x_field","output_mass_unit","output_coordinate_unit")}}
            if job["mode"] == "pr":
                display = report[job["id"].lower()]["results"]["precision_recall_display"]
                bound = [p for p in panels if p["id"] == job["id"]]
                if len(bound) != 1 or bound[0].get("pr_curve") != display:
                    raise ValueError("Origin precision-recall curve lost its display/metric binding")
                job["precision_recall"] = {k:display[k] for k in ("connection","average_precision","curve_area","threshold_count")}
            if job["mode"] == "bet":
                fit = report[job["id"].lower()]["results"]
                read = fit["observed_monolayer"]
                job["bet"] = {"area_status":fit["area_status"], "measured_monolayer":read["status"],
                              "pressure_model":fit["monolayer_pressure"], "pressure_read":read["pressure_read"]}
                if "area_m2_g" in fit:
                    job["bet"]["area_m2_g"] = fit["area_m2_g"]
            if job.pop("xps_peak_track",None):
                result=report[job["id"].lower()]["results"]["xps_comparison"]
                job["xps_comparison"]={"series_count":len(result["series"]), "compare_to":result["compare_to"],
                    "window_basis":result["window_basis"], "nonzero_offsets":any(result["offsets_eV"].values()),
                    "source_state":result["source_state"],"source_reference_label":result["source_reference_label"],
                    "source_reference_eV":result["source_reference_eV"],
                    "spectral_panel":job["id"]+"_spectra" if result["overlay"] else None}
            if job["mode"] == "peaks":
                axis = report[job["id"].lower()]["results"].get("xps_fit_axis")
                if axis:
                    job["xps_fit_axis"] = {k:axis[k] for k in ("quantity","unit","quantity_basis","coordinate_transform")}
            if job["mode"] == "calibration":
                fit = report[job["id"].lower()]["results"]
                job["calibration"]={**job.pop("calibration_contract"),"standard_rows":fit["n"],
                                    "fit_x_range":fit["fit_x_range"],"slope_interval":fit["slope_interval"]}
                if "inverse" in fit:
                    inverse=fit["inverse"]
                    job["calibration"].update(sample_responses=len(inverse),
                        outside_calibration=sum(v["outside_calibration"] for v in inverse.values()),
                        slope_ci_includes_zero=fit["slope_ci_includes_zero"])
        receipt={'analysis':'analysis.json','figure_request':'request.json','jobs':jobs,'panels':[p['id'] for p in panels],
                 'source_sha256':{p.relative_to(config.parent).as_posix():frozen[p.resolve()] for p in paths},
                 'derived_sha256':{f.name:_digest(f) for f in sorted(out.iterdir())},
                 'host_started':False,'figure_created':False,'scientific_scope':'Results follow the supplied jobs, not an independent confirmation of the model or mechanism.'}
        if peak_fits := peak_fit_summary(jobs, report):
            receipt["peak_fit_summary"] = peak_fits
        if wt_checks:
            from collections import Counter
            receipt["wt_condition_summary"] = {"counts":dict(Counter(c["status"] for c in wt_checks)),
                "checks":wt_checks[:8], "additional_checks":max(0,len(wt_checks)-8),
                "scope":"Declared/observed transform conditions only; errors are cell diagnostics. See analysis.json for every job."}
        if any(j["mode"]=="pca" for j in jobs):
            receipt["pca_convention"]="Scores are in each PCA job's derived CSV. components contains the two unrotated principal-axis coefficient vectors in declared feature order, not variable–score correlations; variance_ratio is a fraction, not percent."
        (out/'handoff.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        out.rename(destination)
    return destination/'analysis.json',receipt
