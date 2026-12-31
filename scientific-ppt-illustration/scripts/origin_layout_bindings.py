"""Resolve graph pages before append; bind native FigurePage slots across revisions."""
import json
import math
import re
import secrets
from collections import Counter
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


def _requested(prior, key):
    # Stable slot token, not an assumption about the name accepted by Origin.
    token = digest(json.dumps([prior["id"], key]).encode())[:11]
    return "P" + token, "T" + token


def objects(prior, key):
    slot = prior["slots"].get(key, {})
    obj, tag = _requested(prior, key)
    return _short(slot.get("object", obj)), _short(slot.get("tag_name", tag))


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
                or "object" not in slot
                or slot.get("slot_id", slot["object"]) != _requested(prior, key)[0]):
            raise ValueError("Stale FigurePage slot identity")
        objects(prior, key)  # Validate both native names before any LabTalk interpolation.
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


def _names(op):
    op.set_lt_str("spiLayoutNames", "")
    op.lt_exec("spiRC=0;spiRC=spi_layout_names();")
    raw = op.get_lt_str("spiLayoutNames")
    status = op.lt_float("spiRC")
    if status != 1 or not raw or not raw.startswith("|") or not raw.endswith("|"):
        raise ValueError(f"Cannot read FigurePage object names: status={status}, size={len(raw or '')}")
    return Counter(raw[1:-1].split("|")) if raw != "|" else Counter()


def insert(op, record, key, args):
    """Learn the actual native name only immediately after a successful insertion."""
    op.lt_exec(f"spiRC=0;spiRC=spi_insert({args});")
    if op.lt_float("spiRC") != 1:
        raise ValueError(f"{key}: cannot insert layout graph")
    slot = record["slots"][key]
    graph = _short(slot["target"])
    op.set_lt_str("spiLayoutObject", "")
    op.lt_exec(f'spiRC=0;spiRC=spi_layout_probe("","{graph}");')
    status = op.lt_float("spiRC")
    if status != 1:
        raise ValueError(f"{key}: cannot identify unique new link to {graph}, status={status}")
    slot["object"] = _short(op.get_lt_str("spiLayoutObject"))


def add_label(op, record, key, text, x, y, font):
    requested = _requested(record, key)[1]
    before = _names(op)
    if any(name.casefold() == requested.casefold() for name in before):
        raise ValueError(f"{key}: requested label already exists")
    op.lt_exec(f'label -s -n {requested} "{text}";')
    after = _names(op)
    delta = after - before
    if before - after or sum(delta.values()) != 1:
        raise ValueError(f"{key}: could not isolate new label {requested}; added={dict(delta)}, removed={dict(before-after)}")
    tag = _short(next(iter(delta)))
    if sum(n for name, n in after.items() if name.casefold() == tag.casefold()) != 1:
        raise ValueError(f"{key}: ambiguous native label {tag}")
    record["slots"][key]["tag_name"] = tag
    op.lt_exec(f"{tag}.fsize={font};{tag}.attach=1;{tag}.left={x};{tag}.top={y};")


def _native_slot(op, obj, graph, tag, phase):
    """Check the exact slot; read coordinates from the proven native link API."""
    op.set_lt_str("spiLayoutObject", "")
    op.lt_exec(f'spiRC=0;spiRC=spi_layout_probe("{obj}","{graph}");')
    status = op.lt_float("spiRC")
    observed = op.get_lt_str("spiLayoutObject")
    rect = []
    for i in range(1, 5):
        op.lt_exec(f'spiRC=-99;spiRC=spi_verify("FigurePage","{graph}","",0,0,-{i},0);')
        rect.append(op.lt_float("spiRC"))
    detail = (f"{phase}: object={obj}, graph={graph}, tag={tag}, status={status}; "
              f"native_name={observed!r}, rect={rect}")
    if status != 1 or not observed or observed.casefold() != obj.casefold():
        reason = {
            -1: "missing page", -2: "missing layout layer", -3: "missing or duplicate link",
            -4: "missing named object",
        }.get(status, "unverified native object")
        raise ValueError(f"FigurePage {reason}; {detail}")
    if not all(math.isfinite(v) and v >= 0 for v in rect):
        raise ValueError(f"Invalid native Rect={rect}; {detail}")
    if not tag:
        return rect, None, None
    # Text labels are LabTalk objects; the linked graph pictures are not.
    pos = [op.lt_float(tag + "." + k) for k in ("left", "top", "fsize")]
    op.set_lt_str("spiTag", "")
    op.lt_exec(f"spiTag$={tag}.text$;")
    text = op.get_lt_str("spiTag")
    if not text or not all(math.isfinite(v) for v in pos):
        raise ValueError(f"Unreadable label: {detail}, tag_geometry={pos}, has_text={bool(text)}")
    return rect, pos, text


def _near(a, b, tolerance=2):
    return all(abs(x-y) <= tolerance for x, y in zip(a, b, strict=True))


def inspect(op, record, *, verify, phase="reopen"):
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
    inventory = Counter()
    for name, count in _names(op).items():
        inventory[name.casefold()] += count
    used_tags = set()
    for key, s in record["slots"].items():
        obj, tag = objects(record, key)
        if s["label"] is not None:
            if inventory[tag.casefold()] != 1 or tag.casefold() in used_tags:
                raise ValueError(f"{phase} {key}: missing or ambiguous native label {tag}")
            used_tags.add(tag.casefold())
        graph = _short(s["target"])
        rect, pos, text = _native_slot(op, obj, graph, tag if s["label"] is not None else "", phase)
        x, y, w, h = rect
        if (graph not in names or min(x, y) < -2 or min(w, h) <= 0
                or x+w > size[0]+2 or y+h > size[1]+2):
            raise ValueError(f"{key}: invalid layout object or bounds")
        coords = ",".join(str(round(v)) for v in rect)
        op.lt_exec(f'spiRC=0;spiRC=spi_verify("FigurePage","{graph}","{obj}",{coords});')
        if op.lt_float("spiRC") != 1 or verify and not _near(rect, s["rect"]):
            raise ValueError(f"{phase} {key}: {obj} -> {graph}, link or placement changed; "
                             f"expected {s['rect']}, observed {rect}")
        # Keep the same tolerance baseline through save and reopen.
        if not verify:
            s["rect"] = rect
        if s["label"] is not None:
            if not text or pos[2] <= 0 or verify and (
                    text != s["label"] or not _near(pos[:2], s["tag"][:2])
                    or abs(pos[2] - s["tag"][2]) > .05):
                raise ValueError(f"{phase} {key}: {tag} label changed; "
                                 f"expected {s['tag']}, observed {pos}, text_match={text == s['label']}")
            if not verify:
                s.update(label=text, tag=pos)


def bind(record, panel, rect, tag):
    key = panel["panel_id"]
    obj = _requested(record, key)[0]
    slot = dict(slot_id=obj, object=obj, tag_name=objects(record, key)[1], source=Path(panel["source"]).name, graph=panel["graph"],
                long_name=panel["long_name"], target=panel["target"], rect=list(map(round, rect)),
                label=panel.get("label"), tag=tag)
    record["slots"][key] = slot
    coords = ",".join(str(round(v)) for v in rect)
    return f'"FigurePage","{slot["target"]}","{obj}",{coords}'


def replace(op, record, panels):
    inspect(op, record, verify=False, phase="read author edits")
    for p in panels:
        key = p["panel_id"]
        old = record["slots"][key]
        obj, graph = old["object"], old["target"]
        op.lt_exec(f'spiRC=0;spiRC=spi_layout_edit("{obj}","{graph}",1,0,0);')
        status = op.lt_float("spiRC")
        if status != 1:
            raise ValueError(f"{key}: cannot detach {obj} from {graph}, native status={status}")
        op.lt_exec(f'spiRC=0;spiRC=spi_verify("FigurePage","{graph}","",0,0,-1,0);')
        if op.lt_float("spiRC") != -1:
            raise ValueError(f"{key}: old graph still linked")
        args = bind(record, dict(p, label=old["label"]), old["rect"], old["tag"])
        insert(op, record, key, args)
    inspect(op, record, verify=True, phase="replacement before save")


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
