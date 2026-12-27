# SPDX-License-Identifier: MIT
"""One explicitly defined, unphase-corrected EXAFS transform of a previously extracted oscillation."""
import math
from pathlib import Path
import re
import unicodedata

HEADER=r"(?:请)?(?:只|仅)执行这份exafs傅里叶变换配置"
_WINDOW="full_symmetric_hann"
_CONVENTION="negative_2ikR_dk_over_sqrt_pi"
_REQUIRED={"id","mode","source","k","chi","k_unit","input_weight","kweight","k_range","delta_k","window","convention","nfft"}
def requested(text):
    t=''.join(unicodedata.normalize("NFKC",text).lower().split()).replace('−','-').strip('。!')
    num=r"(\d+(?:\.\d+)?)";unit=r"å\^?-1";sep=r"[,;。]"
    m=re.fullmatch(HEADER+sep+r"k为"+num+r"(?:–|-|至)"+num+unit+sep+r"原权重([0-3])、目标权重([1-3])"+sep
                   +r"δk="+num+unit+sep+r"使用全区间hann窗"+sep+r"fft(\d+)点"+sep+r"采用exp\(-2ikr\)和δk/√π"
                   +sep+r"输出派生表和报告"+sep+r"不启动origin",t)
    if not m:return None
    return dict(k_range=[float(m[1]),float(m[2])],input_weight=int(m[3]),kweight=int(m[4]),delta_k=float(m[5]),
                nfft=int(m[6]),window=_WINDOW,convention=_CONVENTION,k_unit="Å^-1")

def settings(job,cfg=None):
    from wt_exafs_contract import normalized,settings as base
    if set(job)!=_REQUIRED or Path(job["source"]).suffix.lower() not in ('.csv','.tsv'):
        raise ValueError("Use a literal extracted k/chi table with explicit units, input/target weights, k_range, measured delta_k, full_symmetric_hann, convention and nfft only")
    if (set(cfg or {}) & ((_REQUIRED-{"id","mode","source","k","chi"})|{"phase_corrected","resample","phase_correction","background","interpolation","window_width"})):
        raise ValueError("Declare Fourier grid, weight and transform convention on the relevant job, not globally")
    # Reuse the existing k-unit, selected-source and range checks, not its legacy implicit defaults.
    common={k:job[k] for k in ("k","chi","k_unit","input_weight","kweight","k_range","delta_k")};base(common)
    heading=normalized(job["k"]).replace(" ","")
    if not re.fullmatch(r"k(?:\((?:å\^?-1|1/å)\)|\[(?:å\^?-1|1/å)\])",heading):
        raise ValueError("Bind a measured wavevector header k (Å^-1); no energy or phase conversion")
    sig=normalized(job["chi"]).replace(" ","").replace("χ","chi")
    match=re.fullmatch(r"(?:(k)(?:\^?([123]))?(?:\*|·)?)?chi\(k\)",sig)
    if (not match or type(job["input_weight"])!=int or int(match[2] or (1 if match[1] else 0))!=job["input_weight"]
            or type(job["kweight"])!=int or not 1<=job["kweight"]<=3 or job["input_weight"]>job["kweight"]):
        raise ValueError("Bind literal χ(k) or k^n·χ(k) and its actual input weight; no double weighting, removal, μ(E), fit or automatic background")
    if (job["window"]!=_WINDOW or job["convention"]!=_CONVENTION or type(job["nfft"])!=int or not 16<=job["nfft"]<=65536):
        raise ValueError("Unsupported Fourier sign, normalization, window or FFT length; never substitute a host preset")
    return {**{k:job[k] for k in ("delta_k","window","convention","nfft","k_range","input_weight","kweight")},"k_unit":"Å^-1"}

def transform(job,col,graph):
    import numpy as np
    s=settings(job);k=col(job["k"]);y=col(job["chi"]);dk=s["delta_k"]
    if not 16<=len(k)<=65536 or k[0]<0 or len(y)!=len(k) or not np.isfinite(k).all() or not np.isfinite(y).all() or not np.all(np.diff(k)>0):
        raise ValueError("Use finite increasing observed k in source order and the corresponding extracted signal")
    err=k-(k[0]+dk*np.arange(len(k)))
    if np.max(np.abs(err))>dk*1e-8:raise ValueError("The stated uniform source grid disagrees; do not resample or bridge missing intervals")
    indices=[]
    for edge in s["k_range"]:
        hits=np.flatnonzero(np.abs(k-edge)<=min(1e-10,dk*1e-8))
        if len(hits)!=1:raise ValueError("Each k window boundary must match one observed sample")
        indices.append(int(hits[0]))
    i,j=indices;x=k[i:j+1];v=y[i:j+1];n=len(x);nfft=s["nfft"]
    if not 16<=n<=nfft:raise ValueError("FFT length must not truncate the selected 16 or more observations")
    with np.errstate(over="ignore",invalid="ignore",under="ignore",divide="ignore"):
        signal=v*x**(s["kweight"]-s["input_weight"]);w=np.hanning(n);R=(np.pi*np.arange(nfft//2+1)/nfft)/dk
        ft=(dk/math.sqrt(math.pi))*np.fft.rfft(signal*w,n=nfft)*np.exp(-2j*x[0]*R)
    if (not np.isfinite(R).all() or not np.isfinite(ft).all() or np.any((v!=0)&(x!=0)&(signal==0))
            or np.any(signal[1:-1]!=0) and not np.any(ft)):
        raise ValueError("Unrepresentable Fourier coordinates or amplitudes; review the source units")
    graph("_k",["k (Å⁻¹)",f"k^{s['kweight']} χ(k) (weighted scale)"],x,{"Weighted signal":signal,"Windowed signal":signal*w})
    graph("_R",["Uncorrected R (Å)","FT amplitude (weighted scale × Å⁻¹)"],R,{"Magnitude":abs(ft),"Real":ft.real,"Imaginary":ft.imag})
    return {**s,"source_samples":len(k),"selected_samples":n,"source_rows_1based":[i+1,j+1],"used_k_range":[float(x[0]),float(x[-1])],
            "additional_weight":s["kweight"]-s["input_weight"],"max_grid_residual":float(max(abs(err))),"R_bin_angstrom":math.pi/(nfft*dk),
            "equation":"F(R)=dk/sqrt(pi) sum Hann(k) k^w chi(k) exp(-2 i k R); absolute observed k, no coherent-gain normalization.",
            "phase_corrected":False,"resampled":False,"scope":"The two endpoint observations have zero weight in a symmetric full-interval Hann. Zero padding changes the R grid, not physical resolution. R peaks are not bond lengths; no fit, E0 or species inference."}
