# SPDX-License-Identifier: MIT
"""Bind explicitly host-free, configured VTK line profiles to the existing editable PPT delivery."""
import json
import re
import unicodedata
from pathlib import Path, PureWindowsPath

BOUNDARY = "只读取已声明的 VTK 剖面；用原生 Office 图表交付新 PPT，不启动 Origin 或其他桌面软件。"
HEAD = r"(?:请)?(?:按|按照|根据)(?:这份|该)?(?:vtk)?(?:多物理场|矢量场)(?:剖面)?(?:任务)?配置"
NO_HOST = r"(?:不要|不|禁止|勿|别)(?:启动|打开)(?:originpro|origin)"
PROFILE = r"沿(?:配置中)?(?:指定|给定)(?:的)?(?:线段|路径|直线)(?:采样|取剖面)(?:并|和)(?:计算)?(?:线|路径)?积分"
PPT = r"(?:输出|生成|制作)(?:可编辑的?|原生的?)?(?:pptx?|powerpoint)(?:剖面)?曲线(?:图)?"

def requested(text):
    compact = "".join(unicodedata.normalize("NFKC",text).casefold().split())
    from route_support import unquoted_text
    active = unquoted_text(compact)
    if not (re.search(HEAD,active) and re.search(NO_HOST,active)
            and re.search(r"(?:剖面|线段|路径|积分)",active) and re.search(r"(?:ppt|powerpoint)",active)):
        return None  # A genuine Origin build/edit, or a different task.
    clauses = [s for s in re.split(r"[,;。.!！?？]+",compact) if s]
    patterns = (HEAD,PROFILE,PPT,NO_HOST)
    if len(clauses)!=4 or not all(sum(bool(re.fullmatch(p,c)) for c in clauses)==1 for p in patterns):
        return {"issue":"请只指定按配置作线剖面、积分并输出可编辑 PPT；不启动 Origin，不能忽略额外操作或冲突要求。"}
    return {"output":"native_profile_pptx","desktop":"forbidden"}

def bind(paths):
    """Exactly one existing profile job and its own local mesh; no scientific defaults or extra jobs."""
    paths = [Path(p) for p in paths]
    recipes = [p for p in paths if p.suffix.casefold()==".json"]
    if len(recipes)!=1 or len(paths)>2:
        raise ValueError("请提供一份 VTK 路径剖面配置及其本地网格，不混用其他附件。")
    src = recipes[0]
    if not src.is_file() or src.is_symlink() or src.stat().st_size>2_097_152:
        raise ValueError("需要现有的普通 VTK 剖面配置文件（最多 2 MiB）。")
    cfg = json.loads(src.read_bytes().decode("utf-8-sig"))
    if not isinstance(cfg,dict) or set(cfg)!={"jobs"} or not isinstance(cfg["jobs"],list) or len(cfg["jobs"])!=1:
        raise ValueError("只绑定配置中一个已声明的 VTK profile，不选择或混入其他任务。")
    job = cfg["jobs"][0]
    keys = {"id","mode","format","source","field","line","segments","axes","cell_to_point"}
    if (not isinstance(job,dict) or set(job)-keys or not {"id","mode","source","field","line","axes"}<=set(job)
            or job["mode"]!="profile" or job.get("format","vtk")!="vtk" or type(job.get("cell_to_point",False)) is not bool
            or not isinstance(job["field"],str) or not job["field"].strip()
            or not isinstance(job["axes"],list) or len(job["axes"])!=2
            or not all(isinstance(v,str) and v.strip() for v in job["axes"])):
        raise ValueError("只接受现有 VTK profile、其采样路径和字段；不执行其他计算或渲染。")
    name = job["source"]
    if (not isinstance(name,str) or not name or "\\" in name or PureWindowsPath(name).drive
            or Path(name).is_absolute() or ".." in Path(name).parts):
        raise ValueError("请从配置所在目录指定明确的本地 VTK 网格。")
    mesh = src.parent/name
    if (mesh.suffix.casefold() not in {".vtk",".vti",".vtu",".vts",".vtr",".vtp"} or not mesh.is_file()
            or mesh.resolve()!=src.parent.resolve()/name or any(p not in (src,mesh) for p in paths)):
        raise ValueError("所需本地 VTK 网格缺失或附件与配置指向的源不一致。")
    return src,mesh
