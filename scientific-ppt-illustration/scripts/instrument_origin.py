# SPDX-License-Identifier: MIT
"""One text acquisition -> standard figures.curves. The normalized table exists only during binding or native build."""
import csv
import hashlib
import json
from pathlib import Path
import re
import os
from tempfile import TemporaryDirectory
from instrument_xy import EXT, read, bounded
from chi_lsv_text import EXT as CHI_TEXT, matches as chi_text, check_channel

BOUNDARY="原始数据只读；按主测量区原行序，不推断参比、面积、采样时间或设定电位。原生 OPJU 仍需 Windows Origin。"
def _cfg(p,*,strict=False):
    if p.suffix.lower()!=".json" or not p.is_file() or p.stat().st_size>2_097_152:return None
    from reference_anchor_move import _unique
    try:return json.loads(bounded(p).decode("utf-8-sig"),object_pairs_hook=_unique if strict else dict)
    except (OSError,ValueError):
        if strict:raise ValueError("Supply valid figures JSON with no duplicate fields")
        return None

def matches(path):
    p=Path(path)
    if p.suffix.lower() in EXT or chi_text(p):return True
    cfg=_cfg(p)
    return isinstance(cfg,dict) and isinstance(cfg.get("figures"),list) and any(
        isinstance(panel,dict) and isinstance(panel.get("source"),str) and Path(panel["source"]).suffix.lower() in EXT
        for figure in cfg["figures"] if isinstance(figure,dict) and isinstance(figure.get("panels"),list) for panel in figure["panels"])

_ROLE=re.compile(r"(?:(?:实测|测得|设定|程序|施加)(?:电位|电压))|\b(?:measured|applied|programmed) (?:potential|voltage)\b|\bset[- ]?point(?: (?:potential|voltage))?\b",re.I)
_SHORT=re.compile(r"实测|测得|设定|程序|施加")
_AXIS=r"(?:横坐标|横轴|[xX]\s*(?:轴|坐标)|(?:x[- ]axis|horizontal axis|x coordinate))"
_PICK=r"(?:选|取|用|采用|使用|来自|指定|改用|对应|设为|作为|标为|(?<!作)为|是|[:：=]|\b(?:use|select|choose|from|plot against)\b)"
def _axis_roles(text):
    """Consume a complete choice or exclusion; never ignore an unrecognized X/source-column election."""
    from polarization_voltage import WORDS
    needed=set();excluded=set();rest=[];axis_context=False
    # Quoting just a role still selects that channel; quoting an instruction does not.
    text=re.sub(r"""[“‘"']("""+_ROLE.pattern+"|"+_SHORT.pattern+r""")[”’"']""",r"\1",text,flags=re.I)
    if _ROLE.search(text) or _SHORT.search(text):
        text=re.sub(r"而不是|而非|\b(?:rather than|instead of)\b","；not ",text,flags=re.I)
    for clause in re.split(r"([,，;；。.!！?？\n])",text):
        part=clause.strip()
        if not part or part in ",，;；。.!！?？":
            if part in {"。",".","!","！","?","？"}:axis_context=False
            rest.append(clause);continue
        if not re.search(_AXIS,part,re.I) and _current_assignment(part):
            rest.append(clause);axis_context=False;continue  # A new Y source is not an X-column election.
        # An adjacent exclusion inherits an axis choice, but a style-only instruction
        # (e.g. no grid lines) is not a decision about the source of the X data.
        style=r"(?:网格线?|字体|字号|线宽|刻度|配色|颜色|font|grid|colou?r)"
        style_only=re.fullmatch(r"(?:"+_AXIS+r")?\s*(?:不改|不要改|保持|保留|勿改|不用|不要|不使用)\s*(?:原有?|原来的)?"+style,part,re.I)
        keep_axis=re.fullmatch(r"(?:请)?(?:沿用|保持|保留|不改动?|不变更)(?:原来的|现有|原有|原)?"+_AXIS,part,re.I)
        column=r"(?:那一?列|这(?:一|个)?列|第.{1,3}列|数据列|原始列|通道|\bcolumn\b|\bchannel\b)"
        explicit=bool((not style_only and not keep_axis and re.search(_AXIS,part,re.I))
                      or (axis_context and not style_only and re.match(r"(?:不要用|不用|不选|排除|not |exclude |without )",part,re.I))
                      or re.search(_PICK+r".{0,32}"+column+"|"+column+r".{0,32}"+_PICK,part,re.I))
        # Pure unit/title directives belong to the existing voltage validator.
        # Allow complete unit/title literals, not a unit anywhere in an unconsumed source-selection clause.
        action=_AXIS+r"\s*(?:的?单位)?\s*(?:统一)?(?:使用|采用|用|换算为|转换为|显示为|设为|改为|标为|为|以|按|[:：=])\s*"
        unit=re.fullmatch(action+r"("+WORDS+r")",part,re.I)
        label=re.fullmatch(action+r"("+_ROLE.pattern+r"|Potential|E(?:we)?|电位)\s*[(（]\s*("+WORDS+r")\s*[)）]",part,re.I)
        if unit or label:
            if label and _ROLE.fullmatch(label[1]):
                needed.add("measured_potential" if label[1].casefold().startswith(("实测","测得","measured")) else "applied_potential")
            rest.append("横轴用 "+(unit[1] if unit else label[2]));axis_context=True;continue
        if re.fullmatch(_AXIS+r"(?:的?单位)?(?:不用|不要使用|不使用)\s*(?:mV|毫伏(?:特)?)",part,re.I):
            rest.append("横轴不用 mV");axis_context=True;continue
        hits=list(_ROLE.finditer(part));full=bool(hits)
        if not hits:hits=list(_SHORT.finditer(part))
        if len(hits)==1:
            m=hits[0];role="measured_potential" if m[0].casefold().startswith(("实测","测得","measured")) else "applied_potential"
            masked=(part[:m.start()]+"@"+part[m.end():]).strip()
            zh=re.fullmatch(r"(?:请)?(?:"+_AXIS+r")?\s*(?P<no>不允许|不要|不用|不应|不得|禁止|勿|别|不)?\s*"
                            r"(?:只)?(?:选择|选用|采用|使用|选取|选|用|以|把|将|取)?\s*@\s*(?:(?:作为|用作|作|为)"+_AXIS+r")?",masked,re.I)
            en=re.fullmatch(r"(?:(?:for|on) (?:the )?x[- ]axis[ :]+)?(?P<no>do not|don't|never|not|exclude|without)?\s*"
                            r"(?:use |select |plot |take )?(?:the )?@(?: as (?:the )?(?:x[- ]axis|x coordinate))?",masked,re.I)
            directive=zh or en
            if directive and masked!="@":
                (excluded if directive["no"] else needed).add(role);axis_context=True
                continue
        if full or explicit or (hits and re.search(r"(?:不要|不用|排除|选).{0,8}(?:实测|程序|设定|测得|施加)(?:值|列|通道)",part)):
            raise ValueError("Unresolved X/source-column choice. 请明确使用或排除实测／设定电位，并与审核的 figures.curves X 列对应。")
        rest.append(clause);axis_context=False
    if needed & excluded or len(needed)>1:raise ValueError("Conflicting potential-axis requirements")
    return "".join(rest),needed,excluded

# These commands change source values/order, not graph axes, legend order or voltage display units.
# Consume only the particular *prohibited* operation; a neighbouring affirmative one still requires review.
_CURRENT=r"(?:电流(?:数据|值)?|I(?![A-Za-z]))"
_EN_I=r"(?:the\s+)?(?:current(?:\s+(?:values?|data))?|I)\b(?!\s+(?:axis|scale|colou?r|legend)\b)"
_AREA=r"(?:几何|有效|活性)?(?:电极)?面积"
_NO=r"不允许|不要|不得|禁止|无需|不必|不用|不|勿|别|\b(?:do\s+not|don['’]t|never|without|no)\s+"
_OPS=(
    # Scientific sign and magnitude; explicitly exclude a display-axis reversal.
    r"(?:把|将|对)?"+_CURRENT+r"(?:的?(?:符号|正负号))?(?:取反|变号|反号|乘以?\s*[−-]\s*1)",
    r"(?:取反|反转|翻转)"+_CURRENT+r"(?!的?(?:坐标|轴|刻度))(?:的?(?:符号|正负号))?",
    r"(?:逐点)?(?:取|计算|使用)?"+_CURRENT+r"的?绝对值|(?:将|把)?"+_CURRENT+r"取绝对值",
    r"(?:取反|取绝对值)(?=再画|后绘|[，。；,;.!！]|$)",
    r"\b(?:negat(?:e|ing)|invert(?:ing)?|flip(?:ping)?|revers(?:e|ing))\s+(?:(?:the\s+)?(?:sign|polarity)\s+of\s+)?"+_EN_I,
    r"\b(?:(?:take|taking|use|using|plot|plotting|compute)\s+)?(?:the\s+)?(?:absolute value|magnitude)\s+of\s+"+_EN_I,
    r"\b(?:multiply|multiplying)\s+"+_EN_I+r"\s+by\s+[−-]\s*1\b",
    r"\babs\s*\(\s*(?:I|current)\s*\)|\|\s*I\s*\||(?<![\w−-])[−-]\s*I\b",
    # Reordering measured points is different from ordering legend entries or axis ticks.
    r"(?:根据|按照|按|依)\s*(?:电位|电压|电流|[EI])(?:值|列)?\s*(?:(?:从|由)[小低大高]到[小低大高]|升序|降序)?(?:重新)?(?:排序|排列)",
    r"(?:排序|重排)(?:数据行|采集点|原始数据)",
    r"\bsort(?:ing)?\s+(?:(?:the\s+)?(?:data(?:\s+points?)?|rows|points|values|records|measurements)\b|by\s+(?:(?:increasing|decreasing)\s+)?(?:potential|voltage|current|[EI])\b)",
    # Do not treat area normalization as merely changing the displayed electrical unit.
    r"(?:把|将)?"+_CURRENT+r"除以"+_AREA,
    r"\b(?:divide|dividing)\s+"+_EN_I+r"\s+by\s+(?:the\s+)?(?:(?:geometric|active|electrode)\s+)*area\b",
)
_DATA_OP=re.compile(r"(?P<no>"+_NO+r")?(?:"+"|".join(_OPS)+r")",re.I)
def _source_intent(q):
    def guard(m):
        if m['no'] and not re.search(r"(?:不是|不能|并非|不可|not|never)\s*$",q[:m.start()],re.I):
            return " "   # The original request is retained in the outer workflow.
        raise ValueError("原始仪器曲线不更改电流符号、不取绝对值、不按数值重排或除以面积。"
                         "请确认按原始有符号电流及采集顺序绘制，或单独提供已核实的派生列。 "
                         "A source-preserving plot cannot apply this data transform.")
    return _DATA_OP.sub(guard,q)

_YAX=r"(?:纵(?:向)?坐标|纵轴|[Yy]\s*(?:轴|坐标)|\by[- ]axis\b|\bordinate\b|\bvertical axis\b|\by coordinate\b)"
_AMP=r"(?:pA|nA|[uµμ]A|mA|A)"
_I_NAME=r"(?:电流(?:值)?|(?i:current(?: values?)?)|I)"
_SRC_I=r"(?:(?:原始|实测|实际测得的|测得的?|有符号的?|带符号的?)\s*|(?i:(?:the|raw|original|recorded|measured|signed|unchanged|source)\s+))*"+_I_NAME
_CURVE_HELP="Only the source signed current is available as Y / 纵轴仅绑定采集电流及原单位；请确认原始列，或单独提供已核实的派生列。"
def _display_direction(text):
    # A change to display direction is not a sign change. This adapter does
    # not serialize a reversed native axis, so do not silently accept it.
    rest=[]
    for c in re.split(r"([,，;；。.!！?？\n])",text):
        if re.search(r"反转|翻转|反向|倒置|\b(?:reverse|invert|flip)\b",c,re.I) and re.search(
                _AXIS+"|"+_YAX+r"|(?:坐标|电流|电压)轴|轴刻度|\b(?:axis|scale)\b",c,re.I):
            if re.fullmatch(r"(?:请)?(?:不要|不|勿)(?:反转|翻转|倒置)(?:电流|电位|[XYxy]|纵|横)(?:坐标轴|轴)(?:的?显示方向|刻度)?"
                            r"|(?:do not|don't|never) (?:reverse|invert|flip) (?:the )?(?:current|potential|x|y) axis(?: display direction)?",c.strip(),re.I):continue
            raise ValueError("Axis display direction is separate from source values; this instrument route does not write "
                             "a reversed native axis. 数据未变号；请另行设置显示方向。")
        rest.append(c)
    return "".join(rest)

# Standard raw-curve nouns are not, by themselves, a request to replace Y.
# Remove just that noun while examining its clause; never exempt a whole command.
_COORD=r"(?:电位|电压|时间|potential|voltage|time|[Et])"
_RAW_CURVE=re.compile(r"(?:"+_COORD+r"\s*[-–—]\s*"+_I_NAME+"|"+_I_NAME+r"\s*[-–—]\s*"+_COORD+r")\s*(?:曲线|图|curves?|traces?|plots?)",re.I)
_SET=r"(?:换(?:成|为)|改(?:成|为)|替换(?:成|为)|变(?:成|为)|转(?:换)?(?:成|为)|映射到|设(?:置)?为|指定为|[:：]?=)"
_REASSIGN=re.compile(r"(?:(?:把|将)?(?:原始|实测|有符号的?)?"+_I_NAME+r"(?:数据|值|列)?\s*"+_SET+
                     r"|\b(?:replace|change|convert|transform|assign|map|set)\s+(?:the\s+)?(?:raw\s+|signed\s+)?(?:current(?: values?)?|I)\s+(?:with|to|as|into))\s*(.+)$",re.I)

def _current_assignment(part):
    return bool(_REASSIGN.search(part) or re.search(r"(?:把|将|让)\s*"+_SRC_I,part)
                or re.match(_SRC_I+r"(?:数据|值|列)?\s*(?:.{0,12}(?:为|成|到)|[:：]?=)",part))

def _y_election(text):
    # Recognize the grammatical *choice* of Y and validate its entire value,
    # rather than enumerating types of scientific transformations.
    units=set();dimensions=set();rest=[]
    for c in re.split(r"([,，;；。.!！?？\n])",text):
        part=c.strip();expr=None
        carrier=_RAW_CURVE.search(part)
        if carrier:
            dimensions.add("time" if re.search(r"时间|time|(?<![A-Za-z])t(?![A-Za-z])",carrier[0],re.I) else "potential")
            head=part[:carrier.start()];tail=part[carrier.end():].strip()
            if tail and not re.search(r"电流|\bcurrent\b|(?<![A-Za-z])I(?![A-Za-z])|"+_YAX,head,re.I):
                rest.append(head+" trace ")
                c=part=re.sub(r"^(?:并且|然后|并|且|再|and\s+)","",tail,flags=re.I).strip()
            else:part=_RAW_CURVE.sub(" trace ",part).strip()
        # Retaining a sampled channel is not an instruction to compute a replacement.
        if re.fullmatch(r"(?:把|将)?"+_SRC_I+r"(?:数据|值)?(?:保持|保留|维持)(?:原样|原始符号|原正负号|不变)"
                        r"|(?:保留|保持|维持)"+_SRC_I+r"(?:的)?(?:原样|原始符号|原正负号|不变)",part):
            rest.append(c);continue
        assignment=_REASSIGN.search(part)
        if assignment:
            # A positive assignment must name the original signed current or its
            # matching unit. Never silently keep I when the new quantity is unknown.
            expr=assignment[1]
            if re.search(r"(?:不要|不要再|勿|不|do not|don't|never)\s*$",part[:assignment.start()],re.I):
                if re.fullmatch(r"(?:它的|其|its )?(?:相反数|绝对值|累计和|negative|opposite|absolute value|cumulative sum)",expr.strip(),re.I):
                    continue
                raise ValueError(_CURVE_HELP)
        elif carrier and (implied:=re.match(r"(?:并|再|然后|and )?(?:把它|将其|把它的读数)?\s*"+_SET+r"\s*(.+)$",tail,re.I)):
            expr=implied[1]
        elif carrier and re.match(r"(?:的|of\b)",tail,re.I):
            raise ValueError(_CURVE_HELP)
        direct=re.fullmatch(_YAX+r"\s*(?:的?单位)?\s*(?:选用|采用|使用|取|用|设为|标为|为|[:：=]|is|uses?)\s*(.+)",part,re.I)
        trailing=re.fullmatch(r"(.+?)\s*(?:作为|用作|作|as (?:the )?)\s*"+_YAX,part,re.I)
        if direct or trailing:expr=(direct or trailing)[1]
        if expr is None:
            current=bool(re.search(r"电流|(?i:\bcurrent\b)|(?<![A-Za-z])I(?![A-Za-z])",part))
            pick=re.search(r"(?:绘制|作图|绘图|使用|采用|沿用|用|取|画|\b(?:plot|graph|draw|use|compute|calculate|show)\b)",part,re.I)
            if not current and not re.search(_YAX,part,re.I):rest.append(c);continue
            if pick and current:
                expr=part[pick.end():].strip() if part[:pick.start()].strip().casefold() in {"","请","只","仅","please","only"} else part
            elif re.search(_YAX,part,re.I) or _current_assignment(part):
                expr=part  # explicit source/destination but not a recognized identity assignment
            else:rest.append(c);continue
        # A pure visual instruction does not select an alternative reading.
        if not (direct or trailing) and re.fullmatch(r"(?:保持|保留|不改动?|不要调整|不要改动?|keep |preserve )"
                r"(?:原有|原始|原)?(?:电流|曲线|current |curve )?(?:的|原始)?(?:颜色|字体|线宽|线型|符号|正负号|原序|colou?r|style|sign)",part,re.I):
            rest.append(c);continue
        if not direct and re.fullmatch(r"(?:请)?(?:保留|保持|不改动?|不要改动?|keep |preserve )(?:"+_YAX+r")\s*(?:原有|原来的)?(?:刻度|字体|线宽|字号|配色|颜色|tick marks|font|line width)",part,re.I):
            rest.append(c);continue
        expr=re.sub(r"^(?:only\s+|仅|只)","",expr.strip(),flags=re.I)
        # Explicit common preservation controls can accompany a positive source plot.
        # A negation of a derived accumulation does not forbid plotting the original current.
        if re.fullmatch(r"(?:不要|不|无需|do not |don't |without )(?:计算|绘制|画|使用|用|plot |use |compute )?"
                r"(?:电流的?(?:累计和|累加和)|(?:the )?(?:running|cumulative) sum of (?:the )?current)",part,re.I):
            continue
        against=re.fullmatch(r"(.+?)\s+(?:vs\.?|versus|against)\s+(?:the )?(potential|voltage|time|E|t)",expr,re.I)
        if against:
            expr=against[1];dimensions.add("time" if against[2].casefold() in {"time","t"} else "potential")
        value=re.fullmatch(_SRC_I+r"(?:\s*[(（]\s*("+_AMP+r")\s*[)）]|\s*/\s*("+_AMP+r"))?",expr)
        just_unit=re.fullmatch(_AMP,expr) if direct or assignment else None
        if not value and not just_unit:raise ValueError(_CURVE_HELP)
        u=just_unit[0] if just_unit else value[1] or value[2]
        if u:units.add(u.replace("uA","µA").replace("μA","µA"))
        if not (direct or trailing) and re.match(r"(?:请|只|仅|please |only )?(?:画|绘|plot|draw|graph)\s*",part,re.I):
            rest.append(" plot ")  # preserve an affirmative plot verb, never a negated one
        # Data-role verification handled above. Do not re-interpret an accepted current
        # name as an additional, possibly unitless, axis-title instruction downstream.
    return units,dimensions,"".join(rest)

def _request(text):
    from route_support import unquoted_text
    from polarization_sources import check_intent
    remaining,needed,excluded=_axis_roles(_display_direction(text))
    q=_source_intent(unquoted_text(remaining))
    current_units,x_dimensions,safe_text=_y_election(q)
    if not re.search(r'绘|画|作图|\b(?:plot|draw)\b',safe_text,re.I) or re.search(
            r'只读|不要.{0,8}(?:画|绘)|do not (?:plot|draw)|\bnot\b|平滑|拟合|归一化|扣除|求导|积分|插值|重采样|\b(?:fit|smooth|integrate|resample|baseline|interpolate)\b',safe_text,re.I):
        raise ValueError("This instrument route only plots original acquired points; no analysis or derived data")
    if re.search(r"\b(?:PPTX?|PowerPoint|DOCX|Word|PNG|PDF)\b|只(?:绘制|画|保留)(?:正|回|反)扫|仅(?:绘制|画|保留)(?:正|回|反)扫",q,re.I):
        raise ValueError("This instrument route delivers one full original trace in a native OPJU, not a selected branch or other file format")
    check_intent(q)
    modes={kind for kind,expr in (("CV",r"循环伏安|\bCV\b|cyclic voltammetry"),("LSV",r"线性扫描|\bLSV\b|linear sweep"),
            ("IT",r"计时安培|chronoamperometry|\bI[-–]?T\b|\bCA\b"),("EIS",r"阻抗|奈奎斯特|\b(?:EIS|Nyquist|Bode)\b"),
            ("Tafel",r"塔菲尔|Tafel"),("GITT",r"间歇滴定|GITT")) if re.search(expr,q,re.I)}
    if len(modes)>1:raise ValueError("Give one method for one input")
    return next(iter(modes),None),needed,excluded,safe_text,current_units,x_dimensions

def _project(path,supplied,text,tmp):
    from origin_algorithms import resolve_strict_col_index
    from polarization_sources import _local
    from polarization_voltage import requested as voltage
    path=Path(path).resolve(); origin_sha=hashlib.sha256(bounded(path)).hexdigest(); cfg=_cfg(path,strict=True)
    if cfg is None:
        if not matches(path):raise ValueError("Expected an identified instrument input")
        spec={"id":"panel1","source":path.name}
    else:
        if not (set(cfg)=={"figures"} and len(cfg["figures"])==1 and isinstance(cfg["figures"][0],dict)
                and set(cfg["figures"][0])=={"panels"} and len(cfg["figures"][0]["panels"])==1):
            raise ValueError("Provide one instrument panel in standard figures[].panels[]; mixed layouts are not silently discarded")
        spec=cfg["figures"][0]["panels"][0]
    if (not isinstance(spec,dict) or not {"source","id"}<=set(spec) or
            set(spec)-{"source","id","technique","instrument_columns","curves","kind","axes"} or
            not isinstance(spec["id"],str) or not re.fullmatch(r"[\w-]{1,80}",spec["id"]) or spec.get("kind","line") not in {"line","scatter","line_symbol"}):
        raise ValueError("Unsupported instrument panel or plot options; use one explicitly selected curve")
    raw=_local(path.parent,spec["source"],EXT|CHI_TEXT)
    if supplied and (len(supplied)!=1 or raw==path or Path(supplied[0]).resolve()!=raw):
        raise ValueError("Unexpected attachment: use the one instrument file named by the figures configuration")
    expected,needed,excluded,other_instructions,current_units,x_dimensions=_request(text)
    if expected is None and spec.get("technique") is None:raise ValueError("Name the source method (CV, LSV or chronoamperometry/IT) or provide a reviewed figures technique; no unknown request is interpreted as a scan")
    if spec.get("technique") is not None:
        from instrument_xy import _method
        declared=_method(str(spec["technique"]))
        if expected and expected!=declared:raise ValueError("Requested method disagrees with reviewed panel method")
        expected=declared
    headers,rows,rec=read(raw,spec.get("instrument_columns"),expected_method=expected)
    tech=rec["technique"];roles=[c["role"] for c in rec["columns"]]
    if raw.suffix.lower() in CHI_TEXT:check_channel(text,rec.get("declared_result_channel"))
    if raw.suffix.lower() in CHI_TEXT and re.search(r"电荷|库仑|(?<![a-z])q(?![a-z])|\bcharge\b|配对|重建电位|平移|偏移|\b(?:offset|shift|reconstruct|binary comparison)\b",text,re.I):
        raise ValueError("This CHI plot uses the exported potential/current columns only. Charge is a separate source column, not computed or plotted; no binary comparison is performed.")
    xroles={"time"} if tech=="IT" else {"applied_potential","measured_potential","potential"}
    xs=[i for i,r in enumerate(roles) if r in xroles];yi=roles.index("current")
    if current_units-{rec["columns"][yi]["unit"]} or x_dimensions-({"time"} if tech=="IT" else {"potential"}):raise ValueError(_CURVE_HELP)
    if "curves" in spec:
        curves=spec["curves"]
        if (not isinstance(curves,list) or len(curves)!=1 or not isinstance(curves[0],dict) or set(curves[0])!={"x","y"}):
            raise ValueError("Select exactly one original potential/time X and current Y with figures.curves; do not drop extra requested options")
        try:xi,y=tuple(resolve_strict_col_index(headers,curves[0][r]) for r in ("x","y"))
        except (TypeError,ValueError,IndexError,KeyError) as exc:raise ValueError(f"Unknown original X/Y selection; available: {headers}") from exc
        if xi not in xs or y!=yi:raise ValueError("Selected X/Y columns contradict the declared acquisition method")
    elif len(xs)==1:xi=xs[0]
    else:raise ValueError(f"Applied and measured potentials differ in role: explicitly select one with figures.curves (zero-based indexes or exact labels): {headers}")
    selected=roles[xi]
    if ((needed and selected not in needed) or selected in excluded or (excluded and selected=="potential")):
        raise ValueError("Reviewed X column does not prove the requested potential role or violates an explicit exclusion. "
                         "请在 figures.curves 中选择符合要求、已核实的电位列，不会自动更换设定/实测列。")
    src=tmp/"acquired.csv";normal=tmp/"figure.json"
    with src.open("w",newline="",encoding="utf-8") as out:
        writer=csv.writer(out);writer.writerow(headers);writer.writerows(rows)
    ax=[headers[xi],headers[yi]]
    panel={"source":src.name,"id":spec["id"],"technique":tech,"kind":spec.get("kind","line"),
           "curves":[{"x":headers[xi],"y":headers[yi]}]}
    if tech=="IT":
        if spec.get("axes",ax)!=ax or voltage(text):raise ValueError("Use the original time and current units for this instrument IT plot")
        if re.search(r"横轴|纵轴|[XY]轴",text,re.I):raise ValueError("This IT plot uses the reviewed time/current axes; put exact axis labels in figures")
        panel["axes"]=ax
    elif "axes" in spec:
        if spec["axes"]!=ax:raise ValueError("Keep original instrument channel identities in axis labels; do not relabel a setpoint as measured")
        panel["axes"]=ax
    normal.write_text(json.dumps({"figures":[{"panels":[panel]}]},ensure_ascii=False),encoding="utf-8")
    digest=lambda file:hashlib.sha256(file.read_bytes()).hexdigest()
    if tech=="IT":
        from origin_native import table
        labels,values=table(src,panel.copy())
        curve={"source_x":headers[xi],"source_y":headers[yi],"source_yerr":None,"plot_x":labels[0],"plot_y":labels[1]}
        checked={"source_sha256":digest(normal),"table_sha256":{src.name:digest(src)},"raw_technique":None,
                 "panels":[{"id":spec["id"],"source":src.name,"axes":ax,"technique":tech,"curve_count":1,
                            "table_rows":len(values),"curves":[curve],"numbers_sha256":hashlib.sha256(values.astype("<f8").tobytes()).hexdigest()}]}
    else:
        from polarization_sources import inspect
        checked=inspect(normal,[src],other_instructions)  # The axis-role clause was verified against the original column above.
        if roles[xi] in {"applied_potential","measured_potential"} and not checked["panels"][0]["axes"][0].startswith(headers[xi].split(" (")[0]):
            raise ValueError("The approved axis must retain the actual potential role")
    artifact=dict(rec,source=spec["source"],selected_columns={"x":xi,"y":yi},normalized_table_sha256=digest(src))
    panel_receipt=dict(checked["panels"][0],source=spec["source"])
    panel_receipt["curves"]=[dict(c) for c in panel_receipt["curves"]]
    for c in panel_receipt["curves"]:
        c["source_column_evidence"]=rec["column_evidence"]
        if "potential_evidence" in c and rec["column_evidence"]!="source_headers":c["potential_evidence"]=[rec["column_evidence"]]
    info={**checked,"source_sha256":origin_sha,"table_sha256":{spec["source"]:rec["source_sha256"]},
          "panels":[panel_receipt],"scope":BOUNDARY,"instrument":artifact}
    if hashlib.sha256(bounded(raw)).hexdigest()!=rec["source_sha256"] or hashlib.sha256(bounded(path)).hexdigest()!=origin_sha:raise ValueError("Instrument source changed during preparation")
    return info,normal,checked if tech!="IT" else None

def inspect(path,supplied,request):
    with TemporaryDirectory() as d:return _project(path,supplied,request,Path(d))[0]

def build(path,supplied,request,destination,expected):
    from workflow_actions import _origin_build
    destination=Path(destination)
    if destination.suffix.lower()!=".opju" or destination.exists() or destination.is_symlink():
        raise ValueError("Supply one new native .opju output; no fallback to an image or a different delivery")
    with TemporaryDirectory() as d:
        info,normal,checked=_project(path,supplied,request,Path(d))
        if info!=expected:raise ValueError("The original instrument file, mapping, rows or labels changed since binding")
        # The chart writer imports numerical cells, not an external CSV link. Retain the raw-relative source identity in the receipt.
        destination.parent.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(dir=destination.parent) as staging:
            candidate=Path(staging)/destination.name
            _origin_build(normal,candidate,polarization_binding=checked)
            digest=lambda p:hashlib.sha256(bounded(p)).hexdigest()
            raw=Path(path).resolve().parent/info["instrument"]["source"]
            if digest(raw)!=info["instrument"]["source_sha256"] or digest(Path(path))!=info["source_sha256"]:
                raise ValueError("Instrument source or reviewed mapping changed during native delivery")
            os.link(candidate,destination)  # No partial output or overwrite on a refusal/race.
        return destination
