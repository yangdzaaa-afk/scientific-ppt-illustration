# SPDX-License-Identifier: MIT
"""Link a source-bound apparatus drawing and later local moves to the normal entry."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

_DOC = "references/apparatus-map.md"
_KIND = re.compile(r"装置|设备|管路|管线|回流|泵|循环回路|流程图|电解池|反应器|apparatus|reactor|pump|piping|flow\s*(?:diagram|chart|loop|cell)|recirculat", re.I)
_DIRECTION = {"左": "left", "右": "right", "上": "up", "下": "down"}
# A request to preserve a route is not permission to change any of its endpoints.
_KEEP = re.compile(r"(?:保留|保持|不改变|不改)(?:原有|原来的|原)?(?:回流|流动|流向|箭头|管线|连接|管路|标注|标签|其他|其它|其余)(?:的)?(?:方向|关系|内容|位置|流向|连接)?(?:不变)?|(?:其余|其他|其它|别的)(?:部分|内容)?(?:都)?(?:别动|不动|不变|不要动|不改|保持不变)|(?:连接|回流方向|流向|管路|标注|标签)(?:保持)?不变|(?:keep|preserve) (?:the )?(?:return flow|flow direction|connections|everything else)(?: unchanged)?|(?:change nothing else|leave everything else unchanged)", re.I)
_NAME = r'(?P<name>“[^”]{1,100}”|"[^"]{1,100}"|「[^」]{1,100}」|[\w][\w .:()/-]{0,90}?)'


def handoff(source, digest, width, height):
    return {"guide": _DOC, "agent_step": "Inspect visible components and actual arrowheads. Bind the inlet/outlet of each line, not an inferred chemical role. If automatic recovery is incomplete, fill this map yourself for a flat drawing; for complex occlusion use the existing reviewed scene. Ask only about unresolved scientific facts.",
            "starter": {"source": str(source.resolve()), "sha256": digest, "apparatus_map": {
                "schema": "apparatus-map-v1", "width": width, "height": height, "nodes": [], "links": []}}}


def relevant(text):
    return bool(_KIND.search(text))


def automatic(path, request, inspection):
    """Do not replace measured 3-D, enhancement, named-group or chemistry plans."""
    generic = re.search(r"照原|原样|重绘|复刻|重建|复原|重画|还原|redraw|recreate|reproduce", request, re.I)
    if not (relevant(request) or generic) or re.search(r"图表|曲线|晶体|机理|统计|显微|图谱|谱图|数据图|chart|plot|spectrum|三维|3[ＤD]|模型旋转|剖面|分解图|爆炸图|chemical mechanism|cutaway|exploded|分组|组合|原生组|分层|grouped|separate groups", request, re.I):
        return None
    if inspection.get("review_required_native_labels") or inspection.get("shared_opaque_mesh_guide"):
        return None
    from apparatus_intake import inspect_map
    spec = inspect_map(path)
    if spec and spec.get("sha256") == inspection["sha256"]:
        # Check the proposed geometry before claiming an executable binding.
        try:
            from apparatus_map import _normalize
            _normalize(spec)
        except (ValueError, ImportError):
            return None
        return {"source": path.name, "sha256": inspection["sha256"], "apparatus_map": spec}
    return None


def move_request(text):
    bits = re.split(r"\s*[,，;；。]\s*", text.strip().rstrip("。."))
    if len(text)>300 or not bits or len(bits) > 6 or any(not _KEEP.fullmatch(x) for x in bits[1:]):
        return None
    zh = r"(?:请)?(?:帮我)?(?:只|仅)?(?:把|将)?(?:图中|图里|这张图中|这张图里)?(?:的)?\s*" + _NAME + r"\s*(?:向|往|朝|移到|移至|移动到|移动至|放到|(?=[左右上下](?:移|平移|挪)))([左右上下])(?:侧|边|方)?(?:平移|移动|挪动|移|挪)?"
    en = r"(?:please\s+)?move\s+(?:the\s+)?" + _NAME + r"\s+(?:to (?:the )?)?(left|right|up|down)"
    steps = r"(?:\s*(\d{1,5}(?:\.\d{1,4})?)\s*(?:像素|px))?"
    match = re.fullmatch(zh + steps, bits[0], re.I) or re.fullmatch(en + steps, bits[0], re.I)
    if not match:
        return None
    name, direction, amount = match.groups()
    if name.startswith(('“','「','"')):
        name = name[1:-1].strip()
    elif re.search(r"不|别|取消|禁止|示例|假如|如果|或者|以及|先|同时|然后|仅|只|和|与|再|说明|讨论|检查|建议|是否|能否|怎么|如何|能不能|告诉|请问|假设|要是|不要|可以|演示|试问|先别|(?:^|\s)(?:not|and|or|if|never)(?:\s|$)", name, re.I):
        return None
    if not name:
        return None
    direction = _DIRECTION.get(direction, direction.lower())
    if amount is None:
        return {"target": name, "direction": direction}
    delta = float(amount) * (-1 if direction in ("up", "left") else 1)
    return {"target": name, "dx": delta if direction in ("left", "right") else 0,
            "dy": delta if direction in ("up", "down") else 0}


def bind_move(source, edit):
    from apparatus_map import read_map
    try:
        spec = read_map(source)
    except (ValueError, KeyError, BadZipFile, OSError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("无法核实装置图绑定，请核对保存后的几何、名称与箭头，原文件保持不变。") from exc
    if not spec:
        return None
    name = edit["target"].casefold()
    aliases = ({"泵", "pump"}, {"反应器", "reactor"}, {"分离罐", "separator"}, {"储罐", "tank"})
    names = next((group for group in aliases if name in group), {name})
    matches = [n["id"] for n in spec["nodes"] if {n["id"].casefold(), n.get("label", "").strip().casefold()} & names]
    if len(matches) != 1:
        raise ValueError("需要在这张图中唯一确定部件，请使用选择窗格里的确切名称。")
    return {**edit, "target": matches[0]}


def describe_map(spec, source, digest):
    from PIL import Image
    from apparatus_map import _normalize
    if (not isinstance(spec, dict) or set(spec) - {"source", "sha256", "apparatus_map", "style_policy",
            "delivery_mode", "embed_reference", "visual_review", "require_split"}
            or spec.get("delivery_mode", "Native") != "Native" or spec.get("visual_review", False) is not False
            or spec.get("embed_reference", False) is not False or spec.get("require_split", True) is not True
            or spec.get("sha256") != digest or not isinstance(spec.get("apparatus_map"), dict)):
        raise ValueError("Expected one source-bound, native apparatus map without a host or other plans")
    if "style_policy" in spec and spec["style_policy"] != {"mode":"preserve"}:
        raise ValueError("Use a reviewed scene for a change of visual style")
    data = {"sha256": digest, **spec["apparatus_map"]}
    with Image.open(source, formats=["PNG", "JPEG"]) as img:
        if (data["sha256"] != digest or (data.get("width"), data.get("height")) != img.size
                or getattr(img, "is_animated", False) or img.getexif().get(274, 1) != 1):
            raise ValueError("The apparatus map must use the exact reference and its pixel dimensions")
    if not data.get("links"):
        raise ValueError("An apparatus map needs an explicit connection, not an isolated preset")
    return _normalize(data)


def _review(spec):
    colors, labels = {}, {}
    for edge in spec["links"]:
        role = edge["role"]
        if role not in ("leader", "directed"):
            colors.setdefault(edge.get("color","244350").upper(), set()).add(role)
    for node in spec["nodes"]:
        if node.get("label"):
            labels.setdefault(node["label"], []).append(node["id"])
    from collections import defaultdict
    ports = defaultdict(list)
    for edge in spec["links"]:
        if edge["role"] == "leader":
            continue
        for key, field in (("from", "source_port"), ("to", "target_port")):
            ports[(edge[key],edge[field])].append(edge["id"])
    return {"direction_only": [e["id"] for e in spec["links"] if e["role"] == "directed"],
            "shared_ports": [{"part":key[0],"port":key[1],"lines":ids} for key,ids in ports.items() if len(ids)>1],
            "same_label": {k:v for k,v in labels.items() if len(v)>1},
            "shared_strokes": {k:sorted(v) for k,v in colors.items() if len(v)>1},
            "check": "direction_only records arrowheads, not a process. Check ports, repeated labels and color roles against the source before restyling."}


def publish(source, destination, frozen, *, spec=None, edit=None, mode):
    """Stage, reopen, recheck the endpoint graph and all inputs before publishing."""
    from apparatus_map import build_map, move_part, read_map
    from reference_anchor_move import output_path
    dest = output_path(Path(destination))
    if dest.is_symlink() or dest.exists():
        raise FileExistsError(dest)
    digest = frozen[source]
    before = read_map(source) if edit else describe_map(spec, source, digest)
    if not before:
        raise ValueError("Missing apparatus map")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp:
        out = Path(temp)/"bundle"
        out.mkdir()
        deck = out/"figure.pptx"
        change = move_part(source,deck,**edit) if edit else build_map(before,deck)
        result = read_map(deck)
        def connections(data):
            return [(e["id"],e["from"],e["source_port"],e["to"],e["target_port"],e["role"]) for e in data["links"]]
        if not result or connections(result) != connections(before):
            raise ValueError("Apparatus endpoint identity changed")
        report = {"workflow":"reference_figure_reconstruction", "backend":"apparatus_map",
                  "delivery_mode":"Native", "delivery_status":"draft_pending_visual_review",
                  "review_required":True, "source_sha256":digest, "figure_sha256":sha256(deck.read_bytes()).hexdigest(),
                  "origin":mode, "review":_review(result), "map":result,
                  **{k:change[k] for k in ("target","changed","rerouted","dx","dy") if k in change}}
        (out/"reconstruction.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
        if any(sha256(p.read_bytes()).hexdigest()!=expected for p,expected in frozen.items()):
            raise ValueError("An input changed during reconstruction")
        if dest.is_symlink() or dest.exists():
            raise FileExistsError(dest)
        if edit and dest.suffix.lower() == ".pptx":
            # Publish a verified standalone copy; the graph travels inside it.
            import os
            os.link(deck, dest)
        else:
            out.rename(dest)
    return report
