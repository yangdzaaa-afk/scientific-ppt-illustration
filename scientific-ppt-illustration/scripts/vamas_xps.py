# SPDX-License-Identifier: MIT
"""Read explicit, non-inherited ISO 14976 NORM/REGULAR XPS. No calibration or fitting.

Format reference: Dench, Hazell & Seah, doi:10.1002/sia.740130202.
Independent readback comparator: matkrin/vamas 0.2.0 (BSD-3-Clause); not a dependency.
"""
from decimal import Decimal, InvalidOperation, localcontext
import csv
import hashlib
import io
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

IDENT = "VAMAS Surface Chemical Analysis Standard Data Transfer Format 1988 May 4"
BOUNDARY = "读取 NORM/REGULAR XPS 原始能量轴及指定纵坐标；不转换动能/结合能、不标定、不拟合，也不猜测纵轴单位。"
HELP = "列出 VAMAS 谱块和通道；或指定谱块和通道（从1起算）绘制原始能量轴的原生可编辑 PPT。"


class _Cursor:
    def __init__(self, raw):
        if len(raw) > 8_000_000:
            raise ValueError("VAMAS source exceeds 8 MB; do not silently reduce the spectrum")
        try:
            self.lines = raw.decode("utf-8-sig").splitlines()
        except UnicodeDecodeError as exc:
            raise ValueError("VAMAS reader requires UTF-8/ASCII text") from exc
        self.i = 0

    def take(self):
        if self.i >= len(self.lines):
            raise ValueError("Truncated VAMAS source at physical line %d" % (self.i + 1))
        self.i += 1
        return self.lines[self.i - 1].strip()

    def number(self):
        v = self.take()
        if len(v) > 64 or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", v):
            raise ValueError("Invalid VAMAS number at line %d" % self.i)
        try:
            n = Decimal(v)
            if not n.is_finite() or not -300 <= n.adjusted() <= 300:
                raise ValueError("Unrepresentable VAMAS number at line %d" % self.i)
            return n
        except InvalidOperation as exc:
            raise ValueError("Invalid VAMAS number at line %d" % self.i) from exc

    def count(self, limit, positive=False):
        s = self.take()
        if not re.fullmatch(r"[+]?\d{1,9}", s) or not int(positive) <= int(s) <= limit:
            raise ValueError("Invalid VAMAS count at line %d" % self.i)
        return int(s)

    def skip(self, n):
        if self.i + n > len(self.lines):
            raise ValueError("Truncated VAMAS header or comments")
        self.i += n


def parse(raw, *, retain=None):
    """Inventory *all* declared blocks, checking every channel min/max; retain only selected literals."""
    c = _Cursor(raw)
    if c.take() != IDENT:
        raise ValueError("Not the explicit VAMAS 1988 data-transfer signature")
    c.skip(4)                          # institutional/operator identifiers: not needed for plotting
    c.skip(c.count(100000))            # uninterpreted file comments
    if (c.take(), c.take()) != ("NORM", "REGULAR"):
        raise ValueError("Only explicit NORM/REGULAR blocks are supported; no irregular-axis interpolation")
    regions = c.count(100000)
    variables = c.count(32)
    c.skip(2 * variables)               # file-level variable names and literal units
    for field in ("inheritance lists", "manual entries", "future experiment entries", "future block entries"):
        if c.take() != "0":
            raise ValueError(f"Unsupported VAMAS {field}; no inferred fields")
    blocks, literals = [], []
    nblocks = c.count(256, True)
    for block in range(1, nblocks + 1):
        line = c.i + 1
        identity = c.take()
        c.skip(1)                       # sample identifier not required
        for _ in range(7): c.number()    # date/time and offset
        c.skip(c.count(100000))
        if c.take() != "XPS":
            raise ValueError(f"Block {block} is not XPS; mixed techniques are outside this reader")
        c.skip(variables + 1)           # variable values, source name
        for _ in range(6): c.number()    # source energy, strength, beam X/Y, incidence, azimuth
        c.take()                        # analyser mode
        for _ in range(8): c.number()    # pass energy through analyser takeoff azimuth
        species, transition = c.take(), c.take()
        c.number()                      # detected-particle charge
        label, unit = c.take(), c.take()
        role = {"kinetic energy": "kinetic", "binding energy": "binding"}.get(label.casefold())
        if not role or unit != "eV":
            raise ValueError(f"Block {block} must declare kinetic or binding energy in eV; axes are not inferred")
        axis_line = c.i + 1
        start, step = c.number(), c.number()
        if step == 0:
            raise ValueError(f"Block {block} has zero energy step")
        nc = c.count(32, True)
        channels = []
        for j in range(1, nc + 1):
            name, units = c.take(), c.take()
            if any(not t or len(t) > 128 or any(ord(ch) < 32 for ch in t) for t in (name, units)):
                raise ValueError(f"Missing or unsupported ordinate label/unit in block {block} channel {j}")
            channels.append({"index": j, "label": name, "unit": units})
        c.take()                        # signal mode
        for _ in range(6): c.number()    # collection, scans, correction, two tilts, rotation
        for _ in range(c.count(256)):
            c.skip(2); c.number()        # additional named numeric parameter and unit
        nv = c.count(1_000_000, True)
        if nv % nc:
            raise ValueError(f"Block {block} ordinate count is not divisible by its channel count")
        n = nv // nc
        extrema = [(c.number(), c.number()) for _ in channels]
        if any(lo > hi for lo, hi in extrema):
            raise ValueError(f"Invalid declared ordinate range in block {block}")
        data_line = c.i + 1
        mins, maxes = [None] * nc, [None] * nc
        for j in range(nv):
            k = j % nc
            value = c.number()
            if mins[k] is None or value < mins[k]: mins[k] = value
            if maxes[k] is None or value > maxes[k]: maxes[k] = value
            if retain == (block, k + 1): literals.append(str(value))
        for k, ch in enumerate(channels):
            if extrema[k] != (mins[k], maxes[k]):
                raise ValueError(f"Block {block} channel {k+1} disagrees with its declared extrema")
            ch.update(first_ordinate_line=data_line+k, line_stride=nc)
        blocks.append(dict(index=block, identifier=identity, species=species, transition=transition,
                           header_line=line, axis_label=label, axis_unit=unit, axis_role=role,
                           axis_start=str(start), axis_step=str(step), axis_start_line=axis_line,
                           axis_step_line=axis_line+1, points=n, channels=channels))
    if c.take().casefold() != "end of experiment" or any(s.strip() for s in c.lines[c.i:]):
        raise ValueError("Missing VAMAS end of experiment or unexpected trailing records")
    return dict(source_sha256=hashlib.sha256(raw).hexdigest(), experiment_mode="NORM",
                scan_mode="REGULAR", declared_regions=regions, blocks=blocks), literals


def request(text, *, attached=False):
    """Bind a literal inventory or a native plot; do not collapse extra analytical operations."""
    from route_support import unquoted_text
    stated=unquoted_text(text)
    marker=re.search(r"(?<![a-zA-Z0-9])(?:VAMAS|VMS)(?![a-zA-Z0-9])",stated,re.I)
    if not marker and not (attached and re.search("XPS",stated,re.I)):
        return None
    q = re.sub(r"[\s，、。,;；：:]+","",stated.casefold())
    # A source term in a caption, title, reference, or second clause is not the input target.
    lead=(r"^(?:请|please)?(?:把|将|用|按|绘制|画|生成|输出|读取|查看|清点|列出|解析|从|根据|"
          r"read|list|inspect|plot|show|draw)?(?:所附|这份|这个|提供的|我的|the|this)?(?:原始|original)?"
          r"(?:vamas|\.?vms|xps)")
    if not re.search(lead,q):
        return None
    native=bool(re.search(r"pptx?|powerpoint",q)) and bool(re.search(r"原生|可编辑|native|editable",q))
    inv=not native and bool(re.search(r"列出|清点|查看|list|inspect|有哪些",q)) and bool(re.search(r"谱块|通道|清单|blocks?|channels?|inventory",q))
    if not (inv or native):return None
    if re.search(r"图注|论文|综述|审稿|正文|流程图|报告|文档|配色|caption|manuscript|review|flowchart|report",q):return None
    # Require each word/operation to be accounted for (no fit, shift, overlay, or requested conversion).
    ids={}
    for key, cn in (("block","谱块"),("channel","通道")):
        pat = rf"(?:第(\d+)个?{cn}|{cn}#?(\d+)|{key}#?(\d+))"
        found=list(re.finditer(pat,q))
        if len(found)>1:return {"issue":HELP}
        if found:
            m=found[0];ids[key]=int(next(i for i in m.groups() if i is not None)) if len(m.group())<17 else 0
            q=q[:m.start()]+q[m.end():]
    axis=None
    for word, role in (("原始动能轴","kinetic"),("原始结合能轴","binding"),("原始动能","kinetic"),("原始结合能","binding"),("originalkineticenergy","kinetic"),("originalbindingenergy","binding")):
        if word in q:
            if axis:return {"issue":HELP}
            q=q.replace(word,"");axis=role
    allowed=(r"原始(?:坐标轴[与和]单位|能量轴?)?|原生可编辑|可编辑|原生|根据|这份|这个|文件(?:中(?:的)?|里)?|所附|"
             r"有哪些|共有|从|我的|请问|解析|不要换算|不转换能量轴|不拟合|不做拟合|保持原始顺序|将|把|保留|谱块和通道|谱块|通道|清单|按|查看|清点|列出|读取|并|输出|生成|绘制|曲线|绘图|画|图|为|以|用|到|请|的|"
             r"datafile|file|originalenergyaxis|originalenergy|inventory|channels?|blocks?|"
             r"inspect|list|read|plot|the|as|to|in|and|an|a|native|editable|chart|powerpoint|pptx?|\.vms|vamas|vms|xps")
    # Repeated lexical matching, rather than taking a partial intent out of a sentence.
    if stated != text or re.sub(allowed,"",q) or inv and (ids or axis):return {"issue":HELP}
    return {"delivery":"inventory" if inv else "plot",**ids,**({"axis":axis} if axis else {})}


def summary(index):
    """Briefs identify real selectable blocks/channels, without repeating the full inventory or numeric data."""
    blocks=index.get("blocks",[])
    selected=index.get("selection")
    shown=[blocks[selected[0]-1]] if selected else blocks[:20]
    record={"block_count":len(blocks),"blocks":[
        {"index":b["index"],"identifier":b["identifier"][:128],"points":b["points"],
         "axis":[b["axis_label"],b["axis_unit"]],
         "channels":[[v["index"],v["label"],v["unit"]] for v in b["channels"]]} for b in shown]}
    if selected:record["selection"]=selected
    elif len(shown)<len(blocks):record["details"]="Run the read-only block inventory for the remaining blocks"
    return record


def load(path):
    p=Path(path)
    if p.suffix.lower() != ".vms" or not p.is_file() or p.stat().st_size > 8_000_000:
        raise ValueError("Attach one original UTF-8 VAMAS .vms file, up to 8 MB")
    return p.read_bytes()


def choose(index,scope):
    blocks=index["blocks"]
    bi=scope.get("block",1 if len(blocks)==1 else 0)
    if not 1<=bi<=len(blocks):raise ValueError(f"Select one VAMAS block 1..{len(blocks)}; each has a separate grid")
    b=blocks[bi-1];chan=b["channels"];ci=scope.get("channel",1 if len(chan)==1 else 0)
    if not 1<=ci<=len(chan):raise ValueError(f"Select one ordinate channel in block {bi}: "+", ".join(f"{ch['index']} {ch['label']} ({ch['unit']})" for ch in chan))
    if scope.get("axis",b["axis_role"])!=b["axis_role"]:raise ValueError("Requested energy role differs from source: "+b["axis_label"]+"; no conversion is implicit")
    if not 2<=b["points"]<=10000:raise ValueError("A native chart accepts 2..10000 original points in the selected block; no decimation")
    return bi,ci


def bind(path,scope):
    if scope.get("issue"):return {},scope["issue"]
    index,_=parse(load(path));issue=None
    if scope["delivery"]=="plot":
        try: index["selection"]=choose(index,scope)
        except ValueError as exc:issue=str(exc)
    return index,issue


def run(path,expected,scope,out):
    raw=load(path)
    if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError("The VAMAS source changed after binding")
    index,literals=parse(raw,retain=(scope.get("block",1), scope.get("channel",1)) if scope["delivery"]=="plot" else None)
    if scope["delivery"]=="inventory":
        if out:raise ValueError("Read-only VAMAS inventory does not write a deck")
        index["delivery"]="vamas_inventory";return None,index
    bi,ci=choose(index,scope)
    b=index["blocks"][bi-1];ch=b["channels"][ci-1]
    from cli_runtime import publish_new_directory
    from pptx_primitives import Canvas,U
    from panel_delivery import _chart
    from reference_chart_figure import _read_table, verify_chart_tables
    from shared_axis_xy import SharedAxisXY
    dest=Path(out)
    if dest.exists() or dest.is_symlink() or dest.suffix or not dest.parent.is_dir():
        raise ValueError("Use a new VAMAS chart output directory under an existing parent")
    headers=[f"{b['axis_label']} ({b['axis_unit']})",f"{ch['label']} ({ch['unit']})"]
    csv_text=io.StringIO();wr=csv.writer(csv_text,lineterminator="\n");wr.writerow(headers)
    with localcontext() as ctx:
        ctx.prec=128
        for i,y in enumerate(literals):wr.writerow([Decimal(b["axis_start"])+i*Decimal(b["axis_step"]),y])
    raw_csv=csv_text.getvalue();digest=hashlib.sha256(raw_csv.encode()).hexdigest()
    _,rows=_read_table({"csv":raw_csv,"sha256":digest,"provenance":"provided"})
    if any(a[0]==z[0] for a,z in zip(rows,rows[1:])):raise ValueError("Source axis grid collapses in native chart")
    with TemporaryDirectory(dir=dest.parent) as temp:
        stage=Path(temp)/"delivery";stage.mkdir();c=Canvas(900,550,portable=True)
        panel={"id":"vamas-trace","kind":"line","legend":"hide","colors":["#245D74"],"axes":headers,"workbook_layout":"source_columns"}
        c.text("title",f"XPS | {b['identifier'][:68] or 'Block '+str(bi)}",35,14,830,36,size=21,bold=True,font_name="Arial")
        shape=_chart(c,panel,headers,rows,900,550,xy_data=SharedAxisXY(headers[0]));shape.name=panel["id"]
        shape.left=35*U;shape.top=65*U;shape.width=830*U;shape.height=440*U
        c.text("source scope",f"VAMAS block {bi} / channel {ci}  |  original energy grid and ordinate; no correction or fit",35,513,835,23,size=11,font_name="Arial")
        deck=stage/"figure.pptx";c.save(deck);verify_chart_tables(deck,[(panel,headers,rows)])
        (stage/"selected.csv").write_bytes(raw_csv.encode())
        report={"delivery":"vamas_native_trace","source_sha256":expected,"selected_csv_sha256":digest,
                "selection":{"block":bi,"identifier":b["identifier"],"points":b["points"],
                             "axis":{k:b[k] for k in ("axis_label","axis_unit","axis_role","axis_start","axis_step","axis_start_line","axis_step_line")},
                             "ordinate":ch}, "source_coordinate":"regular-grid start + zero-based sample index × step; retained in acquisition order",
                "display_axis":"Numeric X increases left to right; does not imply acquisition direction.", "scope":BOUNDARY}
        (stage/"source.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
        publish_new_directory(stage,dest)
    return dest/"figure.pptx",report
