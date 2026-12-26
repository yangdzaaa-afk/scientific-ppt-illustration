# SPDX-License-Identifier: MIT
"""Match one isolated Origin line graph to explicitly selected full-page peers."""
import argparse
import json
import math
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from origin_native import reframe, reopen, style_graph
from origin_package import contents, digest, scan
from origin_projects import fingerprint
from origin_publication import source_points, stored_points
from origin_session import origin_session
from origin_style import summarize

POINTS = ("tick_pt", "title_pt", "axis_pt", "line_pt")


def measure(op, graph, box=None):
    if len(graph) != 1:
        raise ValueError("Exclude insets and multi-layer panels")
    layer = graph[0]
    plots = layer.plot_list()
    if not plots or any(layer.get_int(f"plot{i+1}.pid") != 200 for i in range(len(plots))):
        raise ValueError("Only ordinary native line panels are peers")
    old = int(op.lt_float("layer.unit"))
    try:
        info = summarize(op, graph, 0, False)
        w, h, factor = [op.lt_float("layer."+k) for k in ("width","height","factor")]
    finally:
        op.lt_exec(f"layer.unit={old};")
    l,t,r,b = info["observed"]["margins_percent_ltrb"]
    page = [w*100/(100-l-r), h*100/(100-t-b)]
    if not all(math.isfinite(v) and v > 0 for v in [*page, w,h,factor]):
        raise ValueError("Unknown layer scale")
    scale = 1.0
    if box is not None:
        scale = box[2]/page[0]
        if scale <= 0 or not math.isclose(scale, box[3]/page[1], rel_tol=.005):
            raise ValueError("Stretched or cropped page")
    profile = info["profile"]
    if any(k not in profile for k in (*POINTS, "font")):
        raise ValueError("Ambiguous axis, title, font or line style")
    return dict(frame_mm=[w*scale,h*scale], native_mm=[w,h], layer_factor=factor,
                page_mm=page, font=profile["font"], scale=scale,
                groups=[p.group for p in plots], axes=[a["scale"] for a in info["observed"]["axes"]],
                points={k:profile[k]*scale*factor for k in POINTS})


def consensus(peers):
    if len(peers)<2 or any(p["axes"] != peers[0]["axes"] or p["font"] != peers[0]["font"] for p in peers):
        raise ValueError("Need at least two comparable graphs with matching fonts and axis scales")
    def shared(values):
        if min(values)<=0 or max(values)/min(values)>1.02:
            raise ValueError("Peer metrics disagree, choose a consistent group")
        return median(values)
    return dict(frame_mm=[shared([p["frame_mm"][i] for p in peers]) for i in range(2)],
                points={k:shared([p["points"][k] for p in peers]) for k in POINTS},
                font=peers[0]["font"], axes=peers[0]["axes"])


def transfer(op, target, saved, goal):
    graph = reopen(op, target, None)
    before = fingerprint(op)
    original = measure(op, graph)
    if original["axes"] != goal["axes"]:
        raise ValueError("Target axis scales differ")
    w,h = goal["frame_mm"]
    reframe(op, graph, w/h)
    state = measure(op, graph)
    pts = stored_points(source_points(goal["points"], state["native_mm"][1], h, state["layer_factor"]))
    style_graph(op, graph, dict(pts, font=goal["font"]))
    del graph
    if not op.save(str(saved)):
        raise ValueError("Origin save failed")
    graph = reopen(op, saved, None)
    actual = measure(op, graph)
    if before != fingerprint(op) or actual["groups"] != original["groups"] or actual["axes"] != goal["axes"]:
        raise ValueError("Data, axes or plot groups changed")
    scale = h/actual["native_mm"][1]
    if not math.isclose(scale*actual["native_mm"][0], w, abs_tol=.05) or actual["font"] != goal["font"]:
        raise ValueError("Frame or font mismatch after reopen")
    effective = {k:v*scale for k,v in actual["points"].items()}
    for k,v in effective.items():
        step = .5 if k in ("tick_pt","title_pt") else .1
        if abs(v-goal["points"][k]) > step*scale*actual["layer_factor"]*.501 + .0005:
            raise ValueError(f"{k} did not persist within Origin rounding")
    return dict(fingerprint=before, original=original, reopened=actual, effective_pt=effective,
                place_full_page_mm=[v*scale for v in actual["page_mm"]])


def run(target, output, refs, deck=None):
    if len(set(refs)) != len(refs) or len(refs)<2 or output.exists() or output.is_symlink():
        raise ValueError("Need distinct peers and a new output")
    if target.suffix.lower() != ".opju" or output.suffix.lower() != ".opju":
        raise ValueError("Use an existing target OPJU and new OPJU")
    if deck:
        if deck.suffix.lower() != ".pptx":
            raise ValueError("Use a trusted PPTX")
        deck = deck.resolve()
    paths = [target, deck] if deck else [target, *(Path(f).resolve() for f in refs)]
    if len(set(paths)) != len(paths) or (not deck and any(f.suffix.lower() != ".opju" for f in paths)):
        raise ValueError("Target cannot be a peer")
    pins = [digest(f.read_bytes()) for f in paths]
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)
        work = root/"target.opju"
        work.write_bytes(target.read_bytes())
        copies = []
        if deck:
            from origin_package import P, A, xml
            inventory = scan(deck)
            with ZipFile(deck) as z:
                for key in refs:
                    item = inventory[key]
                    frames = [n for n in xml(z,item["slide_part"]).iter(P+"graphicFrame")
                              if n.find(P+"nvGraphicFramePr/"+P+"cNvPr").get("name")==key.split("/",1)[1]]
                    if not frames or any(list(n.iterancestors(P+"grpSp")) or n.find(P+"xfrm").attrib
                                         or any(c.attrib for c in n.iter(A+"srcRect")) for n in frames):
                        raise ValueError("Use untransformed full-page Origin frames")
                    copies.append((contents(z.read(item["ole"])), item["box_mm"]))
        else:
            copies = [(f.read_bytes(),None) for f in paths[1:]]
        if any(digest(data) == pins[0] for data,_ in copies):
            raise ValueError("Target or a copy of it cannot define its own style")
        if len({digest(data) for data,_ in copies})!=len(refs):
            raise ValueError("Duplicate reference payload")
        saved = root/"styled.opju"
        with origin_session() as op:
            peers = []
            for i,(data,box) in enumerate(copies):
                f = root/f"peer{i}.opju"
                f.write_bytes(data)
                peers.append(measure(op,reopen(op,f,None),box))
            goal = consensus(peers)
            result = transfer(op,work,saved,goal)
        if pins != [digest(f.read_bytes()) for f in paths] or digest(work.read_bytes()) != pins[0]:
            raise ValueError("Source changed")
        result.update(peers=peers, goal=goal, sources=pins, selected=refs, output_sha256=digest(saved.read_bytes()))
        json.dumps(result, allow_nan=False)
        os.link(saved,output)
        return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--deck",type=Path)
    p.add_argument("--peer",action="append",required=True)
    p.add_argument("--allow-host",required=True,action="store_true")
    a = p.parse_args()
    try:
        print(json.dumps(run(a.target.resolve(),a.output.absolute(),a.peer,a.deck),allow_nan=False))
    except (ValueError,KeyError,OSError) as e:
        p.error(str(e))
