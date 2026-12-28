# SPDX-License-Identifier: MIT
"""Place native slide artwork, images and existing embedded figures at publication size.

Only copy the selected drawing tree and its embedded resources. Never import
masters, notes, macros, or unrelated slides. OLE drawings remain top-level so
that the existing ChemDraw and Origin revision tools can still address them.
"""

from contextlib import nullcontext
from copy import deepcopy
from itertools import count, groupby
from pathlib import Path

from origin_package import A, P, R

EMU = 36000
PT = 72 / 25.4


def artwork(panel):
    return "native" in panel or "image" in panel


def contain(size, box):
    x, y, w, h = box
    iw, ih = size
    ratio = min(w / iw, h / ih)
    return [x + (w - iw * ratio) / 2, y + (h - ih * ratio) / 2, iw * ratio, ih * ratio]


def slide_size(path, number):
    from zipfile import ZipFile

    from origin_package import xml

    if path.suffix.lower() != ".pptx":
        raise ValueError("native requires a PPTX slide")
    with ZipFile(path) as z:
        root = xml(z, "ppt/presentation.xml")
        if type(number) is not int or not 1 <= number <= len(root.find(P + "sldIdLst")):
            raise ValueError("Use an existing one-based slide number")
        return [int(root.find(P + "sldSz").get(k)) for k in ("cx", "cy")]


def _scale_text_and_strokes(node, scale):
    # PowerPoint applies group transforms to geometry but leaves absolute
    # styles in document units. Never scale baseline percentages or rotations.
    attributes = {
        "ln": ("w",),
        "rPr": ("sz", "spc"),
        "defRPr": ("sz", "spc"),
        "endParaRPr": ("sz",),
        "spcPts": ("val",),
        "pPr": ("marL", "marR", "indent"),
        "outerShdw": ("dist", "blurRad"),
        "innerShdw": ("dist", "blurRad"),
        "glow": ("rad",),
        "softEdge": ("rad",),
        "bevelT": ("w", "h"),
        "bevelB": ("w", "h"),
        "sp3d": ("extrusionH", "contourW", "z"),
    }
    for el in node.iter():
        if not isinstance(el.tag, str) or not el.tag.startswith(A):
            continue
        key = el.tag[len(A) :]
        if key == "bodyPr":
            for side, default in (
                ("lIns", 91440),
                ("rIns", 91440),
                ("tIns", 45720),
                ("bIns", 45720),
            ):
                el.set(side, str(round(int(el.get(side, default)) * scale)))
        for attr in attributes.get(key, ()):
            value = el.get(attr)
            if value is not None:
                number = round(int(value) * scale)
                if attr == "sz" and number < 100:
                    raise ValueError(
                        "Text below PowerPoint's 1 pt limit. Enlarge the panel."
                    )
                el.set(attr, str(number))


def _remap_ids(nodes, ids):
    """Reassign local shape IDs and repair both endpoints of internal connectors."""
    ids_by_old = {}
    for node in nodes:
        for el in node.iter(P + "cNvPr"):
            old = el.get("id")
            if old in ids_by_old and old != "0":
                raise ValueError("Duplicate source shape IDs")
            value = str(next(ids))
            ids_by_old[old] = value
            el.set("id", value)
    for node in nodes:
        for el in node.iter():
            if el.tag in (A + "stCxn", A + "endCxn"):
                if el.get("id") not in ids_by_old:
                    raise ValueError("Missing native connector endpoint")
                el.set("id", ids_by_old[el.get("id")])


def _rebind(nodes, original, slide, ids, *, chart_scale=1.):
    """Reassign local shape IDs and copy the referenced original binary parts."""
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part

    _remap_ids(nodes, ids)
    package = slide.part.package
    new_rels = {}
    for node in nodes:
        for el in node.iter():
            for attr, rid in list(el.attrib.items()):
                if not attr.startswith(R):
                    continue
                if rid not in new_rels:
                    rel = original.part.rels[rid]
                    if not rel.is_external and rel.reltype==RT.CHART:
                        from native_panel_charts import copy_chart
                        if el.tag!='{http://schemas.openxmlformats.org/drawingml/2006/chart}chart':
                            raise ValueError('Native chart relationship on unexpected element')
                        imported=copy_chart(rel.target_part,slide,physical_scale=chart_scale)
                        new_rels[rid]=slide.part.relate_to(imported,RT.CHART)
                        el.set(attr,new_rels[rid])
                        continue
                    if rel.is_external or rel.reltype not in (RT.IMAGE, RT.OLE_OBJECT):
                        raise ValueError(
                            "Expected only self-contained image and OLE relationships"
                        )
                    source = rel.target_part
                    if len(source.rels):
                        raise ValueError(
                            "An imported image or OLE part has dependent resources"
                        )
                    ext = Path(str(source.partname)).suffix
                    folder = "media" if rel.reltype == RT.IMAGE else "embeddings"
                    name = package.next_partname(f"/ppt/{folder}/artwork%d{ext}")
                    part = Part(name, source.content_type, package, source.blob)
                    new_rels[rid] = slide.part.relate_to(part, rel.reltype)
                el.set(attr, new_rels[rid])


def _set_box(transform, box):
    for key, tags, pair in (
        ("off", ("x", "y"), box[:2]),
        ("ext", ("cx", "cy"), box[2:]),
    ):
        child = transform.find(A + key)
        for tag, value in zip(tags, pair, strict=True):
            child.set(tag, str(round(value)))


def position_ole(node, box):
    """Keep the embedded frame and its fallback previews co-registered."""
    _set_box(node.find(P + "xfrm"), box)
    for obj in node.iter(P + "oleObj"):
        obj.set("imgW", str(round(box[2])))
        obj.set("imgH", str(round(box[3])))
        for xf in obj.findall(".//" + P + "pic/" + P + "spPr/" + A + "xfrm"):
            _set_box(xf, box)


def _ole(node, slide, key, box):
    name = node.find(P + "nvGraphicFramePr/" + P + "cNvPr")
    name.set("name", key)
    position_ole(node, box)
    slide.shapes._spTree.insert_element_before(node, "p:extLst")


def _copy_slide(item, original, slide, ids):
    from pptx.oxml.ns import qn
    from pptx.oxml.xmlchemy import OxmlElement

    tree = original.shapes._spTree
    nodes = [
        deepcopy(n)
        for n in tree
        if n.tag not in (P + "nvGrpSpPr", P + "grpSpPr", P + "extLst")
    ]
    allowed = {P + t for t in ("sp", "cxnSp", "pic", "grpSp", "graphicFrame")}
    if not nodes or any(n.tag not in allowed for n in nodes):
        raise ValueError("Expected a nonempty slide of native figures")
    if "panel_key" not in item and original._element.find(P + "cSld/" + P + "bg") is not None:
        raise ValueError("Use a native background shape in place of a slide background")
    from native_panel_tables import is_table_frame, prepare as prepare_table
    table_evidence={}
    for node in nodes:
        if node.find(".//" + P + "ph") is not None:
            raise ValueError("Use explicit shapes instead of master placeholders")
        for frame in node.iter(P + "graphicFrame"):
            from native_panel_charts import is_chart_frame,same_theme
            if frame is node and is_chart_frame(frame):
                if item.get('_table_grid_chart_scale'):
                    from native_panel_tables import require_chart_paint
                    require_chart_paint(frame,original)
                if not same_theme(original,slide):
                    raise ValueError('Native charts rely on donor theme; use matching source theme before assembly')
                continue
            if is_table_frame(frame):
                if frame is not node or "panel_key" not in item or item.get('_reference_chart_scale'):
                    raise ValueError("Native table panels require a top-level table in a standard grid, not a reference/embedded layout")
                table_evidence[frame]=prepare_table(frame,original,slide,item["page_box_mm"][2]*EMU/item["size"][0])
                continue
            objects = list(frame.iter(P + "oleObj"))
            if (
                frame is not node
                or not objects
                or not all(
                    obj.get("progId")
                    in ("ChemDraw.Document.6.0", "ChemDraw_x64.Document.6.0")
                    and obj.find(P + "embed") is not None
                    for obj in objects
                )
            ):
                raise ValueError(
                    "Use top-level ChemDraw drawings. Select Origin via embedded_panel."
                )
    chart_scale = item["page_box_mm"][2] * EMU / item["size"][0] if item.get("_reference_chart_scale") or item.get("_table_grid_chart_scale") else 1.
    _rebind(nodes, original, slide, ids, chart_scale=chart_scale)
    backdrop=None
    if "panel_key" in item:
        from native_panel_backdrop import prepare
        backdrop=prepare(original,slide,item,ids)
        if backdrop:nodes.insert(0,backdrop[0])
    key = item["id"]
    x, y, w, h = [v * EMU for v in item["page_box_mm"]]
    sw, sh = item["size"]
    scale = w / sw
    groups, drawings, charts, tables = [], [], [], []
    def object_layer(node):
        if node.tag==P+"graphicFrame":return "application"
        if item.get("_preserved_photo") and node.tag==P+"pic":return "photo"
        return "native"
    for layer, block in groupby(nodes, object_layer):
        if layer=="photo":
            from native_panel_photo import box as source_box
            for photo in block:
                ident=photo.find(P+"nvPicPr/"+P+"cNvPr")
                if ident.get("name")!=item["_preserved_photo"]["name"]:raise ValueError("Unbound photograph occurrence")
                xf=photo.find(P+"spPr/"+A+"xfrm");sx,sy,sw0,sh0=source_box(xf)
                _set_box(xf,[x+sx*scale,y+sy*scale,sw0*scale,sh0*scale])
                ident.set("name",key+"."+ident.get("name"))
                slide.shapes._spTree.insert_element_before(photo,"p:extLst")
            continue
        if layer=="application":
            for frame in block:
                name = key + "." + frame.find(".//" + P + "cNvPr").get("name")
                if name in drawings:
                    raise ValueError(f"Ambiguous molecular drawing {name}")
                if name in charts or any(t["name"] == name for t in tables):
                    raise ValueError(f"Ambiguous native chart or table {name}")
                xf = frame.find(P + "xfrm")
                off, ext = xf.find(A + "off"), xf.find(A + "ext")
                bounds = [
                    base + scale * int(el.get(axis))
                    for base, el, axis in (
                        (x, off, "x"),
                        (y, off, "y"),
                        (0, ext, "cx"),
                        (0, ext, "cy"),
                    )
                ]
                if is_chart_frame(frame) or is_table_frame(frame):
                    ident=frame.find(P+'nvGraphicFramePr/'+P+'cNvPr')
                    ident.set('name',name)
                    _set_box(xf,bounds)
                    slide.shapes._spTree.insert_element_before(frame,'p:extLst')
                    if is_table_frame(frame):tables.append({"name":name,**table_evidence[frame]})
                    else:charts.append(name)
                else:
                    _ole(frame, slide, name, bounds)
                    drawings.append(name)
            continue
        # Native blocks cannot cross a top-level chart, application or authorized photo. Moving an overlay in front of its
        # neighbours would change the scientific meaning of the drawing.
        group = slide.shapes.add_group_shape()
        group.name = key if not groups else f"{key}.{len(groups) + 1}"
        groups.append(group.name)
        if 'panel_key' in item:
            from edit_native import set_semantic_metadata
            set_semantic_metadata(group,{'id':f"figure-panel:{item['panel_key']}:block-{len(groups)}",'role':'figure_panel_block'})
        group._element.find(".//" + P + "cNvPr").set("id", str(next(ids)))
        xf = group._element.find(P + "grpSpPr/" + A + "xfrm")
        _set_box(xf, [x, y, w, h])
        for tag, values in (
            ("chOff", {"x": 0, "y": 0}),
            ("chExt", {"cx": sw, "cy": sh}),
        ):
            entry = xf.find(qn("a:" + tag))
            if entry is None:
                entry = OxmlElement("a:" + tag)
                xf.append(entry)
            entry.attrib.update({k: str(v) for k, v in values.items()})
        for node in block:
            _scale_text_and_strokes(node, scale)
            group._element.insert_element_before(node, "p:extLst")
    item["native_objects"] = {**({"background":backdrop[1]} if backdrop else {}),"groups": groups, "drawings": drawings, **({"charts":charts} if charts else {}), **({"tables":tables} if tables else {}), "scale": scale}


def _copy_origin(item, original, slide, ids):
    key = item["embedded_panel"].split("/", 1)[1]
    matches = [sh for sh in original.shapes if sh.name == key]
    if len(matches) != 1 or matches[0]._element.tag != P + "graphicFrame":
        raise ValueError("Choose an ungrouped Origin frame")
    frame = deepcopy(matches[0]._element)
    _rebind([frame], original, slide, ids)
    _ole(frame, slide, item["id"], [v * EMU for v in item["page_box_mm"]])


def _label(slide, item, seq, opts, pos):
    from native_scripts import scientific_segments
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Mm, Pt

    font = opts.get("label_pt", 9)
    x, y, w = pos
    value = item.get("label", chr(97 + seq) if seq < 26 else str(seq + 1))
    if not value:
        return
    shape = slide.shapes.add_textbox(Mm(x), Mm(y), Mm(w), Pt(font * 1.4))
    shape.name = item["id"] + "_label"
    tf = shape.text_frame
    tf.auto_size = None
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    for text, baseline in scientific_segments(value):
        run = p.add_run()
        run.text = text
        run.font.name = opts.get("font", "Arial")
        run.font.size = Pt(font)
        run.font.bold = True
        if baseline:
            run._r.get_or_add_rPr().set("baseline", str(baseline))


def assemble(path, sheets, *, fresh):
    """Use an empty package or a freshly built OLE deck. Never save a donor."""
    from office_output import save
    from origin_layout import geometry
    from pptx import Presentation
    from pptx.util import Mm

    prs = Presentation() if fresh else Presentation(path)
    page = sheets[0]["options"]["page"]
    if any(s["options"]["page"] != page for s in sheets):
        raise ValueError("A presentation requires one common page size")
    if fresh:
        prs.slide_width, prs.slide_height = map(Mm, page)
    cache = {}
    if fresh and sheets[0]["options"].get("shared_native_theme"):
        from native_panel_charts import share_selected_themes
        selected=[i for sheet in sheets for i in sheet['panels']]
        cache={src:Presentation(src) for src in dict.fromkeys(i['_source'] for i in selected)}
        share_selected_themes(prs,(cache[i['_source']].slides[i.get('slide',1)-1] for i in selected))
    for index, sheet in enumerate(sheets):
        slide = (
            prs.slides.add_slide(prs.slide_layouts[6]) if fresh else prs.slides[index]
        )
        opts = sheet["options"]
        frames = sheet["layout"]["frames"]
        tops = {}
        for item in sheet["panels"]:
            _, y, _, h = frames[item["id"]]
            tops[y] = min(tops.get(y, y), y - geometry(item)[1][1] * h)
        for j, item in enumerate(sheet["panels"]):
            frame = frames[item["id"]]
            if not fresh and "native" not in item:
                continue
            box = contain(item["size"], frame)
            item["page_box_mm"] = box
            src = item["_source"]
            if "image" in item:
                shape = slide.shapes.add_picture(str(src), *map(Mm, box))
                shape.name = item["id"]
            else:
                if src not in cache:
                    cache[src] = Presentation(src)
                ids = count(slide.shapes._next_shape_id)
                if "native" in item:
                    _copy_slide(
                        item, cache[src].slides[item.get("slide", 1) - 1], slide, ids
                    )
                else:
                    number = int(item["embedded_panel"].split("/", 1)[0])
                    _copy_origin(item, cache[src].slides[number - 1], slide, ids)
            if fresh and '_ref_label_body' in item:
                from native_panel_reference import add_label
                add_label(slide,item)
            elif fresh and opts.get("labels", True):
                x, y, w, _ = frame
                pos = (x, tops[y] - opts.get("label_pt", 9) * 1.4 / PT, w)
                label_box = sheet["layout"].get("label_boxes_mm", {}).get(
                    item["id"], item.get("box_mm")
                )
                if label_box:
                    pos = label_box[:3]
                elif "label_offset" in opts:
                    dx, dy = opts["label_offset"]
                    pos = (
                        x + dx - opts.get("label_pt", 9) * 0.45 / PT,
                        y + dy - opts.get("label_pt", 9) * 0.7 / PT,
                        w,
                    )
                _label(slide, item, j, opts, pos)
    import re
    workbooks=tuple(str(part.partname).lstrip('/') for part in prs.part.package.iter_parts()
                    if re.fullmatch(r'/ppt/embeddings/figure-data[1-9][0-9]*\.xlsx',str(part.partname)))
    save(prs, path, new=fresh, overwrite=not fresh,preserved_workbooks=workbooks)


def _windows_export(path, folder, width, roundtrip=False, slides=None, *, app=None):
    """Open a private task copy. Never activate, edit, or close an author's deck."""
    from shutil import copyfile
    from tempfile import TemporaryDirectory

    from delivery_check import generated_png
    from office_output import write
    from office_session import powerpoint_session

    pages = []
    with TemporaryDirectory(dir=folder.parent) as tmp:
        staged = Path(tmp) / "preview.pptx"
        copyfile(path, staged)
        session = powerpoint_session() if app is None else nullcontext(app)
        with session as host:
            version = host.Version
            deck = host.Presentations.Open(str(staged), True, False, False)
            try:
                # PowerPoint rounds the two axes independently if ScaleHeight
                # is omitted, even for nominally identical 16:9 documents.
                page = deck.PageSetup
                height = max(1, round(width * page.SlideHeight / page.SlideWidth))
                count = deck.Slides.Count
                selected = range(1, count + 1) if slides is None else slides
                for i in selected:
                    out = folder / f"page-{i}.png"
                    deck.Slides(i).Export(str(out), "PNG", width, height)
                    generated_png(out)
                    pages.append(out.name)
                if roundtrip:
                    saved = Path(tmp) / "roundtrip.pptx"
                    deck.SaveCopyAs(str(saved), 24)
                    write(
                        saved.read_bytes(),
                        folder / "powerpoint-roundtrip.pptx",
                        source=path,
                    )
            finally:
                deck.Close()
                page = deck = None
    return {
        "renderer": "Microsoft PowerPoint (Windows)",
        "powerpoint_version": version,
        "page_count": len(pages),
        "pages": pages,
        "width_px": width,
        "height_px": height,
        "powerpoint_saved_roundtrip": roundtrip,
    }


def preview(path, destination, *, width=2400, roundtrip=False, slides=None, _session_stack=None):
    """Export editable originals on the host, with no fallback or desktop activation."""
    return _preview(path, destination, width=width, roundtrip=roundtrip, slides=slides,
                    _session_stack=_session_stack)


def _preview(
    path, destination, *, width, roundtrip, slides, app=None, _session_stack=None
):
    import sys
    from tempfile import TemporaryDirectory
    from zipfile import ZipFile

    from origin_package import digest, xml
    from render_pptx import _publish, _require_empty

    path, destination = Path(path).resolve(), Path(destination).resolve()
    if path.suffix.lower() != ".pptx" or not path.is_file():
        raise ValueError("Supply a PPTX file")
    if type(width) is not int or width < 1:
        raise ValueError("Specify a positive width in pixels")
    if slides is not None:
        with ZipFile(path) as z:
            count = len(xml(z, "ppt/presentation.xml").find(P + "sldIdLst"))
        slides = tuple(slides)
        if (
            not slides
            or any(type(i) is not int or not 1 <= i <= count for i in slides)
            or len(set(slides)) != len(slides)
        ):
            raise ValueError("Specify distinct existing one-based slide numbers")
    _require_empty(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        if slides is not None:
            raise ValueError("Slide selection requires Windows PowerPoint")
        from render_powerpoint import render

        with ZipFile(path) as z:
            emu = int(xml(z, "ppt/presentation.xml").find(P + "sldSz").get("cx"))
        return render(
            path,
            destination,
            dpi=max(1, round(width * 914400 / emu)),
            roundtrip=roundtrip,
        )
    if sys.platform != "win32":
        raise RuntimeError(
            "Native preview requires desktop PowerPoint on Windows or macOS"
        )
    signature = digest(path.read_bytes())
    with TemporaryDirectory(dir=destination.parent) as tmp:
        out = Path(tmp) / "rendered"
        out.mkdir()
        options = {"slides": slides} if slides is not None else {}
        if _session_stack is not None:
            from office_session import powerpoint_session

            app = _session_stack.enter_context(powerpoint_session())
        if app is not None:
            options["app"] = app
        report = _windows_export(path, out, width, roundtrip, **options)
        if signature != digest(path.read_bytes()):
            raise ValueError("PPTX changed during export")
        report["source_sha256"] = signature
        _publish(out, destination)
    return report


def preview_batch(config, destination, *, _session_stack=None):
    """Export selected pages of related decks in one private PowerPoint session."""
    import json
    import sys
    from tempfile import TemporaryDirectory

    from office_session import powerpoint_session
    from origin_package import digest

    if sys.platform != "win32":
        raise RuntimeError("Batch preview requires desktop PowerPoint on Windows")
    config = Path(config).resolve(strict=True)
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    spec = json.loads(config.read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict) or spec.keys() != {"decks"}:
        raise ValueError("Supply a decks list")
    decks = spec["decks"]
    if not isinstance(decks, list) or not decks:
        raise ValueError("Supply one or more decks")
    sources = []
    for item in decks:
        if (
            not isinstance(item, dict)
            or item.keys() - {"source", "slides", "width_px", "roundtrip"}
            or not isinstance(item.get("source"), str)
            or not item["source"].strip()
            or ("slides" in item and not isinstance(item["slides"], list))
            or type(item.get("roundtrip", False)) is not bool
        ):
            raise ValueError(
                "Each deck needs a source and optional slides, width_px and roundtrip"
            )
        source = (config.parent / item["source"]).resolve(strict=True)
        if not source.is_file() or source.suffix.lower() != ".pptx":
            raise ValueError("Each source must be an existing PPTX file")
        sources.append(source)
    pins = {source: digest(source.read_bytes()) for source in sources}
    destination.parent.mkdir(parents=True, exist_ok=True)
    items = []
    with TemporaryDirectory(prefix=".pptx-batch-", dir=destination.parent) as folder:
        stage = Path(folder) / "result"
        stage.mkdir()
        session = powerpoint_session()
        if _session_stack is not None:
            session = nullcontext(_session_stack.enter_context(session))
        with session as app:
            for i, (source, item) in enumerate(zip(sources, decks, strict=True), 1):
                directory = f"deck-{i:02d}"
                details = _preview(
                    source,
                    stage / directory,
                    width=item.get("width_px", 2400),
                    roundtrip=item.get("roundtrip", False),
                    slides=item.get("slides"),
                    app=app,
                )
                if details["source_sha256"] != pins[source]:
                    raise ValueError(f"{source.name} changed during batch export")
                items.append(dict(details, directory=directory, source=str(source)))
        if any(digest(source.read_bytes()) != pin for source, pin in pins.items()):
            raise ValueError("A source changed during batch export")
        report = {"decks": items}
        (stage / "preview.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        stage.rename(destination)
    return report


def render(path, sheets):
    """Optional preview when assembling an existing presentation without Origin."""
    import sys

    if sys.platform == "win32":
        _windows_export(path, path.parent, 2200)
    else:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory(dir=path.parent) as tmp:
            report = preview(path, tmp, width=2200)
            for i, page in enumerate(report["pages"], 1):
                (Path(tmp) / page).rename(path.parent / f"page-{i}.png")


def quick_preview(source, destination, **options):
    """CLI only. The worker retains exclusive responsibility for COM teardown."""
    import json
    import subprocess
    import sys

    if sys.platform != "win32":
        raise RuntimeError("Quick preview requires Windows PowerPoint")
    request = [str(source), str(destination), options]
    worker = subprocess.Popen(
        [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve())],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    with worker.stdin:
        worker.stdin.write(json.dumps(request).encode("ascii"))
    with worker.stdout:
        line = worker.stdout.readline()
        if not line.startswith(b"READY "):
            error = line + worker.stdout.read()
            worker.wait()
            raise RuntimeError(
                error.decode(errors="replace") or "Preview worker failed"
            )
        return json.loads(line[6:])


def _review_worker(source, destination, options):
    import json
    import os
    from contextlib import ExitStack

    from time import perf_counter

    started = perf_counter()
    folder = Path(destination).absolute()
    if folder.exists() or folder.is_symlink():
        raise FileExistsError(folder)
    status = folder / "cleanup.json"
    # Hold the new status file open so later directory replacement cannot
    # redirect a background write. An empty file never means success.
    with ExitStack() as files:
        receipt = None
        try:
            with ExitStack() as sessions:
                if "_series" in options:
                    from paper_series import step

                    changes = step(source, options["_series"], folder, _session_stack=sessions)
                    report = {
                        "report": str(folder / "changes.json"),
                        "round": changes["round"],
                        "reused_render": changes["reused_render"],
                        "review_findings": len(changes["review"]),
                    }
                elif options.pop("_revision", False):
                    from figure_revision import revise

                    changes = revise(source, folder, _session_stack=sessions)
                    report = {
                        "report": str(folder / "revision.json"),
                        "documents": len(changes["documents"]),
                        "review_findings": sum(len(item["review"]) for item in changes["documents"].values()),
                    }
                elif options.pop("_print", False):
                    from figure_print import print_figures

                    report = print_figures(
                        source, folder, _session_stack=sessions, **options
                    )
                elif options:
                    report = _preview(
                        source, folder, _session_stack=sessions, **options
                    )
                else:
                    report = preview_batch(source, folder, _session_stack=sessions)
                receipt = files.enter_context(status.open("x", encoding="utf8"))
                report.update(cleanup_file=str(status), worker_pid=os.getpid(),
                              ready_seconds=round(perf_counter() - started, 4))
                print("READY " + json.dumps(report), flush=True)
        except BaseException as exc:
            if receipt is None:
                raise
            json.dump({"cleanup": "failed", "error": str(exc)}, receipt)
            raise
        else:
            json.dump({"cleanup": "complete"}, receipt)


if __name__ == "__main__":
    import json
    import sys

    _review_worker(*json.load(sys.stdin))
