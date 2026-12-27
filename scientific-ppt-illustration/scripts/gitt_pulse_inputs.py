# SPDX-License-Identifier: MIT
"""Bind GITT pulse-summary columns, not raw trace clocks, absolute voltages or ohmic jumps."""
import re
import unicodedata

ROLES = ("duration_s", "delta_steady_v", "delta_transient_v")
OTHER_CLOCK = re.compile(
    r"\b(?:(?:total|overall|cumulative|accumulated|experiment(?:al)?|test|wall)\s+(?:elapsed\s+)?(?:time|clock)"
    r"|pulse (?:start|end) time|time at (?:the )?pulse (?:start|end)"
    r"|(?:rest(?:ing)?|relaxation|open circuit)\s+(?:time|duration|period)|time\s+stamp|timestamp)\b"
    r"|累计时间|累积时间|总时间|静置时[长间]|弛豫时[长间]", re.I)
STEADY = re.compile(r"(?:δ|\bdelta)\s*e\s*s(?:s)?\b|\bsteady(?:\s+state)?\b|稳态", re.I)
TRANSIENT = re.compile(r"(?:δ|\bdelta)\s*e\s*(?:t|τ|tau)\b|\btransient\b|瞬态", re.I)
CHANGE = re.compile(r"δ|\bdelta|\bd?e\s*(?:s|t|τ)\b|change|difference|step|swing|drop|变化|差值|电位差|电压差", re.I)
IR = r"(?:(?<![A-Za-z0-9])i\s*r(?![A-Za-z0-9])|\bohmic\b|欧姆)"
DROP = rf"(?:(?:instantaneous\s+)?{IR}(?:\s*(?:voltage\s+)?(?:drop|jump)|压降|项)?|instantaneous\s+(?:voltage\s+|potential\s+)?(?:drop|jump)|瞬时(?:电压|电位)?(?:跳变|压降))"
REMOVED = re.compile(
    rf"(?:\b(?:exclud(?:e[sd]?|ing)|without|minus|no|subtracting|removing)\s+(?:the\s+)?|(?:扣除|去除|不含)\s*){DROP}"
    rf"|{DROP}\s*(?:corrected|compensated|removed|excluded|subtracted|free|已扣除|已去除)"
    rf"|(?:after|with)\s+(?:the\s+)?{IR}\s+(?:correction|compensation)"
    rf"|{IR}\s+(?:correction|compensation)\s+(?:applied|performed)", re.I)
NOT_CORRECTED = re.compile(
    rf"\b(?:not|no|without|before)\s+(?:the\s+)?{DROP}\s+(?:correct|compensat|remov|subtract|free|exclu)"
    rf"|\bnot\s+(?:exclud(?:ed|ing)|subtracting)\s+(?:the\s+)?{DROP}"
    rf"|(?:未|未做|未经|未被)(?:扣除|去除|补偿|校正)\s*{IR}|{IR}\s*(?:尚未|未)(?:扣除|去除|补偿|校正)", re.I)


def projected(job, path):
    """Resolve physical worksheet titles before derive(); never use a logical alias as evidence."""
    if path.suffix.lower() != ".xlsx" or not isinstance(job.get("columns"), dict):
        return job
    from eis_units import positional_headers
    headers = positional_headers(job, path, technique="GITT pulse summary")
    if headers is None:
        raise ValueError("Select the real GITT pulse-summary header_row above the declared worksheet data rows")
    return {**job, "columns": headers}


def _check(role, header):
    text = unicodedata.normalize("NFKC", header).replace("_", " ").replace("-", " ").replace("–", " ")
    if role == "duration_s":
        # The raw voltage-time plotting route legitimately accepts a cumulative
        # clock. The diffusion formula instead divides by *this pulse's duration*.
        from gitt_trace import TT, tu
        clock = text
        if re.search(r"\bpulse\s+(?:on\s+)?(?:duration|time)\b", clock, re.I):
            clock = re.sub(r"\b(?:excluding|without)\s+(?:the\s+)?(?:rest|relaxation)\s+(?:time|duration)\b",
                           "", clock, flags=re.I)
        if OTHER_CLOCK.search(clock) or STEADY.search(text) or TRANSIENT.search(text):
            raise ValueError(f"GITT duration_s needs the current pulse duration, not {header!r}")
        units = list(TT.finditer(text))
        if (any(tu(m[0]) != "s" for m in units) or "%" in text or re.search(r"毫秒|微秒|分钟|小时", text)
                or re.search(r"\b(?:voltage|potential|frequency|capacity)\b|[\[(]\s*[µμumk]?(?:V|Hz|A)\s*[)\]]", text, re.I)):
            raise ValueError(f"GITT duration_s expects seconds, not {header!r}; no implicit conversion")
        return

    from rrde_potential import _label
    # The mathematical minus sign is subtraction; a hyphen in a title is
    # not enough to establish that the instantaneous voltage was removed.
    remaining = REMOVED.sub(" ", re.sub(rf"−\s*{DROP}(?=\s*(?:$|[\[(]\s*V\s*[)\]]\s*$))", "", text, flags=re.I))
    if (NOT_CORRECTED.search(text) or re.search(DROP, remaining, re.I)
            or re.search(DROP, text, re.I) and not CHANGE.search(remaining)):
        # "iR drop removed (V)" could be the removed term itself. A correction
        # annotation alone does not bind the physical voltage-change column.
        raise ValueError(f"GITT {role} cannot verify the required IR-excluded pulse change from this ohmic/IR-labelled column: {header!r}; "
                         "select the supplied pulse voltage change excluding the instantaneous IR drop")
    if (TRANSIENT.search(text) if role == "delta_steady_v" else STEADY.search(text)):
        raise ValueError(f"GITT {role} conflicts with the selected physical voltage-change column {header!r}")
    quantity = re.sub(r"\b(?:current\s+pulse|pulse\s+current)\b", "pulse", text, flags=re.I)
    if (re.search(r"\b(?:clock|duration|time|capacity|uncertainty|stderr|SEM|SD|current)\b|时间|时长|容量|标准差", quantity, re.I)
            or (re.search(r"\b(?:voltage|potential|OCV|Ewe)\b|电压|电位", text, re.I)
                and not CHANGE.search(remaining))):
        raise ValueError(f"GITT {role} requires a voltage change, not {header!r}")
    # Lowercase snake_case identifiers (e.g. delta_steady_v) are common.
    scale = re.sub(r"(?<![A-Za-z0-9])v(?![A-Za-z0-9])", "V", text)
    unit, _ = _label(scale)
    if unit not in (None, "V") or re.search(r"毫伏|微伏|[\[(]\s*[µμumk]?(?:A|Ah|Hz|s)\s*[)\]]", text, re.I):
        raise ValueError(f"GITT {role} expects a voltage change in V, not {header!r}; no implicit conversion")


def binding(job):
    columns = job.get("columns")
    evidence = {}
    for role in ROLES:
        field = job[role]
        header = columns.get(field) if isinstance(columns, dict) else field
        if not isinstance(header, str) or not header.strip():
            raise ValueError(f"GITT {role}: select an original named pulse-summary column")
        _check(role, header)
        evidence[role] = {"field": field, "source_header": header}
    return evidence
