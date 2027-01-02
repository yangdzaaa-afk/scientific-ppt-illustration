# SPDX-License-Identifier: MIT
"""Targeted evidence questions and independent checks on stated scientific paths."""
from collections import defaultdict, deque
import re


def checks_for(text, *, preserve=False):
    """Assign discriminating questions to the agent, not a form for the user."""
    checks = {
        "basis": "先找能区分两种画法的事实。核对适用工况的一手图、原理或数据，记录具体位置和支持的关系。"
                 "依据不足时只画可确认部分，不能用参考图自身证明其合理。",
    }
    if re.search(r"流|管路|回路|循环|通道|换热|传递|传输|扩散|迁移|\b(?:flow|circuit|transfer|diffusion)\b", text, re.I):
        checks["path"] = ("逐种介质追踪入口到出口，列出必须隔离的两端；区分传质、传热与电荷，"
                          "按工况检查是否误通、断路或倒流。可绑定的路径用 path_basis 回读。")
    if re.search(r"光[路线纤束学]|反射|折射|透镜|成像|衍射|干涉|偏振|\b(?:ray|lens|refraction|optical)\b", text, re.I):
        checks["optics"] = ("逐界面标介质、入射侧和法线，用折射率和入射角核对传播方向与临界条件；"
                            "区分实际光路和延长线。涉及干涉另核光程差与相干条件。")
    if re.search(r"剖|透明|遮挡|分层|[俯仰侧]视|[正背]面|[内外上下]表面|爆炸|拆解|透视|层叠|装置|\b(?:cutaway|assembly|transparent|section)\b", text, re.I):
        checks["view"] = ("按剖面确认承载面和朝向，先在不透明视图判断谁挡谁，再决定透显或剖切；"
                          "对位点用同一相机和实际遮挡面复核，不能让图层顺序代替物理深度。")
    if re.search(r"反应|催化|机理|电子转移|氧化还原|\b(?:reaction|catalysis|mechanism)\b", text, re.I):
        checks["mechanism"] = ("核实物种与所处相、反应前后原子和电荷、箭头所指的过程。"
                               "不要把可能路径画成已确认的因果或同步事件。")
    if preserve:
        checks["scope"] = "按要求保留来源，核查结果单独记录，不能据此改图。"
    return checks


def _find(graph, start, end):
    previous = {start: None}
    queue = deque([start])
    while queue:
        here = queue.popleft()
        for node, edge in graph.get(here, ()):
            if node in previous:
                continue
            previous[node] = (here, edge)
            if node == end:
                trail = []
                while previous[node] is not None:
                    node, key = previous[node]
                    trail.append(key)
                return trail[::-1]
            queue.append(node)
    return []


def _audit(nodes, links, basis):
    from reference_relations import RELATIONS
    if not isinstance(basis, list) or not 1 <= len(basis) <= 128:
        raise ValueError("path_basis requires 1..128 scoped paths")
    findings = []
    for rule in basis:
        fields = {"source", "target", "type", "expect", "locator"}
        if (not isinstance(rule, dict) or not fields <= rule.keys()
                or rule.keys() - fields - {"species", "condition", "step"}
                or not all(isinstance(v, str) and v.strip() for v in rule.values())
                or rule["type"] not in RELATIONS - {"association"}
                or rule["expect"] not in ("connected", "isolated")
                or rule["source"] == rule["target"]):
            raise ValueError("Specify distinct endpoints, directed type, expectation and locator")
        source, target = rule["source"], rule["target"]
        scope = {k: rule.get(k, "") for k in ("species", "condition", "step")}
        isolated = rule["expect"] == "isolated"
        graph, unknown = defaultdict(list), []
        for key, a, b, head, tail, meta in links:
            kind = meta.get("scientific_relation")
            if not isinstance(kind, str) or kind not in RELATIONS:
                unknown.append(key)
                continue
            if kind != rule["type"]:
                continue
            if any(meta.get(k, "") != v for k, v in scope.items()):
                if not any(meta.get(k) and v and meta[k] != v for k, v in scope.items()):
                    unknown.append(key)
                continue
            if a not in nodes or b not in nodes or (not isolated and head == tail):
                unknown.append(key)
                continue
            if head or isolated:
                graph[b].append((a, key))
            if tail or isolated:
                graph[a].append((b, key))
        trail = _find(graph, source, target)
        if source not in nodes or target not in nodes:
            risk = "unbound_path_endpoint"
        elif isolated and trail:
            risk = "unexpected_connection"
        elif unknown:
            risk = "incomplete_path_evidence"
        elif not isolated and not trail:
            risk = "missing_directed_path"
        else:
            continue
        findings.append(dict(source=source, target=target, risk=risk, type=rule["type"],
                             trail=trail[:16], unresolved=unknown[:6]))
    return dict(checked=len(basis), count=len(findings), findings=findings[:8],
                scope="Explicit connections with matching type and conditions only; no physical certification.")


def review_paths(scene, basis):
    """Preflight before compiling; do not edit the user's topology."""
    def ids(objects):
        for obj in objects:
            yield obj["id"]
            yield from ids(obj.get("children", ()))
    tips = {"triangle", "arrow", "stealth"}
    links = [(c["id"], c.get("source"), c.get("target"), c.get("head") in tips,
              c.get("tail", "triangle") in tips, c.get("metadata", {}))
             for c in scene.get("connections", ())]
    return _audit(set(ids(scene["objects"])), links, basis)


def review_saved_paths(path, basis):
    """Read native anchors and arrowheads after save, including extra, unlabelled links."""
    from zipfile import ZipFile
    from lxml import etree
    from edit_native import N, _shapes
    with ZipFile(path) as z:
        page = etree.fromstring(z.read("ppt/slides/slide1.xml"))
    nodes, ids, links, seen = set(), {}, [], set()
    for row, shape in _shapes(page):
        number = str(row["shape_id"])
        meta = row.get("metadata") or {}
        key = meta.get("scene_id")
        if number in ids or (key and key in seen):
            raise ValueError("Ambiguous saved path identity")
        if key:
            seen.add(key)
        ids[number] = None
        if row["type"] == "cxnSp":
            tips = []
            endpoints = []
            for end in ("stCxn", "endCxn"):
                endpoint = shape.find("p:nvCxnSpPr/p:cNvCxnSpPr/a:" + end, N)
                endpoints.append(endpoint.get("id") if endpoint is not None else None)
            for end in ("headEnd", "tailEnd"):
                marker = shape.find("p:spPr/a:ln/a:" + end, N)
                tips.append(marker is not None and marker.get("type") in {"arrow", "stealth", "triangle"})
            links.append((key or "shape:" + number, *endpoints, *tips, meta.get("metadata", {})))
        elif key:
            ids[number] = key
            nodes.add(key)
    return _audit(nodes, [(key, ids.get(a), ids.get(b), *other) for key, a, b, *other in links], basis)
