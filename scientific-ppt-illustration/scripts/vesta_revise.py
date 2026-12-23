# SPDX-License-Identifier: MIT
"""Revise selected VESTA panels in working copies of a deck and its linked papers."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from office_pictures import locate
from office_text import edit_text
from origin_package import P, R, relationships, xml
from vesta_cache import _read, export_plates, layout_key, plate_key

DECK = "SI_Figures.pptx"
WORD = "SI.docx"


def _copy(root, folder, src, dst, expected):
    data = _read(root, src, expected)
    if not data:
        raise ValueError(f"Previous artifact missing or changed: {src}")
    (folder / dst).write_bytes(data)


def _plan(deck, pages, edits, refresh, renderer):
    if (
        not isinstance(edits, dict)
        or not isinstance(refresh, list)
        or not (edits or refresh)
    ):
        raise ValueError("Supply edits or figures to refresh")
    selected = set(refresh)
    todo = {}
    slides = set()
    figures = set()
    stems = set()
    for page in pages:
        fig = page["figure"]
        n = page["slide"]
        if type(n) is not int or n < 1 or n in slides or fig in figures:
            raise ValueError("Ambiguous previous layout")
        slides.add(n)
        figures.add(fig)
        for i, item in enumerate(page["panels"]):
            stem = item["stem"]
            if not re.fullmatch(r"vsi_\d{3,}", stem) or stem in stems:
                raise ValueError("Invalid or ambiguous model name")
            stems.add(stem)
            name = fig + "." + chr(97 + i)
            if name in edits:
                selected.add(fig)
                todo[name] = (page, item)
    if edits.keys() != todo.keys() or selected - figures:
        raise ValueError("Unknown VESTA panel or figure")
    active = [p for p in pages if p["figure"] in selected]
    if len({p["width_px"] for p in active}) != 1:
        raise ValueError("Use a consistent plate resolution")
    direct = renderer != "powerpoint" and all(p["renderer"] == "direct" for p in active)
    if direct:
        from vesta_plate import fonts

        face_key = [sha256(f.buffer).hexdigest() for f in fonts()]
    with ZipFile(deck) as z:
        main = "ppt/presentation.xml"
        doc = xml(z, main)
        bounds = doc.find(P + "sldSz")
        dims = [bounds.get(k) for k in ("cx", "cy")]
        rels = relationships(z, main)
        by_name = {}
        for i, node in enumerate(doc.find(P + "sldIdLst"), 1):
            part, kind = rels[node.get(R + "id")]
            if kind != "slide":
                raise ValueError("Invalid slide target")
            title = xml(z, part).find(P + "cSld").get("name")
            by_name.setdefault(title, []).append((i, part))
        for page in pages:
            matches = by_name.get("Figure " + page["figure"], [])
            if len(matches) != 1:
                raise ValueError(f"Missing or ambiguous slide for {page['figure']}")
            page["slide"], part = matches[0]
            if page not in active:
                continue
            # Direct plates can only reproduce the original white slide and views.
            if page.get("layout_key") and layout_key(page) != page["layout_key"]:
                raise ValueError(
                    "Layout record changed. Use the edited PPT as input, not an altered layout.json."
                )
            if direct and plate_key(
                page, "direct", face_key, None, dims, page["width_px"], z.read(part)
            ) != page.get("plate_key"):
                direct = False
            for i, item in enumerate(page["panels"]):
                name = page["figure"] + "." + chr(97 + i)
                if not direct and name not in todo:
                    continue
                media = locate(z, {"slide": page["slide"], "name": name + ".model"})[3]
                if sha256(z.read(media)).hexdigest() != item["png_sha256"]:
                    if name in todo:
                        raise ValueError(f"{name}: PPT model image changed")
                    direct = False
    if renderer == "direct" and not direct:
        raise ValueError("Edited slide or template requires PowerPoint rendering")
    return active, todo, "direct" if direct else "powerpoint"


def _models(previous, folder, work, pages, todo, edits, exe, palette=None):
    from vesta_native import bound_colors, project
    from vesta_si import render

    inputs = work / "input"
    results = work / "render"
    inputs.mkdir()
    results.mkdir()
    changed = {item["stem"] for page, item in todo.values()}
    for page in pages:
        for panel in page["panels"]:
            stem = panel["stem"]
            panel["reused"] = stem not in changed
            if panel["reused"]:
                for ext, digest in ((".vesta", "vesta_sha256"), (".png", "png_sha256")):
                    _copy(previous, folder, stem + ext, stem + ext, panel[digest])
    if not todo:
        return []
    config = None
    items = []
    images = []
    for name, (page, item) in todo.items():
        spec = edits[name]
        if (
            not isinstance(spec, dict)
            or spec.keys() - {"element_colors", "site_colors", "palette_elements"}
            or not any(spec.values())
        ):
            raise ValueError(
                "Use element_colors, site_colors or palette_elements for each selected panel"
            )
        settings = item.get("view_settings")
        if not settings:
            raise ValueError(
                "This output predates saved viewport settings. Build once with the current version."
            )
        params = {k: settings[k] for k in ("width_angstrom", "scale", "hide_axes")}
        if config and params != config:
            raise ValueError("Use one batch viewport")
        config = params
        filename = item["stem"] + ".vesta"
        raw = _read(previous, filename, item["vesta_sha256"])
        if not raw:
            raise ValueError(f"{name}: saved project is missing or changed")
        color_spec = {k: spec[k] for k in ("element_colors", "palette_elements") if k in spec}
        if "palette_elements" in spec:
            color_spec["semantic_palette"] = palette
        colors = bound_colors(color_spec, work)
        model, present = project(raw, colors, spec.get("site_colors", {}))
        if colors.keys() - present:
            raise ValueError(f"{name}: missing requested element")
        (inputs / filename).write_bytes(model)
        items.append({"file": filename})
        images.append(
            {
                "slide": page["slide"],
                "name": name + ".model",
                "source": item["stem"] + ".png",
                "expected_sha256": item["png_sha256"],
                "isolate": True,
            }
        )
    render(dict(config, vesta=str(exe), source=str(inputs)), work, results, items)
    for rendered, (name, (_, item)) in zip(items, todo.items()):
        if any(list(rendered[k]) != list(item[k]) for k in ("crop", "viewport")):
            raise ValueError(
                f"{name}: viewport or crop changed. Rebuild the plate at the new scale."
            )
        for ext in (".vesta", ".png"):
            (results / (rendered["stem"] + ext)).rename(folder / (item["stem"] + ext))
        item.update({k: v for k, v in rendered.items() if k not in ("file", "stem")})
        item["last_edit"] = edits[name]
    return images


def _publish(source, folder, name, images):
    dest = folder / name
    if source.suffix.lower() != dest.suffix.lower():
        raise ValueError("Keep each linked file's extension")
    if not images:
        dest.write_bytes(source.read_bytes())
        return []
    edit_text(source, {"images": images}, dest, base=folder)
    with ZipFile(dest) as archive, ZipFile(source) as original:
        for spec in images:
            part = locate(archive, spec)[3]
            if archive.read(part) != (folder / spec["source"]).read_bytes():
                raise ValueError(f"{name}: image did not propagate")
        before = set(original.namelist())
        after = set(archive.namelist())
        return sorted(
            (before ^ after)
            | {
                part
                for part in before & after
                if original.read(part) != archive.read(part)
            }
        )


def _linked(root, folder, links, plates):
    changed = {}
    taken = {DECK.casefold(), WORD.casefold()}
    for name, link in links.items():
        if (
            name.casefold() in taken
            or Path(name).name != name
            or any(c in name for c in "/\\:")
            or Path(name).suffix.lower() not in (".docx", ".pptx")
            or set(link) != {"source", "images"}
            or not link["images"]
        ):
            raise ValueError(
                "Supply distinct linked Word or PPT filenames, sources and image selectors"
            )
        taken.add(name.casefold())
        images = []
        for target in link["images"]:
            spec = target.copy()
            fig = spec.pop("figure")
            if fig not in plates or "part" in spec or "source" in spec:
                raise ValueError(
                    "Bind a selected figure to a named drawing or bookmark"
                )
            source, old = plates[fig]
            spec.setdefault("expected_sha256", old)
            images.append(dict(spec, source=source, isolate=True))
        changed[name] = _publish(root / link["source"], folder, name, images)
    return changed


def revise(previous, request, output, *, renderer="auto"):
    previous = Path(previous).resolve(strict=True)
    request = Path(request).resolve(strict=True)
    root = request.parent
    cfg = json.loads(request.read_text(encoding="utf-8-sig"))
    if set(cfg) - {
        "vesta",
        "pptx",
        "si",
        "edits",
        "refresh",
        "links",
        "semantic_palette",
    } or renderer not in ("auto", "direct", "powerpoint"):
        raise ValueError("Unknown revision options")
    deck = root / cfg.get("pptx", previous / DECK)
    si = root / cfg.get("si", previous / WORD)
    edits = cfg.get("edits", {})
    palette = cfg.get("semantic_palette")
    if palette is not None:
        from semantic_palette import load_palette

        palette = load_palette(root / palette if isinstance(palette, str) else palette)
    if edits and not cfg.get("vesta"):
        raise ValueError("Supply a local VESTA executable to edit structures")
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    pages = json.loads((previous / "layout.json").read_text(encoding="utf8"))
    before = {p["figure"]: p["slide"] for p in pages}
    active, todo, renderer = _plan(deck, pages, edits, cfg.get("refresh", []), renderer)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        folder = work / "rev"
        folder.mkdir()
        images = _models(
            previous, folder, work, pages, todo, edits, root / cfg.get("vesta", ""), palette
        )
        changed = {DECK: _publish(deck, folder, DECK, images)}
        plates = {}
        for p in pages:
            fig = p["figure"]
            filename = f"page-{p['slide']}"
            if p in active:
                plates[fig] = (filename + ".png", p["plate_sha256"])
                p.pop("pdf_sha256", None)
            else:
                p["plate_reused"] = True
                for ext, field in ((".png", "plate_sha256"), (".pdf", "pdf_sha256")):
                    if p.get(field):
                        _copy(
                            previous,
                            folder,
                            f"page-{before[fig]}{ext}",
                            filename + ext,
                            p[field],
                        )
        export_plates(
            folder / DECK,
            folder,
            active,
            {},
            deck if renderer == "powerpoint" else None,
            active[0]["width_px"],
            renderer=renderer,
        )
        word_images = [
            {
                "name": "Figure " + fig,
                "source": src,
                "expected_sha256": old,
                "isolate": True,
            }
            for fig, (src, old) in plates.items()
        ]
        changed[WORD] = _publish(si, folder, WORD, word_images)
        changed.update(_linked(root, folder, cfg.get("links", {}), plates))
        report = {
            "renderer": renderer,
            "panels": list(todo),
            "figures": list(plates),
            "reused_models": sum(len(p["panels"]) for p in pages) - len(todo),
            "reused_pages": len(pages) - len(active),
            "changed_parts": changed,
        }
        for name, data in (("layout", pages), ("revision", report)):
            (folder / (name + ".json")).write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8"
            )
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        folder.rename(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--renderer", choices=("auto", "direct", "powerpoint"), default="auto"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            revise(args.previous, args.request, args.output, renderer=args.renderer),
            indent=2,
        )
    )
