# SPDX-License-Identifier: MIT
"""Read explicitly authored XPS coordinate history. Never determine a reference from a peak."""
import math
import re

_RAW=r"(?:raw|uncorrected|unshifted|unreferenced)\s+|(?:原始|未(?:荷电|电荷)?校正的?)\s*"
_DONE=r"(?:(?:already\s+)?(?:charge[- ]corrected|charge[- ]referenced|corrected|calibrated|aligned))\s+|(?:已(?:荷电|电荷)?(?:校正|校准|对齐)的?)\s*"
_REF=r"(?:ref(?:erence)?\.?|参(?:考|比))\s*[:：]?\s*(?P<label>[^;；=]{1,64}?)\s*=\s*(?P<value>[0-9]+(?:\.[0-9]+)?)\s*eV"
STATE_KEYS={"already_charge_corrected","source_state","source_reference_label","source_reference_eV","source_references_eV",
            "already_corrected","already_aligned","already_calibrated","energy_state","reference_shift_eV","source_reference_labels"}

def _identity(value):
    if not isinstance(value,str) or not value.strip() or any(c in value for c in "\r\n;；="):
        raise ValueError("Use a literal unambiguous source reference label; not a list or conversion")
    return " ".join(value.split())  # preserve elemental case, subscript and orbital punctuation

def split_reference(header,*,energy=False):
    if not isinstance(header,str) or not header.strip():raise ValueError("Select the original XPS source header")
    chunks=re.split(r"[;；]",header.strip())
    if len(chunks)==1:return header.strip(),None,None
    if not energy and not any(re.match(r"\s*(?:ref(?:erence)?\b|参比|参考)",part,re.I) for part in chunks[1:]):
        return header.strip(),None,None
    m=re.fullmatch(_REF,chunks[1].strip(),flags=re.I) if len(chunks)==2 else None
    if not m:raise ValueError("Unverified source reference annotation; name the original reference and its eV value")
    value=float(m["value"])
    if not math.isfinite(value):raise ValueError("Invalid source reference energy")
    return chunks[0].strip(),_identity(m["label"]),value

def series_roles(keys,heads,opts,history,declared_refs):
    from xps_peak_track import _intensity
    requested=opts.get("expected_series_headers")
    if "expected_series_headers" in opts and (not isinstance(requested,dict) or set(requested)!=set(keys) or
           any(requested[k]!=h for k,h in zip(keys,heads,strict=True))):
        raise ValueError("Expected XPS sample/standard headers do not match the actual selected columns; do not reassign the spectrum using its alias")
    units={};refs={}
    for k,h in zip(keys,heads,strict=True):
        core,label,value=split_reference(h);units[k]=_intensity(core)
        if label:refs[k]={"label":label,"eV":value}
    labels={r["label"] for r in refs.values()};energies={r["eV"] for r in refs.values()}|set(declared_refs)
    if history["source_reference_label"]:labels.add(history["source_reference_label"])
    if (len(labels)>1 or len(energies)>1 or refs and len(refs)!=len(keys) and
            not (history["source_reference_label"] and declared_refs)):
        raise ValueError("XPS series references differ or a comparison lacks a complete shared reference; no automatic re-referencing")
    history["source_reference_label"]=next(iter(labels),None)
    return units,refs,next(iter(energies),None)

def source(header,job,opts):
    if not isinstance(header,str) or not header.strip():raise ValueError("Provide the original selected XPS energy header")
    if (STATE_KEYS-{"already_charge_corrected","source_reference_eV"}).intersection(job):
        raise ValueError("Describe one shared source_state and reference in xps_energy; mixed or unbound reference histories cannot be compared")
    core,header_ref,ref_value=split_reference(header,energy=True)
    state=None
    for pattern,word in ((_RAW,"raw"),(_DONE,"already_corrected")):
        m=re.match(pattern,core,flags=re.I)
        if m:state=word;core=core[m.end():].strip();break
    declarations={}
    if state:declarations["source_header"]=state
    if "source_state" in opts:
        if opts["source_state"] not in ("raw","already_corrected"):raise ValueError("Declare xps_energy.source_state as raw or already_corrected, or omit it")
        declarations["job.xps_energy.source_state"]=opts["source_state"]
    if "already_charge_corrected" in job:
        if type(job["already_charge_corrected"]) is not bool:raise ValueError("already_charge_corrected must be a boolean")
        declarations["job.already_charge_corrected"]="already_corrected" if job["already_charge_corrected"] else "raw"
    if len(set(declarations.values()))>1:raise ValueError("XPS selected source header and correction-state declarations conflict; do not overwrite the measured history")
    label=_identity(opts["source_reference_label"]) if "source_reference_label" in opts else header_ref
    if header_ref is not None and label!=header_ref:raise ValueError("XPS source reference labels differ; matching eV numbers are not matching reference identities")
    return core,{"source_state":next(iter(declarations.values()),"as_supplied"),"source_state_evidence":declarations,
                 "source_reference_label":label,"header_reference_eV":ref_value}

def measured_ordinate(label):
    # Explicit error/quality/energy columns do not become detector intensities through an alias.
    if re.search(r"(?<![A-Za-z0-9])(?:SD|SE|SEM|RSD|σ)(?![A-Za-z0-9])",label) or re.search(r"(?<![A-Za-z0-9])(?:stderr|stddev|sigma)(?![A-Za-z0-9])|(?:std\.?|standard)[ _-]*(?:dev(?:iation)?|err(?:or)?)\b|\b(?:uncertaint(?:y|ies)|variance|errors?|residuals?|dwell time)\b|标准(?:差|误)|不确定度|方差|误差|残差|驻留时间|(?:binding|kinetic|photon)[ _-]*energy|结合能|动能|光子能量|[(\[]\s*(?:meV|eV|keV|ms|Hz|s)\s*[)\]]",label,re.I):
        raise ValueError(f"{label!r} is an uncertainty, residual or different physical channel, not a measured XPS spectrum")

def workbook_receipt(job,results):
    from openpyxl.utils import get_column_letter
    mapping=job.get("columns")
    if not isinstance(mapping,dict) or not mapping or not all(type(v) is int for v in mapping.values()):return
    result=results["xps_comparison"];start=job["rows"][0];energy=get_column_letter(mapping[job["x"]])
    for key,row in result["peaks"].items():
        at=start+row["input_data_row"]-1
        row["source_cells"]={"sheet":job["sheet"],"energy":f"{energy}{at}","intensity":f"{get_column_letter(mapping[key])}{at}"}
