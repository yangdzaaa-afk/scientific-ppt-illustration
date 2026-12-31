"""Resolve graph pages before append; bind native FigurePage slots across revisions."""
import json
import math
import re
import secrets
from pathlib import Path

from origin_package import digest

WARNING = ("Only the selected graph pages are linked into the layout. Whole source "
           "projects, unselected data and previous graph versions can travel in the "
           "OPJU; review the entire project before sharing.")


def resolve_graph(graphs, name):
    pages = list(graphs)
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise ValueError("Use a nonempty graph name")
    matches = [g for g in pages if name is None or name in (g.name, getattr(g, "lname", ""))]
    if len(matches) != 1:
        choices = [g.name for g in matches or pages]
        raise ValueError(f"Choose one graph for {name!r} from {choices}")
    return matches[0]


def sidecar(path):
    return path.with_name(path.name + ".layout.json")


def _short(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
        raise ValueError("Unsupported native graph short name")
    return name


def objects(prior, key):
    # Tie the native object name to this layout AND slot, never to a row index.
    token = digest(json.dumps([prior["id"], key]).encode())[:11]
    return "P" + token, "T" + token


def _seal(record):
    fields = [record["id"], record["slots"]]
    return digest(json.dumps(fields, sort_keys=True).encode())


def _load(path):
    mapping = sidecar(path)
    if not mapping.is_file():
        raise ValueError(f"Supply the original slot map {mapping.name} with the edited layout")
    prior = json.loads(mapping.read_text(encoding="utf-8-sig"))
    if (not isinstance(prior, dict) or prior.get("schema") != "FigurePage/1"
            or not isinstance(prior.get("id"), str)
            or not isinstance(prior.get("slots"), dict) or not 1 <= len(prior["slots"]) <= 36):
        raise ValueError("Invalid FigurePage map")
    if prior.get("bindings") != _seal(prior):
        raise ValueError("Changed FigurePage map; supply the original mapping")
    seen = set()
    for key, slot in prior["slots"].items():
        if (not key.strip() or not isinstance(slot, dict) or "label" not in slot
                or slot.get("object") != objects(prior, key)[0]):
            raise ValueError("Stale FigurePage slot identity")
        graph = _short(slot.get("target")).casefold()
        if graph in seen:
            raise ValueError("Duplicate FigurePage graph binding")
        seen.add(graph)
    return prior


def plan(config, base):
    """Validate mapping without opening Origin. Only missing requests require input."""
    if not isinstance(config, dict) or set(config) - {
        "page_mm", "gap_mm", "margin_mm", "columns", "align", "aspect",
        "label_pt", "layout_from", "panels"
    }:
        raise ValueError("Unsupported layout option")
    panels = config.get("panels")
    if not isinstance(panels, list) or not 1 <= len(panels) <= 36:
        raise ValueError("Specify 1–36 panels")
    prior = None
    if "layout_from" not in config:
        size = config.get("page_mm")
        if not isinstance(size, (list, tuple)) or len(size) != 2:
            raise ValueError("Specify page_mm as [width, height]")
    if "layout_from" in config:
        if set(config) - {"layout_from", "panels"}:
            raise ValueError("Use only layout_from and panels to preserve the author's layout")
        if not isinstance(config["layout_from"], str) or not config["layout_from"].strip():
            raise ValueError("Specify layout_from")
        prior = _load(base / config["layout_from"])
    result, seen, missing = [], set(), []
    for p in panels:
        if (not isinstance(p, dict) or set(p) - {"source", "graph", "label", "panel_id"}
                or not isinstance(p.get("source"), str) or not p["source"].strip()):
            raise ValueError("Expected source and optional graph, panel_id, label")
        for field in ("graph", "panel_id", "label"):
            if field in p and (not isinstance(p[field], str) or not p[field].strip()):
                raise ValueError(f"Invalid panel {field}")
        if "label" in p and not re.fullmatch("[A-Za-z0-9]{1,3}", p["label"]):
            raise ValueError("Use a short panel label")
        key = p.get("panel_id")
        if not prior:
            key = key or p.get("label") or p.get("graph") or Path(p["source"]).stem
        elif not key:
            # Only a unique saved identity is evidence. A row position is never one.
            matches = [k for k, s in prior["slots"].items()
                       if "graph" in p and p["graph"] in (s.get("graph"), s.get("long_name"))]
            if "label" in p:
                labels = [k for k, s in prior["slots"].items() if s["label"] == p["label"]]
                matches = [k for k in labels if not matches or k in matches]
            if len(matches) == 1:
                key = matches[0]
        if not key or key in seen or (prior and key not in prior["slots"]):
            missing.append(p.get("graph", p["source"]))
            continue
        if prior and "label" in p and p["label"] != prior["slots"][key]["label"]:
            raise ValueError(f"{key}: omit label to preserve the saved numbering")
        seen.add(key)
        item = dict(p, panel_id=key)
        if prior and "panel_id" not in p:
            item["_inferred"] = prior["slots"][key]
        result.append(item)
    if missing:
        raise ValueError(f"Specify a unique panel_id for {missing}")
    return result, prior


def _open(op, path):
    op.new()
    if not op.open(str(path)):
        raise ValueError("Cannot open staged Origin project")


def prepare(op, directory, base, panels, template):
    """Resolve against isolated copies. Avoid relying on Origin's automatic renaming."""
    from origin_projects import stage

    inputs = {}
    used = set()
    if template:
        _open(op, template)
        used.update(g.name.casefold() for g in op.graph_list("p"))
    for p in panels:
        path = (base / p["source"]).resolve(strict=True)
        # Resolve hard links as well as symlinks and relative path aliases.
        source = next((q for q in inputs if q.samefile(path)), path)
        inputs.setdefault(source, []).append(p)
    imports, issues = [], []
    for path, requests in inputs.items():
        copy = stage(path, directory)
        _open(op, copy)
        pages = list(op.graph_list("p"))
        chosen = {}
        for p in requests:
            try:
                g = resolve_graph(pages, p.get("graph"))
            except ValueError as exc:
                issues.append(f"{p['panel_id']}: {exc}")
                continue
            name = _short(g.name)
            old = p.get("_inferred")
            if (old and name == old["graph"] and old.get("long_name")
                    and getattr(g, "lname", "") != old["long_name"]):
                issues.append(f"{name}: graph title changed; specify panel_id")
                continue
            if name in chosen:
                raise ValueError(f"{path.name}: graph {name} requested more than once")
            chosen[name] = (g, p)
        if issues:
            continue
        names = {g.name.casefold() for g in pages}
        renamed = False
        for name, (g, p) in chosen.items():
            p.update(graph=name, long_name=getattr(g, "lname", ""), target=name)
            # A colliding *unselected* page could also take a selected short
            # name during append. Isolate every target when merging projects.
            if used or name.casefold() == "figurepage":
                alias = "G" + secrets.token_hex(5)
                if alias.casefold() in used | names:
                    raise ValueError("Graph alias conflict")
                g.name = alias
                if g.name != alias:
                    raise ValueError(f"Cannot isolate {name} on a disposable copy")
                names.add(alias.casefold())
                p["target"] = alias
                renamed = True
        if renamed:
            copy = directory / f"import{len(imports)}.opju"
            if not op.save(str(copy)):
                raise ValueError("Cannot stage distinct graph names")
        used.update(names)
        imports.append((copy, requests))
    if issues:
        raise ValueError("; ".join(issues))

    if template:
        _open(op, template)
    else:
        op.new()
    for copy, requests in imports:
        before = {g.name.casefold() for g in op.graph_list("p")}
        op.set_lt_str("spiPath", str(copy))
        op.lt_exec('pe_cd /; doc -a "%(spiPath$)";')
        added = {g.name for g in op.graph_list("p") if g.name.casefold() not in before}
        if any(p["target"] not in added for p in requests):
            raise ValueError("Appended graph identity changed; refusing positional fallback")
    pages = {g.name: g for g in op.graph_list("p")}
    return [pages[p["target"]] for p in panels]


def activate(op):
    op.lt_exec("win -a FigurePage;")
    if op.get_lt_str("%H") != "FigurePage":
        raise ValueError("Missing FigurePage")
    size = [op.lt_float("page." + k) for k in ("width", "height")]
    if op.lt_float("page.unit") != 1 or not all(0 < v < 1e6 for v in size):
        raise ValueError("Invalid FigurePage units or size")
    return size


def _read(op, obj, fields):
    values = [op.lt_float(obj + "." + k) for k in fields]
    if not all(math.isfinite(v) for v in values):
        raise ValueError(f"Cannot inspect native object {obj}")
    return values


def _near(a, b, tolerance=2):
    return all(abs(x-y) <= tolerance for x, y in zip(a, b, strict=True))


def inspect(op, record, *, verify):
    """Cross-check named objects with the existing native graph-link probe."""
    size = activate(op)
    if verify and not _near(size, record["size"], 1):
        raise ValueError("Layout size changed")
    record["size"] = size
    names = {g.name for g in op.graph_list("p")}
    linked = {s["target"] for s in record["slots"].values()}
    for other in names - linked:
        graph = _short(other)
        op.lt_exec(f'spiRC=0;spiRC=spi_verify("FigurePage","{graph}","",0,0,-1,0);')
        if op.lt_float("spiRC") != -1:
            raise ValueError(f"Unexpected graph on FigurePage: {graph}")
    for key, s in record["slots"].items():
        obj, tag = objects(record, key)
        graph = _short(s["target"])
        rect = _read(op, obj, ("left", "top", "width", "height"))
        x, y, w, h = rect
        if (graph not in names or min(x, y) < -2 or min(w, h) <= 0
                or x+w > size[0]+2 or y+h > size[1]+2):
            raise ValueError(f"{key}: invalid layout object or bounds")
        coords = ",".join(str(round(v)) for v in rect)
        op.lt_exec(f'spiRC=0;spiRC=spi_verify("FigurePage","{graph}","{obj}",{coords});')
        if op.lt_float("spiRC") != 1 or verify and not _near(rect, s["rect"]):
            raise ValueError(f"{key}: graph link or placement changed")
        s["rect"] = rect
        if s["label"] is not None:
            pos = _read(op, tag, ("left", "top", "fsize"))
            op.set_lt_str("spiTag", "")
            op.lt_exec(f"spiTag$={tag}.text$;")
            text = op.get_lt_str("spiTag")
            if not text or pos[2] <= 0 or verify and (
                    text != s["label"] or not _near(pos[:2], s["tag"][:2])
                    or abs(pos[2] - s["tag"][2]) > .05):
                raise ValueError(f"{key}: layout label changed")
            s.update(label=text, tag=pos)


def bind(record, panel, rect, tag):
    key = panel["panel_id"]
    obj = objects(record, key)[0]
    slot = dict(object=obj, source=Path(panel["source"]).name, graph=panel["graph"],
                long_name=panel["long_name"], target=panel["target"], rect=rect,
                label=panel.get("label"), tag=tag)
    record["slots"][key] = slot
    coords = ",".join(str(round(v)) for v in rect)
    return f'"FigurePage","{slot["target"]}","{obj}",{coords}'


def replace(op, record, panels):
    inspect(op, record, verify=False)
    for p in panels:
        key = p["panel_id"]
        old = record["slots"][key]
        obj, graph = old["object"], old["target"]
        op.lt_exec(f'label -r {obj};spiRC=0;spiRC=spi_verify("FigurePage","{graph}","",0,0,-1,0);')
        if op.lt_float("spiRC") != -1:
            raise ValueError(f"{key}: old graph still linked")
        args = bind(record, dict(p, label=old["label"]), old["rect"], old["tag"])
        op.lt_exec(f"spiRC=0;spiRC=spi_insert({args});")
        if op.lt_float("spiRC") != 1:
            raise ValueError(f"{key}: cannot replace graph")
    inspect(op, record, verify=True)


def finish(op, directory, output, record):
    from origin_projects import publish
    path = directory / "figure.opju"
    if not op.save(str(path)):
        raise ValueError("Layout save failed")
    _open(op, path)
    inspect(op, record, verify=True)
    op.new()
    deliver(path, output, record, publish)


def deliver(path, output, record, publish):
    mapping = sidecar(output)
    record["bindings"] = _seal(record)
    stream = mapping.open("x", encoding="utf-8")
    try:
        with stream:
            json.dump(record, stream, ensure_ascii=False, indent=2, allow_nan=False)
        publish(path, output)
    except BaseException:
        mapping.unlink()
        raise
    print(json.dumps({"layout_map": mapping.name, "warning": WARNING}))
