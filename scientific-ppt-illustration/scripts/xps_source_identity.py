# SPDX-License-Identifier: MIT
"""Check raw XPS fit coordinates and common overlay ordinate. No scientific transformations."""
import re
from xps_peak_track import (AMBIGUOUS, ROLE, _intensity, _label, _num,
                            check_workbook_fields, physical)

KINETIC = r"(?:kinetic[\s_-]*energy|K\.?E\.?|动能)"
PHOTON = r"(?:photon[\s_-]*energy|incident[\s_-]*(?:photon[\s_-]*)?energy|光子能量|入射能量)"


def fit_candidate(job):
    axes=job.get("axes");x=physical(job,job.get("x"));out=axes[0] if isinstance(axes,list) and len(axes)==2 else None
    def electron_axis(v):
        if not isinstance(v,str):return False
        if re.search(r"(?:binding|kinetic)[\s_-]*energy|结合能|束缚能|动能",v,re.I):return True
        # A Be K-edge (beryllium) label is not the abbreviation BE for binding energy.
        return bool(re.fullmatch(r"(?:B\.?E\.?|K\.?E\.?)(?:[\s_/]*(?:\(|\[)?(?:meV|eV|keV)(?:\)|\])?)?",_label(v)))
    return job.get("mode")=="peaks" and (str(job.get("technique","")).casefold()=="xps"
            or any(electron_axis(v) for v in (out,x)))


def coordinate(label):
    """Return quantity and unit only from a single unambiguous source/title declaration."""
    v=_label(label)
    match=re.match(r"^(?:raw\s+|measured\s+|recorded\s+|reported\s+|corrected\s+|已校正的?|原始|实测)?"
                   rf"(?P<kind>{ROLE}|{KINETIC}|{PHOTON}|energy|E|X|能量|坐标|coordinate)(?=$|[\s_/(\[])",
                   v,re.I)
    if match:
        role=match["kind"]
        quantity=("binding_energy" if re.fullmatch(ROLE,role,re.I) else
                  "kinetic_energy" if re.fullmatch(KINETIC,role,re.I) else
                  "photon_energy" if re.fullmatch(PHOTON,role,re.I) else None)
        tail=v[match.end():].strip()
        if not tail:return quantity,None
        m=re.fullmatch(r"(?:\(\s*(meV|eV|keV)\s*\)|\[\s*(meV|eV|keV)\s*\]|(?:[_/]\s*)?(meV|eV|keV))",tail)
        if m:return quantity,next(z for z in m.groups() if z is not None)
    elif v in ("meV","eV","keV"):return None,v
    raise ValueError("XPS 拟合需要明确的原列/坐标物理量和能量单位；不通过数值范围推断能量轴。")


def fit_binding(job):
    if AMBIGUOUS.intersection(job) or "xps_energy" in job:
        raise ValueError("XPS 拟合只使用来源坐标；未执行校准、偏移或能量类型转换。请先独立核实原表，再声明拟合参数。")
    if "reverse_x" in job and type(job["reverse_x"]) is not bool:
        raise ValueError("XPS reverse_x is a boolean display setting, not an energy conversion")
    field=job["x"];source=physical(job,field);title=job["axes"][0]
    if field==job["y"] or source==physical(job,job["y"]):
        raise ValueError("Select separate measured XPS energy and intensity columns")
    s,us=coordinate(source);t,ut=coordinate(title)
    if s and t and s!=t:
        raise ValueError(f"XPS 拟合源列 {source!r} 与目标轴 {title!r} 不是同一物理量；不把动能当结合能，也不自动转换。")
    if (s=="photon_energy" or t=="photon_energy") and not (s==t):
        raise ValueError("Photon-energy data are not a source for an electron binding/kinetic-energy assignment")
    units=[v for v in (us,ut,job.get("energy_unit"),job.get("x_unit")) if v is not None]
    if any(not isinstance(v,str) for v in units):
        raise ValueError("Declare a single literal XPS energy unit")
    known=set(units)
    if len(known)!=1 or next(iter(known)) not in ("meV","eV","keV"):
        raise ValueError("XPS 源列和图轴必须使用一致且明确的能量单位；不隐式缩放峰心/峰宽/面积。")
    unit=known.pop();qty=s or t
    basis=("source_and_axis" if s and t else "source_header" if s else
           "explicit_axis_declaration_on_unqualified_source" if t else "energy_quantity_unspecified")
    return {"source_field":field,"source_header":source,"axis_title":title,"quantity":qty,"unit":unit,
            "quantity_basis":basis,"source_unit_basis":"source_header" if us else "declared_by_job",
            "source_reference_eV":_num(job["source_reference_eV"]) if "source_reference_eV" in job else None,
            "coordinate_transform":"none","reverse_display":job.get("reverse_x",False),
            "scope":"Parameters, source data and fitted/residual X remain in the same coordinates. No KE/BE, unit, energy-reference or charge conversion."}


def fit_source_job(job,path,cfg,names,data):
    if not fit_candidate(job):return job
    selected=job
    if path.suffix.lower()==".xlsx" and isinstance(job.get("columns"),dict):
        from eis_units import positional_headers
        h=positional_headers(job,path,technique="XPS fit")
        if h is None:raise ValueError("Positional XPS fits require the actual energy header_row, not just a projected alias")
        selected={**job,"columns":h}
    if (AMBIGUOUS|{"source_reference_eV","energy_unit","x_unit"}).intersection(cfg):
        raise ValueError("Declare energy units and references on their individual XPS fit; global corrections are not supported")
    # Raw ordinate/source roles and the solver are not changed by this coordinate check.
    check_workbook_fields(job,path,names,data,[job["x"]])
    return selected


def overlay_ordinate(measured, envelope, rate):
    want="cps" if rate else "counts"
    if any(re.search(r"normaliz|normalis|relative\s+intensity|arbitrary\s+unit|归一化|任意单位|%",name,re.I)
           for name in (measured,envelope)):
        raise ValueError("实测和来源包络都需在同一原始计数或计数率尺度；不做归一化。")
    a,b=_intensity(measured),_intensity(envelope,measured=False)
    if any(unit is not None and unit!=want for unit in (a,b)):
        raise ValueError("实测、来源包络和声明的共同纵轴单位不一致。counts 与 counts/s 不可直接叠绘；不会猜驻留时间、扫描累积或做强度换算。")
    return {"unit":"counts/s" if rate else "counts", "measured_basis":"source_header" if a else "declared_measured_role",
            "envelope_basis":"source_header" if b else "declared_common_source_envelope_scale",
            "conversion":"none"}
