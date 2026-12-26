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
            try:
                peers = []
                for i,(data,box) in enumerate(copies):
                    f = root/f"peer{i}.opju"
                    f.write_bytes(data)
                    peers.append(measure(op,reopen(op,f,None),box))
                goal = consensus(peers)
                result = transfer(op,work,saved,goal)
            finally:
                # A composite workflow may retain this private Origin session
                # beyond the temporary folder. Release the project's file lock.
                op.new()
        if pins != [digest(f.read_bytes()) for f in paths] or digest(work.read_bytes()) != pins[0]:
            raise ValueError("Source changed")
        result.update(peers=peers, goal=goal, sources=pins, selected=refs, output_sha256=digest(saved.read_bytes()))
        json.dumps(result, allow_nan=False)
        os.link(saved,output)
        return result


def _group_colors(op, plots):
    """Observe native increment lists. Plot.color alone only reports the base."""
    starts = [i for i, p in enumerate(plots) if p.group == 1]
    if not starts:
        return []
    helper = Path(__file__).with_name("origin_group_palette.c").resolve()
    previous = op.get_lt_str("spiLineGroupSource")
    try:
        op.set_lt_str("spiLineGroupSource", str(helper))
        if op.lt_float('run.LoadOC("%(spiLineGroupSource$)",16)') != 0:
            raise ValueError("Cannot inspect native group colors")
    finally:
        op.set_lt_str("spiLineGroupSource", previous or "")
    palettes = []
    for index, start in enumerate(starts):
        end = start+1
        while end < len(plots) and plots[end].group == 2:
            end += 1
        count = end-start
        if count < 2 or plots[start].colorinc != 1:
            raise ValueError("Require ordinary native line groups with unit color increment")
        values = [op.lt_float(f"spi_peer_group_color({index},{count},{i})") for i in range(count)]
        if not all(0 <= v <= 0xffffff and int(v) == v for v in values):
            raise ValueError("Cannot verify native group palette")
        palettes.append(["#" + int(v).to_bytes(3, "little").hex().upper() for v in values])
    return palettes


def _panel_state(op, path):
    """Compare a full, single-sheet, shared-X embedded project before and after."""
    from openpyxl.utils import get_column_letter

    graph = reopen(op, path, None)
    style = measure(op, graph)
    plots = graph[0].plot_list()
    books = list(op.pages("w"))
    if len(books) != 1 or len(books[0]) != 1 or list(op.pages("m")):
        raise ValueError("Require one embedded data worksheet")
    sheet = books[0][0]
    names = [p.name for p in plots]
    expected = [books[0].name + "_" + get_column_letter(i+2) for i in range(len(plots))]
    if (sheet.cols != len(plots)+1 or names != expected or sheet.rows < 2):
        raise ValueError("Require complete shared-X worksheet and ordered plot bindings")
    for i in range(sheet.cols):
        values = sheet.to_list(i)
        if len(values) != sheet.rows or any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
            raise ValueError("Missing or non-numeric embedded worksheet observations")
    legend = graph[0].label("Legend")
    linked = [rf"\l({i}) %({i})" for i in range(1, len(plots)+1)]
    if not legend or op.lt_float("legend.show") != 1 or legend.text.split() != " ".join(linked).split():
        raise ValueError("Require a visible, linked legend in source order")
    return dict(fingerprint=fingerprint(op), groups=style["groups"], plots=names, legend=linked,
                axes=[list(graph[0].xlim), list(graph[0].ylim)], rows=sheet.rows,
                base_colors=[list(p.color) for p in plots], increments=[p.colorinc for p in plots],
                group_palettes=_group_colors(op, plots))


def _page_slot(box, size):
    """Only shrink within the original object, keeping the centre fixed."""
    x, y, w, h = box
    a, b = size
    if (not all(math.isfinite(n) for n in box + size) or min(w,h,a,b) <= 0
            or min(x,y) < 0 or a > w or b > h):
        raise ValueError("Matched page would exceed the authorized target frame")
    return [x+(w-a)/2, y+(h-b)/2, a, b]


def _validate_frame(z, row, key):
    from origin_package import P, A, xml
    frames = [n for n in xml(z, row["slide_part"]).iter(P+"graphicFrame")
              if n.find(P+"nvGraphicFramePr/"+P+"cNvPr").get("name") == key.split("/",1)[1]]
    if (len(frames) != 1 or frames[0].getparent().tag != P+"spTree"
            or frames[0].find(P+"xfrm").attrib
            or any(c.attrib for c in frames[0].iter(A+"srcRect"))
            or any(c.attrib for c in frames[0].iter(A+"xfrm"))):
        raise ValueError("Require a unique, untransformed full-page Origin object")


def return_to_deck(deck, output, key, peers, expected_sha256):
    """Return one selected panel to a new deck, never to a live application."""
    from origin_figures import publish
    from origin_package import private_targets, replace

    if (output.suffix.lower() != ".pptx" or output.exists() or output.is_symlink()
            or deck.suffix.lower() != ".pptx" or len(peers) < 2 or key in peers
            or len(set(peers)) != len(peers)
            or any(ref.split("/",1)[0] != key.split("/",1)[0] for ref in peers)):
        raise ValueError("Require a new PPTX and distinct same-slide target and peers")
    with TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp).resolve()
        base = root/"base.pptx"
        base.write_bytes(deck.read_bytes())
        if digest(base.read_bytes()) != expected_sha256:
            raise ValueError("Deck changed after binding")
        inventory = scan(base)
        if not set([key, *peers]) <= inventory.keys():
            raise ValueError("Unknown target or peer object")
        old = inventory[key]
        target = root/"target.opju"
        with ZipFile(base) as z:
            private_targets(z, [key], inventory)
            for name in [key, *peers]:
                _validate_frame(z, inventory[name], name)
            target.write_bytes(contents(z.read(old["ole"])))
        matched = root/"matched.opju"
        donor = root/"figures.pptx"
        candidate = root/"candidate.pptx"
        with origin_session() as op:
            before = _panel_state(op, target)
            report = run(target, matched, peers, base)
            if report["fingerprint"] != before["fingerprint"] or _panel_state(op, matched) != before:
                raise ValueError("Style transfer changed source bindings, axes, groups or linked legend")
            size = report["place_full_page_mm"]
            w,h = size
            # Fit within the existing frame even when the host rounds its
            # page aspect. Still require the original effective-size checks.
            fit = min(1., old["box_mm"][2]/w, old["box_mm"][3]/h)
            if (any(abs(v*(1-fit)) > .05 for v in report["goal"]["frame_mm"])
                    or any(abs(v*(1-fit)) > .005 for v in report["effective_pt"].values())):
                raise ValueError("Matched page would exceed the authorized target frame")
            h *= fit
            w *= fit
            item = dict(id="matched", size=size, frame=[0,0,w,h], ink=[0,0,w,h],
                        _project=matched, graph=None)
            publish(op, root, [dict(options=dict(page=[w+20,h+20], labels=False, strict_clipboard=True),
                                    panels=[item], layout=dict(frames={"matched":[10,10,w,h]}))])
            new = scan(donor)["1/matched"]
            dw,dh = new["box_mm"][2:]
            actual = _page_slot(old["box_mm"], [dw*h/dh,h])
            placement = dict(donor="1/matched", donor_plot=[0,0,1,1], target_plot_mm=actual)
            check = replace(base, donor, {key:placement}, candidate)
            if any(check[k] != v for k,v in inventory.items() if k != key):
                raise ValueError("Unselected Origin panel changed")
            saved = root/"returned.opju"
            with ZipFile(candidate) as z:
                saved.write_bytes(contents(z.read(check[key]["ole"])))
            if _panel_state(op, saved) != before:
                raise ValueError("Embedded Origin data, groups or linked legend changed")
            reopened = measure(op, reopen(op, saved, None), check[key]["box_mm"])
            if (reopened["font"] != report["goal"]["font"]
                    or any(abs(a-b) > .05 for a,b in zip(reopened["frame_mm"],report["goal"]["frame_mm"]))
                    or any(abs(reopened["points"][k]-report["effective_pt"][k]) > .005 for k in POINTS)):
                raise ValueError("Effective embedded frame or point sizes changed")
        if digest(deck.read_bytes()) != expected_sha256:
            raise ValueError("Source deck changed before publication")
        result = dict(report, stage="peer_ppt", target_panel=key, ppt_written=True,
                      input_sha256=expected_sha256, output=str(output), output_sha256=digest(candidate.read_bytes()),
                      embedded_before=old, embedded_after=check[key], placement_mm=check[key]["box_mm"],
                      other_panels_verified=len(check)-1, groups=before["groups"], readback=before,
                      embedded_style=reopened, activation="not tested", edit_writeback="not tested")
        json.dumps(result, allow_nan=False)
        os.link(candidate, output)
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
