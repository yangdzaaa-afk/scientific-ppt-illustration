# SPDX-License-Identifier: MIT
"""Small XDI 1.x single-energy-scan adapter, not a full XDI validator or EXAFS processor.

Header contract: https://github.com/XraySpectroscopy/XAS-Data-Interchange/blob/master/specification/spec.md
Retain the frozen original; bind only declared channels, never guess from array order.
"""
from hashlib import sha256
from pathlib import Path
import re

HELP = "XDI 含采集通道而非默认吸收列。请明确使用透射 ln(i0/itrans) 或读取已记录的 mutrans、mufluor 列；不按列号猜。"
MODES = {"ln(i0/itrans)", "mutrans", "mufluor"}


def _monitor_unit(words):
    if not words:
        return None  # Both missing can still describe standard XDI intensity channels.
    unit=words[0].replace("µ","u").replace("μ","u")
    if re.fullmatch(r"(?:[fpnumkM]?A|[numkM]?V)",unit):
        return unit  # 'mA' and 'MA' are not the same scale.
    aliases={"counts":"counts","count":"counts","counts/s":"cps","count/s":"cps","cps":"cps",
             "a.u.":"a.u.","arb.":"a.u.","au":"a.u."}
    if unit.casefold() in aliases:
        return aliases[unit.casefold()]
    raise ValueError("Confirm or convert unrecognized XDI monitor units before a ratio")


def source_table(path, mode, declared_unit=None, *, source_bytes=None):
    import numpy as np
    from route_support import _table_from_rows
    from spectral_inputs import energy_scale
    if mode not in MODES:
        raise ValueError(HELP)
    path = Path(path)
    raw = path.read_bytes() if source_bytes is None else source_bytes
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        raise ValueError("Expected an uncompressed UTF-8/ASCII XDI scan") from None
    version = lines and re.fullmatch(r"\s*#\s*XDI/(1\.\d+(?:\.\d+)?)(?:\s+.*)?", lines[0], re.I)
    if not version:
        raise ValueError("Expected a single XDI/1.x scan, not a filename-based guess")
    columns = {}
    fields = {}
    in_comments = False
    for n, line in enumerate(lines[1:], 1):
        content = line.strip()
        if not content.startswith("#"):
            raise ValueError("Missing XDI header separator")
        body = content[1:].strip()
        if re.fullmatch("-{3,}", body):
            break
        if re.fullmatch("/{3,}", body):
            in_comments = True
        if in_comments:
            continue
        tag, sep, value = body.partition(":")
        if not sep:
            continue
        tag = tag.strip().casefold()
        if (match := re.fullmatch(r"column\.([1-9]\d*)", tag)):
            index = int(match[1])
            declaration = value.split("||", 1)[0].split()
            if not 1 <= len(declaration) <= 2:
                raise ValueError("Expected a single XDI column label and optional unit")
            if index in columns and columns[index] != declaration:
                raise ValueError("Conflicting XDI Column declarations, specify a reconciled single scan")
            columns[index] = declaration
        elif tag in {"element.symbol","element.edge","mono.d_spacing","facility.name","beamline.name","scan.start_time"}:
            value=value.strip()
            if tag in {"element.symbol","element.edge"} and tag in fields and fields[tag].casefold()!=value.casefold():
                raise ValueError(f"Conflicting XDI {tag}: {fields[tag]!r} and {value!r}; confirm identity before interpreting the scan")
            fields[tag] = value
    else:
        raise ValueError("Missing XDI header separator")
    if not fields.get("element.edge") or not fields.get("element.symbol"):
        raise ValueError("XDI scan requires Element.symbol and Element.edge; do not infer from the filename")
    if sorted(columns) != list(range(1,len(columns)+1)) or not columns:
        raise ValueError("Expected a contiguous explicit Column.N declaration for every XDI array")
    declarations = [columns[i] for i in range(1,len(columns)+1)]
    names = [c[0].casefold() for c in declarations]
    if len(set(names)) != len(names):
        raise ValueError("Choose unique XDI channel names before reading")
    if names[0] != "energy" or len(declarations[0]) != 2 or declarations[0][1].casefold() not in {"ev","kev"}:
        raise ValueError("Require Column.1: energy with explicit eV or keV; no angle, pixel or guessed calibration")
    unit = declarations[0][1]
    factor = energy_scale(unit)
    if declared_unit and energy_scale(declared_unit) != factor:
        raise ValueError("Declared energy unit contradicts XDI")
    data = [l.strip() for l in lines[n+1:] if l.strip()]
    if data and data[0].startswith("#"):
        if data.pop(0)[1:].strip().casefold().split() != names:
            raise ValueError("XDI data labels disagree with the Column.N declarations")
    table = _table_from_rows(path, [names]+[l.split() for l in data], decoded_labels=True)
    use = ["i0","itrans"] if mode == "ln(i0/itrans)" else [mode]
    if any(k not in names for k in use):
        raise ValueError("Requested XDI channel is not recorded: "+", ".join(use))
    selected = [names.index(k) for k in use]
    if mode == "ln(i0/itrans)":
        units = [_monitor_unit(declarations[i][1:]) for i in selected]
        if units[0] != units[1]:
            raise ValueError("XDI monitor units differ; explicitly reconcile channels before taking a ratio")
        a,b = (np.asarray(table["columns"][i]) for i in selected)
        if not np.all(a>0) or not np.all(b>0):
            raise ValueError("Nonpositive transmission monitor: no clipping, absolute value or silent drop")
        with np.errstate(over="ignore",under="ignore",divide="ignore"):
            ratio=a/b
            y=np.log(ratio)
        extreme=~np.isfinite(y) | (ratio < np.finfo(float).tiny)
        y[extreme]=np.log(a[extreme])-np.log(b[extreme])
        values = y.tolist()
    else:
        val_unit = declarations[selected[0]][1:]
        if val_unit and val_unit[0].casefold() not in {"1","dimensionless","unitless","a.u.","au","arb.","cm^-1","cm-1","1/cm"}:
            raise ValueError("Confirm the recorded XDI absorption unit; detector counts and currents are not absorption")
        values = table["columns"][selected[0]]
    binding = {"format":"XDI/"+version[1],"source_sha256":sha256(raw).hexdigest(),"metadata":fields,
               "columns":[{"number":i,"label":c[0],"unit":c[1] if len(c)>1 else None} for i,c in enumerate(declarations,1)],
               "energy_column":1,"source_energy_unit":unit,"selected_columns":[i+1 for i in selected],
               "transform":mode if len(selected)==2 else "as_recorded:"+mode,
               "normalization_or_calibration_applied":False}
    if len(selected)==2:
        binding["monitor_unit_status"]=("both_unreported" if units[0] is None else "matching_declared_units")
        binding["quantity_scope"]=("Explicit natural-log ratio of archived detector arrays; units were not reported for either channel. "
                                    if units[0] is None else "Explicit natural-log ratio in the matching stated monitor units. ")
        binding["quantity_scope"]+="No detector-gain, common physical scale or absolute absorption calibration is established."
    else:
        binding["quantity_scope"]="Absorption channel as recorded; no additional log, normalization or inferred calibration."
    return {"path":path, "header":["Energy ("+unit+")", mode], "rows":table["rows"],
            "columns":[table["columns"][0],values], "xdi_binding":binding},factor
