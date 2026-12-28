# SPDX-License-Identifier: MIT
"""One explicitly selected transmission trace on its archived energy grid."""
import re
import unicodedata
from pathlib import Path

HELP='One XDI/1.x scan, one explicit ln(i0/itrans) sample trace or stored mutrans column, one new native PPTX. No energy alignment, normalization, peak fit, reference substitution or Origin host.'
def request(text):
    if not isinstance(text,str) or len(text)>600:return None
    q=unicodedata.normalize('NFKC',text).strip().lower().rstrip('.。')
    signal=r'ln\(i0/itrans\)|mutrans'
    zh=re.fullmatch(r'(?:请)?(?:只)?(?:把|将)(?:这份|所附的?|该)?xdi(?:文件)?(?:中的?|的)?(?:样品)?(?:透射谱|透射信号|透射曲线|记录的?|已记录的?)?('+signal+r')?(?:列|曲线|谱线)?(?:画成|绘制为|制成|输出为|做成)(?:一页|一张)?(?:原生可编辑的?|可编辑的?原生|原生的?|可编辑的?)pptx?(?:[,，]保留原始的?(?:光子)?能量)?',q.replace(' ',''))
    if zh:return zh[1] or 'missing_channel'
    en=re.fullmatch(r'(?:please )?(?:plot|draw|export) (?:the |this )?(?:archived |stored )?xdi (?:sample )?(?:transmission (?:spectrum |trace )?)?('+signal+r')?(?: column| curve| trace)? (?:as|in|to) (?:an? )?(?:native editable|editable native|native|editable) (?:pptx?|powerpoint)(?: (?:slide|chart))?',q)
    return (en[1] or 'missing_channel') if en else None

def _read(path,mode):
    import numpy as np
    from xdi_transmission import source_table
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=2_000_000:raise ValueError('Use a bounded original XDI (up to 2 MB)')
    with path.open('rb') as stream:raw=stream.read(2_000_001)
    if len(raw)>2_000_000:raise ValueError('XDI scan exceeds native chart input budget')
    table,_=source_table(path,mode,source_bytes=raw)
    x,y=map(np.asarray,table['columns']); n=len(x);d=np.diff(x)
    if not 5<=n<=10000 or not np.isfinite(x).all() or not np.isfinite(y).all() or np.min(x)<=0 or not (np.all(d>0) or np.all(d<0)):
        raise ValueError('Need 5–10,000 finite samples on a positive, strictly monotone archived energy grid; no sorting or point deletion')
    b=table['xdi_binding'];decl=b['columns']
    if len(decl)>48 or any(len(c['label'])>64 or len(c['unit'] or '')>32 for c in decl) or any(len(v)>128 for v in b['metadata'].values()):raise ValueError('Review unusually large column/header declarations before charting')
    unit=decl[b['selected_columns'][0]-1]['unit'];ylab='ln(I0/Itrans)' if mode=='ln(i0/itrans)' else 'mutrans ('+(unit or 'unit unreported')+')'
    return {**b,'mode':'xdi_single_transmission','file':path.name,'points':n,'x_first':float(x[0]),'x_last':float(x[-1]),
            'x_label':'Photon energy ('+b['source_energy_unit']+')','y_label':ylab,
            'row_scope':'All complete stored rows in original order. XDI has no universal acquisition row-count footer; a missing complete tail cannot be certified.'},np.column_stack([x,y])

def inspect(text,paths):
    mode=request(text)
    if mode not in ('ln(i0/itrans)','mutrans') or len(paths)!=1 or Path(paths[0]).suffix.lower()!='.xdi':return {},HELP
    try:return _read(Path(paths[0]),mode)[0],None
    except (OSError,ValueError,IndexError,OverflowError) as exc:return {},str(exc)

def build(text,frozen,dest,expected):
    from tabular_slide import build_sampled_line
    mode=request(text)
    if mode not in ('ln(i0/itrans)','mutrans') or len(frozen)!=1 or dest.suffix.lower()!='.pptx' or dest.exists() or dest.is_symlink():raise ValueError(HELP)
    path=next(iter(frozen))
    if path.suffix.lower()!='.xdi':raise ValueError(HELP)
    info,rows=_read(path,mode)
    if info!=expected or info['source_sha256']!=frozen[path]:raise ValueError('Bound XDI channels or the original scan changed')
    return build_sampled_line(path,frozen[path],dest,info,rows,title='XDI transmission spectrum',chart_name='XDI transmission spectrum',mode=info['mode'])
