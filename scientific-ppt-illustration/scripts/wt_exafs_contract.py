# SPDX-License-Identifier: MIT
"""Source-grid contract for the existing (magnitude-only) EXAFS wavelet kernels."""
import math
import re
import unicodedata

# Reader and panel options already handled by origin_analysis. Scientific parameters
# not consumed here must not silently reappear in the report as if executed.
_FIELDS = set("""
    id mode source k chi kernel width order input_weight kweight r_grid output_columns
    k_range k_unit delta_k phase_corrected axes reference_matrix delimiter encoding header_row sheet columns rows missing
    tick_direction minor_ticks max_ticks symbol_pt tick_length_pt text_bold legend_pt major_tick_pt minor_tick_pt
    colors levels level_minors color_scale palette quantity unit
""".split())
_GRID_FIELDS = {"k_range", "k_unit", "delta_k", "dk", "kmin", "kmax", "r_grid", "kweight", "input_weight",
                "k_window", "k_min", "k_max", "window", "k_units", "phase_corrected", "phase_correction", "output_columns"}

def location(config):
    if bad := sorted(set(config) & _GRID_FIELDS):
        raise ValueError(f"Move WT grid/weight parameters {bad} inside the relevant wt_exafs job")

def normalized(value):
    return unicodedata.normalize("NFKC",value).casefold().replace("−","-").replace("Å","å").replace("ångström","angstrom").replace("ångstrom","angstrom")

def check_axis(label, reciprocal):
    """An arbitrary legacy label isn't a unit claim. Reject contradictory explicit physical units."""
    if not isinstance(label,str):return
    text=normalized(label)
    # A recognized length is either reciprocal or direct; recognize nm independently
    # of whether a separate job unit was declared, including a projected source header.
    if re.search(r"(?<![a-z])(?:nm|pm|cm|mm|ev|kev|hz|bohr|meters?|metres?|nanometers?|nanometres?)(?![a-z])",text) or re.search(r"1\s*/\s*m\b|(?<![a-z])m\s*(?:\^|-)\s*[({]?-?\d|[(/\[]\s*m\s*(?:[)\]]|$)",text):
        raise ValueError("EXAFS WT requires k in inverse angstroms and R in angstroms; no implicit unit conversion")
    if re.search(r"1\s*/\s*(?:å|angstroms?|a)\s*\^?\s*[({]?\s*[-+]?\d", text):
        raise ValueError("Use a simple inverse-length unit 1/Å or Å^-1, not an additional denominator power")
    if re.search(r"(?:å|angstroms?|(?<![a-z])a)\s*\^?\s*[({]?\s*[-+]?\d",text) and not _inverse_in(text):
        raise ValueError("EXAFS WT axes must be k in Å^-1 and uncorrected R in Å")
    length = re.search(r"(?<![a-z])(?:å|angstroms?|a)(?![a-z])",text)
    # "channel A (repeat 2)" is not an angstrom claim. ASCII A is a unit
    # only in an actual unit slot or reciprocal expression, not near unrelated punctuation.
    if length and (length[0]!="a" or _inverse_in(text) or re.search(r"[(/\[]\s*a\s*(?:[)\]]|$)",text)):
        if _inverse_in(text) != reciprocal:
            raise ValueError("Conflicting EXAFS k/R coordinate units (k: Å^-1, R: Å)")

def _inverse_in(text):
    return bool(re.search(r"(?:1\s*/\s*(?:å|angstroms?|a)\b|(?:å|angstroms?|a)\s*\^?\s*[({]?\s*-1(?![\w.])\s*[)}]?)",text))

def settings(job):
    if bad := sorted(set(job)-_FIELDS):
        raise ValueError(f"Unsupported WT options {bad}; use k_range, k_unit, delta_k and r_grid; no resampling, taper or phase correction")
    if not all(isinstance(job.get(k),str) and job[k].strip() for k in ('k','chi')) or job['k']==job['chi']:
        raise ValueError("WT requires distinct explicit k and chi signal columns")
    cols=job.get('columns')
    def original(key):
        if isinstance(cols,dict):return cols.get(job[key],job[key])
        return job[key]
    kcol,signal=original('k'),original('chi')
    if job.get("phase_corrected",False) is not False:
        raise ValueError("WT returns uncorrected magnitude; no phase correction is available")
    if isinstance(signal,str):
        sig=normalized(signal).replace(" ","").replace("χ","chi")
        header_weight=re.fullmatch(r"chik([123])",sig) or re.fullmatch(r"k\^?([123])(?:\*|·)?chi(?:\(k\))?",sig)
        if header_weight and job.get("input_weight",0)!=int(header_weight[1]):
            raise ValueError("The weighted chi column label conflicts with input_weight; declare its actual existing weight")
    if kcol==signal:raise ValueError("WT k and chi must reference different source columns")
    for label in (kcol, job['k']):check_axis(label,True)
    if 'axes' in job:
        if not isinstance(job['axes'],list) or len(job['axes'])!=2 or not all(isinstance(t,str) for t in job['axes']):
            raise ValueError("Specify exactly two WT k/R display-axis labels")
        check_axis(job['axes'][0],True);check_axis(job['axes'][1],False)
        title = normalized(job['axes'][1]).replace("not phase-corrected","").replace("not phase corrected","")
        title=re.sub(r"未(?:经|作|做|进行)?相位校正|不(?:作|做|进行)相位校正","",title)
        if re.search(r"phase[- ]corrected|相位(?:已)?校正",title):
            raise ValueError("WT plots uncorrected R, not a phase-corrected distance")
    if 'k_unit' in job:
        unit=job['k_unit']
        if not isinstance(unit,str) or not re.fullmatch(r"(?:1/(?:å|a|angstroms?)|(?:å|a|angstroms?)\^?(?:-1|\{-1\}|\(-1\))|inverseangstroms?)",normalized(unit).replace(' ','')):
            raise ValueError("WT k_unit must be Å^-1; convert source coordinates and any weighted signal explicitly")
    window=job.get('k_range')
    if 'k_range' in job and (not isinstance(window,list) or len(window)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in window) or not 0<=window[0]<window[1]):
        raise ValueError("k_range must contain two increasing finite nonnegative bounds in Å^-1")
    delta=job.get('delta_k')
    if 'delta_k' in job and (type(delta) not in (int,float) or not math.isfinite(delta) or delta<=0):
        raise ValueError("delta_k is a positive actual uniform source spacing, not a requested resampling step")
    basis = ("explicit job.k_unit" if "k_unit" in job else
             "required Demeter header" if re.search(r"\.chik[123]$",str(job.get("source","")),re.I) else
             "source column label" if isinstance(kcol,str) and _inverse_in(normalized(kcol)) else
             "legacy input convention; source unit not independently established")
    return dict(k_unit_basis=basis,k_column=job['k'],chi_column=job['chi'],source_k_column=kcol,source_chi_column=signal,
                k_unit='Å^-1',r_unit='Å',requested_k_range=window,declared_delta_k=delta)


# Conditions of the matrix calculation, not externally inferred beamline/chi preparation.
def executed_conditions(result):
    return {**{k:result[k] for k in ("used_k_range", "input_samples", "delta_k", "input_weight",
                                      "resampled", "phase_corrected")},
            "window":"none", "normalization":"none"}


def condition_check(actual, declared):
    """Do not derive a reference's input limits from its cropped display extent."""
    if not isinstance(declared, dict):
        raise ValueError("reference_matrix.conditions must be an object; omit unknown conditions")
    if extras := sorted(set(declared) - set(actual)):
        raise ValueError(f"Unsupported reference_matrix.conditions {extras}; no processing operation was inferred")
    fields, missing = {}, []
    finite = lambda x: type(x) in (int, float) and math.isfinite(x)
    for key, current in actual.items():
        other = declared.get(key)
        if other is None:
            missing.append(key)
            continue
        if key == "used_k_range":
            if not (isinstance(other, list) and len(other)==2 and all(finite(x) for x in other)
                    and 0 <= other[0] < other[1]):
                raise ValueError("Reference used_k_range requires two finite increasing included bounds")
            # Fixed tolerance in reciprocal angstroms, not proportional to the absolute k offset.
            same = all(math.isclose(a,b,rel_tol=0,abs_tol=1e-9) for a,b in zip(current,other))
        elif key == "delta_k":
            if not finite(other) or other <= 0:
                raise ValueError("Reference delta_k must be a finite positive measured spacing")
            same = math.isclose(current,other,rel_tol=1e-6,abs_tol=1e-12)
        elif key in {"input_samples", "input_weight"}:
            if type(other) is not int or not (other>=2 if key=="input_samples" else 0<=other<=3):
                raise ValueError(f"Invalid declared reference {key}")
            same = current == other
        elif key in {"resampled", "phase_corrected"}:
            if type(other) is not bool:
                raise ValueError(f"Declare reference {key} as a boolean or omit it")
            same = current == other
        else:
            if not isinstance(other,str) or not other.strip():
                raise ValueError(f"Declare reference {key} as a nonempty string or omit it")
            if other.strip().casefold() in {"unknown", "unspecified", "unverified"}:
                missing.append(key)
                continue
            same = current == other.strip().casefold()
        if not same:
            fields[key] = {"actual":current, "declared":other}
    return {"status": "conflict" if fields else "unverified" if missing else "matched",
            "differing":fields, "missing":missing}
