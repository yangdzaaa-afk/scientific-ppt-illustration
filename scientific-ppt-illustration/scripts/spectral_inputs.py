"""Unit and new-output contracts shared by the spectrum entry points."""
import re
import unicodedata
from pathlib import Path


def scan_worksheet(book, name=None):
    """A workbook's tab order and active view are not specimen identifiers."""
    if name is None:
        if len(book.sheetnames) != 1:
            raise ValueError("多工作表不能默认选择当前或首个工作表；请指定精确工作表，或提供只含目标扫描的单表副本。")
        name = book.sheetnames[0]
    if not isinstance(name, str) or not name or name not in book.sheetnames:
        raise ValueError(f"Unknown worksheet {name!r}")
    sheet = book[name]
    if not hasattr(sheet, "iter_rows"):
        raise ValueError(f"{name!r} is not a numeric worksheet")
    return sheet


def _axis_key(header):
    return re.sub(r"[\s_()\[\]/-]", "", unicodedata.normalize("NFKC", str(header)).casefold())


def decimal_energy(value, decade=0):
    """Exact decimal eV/keV shift, independent of the Decimal context precision."""
    from decimal import Decimal
    number = Decimal(str(value))
    if not decade or not number.is_finite():
        return number
    sign, digits, exponent = number.as_tuple()
    return Decimal((sign, digits, exponent + decade))


def energy_coordinate(value, decade=0):
    """Round a source or request coordinate only after converting its original unit."""
    return float(decimal_energy(value, decade)) if decade else float(value)


def energy_scale(header):
    """Return the factor to eV for explicit energy axes; X/energy are conventional eV."""
    key = _axis_key(header)
    if key in {"x", "e", "energy", "photonenergy", "energyaxis", "能量", "光子能量"}:
        return 1.0
    match = re.fullmatch(r"(?:energy|photonenergy|incidentenergy|bindingenergy|e|能量|光子能量|结合能)?(kev|ev)", key)
    if not match:
        raise ValueError(f"Expected an energy axis in eV or keV, not {header!r}; declare the column unit")
    return 1000.0 if match[1] == "kev" else 1.0


# Tauc converts wavelength [nm] to photon energy [eV]. Reject conflicting
# named coordinates, without guessing units from magnitudes or changing rows.
_TAUC_UNITS = re.compile(r"(?<![a-z0-9])(?:[fpnumkgtμ]?ev|electron[ -]?volts?|[kmμunp]?m|"
                         r"(?:nano|micro|milli|pico|kilo)?met(?:er|re)s?|å|ångströms?|angstroms?|"
                         r"(?:[kmgt]?hz)|(?:k?j|joules?)|cm|nm|微米|纳米|埃)(?![a-z0-9])",re.I)
_WAVELENGTH = re.compile(r"wave\s*length|波长|λ")
_ENERGY = re.compile(r"(?<![a-z])(?:photon\s*)?energy(?![a-z])|光子能量|能量")
_INVERSE = re.compile(r"wave\s*number|frequency|波数|频率|(?:1|2π)\s*/\s*(?:[a-zμ]*m|λ)|(?:cm|nm|μm|m|å)\s*(?:\^\s*\{?\s*)?-\s*1")
def check_tauc_coordinate(label, *, output=False):
    if not isinstance(label,str) or not label.strip():raise ValueError("Tauc needs a named source coordinate and output X axis")
    text=unicodedata.normalize('NFKC',label).casefold().replace('_',' ').replace('−','-')
    expected="output photon energy in eV" if output else "input wavelength in nm"
    allowed={'ev','electronvolt','electronvolts'} if output else {'nm','nanometer','nanometers','nanometre','nanometres','纳米'}
    units={w.replace(' ','').replace('-','') for w in _TAUC_UNITS.findall(text)}
    if (_INVERSE.search(text) or (_WAVELENGTH if output else _ENERGY).search(text) or units-allowed):
        raise ValueError(f"Tauc expects {expected}, not {label!r}. Convert and identify the coordinate explicitly.")
    # If the quantity is spelled out and an otherwise unknown bracketed
    # unit is given, do not allow the field name to conceal that unit.
    if (_ENERGY if output else _WAVELENGTH).search(text):
        for unit in re.findall(r'[(\[]([^()\[\]]+)[)\]]',text):
            if unit.replace(' ','').replace('-','') not in allowed:
                raise ValueError(f"Confirm {expected}; unrecognized or composite unit in {label!r}")


def tauc_inputs(job, path=None):
    field=job["wavelength_nm"];alpha=job["alpha"];cols=job.get("columns",{});axes=job.get("axes")
    check_tauc_coordinate(field)
    if not isinstance(axes,list) or len(axes)!=2:raise ValueError("Tauc needs two declared axis titles")
    check_tauc_coordinate(axes[0],output=True)
    projected=cols if isinstance(cols,dict) else {}
    if path is not None and path.suffix.lower()==".xlsx" and "columns" in job:
        from eis_units import positional_headers
        headers=positional_headers(job,path,technique="Tauc")
        if headers is None:raise ValueError("Specify the actual Tauc worksheet header_row for positional wavelength data")
        check_tauc_coordinate(headers.get(field))
    elif isinstance(projected.get(field),str):check_tauc_coordinate(projected[field])
    signal=projected.get(alpha,alpha)
    return [Path(job["source"]).as_posix() if job.get("source") else None,job.get("sheet"),job.get("rows"),
            signal.strip() if isinstance(signal,str) else signal]


def check_twotheta(header, *, require_explicit=False):
    """Q, d-spacing, theta and radian data are not 2theta in degrees."""
    key = _axis_key(header)
    if require_explicit:
        if re.fullmatch(r"(?:2[ _-]*(?:theta|θ)|two[ _-]*theta|tth|两倍衍射角)[ _/]*(?:degrees?|deg|°|度)",
                        re.sub(r"[()\[\]]", " ", unicodedata.normalize("NFKC", header).casefold()).strip()):
            return
        raise ValueError(f"Candidate hkl comparison requires an explicit 2θ coordinate in degrees; got {header.strip()!r}. "
                         "An unspecified angle or unit is not a measured 2θ (deg) axis.")
    if re.fullmatch(r"(?:2theta|twotheta|2θ|tth|angle|diffractionangle|衍射角|两倍衍射角|x)(?:degree[s]?|deg|°|度)?", key):
        return
    raise ValueError(f"Expected 2θ (2theta in degrees); got {header!r}. Convert Q, d-spacing or other axes explicitly.")


# An intensity unit alone cannot distinguish a Rietveld observation from its
# fit or residual. Match quantity roles, not sample names or the curve shape.
_MODEL = r"(?:calc(?:ulated)?|fit(?:ted)?|model(?:led|ed)?|simulated|theoretical|residual|difference)"
_SIGNAL = r"(?:intensit(?:y|ies)|counts?|cps|profiles?|patterns?|spectr(?:um|a)|curves?)"
_XRD_OTHER = re.compile(
    r"(?<![A-Za-z0-9])(?:[yi]\s*[_ (.-]?\s*(?:cal(?:c(?:ulated)?)?|fit(?:ted)?|diff|resid(?:ual)?)\)?(?![A-Za-z0-9])"
    rf"|{_MODEL}[ -]+(?:(?:relative|powder|xrd|diffraction)[ -]+){{0,2}}{_SIGNAL}\b"
    rf"|{_MODEL}\s*[(\[]\s*(?:counts?|cps)\s*[])]"
    rf"|{_SIGNAL}\s*(?:[(:=]\s*|[ -]+){_MODEL}\b)"
    r"|(?:计算|拟合|模拟|理论)(?:衍射)?(?:相对)?(?:强度|计数|图谱|曲线)"
    r"|(?:差值|残差)(?:强度|计数|图谱|曲线)", re.I)


def check_xrd_observation(header, *, require_named=False):
    """Refuse explicit fit/model/difference channels in routes that promise a measured scan."""
    label = str(header).strip().replace("_", " ").translate(str.maketrans("‐‑–−", "----"))
    for tag in _XRD_OTHER.finditer(label):
        if re.search(r"(?:\bnot(?: a)?|\bnon|未经|非|未)[ -]*$", label[:tag.start()], re.I):
            continue
        raise ValueError(f"Expected the observed XRD intensity, not the declared model/fit/residual channel {header!r}; "
                         "supply the measured scan, not a calculated reference pattern.")
    if require_named and not (re.search(r"intens|counts?|cps|强度|计数", label, re.I) or label == "I"):
        raise ValueError("Second column must explicitly identify measured intensity/counts, not another coordinate")


def new_output(path, *inputs):
    target = Path(path)
    if any(source is not None and target.resolve() == Path(source).resolve() for source in inputs):
        raise ValueError(f"Output aliases an input or another destination: {target}")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Use a new output path: {target}")
    return target
