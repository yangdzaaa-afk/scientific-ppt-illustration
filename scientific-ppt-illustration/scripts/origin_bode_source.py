# SPDX-License-Identifier: MIT
"""Bound one *prepared* magnitude trace to the existing native Origin writer."""
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

HELP="One figures JSON: one Bode magnitude panel with explicit named linear frequency (Hz) and total |Z| (Ω) columns in one local CSV/TSV."
BOUNDARY="Only the supplied frequency and impedance magnitude; no component conversion, fitting, phase panel or OLE. Native OPJU needs a licensed Windows Origin host."
FIELDS={'id','source','technique','curves','axes','x_unit','y_unit','x_scale','y_scale','kind'}
def request(t):
    """Affirmative, complete single-output instructions only. Do not search for Bode as a keyword."""
    q=' '.join(t.strip().rstrip('.。').lower().split())
    if 'bode' not in q and '波特' not in q:return False
    mag=r'(?:bode|波特)(?:幅值|模值|幅频|模量|magnitude)(?:图|曲线)?'
    compact=q.replace(' ','')
    zh=(r'(?:请)?(?:按(?:照)?(?:这份|所附|已审定的?)?(?:figures)?配置[,，]?)?(?:用|使用|在)origin(?:pro)?(?:中)?(?:绘制|绘出|画出|画|生成|制作)'+mag+
        r'[,，;；]?(?:并)?(?:输出|保存为|另存为|生成|保存成)(?:可编辑的?)?(?:原生)?(?:的)?opju(?:工程|文件|项目)?')
    en=(r'(?:please )?(?:(?:create|build|save) (?:an? )?(?:editable )?(?:native )?origin (?:project|opju) from (?:this|the|the reviewed|the supplied) bode magnitude (?:figure )?(?:specification|config(?:uration)?)|'
        r'(?:plot|draw|make|create) (?:an? |the )?bode magnitude (?:plot|curve|graph) in origin(?:pro)?[,;]? (?:and )?(?:save|export|output)(?: it)? (?:as |to )?(?:an? )?(?:editable )?(?:native )?(?:origin )?opju(?: file| project)?)')
    return bool(re.fullmatch(zh,compact) or re.fullmatch(en,q))

def _read(p,limit):
    if p.is_symlink() or not p.is_file():raise ValueError(HELP)
    with p.open('rb') as f:data=f.read(limit+1)
    if len(data)>limit:raise ValueError("Bode source exceeds the review size limit")
    return data

def _one(seq):
    if not isinstance(seq,list) or len(seq)!=1 or not isinstance(seq[0],dict):raise ValueError(HELP)
    return seq[0]

def _label(t,role):
    from eis_units import _header_unit,_norm,_END
    want='Hz' if role=='frequency' else 'Ω'
    if not isinstance(t,str) or _header_unit(t,role)!=want:raise ValueError(f"Bode needs a confirmed {role} header and axis in {want}: {t!r}")
    text=_norm(t);end=_END.search(text)
    stem=text[:end.start()].strip() if end else ''
    names=(r'f|freq\.?|frequency|频率' if role=='frequency' else r'\|\s*z\s*\||zmod|zmag|abs\(z\)|mod\(z\)|impedance magnitude|阻抗幅值|阻抗模值|阻抗模量')
    if not re.fullmatch(names,stem,re.I):raise ValueError(f"Bode {role} is not an unambiguous measured column: {t!r}")

def bind(config):
    from reference_anchor_move import _unique
    from polarization_sources import _local
    from origin_profiles import prepare_profiles
    from origin_native import table
    from origin_curves import validate_scales
    from copy import deepcopy
    import numpy as np
    path=Path(config);raw=_read(path,256*1024);cfg=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_unique)
    if not isinstance(cfg,dict) or set(cfg)!={'figures'}:raise ValueError(HELP)
    sh=_one(cfg['figures'])
    if set(sh)!={'panels'}:raise ValueError(HELP)
    p=_one(sh['panels'])
    if set(p)-FIELDS or not isinstance(p.get('id'),str) or not re.fullmatch(r'[\w-]{1,64}',p['id']):raise ValueError(HELP)
    if str(p.get('technique','')).casefold()!='bode magnitude' or p.get('x_unit')!='frequencyValues' or p.get('y_unit')!='ohm':raise ValueError(HELP)
    if p.get('kind','line') not in ('line','scatter','line_symbol') or p.get('x_scale','log10')!='log10' or p.get('y_scale','linear') not in ('linear','log10'):raise ValueError("Use supplied positive linear Hz, log10 X and an explicit compatible magnitude scale")
    axes=p.get('axes');c=_one(p.get('curves'))
    if set(c)!={'x','y'} or not isinstance(axes,list) or len(axes)!=2:raise ValueError(HELP)
    for label,role in [(c['x'],'frequency'),(axes[0],'frequency'),(c['y'],'magnitude'),(axes[1],'magnitude')]:_label(label,role)
    rel=p.get('source')
    if not isinstance(rel,str) or Path(rel).name!=rel:raise ValueError(HELP)
    src=_local(path.parent,rel,{'.csv','.tsv'});data=_read(src,2*1024**2);digest=lambda b: hashlib.sha256(b).hexdigest()
    checked=deepcopy(cfg);prepare_profiles(checked,{});panel=checked['figures'][0]['panels'][0]
    _,values=table(src,panel);validate_scales(values,panel['column_map'],panel)
    if not 2<=len(values)<=10000 or values.shape[1]!=2 or not np.isfinite(values).all() or np.min(values[:,0])<=0 or np.min(values[:,1])<0:raise ValueError("Bode needs 2–10,000 finite measured pairs, positive frequency and nonnegative magnitude")
    if _read(src,2*1024**2)!=data or _read(path,256*1024)!=raw:raise ValueError("Bode figure/table changed during preparation")
    return src,{'source_sha256':digest(raw),'table':rel,'table_sha256':digest(data),'panel_id':p['id'],'source_columns':[c['x'],c['y']],
                'axes':axes,'axis_scales':[panel['x_scale'],panel.get('y_scale','linear')],'rows':len(values),
                'numbers_sha256':digest(values.astype('<f8').tobytes()),'first_xy':values[0].tolist(),'last_xy':values[-1].tolist(),
                'status':'bound_not_executed'}

def build(source,target,wanted,frozen):
    from workflow_actions import _origin_build
    root=Path(source).parent; src=root/wanted['table']
    if set(frozen)!={source,src} or frozen.get(source)!=wanted['source_sha256'] or frozen.get(src)!=wanted['table_sha256']:raise ValueError("Bode source bindings changed")
    # Freeze the exact verified bytes for the registered host writer. It opens the
    # table again via the relative source in this configuration, not the live original.
    with TemporaryDirectory() as tmp:
        cfg=Path(tmp)/'bound.json';cfg.write_bytes(_read(source,256*1024));(cfg.parent/src.name).write_bytes(_read(src,2*1024**2))
        _,actual=bind(cfg)
        if actual!=wanted:raise ValueError("Bode source/configuration changed before native build")
        import sys
        if sys.platform!='win32':raise ValueError("Native Bode OPJU requires Windows and licensed Origin; the host was not run")
        return _origin_build(cfg,target)
