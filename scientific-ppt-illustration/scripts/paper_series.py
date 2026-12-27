# SPDX-License-Identifier: MIT
"""Keep one multi-panel figure, Word files and related talk decks in sync."""

import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from edit_native import read_inventory, patch_pptx
from figure_reflow import panel_mark
from figure_revision import revise, _fields
from office_text import edit_text, _picture_part
from origin_package import digest, scan, replace, xml, P
from panel_mentions import update
from semantic_palette import load_palette


def _load(path):
    def distinct(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"Review required: duplicate series JSON key {key!r}")
            obj[key] = value
        return obj

    return json.loads(Path(path).read_text("utf-8-sig"), object_pairs_hook=distinct)


def _save(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def _pin(path):
    return digest(path.read_bytes())


def _palette_record(source, folder):
    """Normalize a paper-level semantic palette and pin file-backed sources."""
    path = None
    if isinstance(source, str):
        path = (folder / source).resolve(strict=True)
        data = path.read_bytes()
        palette = load_palette(json.loads(data.decode("utf-8-sig")))
    else:
        palette = load_palette(source)
    record = {
        "schema": palette["schema"],
        "background": palette.get("background", "#FFFFFF"),
        "palette_family": palette.get("palette_family", "categorical"),
        "warnings": palette.get("warnings", []),
        "continuous_scales": palette.get("continuous_scales", {}),
        "colors": palette["colors"],
        "encodings": palette.get("encodings", {}),
        "entities": palette.get("entities", []),
        "metrics": palette.get("metrics", {}),
        "provenance": palette.get("provenance", {}),
        "locked_entities": palette.get("locked_entities", [
            item["id"] for item in palette.get("entities", [])
            if item.get("color_policy") == "locked"
        ]),
    }
    if path is not None:
        record["source"] = str(path)
        record["sha256"] = digest(data)
    else:
        record["source"] = "inline"
    return record, path


def _entity_graph_record(source, folder):
    """Pin a conservative cross-file entity graph to a paper series."""
    from scientific_entity_graph import EntityGraph

    if not isinstance(source, str) or not source.strip():
        raise ValueError("entity_graph must be a manifest path")
    path = (folder / source).resolve(strict=True)
    graph = EntityGraph.load(path, verify=True)
    return {
        "source": str(path),
        "sha256": _pin(path),
        "schema": "scientific-entity-graph-v1",
        "entity_count": len(graph.entities),
        "source_count": len(graph.sources),
        "unresolved_count": len(graph.unresolved),
    }


def _guard_locked_palette(previous, updated):
    """Reject silent changes to paper-level locked semantic encodings."""
    if not previous or not updated:
        return []
    locked = set(previous.get("locked_entities", [])) | set(updated.get("locked_entities", []))
    previous_entities = {item.get("id"): item for item in previous.get("entities", [])}
    updated_entities = {item.get("id"): item for item in updated.get("entities", [])}
    reasons = []
    for identity in sorted(locked):
        before = previous.get("colors", {}).get(identity)
        after = updated.get("colors", {}).get(identity)
        if before is not None and after != before:
            reasons.append({"entity": identity, "field": "color", "before": before, "after": after})
        old_encoding = previous.get("encodings", {}).get(identity)
        new_encoding = updated.get("encodings", {}).get(identity)
        if old_encoding is not None and new_encoding != old_encoding:
            reasons.append({"entity": identity, "field": "encoding", "before": old_encoding, "after": new_encoding})
        old_entity = previous_entities.get(identity, {})
        new_entity = updated_entities.get(identity, {})
        if old_entity.get("aliases") and new_entity.get("aliases") and set(old_entity["aliases"]) != set(new_entity["aliases"]):
            reasons.append({"entity": identity, "field": "aliases"})
    if reasons:
        raise ValueError(f"Locked semantic palette update rejected: {reasons}")
    return sorted(locked)


def _palette_plan(deck, page, palette, bindings, *, auto_bind=False):
    from figure_styles import plan

    auto_report = None
    if auto_bind:
        from semantic_bindings import plan_bindings
        _, _, _, _, slides = __import__("edit_native")._load(deck)
        inventory = {
            i: [row for row, _ in __import__("edit_native")._shapes(root)]
            for i, _, root in slides
        }
        auto_report = plan_bindings(inventory, palette, slide=page)
        if not auto_report["bindings"]:
            return {
                "source_sha256": _pin(deck), "objects": [],
                "review": [*auto_report["review"], *auto_report["pending"]],
                "operations": [], "auto_bindings": auto_report,
            }
        bindings = [*bindings, *auto_report["bindings"]]
    if not palette or not isinstance(bindings, list) or not bindings:
        raise ValueError("Palette bindings require a semantic palette and a nonempty list")
    if any(not isinstance(b, dict) or "slides" in b for b in bindings):
        raise ValueError("Palette bindings are scoped to the registered Figure slide")
    report = plan(
        deck, {"semantic_palette": palette, "palette_bindings": bindings}, slide=page
    )
    blocked = [r for r in report["review"] if r["reason"] != "small_print"]
    if blocked:
        raise ValueError(f"Cannot apply Figure palette bindings: {blocked}")
    if auto_report is not None:
        report["auto_bindings"] = auto_report
        report["review"].extend(auto_report["review"])
        report["review"].extend(auto_report["pending"])
    return report


def _slide_ids(deck):
    with ZipFile(deck) as archive:
        ids = [
            int(n.get("id"))
            for n in xml(archive, "ppt/presentation.xml").find(P + "sldIdLst")
        ]
    if len(set(ids)) != len(ids):
        raise ValueError("Ambiguous PowerPoint slide IDs")
    return ids


def _rows(deck, page):
    rows = [
        r
        for r in read_inventory(deck, slide=page)["slides"][0]["shapes"]
        if not r["parent_path"]
    ]
    if len({r["shape_id"] for r in rows}) != len(rows):
        raise ValueError("Ambiguous PowerPoint shape IDs")
    return rows


def _identify(rows, selector):
    key = "shape_id" if type(selector) is int else "name"
    matches = [r for r in rows if r[key] == selector]
    if (
        len(matches) != 1
        or not matches[0]["name"]
        or sum(r["name"] == matches[0]["name"] for r in rows) != 1
    ):
        raise ValueError(f"Expected one uniquely named object for {selector}")
    return matches[0]


def _series_layout(layout, panels, order, *, explicit):
    """Translate stable experiment keys to current PowerPoint selection names."""
    if "evidence_layout" not in layout:
        return layout, order
    from evidence_layout import plan

    evidence = layout["evidence_layout"]
    _fields(evidence, ("panels",), ("columns", "primary", "preserve_order"))
    info = plan(evidence["panels"], columns=evidence.get("columns", layout.get("columns", 2)),
                primary=evidence.get("primary", ()), preserve_order=evidence.get("preserve_order", False))
    if {row["id"] for row in info["panels"]} != panels.keys():
        raise ValueError("Use all registered experiment keys as evidence panel IDs")
    if not explicit:
        order = [row["id"] for row in info["panels"]]
    entries = {entry["id"]: entry for entry in evidence["panels"]}
    resolved = {row["id"]: row for row in info["panels"]}
    translated = dict(evidence, preserve_order=True,
                      primary=[panels[k]["name"] for k in evidence.get("primary", [])],
                      panels=[dict(entries[k], id=panels[k]["name"],
                                   paired_with=[panels[other]["name"] for other in resolved[k]["paired_with"]])
                              for k in order])
    return dict(layout, evidence_layout=translated), order


def _snapshot(deck, page, panels, *, initial=False):
    rows = _rows(deck, page)
    graphs = scan(deck)
    wanted = set()
    for entry in panels.values():
        if initial:
            _fields(entry, ("name", "label"), ("also", "span", "break_before", "compact_native"))
            if not isinstance(entry.get("name"), str) or type(entry.get("compact_native", False)) is not bool:
                raise ValueError("Supply a panel name and optional compact_native boolean")
        wanted.add(entry["name"] if initial else entry["ids"][0])
    selected = {row["shape_id"] for row in rows if row["type"] in {"grpSp", "pic"}
                and row["name" if initial else "shape_id"] in wanted}
    artwork = {}
    if selected:
        from panel_refresh import inventory

        artwork = inventory(deck, page, selected=selected)
    used = set()
    output = {}
    for key, entry in panels.items():
        if not key or not isinstance(key, str):
            raise ValueError("Name each scientific panel")
        if initial:
            if not isinstance(entry.get("also", []), list):
                raise ValueError("List additional objects in also")
            selectors = [entry["name"], entry["label"], *entry.get("also", [])]
        else:
            selectors = entry["ids"]
        main, label, *also = [_identify(rows, x) for x in selectors]
        ids = [n["shape_id"] for n in (main, label, *also)]
        if used.intersection(ids) or len(ids) != len(set(ids)):
            raise ValueError("Each object can belong to only one panel")
        used.update(ids)
        mark = panel_mark(label["text"])
        if (
            not mark
            or label["type"] != "sp"
            or any(mark.casefold() == p["mark"].casefold() for p in output.values())
        ):
            raise ValueError("Choose distinct editable panel letters")
        panel = {
            "ids": ids,
            "name": main["name"],
            "mark": mark,
            "label": label["name"],
            "also": [a["name"] for a in also],
            "types": [n["type"] for n in (main, label, *also)],
            "title": label["text"].replace(mark, "", 1),
        }
        if ids[0] in artwork:
            panel["artwork_sha256"] = artwork[ids[0]]["expected_sha256"]
        for field in ("span", "break_before", "compact_native"):
            if field in entry:
                panel[field] = entry[field]
        graph = graphs.get(f"{page}/{main['name']}")
        if graph:
            panel["origin"] = graph["contents_sha256"]
        output[key] = panel

    # A registered panel owns its primary object and its explicitly declared
    # companions. Do not discover chart membership by names or spatial overlap.
    owners = {sid for panel in output.values() for sid, kind in zip(panel["ids"], panel["types"])
              if kind in {"graphicFrame", "grpSp"}}
    if owners:
        from native_chart_evidence import owned_frames

        charts = owned_frames(deck, page, owners)
        for panel in output.values():
            primary = panel["ids"][0]
            if str(primary) in charts.get(primary, {}):
                panel["native_chart_source"] = charts[primary][str(primary)]["source"]
            members = [sid for i, (sid, kind) in enumerate(zip(panel["ids"], panel["types"]))
                       if kind == "grpSp" or (i >= 2 and kind == "graphicFrame")]
            if members:
                # An explicitly empty baseline is distinct from a legacy series
                # in which these owners were never inspected.
                panel["member_chart_sources"] = {
                    key: record for sid in members for key, record in charts[sid].items()
                }
    return output


def _picture(path, spec):
    if path.suffix.lower() == ".pptx":
        _fields(spec, ("slide", "name"), ("fit", "isolate"))
        with ZipFile(path) as archive:
            part = _picture_part(archive, spec["slide"], spec["name"])
    else:
        from office_pictures import locate

        _fields(spec, (), ("bookmark", "name", "isolate"))
        if len(spec.keys() & {"name", "bookmark"}) != 1:
            raise ValueError("Select one Word drawing name or bookmark")
        with ZipFile(path) as archive:
            part = locate(archive, spec)[3]
    with ZipFile(path) as archive:
        return digest(archive.read(part))


def _valid_output(name, ext):
    return (
        name == Path(name).name
        and "/" not in name
        and "\\" not in name
        and ":" not in name
        and name.casefold() != "figure.pptx"
        and ext in (".docx", ".pptx")
        and Path(name).suffix.lower() == ext
    )


def _documents(config, folder, panels):
    result = {}
    taken = {"figure.pptx"}
    for name, item in config.items():
        _fields(item, ("source",), ("image", "links", "origin", "role"))
        path = (folder / item["source"]).resolve(strict=True)
        ext = path.suffix.lower()
        if "role" in item and item["role"] not in (("talk",) if ext == ".pptx" else ("main", "si")):
            raise ValueError("Document role must be main/si for DOCX or talk for PPTX")
        if not _valid_output(name, ext) or name.casefold() in taken:
            raise ValueError("Use distinct DOCX and PPTX filenames")
        taken.add(name.casefold())
        row = dict(item, source=str(path), sha256=_pin(path))
        if "image" in item:
            row["image_sha256"] = _picture(path, item["image"])
        if "origin" in item:
            if (
                ext != ".pptx"
                or not isinstance(item["origin"], dict)
                or not item["origin"]
            ):
                raise ValueError("Map talk Origin frames to scientific panel keys")
            graphs = scan(path)
            row["pins"] = {}
            for frame, key in item["origin"].items():
                if (
                    frame not in graphs
                    or key not in panels
                    or "origin" not in panels[key]
                ):
                    raise ValueError("Unknown linked Origin frame")
                row["pins"][frame] = graphs[frame]["contents_sha256"]
        if "links" in item:
            if not isinstance(item["links"], list) or not item["links"]:
                raise ValueError("List one or more panel reference groups")
            row["marks"] = [
                {k: v["mark"] for k, v in panels.items()} for _ in item["links"]
            ]
        result[name] = row
    return result


def register(config, output):
    path = Path(config).resolve(strict=True)
    spec = _load(path)
    _fields(
        spec,
        ("base", "slide", "panels", "documents"),
        ("layout", "width_px", "semantic_palette", "palette_bindings", "visual_semantics", "auto_bind_semantics", "entity_graph"),
    )
    deck = (path.parent / spec["base"]).resolve(strict=True)
    deck_pin=_pin(deck)
    ids = _slide_ids(deck)
    slide = spec["slide"]
    if (
        type(slide) is not int
        or not 1 <= slide <= len(ids)
        or not isinstance(spec["panels"], dict)
        or not spec["panels"]
    ):
        raise ValueError("Select a slide and its scientific panels")
    panels = _snapshot(deck, slide, spec["panels"], initial=True)
    palette_record = None
    if "semantic_palette" in spec:
        palette_record, _ = _palette_record(spec["semantic_palette"], path.parent)
    entity_graph_record = None
    if "entity_graph" in spec:
        entity_graph_record = _entity_graph_record(spec["entity_graph"], path.parent)
    state = {
        "version": 1,
        "round": 0,
        "base": str(deck),
        "sha256": deck_pin,
        "slide_id": ids[slide - 1],
        "panels": panels,
        "layout": spec.get("layout", {}),
        "width_px": spec.get("width_px", 2400),
        "order": sorted(panels, key=lambda k: panels[k]["mark"].lower()),
        "documents": _documents(spec["documents"], path.parent, panels),
    }
    if palette_record is not None:
        state["semantic_palette"] = palette_record
    if entity_graph_record is not None:
        state["entity_graph"] = entity_graph_record
    if "visual_semantics" in spec:
        semantics = spec["visual_semantics"]
        if not isinstance(semantics, dict) or semantics.keys() - {"manuscript", "supporting"} or "manuscript" not in semantics:
            raise ValueError("visual_semantics needs manuscript and optional supporting DOCX")
        from manuscript_visual_semantics import analyze

        manuscript = (path.parent / semantics["manuscript"]).resolve(strict=True)
        supporting = semantics.get("supporting")
        if supporting is not None:
            supporting = (path.parent / supporting).resolve(strict=True)
        state["visual_semantics"] = analyze(manuscript, figure=deck, supporting=supporting)
    if "palette_bindings" in spec:
        bindings = spec["palette_bindings"]
        _palette_plan(deck, slide, palette_record, bindings,
                      auto_bind=bool(spec.get("auto_bind_semantics", False)))
        state["palette_bindings"] = bindings
    if any("native_chart_source" in p or "member_chart_sources" in p for p in panels.values()) and _pin(deck)!=deck_pin:
        raise ValueError("PPT source changed during native chart registration")
    _save(Path(output), state)
    return state


def _member_chart_changes(key, old, now, page, slide_id, deck_changed):
    from native_chart_evidence import SCHEMA, changes

    before = old.get("member_chart_sources")
    if before is not None and (
        not isinstance(before, dict) or any(
            not k.isascii() or not k.isdecimal() or str(int(k)) != k or not isinstance(v, dict)
            or not isinstance(v.get("group_ids"), list) or not all(type(n) is int for n in v["group_ids"])
            or not isinstance(v.get("source"), dict) or v["source"].get("schema") != SCHEMA
            for k, v in before.items()
        )
    ):
        raise ValueError("Review required: invalid registered chart member evidence; re-register approved sources")
    after = now.get("member_chart_sources", {})
    known = before is not None
    before = before or {}
    findings = []
    base = {"panel": key, "slide": page, "slide_id": slide_id, "panel_shape_id": now["ids"][0]}
    if not known and deck_changed and not after and "member_chart_sources" in now:
        # A legacy pure-drawing group had a content fingerprint and could
        # not contain a chart. Other unobserved groups/companions might have
        # lost their last chart, so an empty current inventory proves nothing.
        if not (old.get("artwork_sha256") and old["types"][0] == "grpSp"
                and not {"grpSp", "graphicFrame"}.intersection(old["types"][2:])):
            findings.append(dict(base, field="native_chart_baseline_unavailable", shape_id=now["ids"][0],
                                 components=[], before=None, current=None))
    for ident in sorted(before.keys() | after.keys(), key=int):
        left, right = before.get(ident), after.get(ident)
        previous, current = (r["source"] if r else None for r in (left, right))
        delta = changes(previous, current) if known else []
        old_path, new_path = (r["group_ids"] if r else None for r in (left, right))
        if left and right and old_path != new_path:
            delta.append("group_binding")
        if any(v and v.get("state") == "unverified" for v in (previous, current)):
            field = "native_chart_source_unverified"
        elif not known:
            if not deck_changed:
                continue
            field = "native_chart_baseline_unavailable"
        elif delta:
            field = "native_chart_source_changed"
        else:
            continue
        findings.append(dict(base, field=field, shape_id=int(ident), components=delta,
                             before_group_ids=old_path, current_group_ids=new_path,
                             before=previous, current=current))
    return findings


def _inspect(state, folder):
    deck = (folder / state["base"]).resolve(strict=True)
    deck_pin=_pin(deck)
    page = _slide_ids(deck).index(state["slide_id"]) + 1
    panels = _snapshot(deck, page, state["panels"])
    findings = []
    deck_changed=state["sha256"] != deck_pin
    if deck_changed:
        findings.append({"document": "figure.pptx", "field": "manual_edits"})
    for key, old in state["panels"].items():
        now = panels[key]
        prior,latest=old.get("native_chart_source"),now.get("native_chart_source")
        if prior or latest:
            from native_chart_evidence import SCHEMA,changes
            if not isinstance(prior,dict) or prior.get("schema")!=SCHEMA:prior=None
            field=None;delta=changes(prior,latest) if prior else []
            if any(v and v.get("state")=="unverified" for v in (prior,latest)):
                field="native_chart_source_unverified"
            elif not prior and deck_changed:field="native_chart_baseline_unavailable"
            elif delta:field="native_chart_source_changed"
            if field:findings.append({"panel":key,"field":field,"slide":page,"slide_id":state["slide_id"],"shape_id":now["ids"][0],
                                      "components":delta,"before":prior,"current":latest})
        if "member_chart_sources" in old or "member_chart_sources" in now:
            findings.extend(_member_chart_changes(key, old, now, page, state["slide_id"], deck_changed))
        if old.get("artwork_sha256") and now.get("artwork_sha256") != old["artwork_sha256"]:
            findings.append({"panel": key, "field": "manual_artwork",
                             "old": old["artwork_sha256"], "current": now.get("artwork_sha256")})
        for field in ("types", "name", "label", "also", "title", "mark", "origin"):
            if now.get(field) != old.get(field):
                findings.append(
                    {
                        "panel": key,
                        "field": field,
                        "old": old.get(field),
                        "current": now.get(field),
                    }
                )
    docs = {};word_images=[]
    chart_findings=[f for f in findings if f["field"].startswith("native_chart_")]
    for name, item in state["documents"].items():
        path = (folder / item["source"]).resolve(strict=True)
        if not _valid_output(name, path.suffix.lower()) or name.casefold() in {
            n.casefold() for n in docs
        }:
            raise ValueError("Invalid series document output name")
        docs[name] = path
        doc_pin=_pin(path)
        if doc_pin != item["sha256"]:
            findings.append({"document": name, "field": "manual_edits"})
        if "image" in item:
            current_image=_picture(path,item["image"])
            if chart_findings and path.suffix.lower()==".docx":
                if _pin(path)!=doc_pin:raise ValueError("Word source changed during registered picture inspection")
                word_images.append({"document":name,"role":item.get("role","main"),"file_sha256":doc_pin,
                                    "selector":{k:v for k,v in item["image"].items() if k in ("name","bookmark")},
                                    "image_sha256":current_image,"matches_registered_image":current_image==item["image_sha256"]})
            if current_image!=item["image_sha256"]:findings.append({"document":name,"field":"changed_picture"})
        if "origin" in item:
            graphs = scan(path)
            for frame, pin in item["pins"].items():
                if graphs.get(frame, {}).get("contents_sha256") != pin:
                    findings.append(
                        {
                            "document": name,
                            "field": "changed_linked_data",
                            "frame": frame,
                        }
                    )
    if (chart_findings or any("native_chart_source" in p or "member_chart_sources" in p for p in panels.values())) and _pin(deck)!=deck_pin:
        raise ValueError("PPT source changed during native chart inspection")
    for finding in chart_findings:finding["registered_word_images_for_review"]=word_images
    graph = state.get("entity_graph")
    if graph:
        path = Path(graph["source"])
        if not path.is_file():
            findings.append({"document": "entity_graph", "field": "missing_source"})
        elif _pin(path) != graph.get("sha256"):
            findings.append({"document": "entity_graph", "field": "changed_provenance"})
    return deck, page, panels, docs, findings


def _document(src, dest, item, work, figure, page, panels, order, png, edits, *, formatting=None):
    work.mkdir()
    current = src
    _fields(edits, (), ("replacements", "manuscript_edits"))
    detail = {"review": [], "links": [], "origin": {}}
    if "origin" in item:
        pairs = {}
        for frame, key in item["origin"].items():
            panel = panels[key]
            if panel["origin"] != item["pins"][frame]:
                pairs[frame] = f"{page}/{panel['name']}"
                detail["origin"][frame] = {
                    "panel": key,
                    "before": item["pins"][frame],
                    "after": panel["origin"],
                }
        if pairs:
            candidate = work / "linked.pptx"
            replace(
                current,
                figure,
                _fit(current, figure, pairs),
                candidate,
                reuse_source=True,
            )
            current = candidate
    refresh = "image" in item and item["image_sha256"] != _pin(png)
    if refresh or "replacements" in edits:
        request = {"replacements": edits.get("replacements", [])}
        if refresh:
            image = dict(
                item["image"], source=str(png), expected_sha256=item["image_sha256"]
            )
            request["images"] = [image]
        target = work / ("media" + src.suffix)
        edit_text(current, request, target)
        current = target
    if "manuscript_edits" in edits:
        from manuscript_objects import apply

        target = work / "objects.docx"
        if src.suffix.lower() != ".docx":
            raise ValueError("Use manuscript_edits only for Word")
        report = apply(current, edits["manuscript_edits"], target)
        detail["manuscript"] = {
            k: report[k] for k in ("tracked_edits", "revisions") if k in report
        }
        current = target
    new = {k: v["mark"] for k, v in panels.items()}
    for i, rule in enumerate(item.get("links", [])):
        target = work / (str(i) + src.suffix)
        changes = update(current, target, rule, item["marks"][i], new, order)
        detail["links"].append(changes)
        detail["review"].extend(changes["review"])
        if not changes["review"]:
            item["marks"][i] = new
        current = target
    if formatting:
        from manuscript_format import apply_styles

        formatted = work / "formatted.docx"
        detail["formatting"] = apply_styles(current, formatting.get("spec"), formatted,
                                            profile=formatting.get("profile"))
        current = formatted
    dest.write_bytes(current.read_bytes())
    if "manuscript" in detail:
        from manuscript_objects import inspect

        detail["manuscript"].update(inspect(dest))
    if "image" in item:
        prior_image = item["image_sha256"]
        item["image_sha256"] = _picture(dest, item["image"])
        detail["figure_image"] = {
            "selector": {k: v for k, v in item["image"].items() if k in {"name", "bookmark", "slide"}},
            "before_sha256": prior_image, "after_sha256": item["image_sha256"],
        }
        if item["image_sha256"] != _pin(png):
            raise ValueError("Embedded figure differs from final render")
    if "origin" in item:
        actual = scan(dest)
        for frame, key in item["origin"].items():
            if actual[frame]["contents_sha256"] != panels[key]["origin"]:
                raise ValueError("Linked Origin content changed during publication")
            item["pins"][frame] = panels[key]["origin"]
    item.update(source=dest.name, sha256=_pin(dest))
    with ZipFile(src) as old, ZipFile(dest) as after:
        a, b = set(old.namelist()), set(after.namelist())
        detail["changed_parts"] = sorted(
            (a ^ b) | {k for k in a & b if old.read(k) != after.read(k)}
        )
    return detail


def _fit(source, donor, pairs):
    """Contain changed graph aspect ratios inside the existing slot."""
    from figure_panels import contain

    old, incoming = scan(source), scan(donor)
    result = {}
    for key, name in pairs.items():
        if not isinstance(name, str) or name not in incoming:
            raise ValueError(f"Missing donor panel for {key}")
        frame = old[key]["box_mm"]
        dims = incoming[name]["box_mm"][2:]
        if abs(frame[2] * dims[1] / (frame[3] * dims[0]) - 1) > 0.003:
            result[key] = {
                "donor": name,
                "donor_plot": [0, 0, 1, 1],
                "target_plot_mm": contain(dims, frame),
            }
        else:
            result[key] = name
    return result


def _origin_claims(records, stage, panels, documents):
    import re
    from manuscript_quantities import compare_measured_value

    word = {
        name: {"source": name}
        for name in documents
        if Path(name).suffix.lower() == ".docx"
    }

    def mark(match):
        if match[1] not in panels:
            raise ValueError(f"Unknown panel key in quantity observation: {match[1]}")
        return panels[match[1]]["mark"]

    checks = []
    for panel, record in records.items():
        for claim in record["claims"]:
            observations = [
                {
                    k: re.sub(r"{mark:([^{}]+)}", mark, v)
                    if k in {"prefix", "suffix"} and isinstance(v, str)
                    else v
                    for k, v in observation.items()
                }
                for observation in claim["observations"]
            ]
            checked = compare_measured_value(
                claim["after"],
                claim["unit"],
                observations,
                root=stage,
                documents=word,
                tolerance=claim.get("tolerance", 0),
            )
            checks.append(
                dict(
                    checked,
                    id=claim["id"],
                    panel=panel,
                    dataset=record["dataset"],
                    row=claim["row"],
                    x=claim["x"],
                    before=claim["before"],
                    after=claim["after"],
                )
            )
    return checks


def _word_pdfs(stage, names):
    """Export only requested final files in one owned, read-only Word session."""
    import pymupdf
    from office_session import word_session

    dest = stage / "word-pdf"
    dest.mkdir()
    records = {}
    with word_session() as app:
        for name in names:
            path = dest / Path(name).with_suffix(".pdf")
            source = stage / name
            original = _pin(source)
            doc = app.Documents.Open(
                str(source.resolve()), ReadOnly=True, AddToRecentFiles=False, Visible=False
            )
            try:
                doc.ExportAsFixedFormat(str(path.resolve()), 17)
            finally:
                doc.Close(SaveChanges=False)
                del doc
            with pymupdf.open(path) as pdf:
                if not pdf.page_count or pdf.needs_pass or _pin(source) != original:
                    raise ValueError(f"Unverified Word export for {name}")
                records[name] = {
                    "path": path.relative_to(stage).as_posix(), "pages": pdf.page_count,
                    "source_sha256": original, "sha256": _pin(path),
                }
    return records


def step(manifest, changes, output, *, expected_figure=None, expected_panel=None, _session_stack=None):
    manifest, changes = (
        Path(manifest).resolve(strict=True),
        Path(changes).resolve(strict=True),
    )
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    manifest_pin, request_pin = _pin(manifest), _pin(changes)
    state = _load(manifest)
    request = _load(changes)
    _fields(
        request,
        (),
        (
            "order",
            "layout",
            "rename",
            "rename_labels",
            "donor",
            "panels",
            "origin_data",
            "origin_palette",
            "word_styles",
            "artwork",
            "auto_bind_semantics",
            "auto_bind_manuscript",
            "sample_aliases",
            "native_edits",
            "documents",
            "chemdraw",
            "semantic_palette",
            "palette_bindings",
            "resolved",
            "print_figure",
            "word_pdfs",
        ),
    )
    if state["version"] != 1:
        raise ValueError("Unknown series version")
    folder = manifest.parent
    frozen_panel = None
    if expected_panel is not None:
        from linked_figure_identity import bind_artwork_panel

        if expected_figure is None:
            raise ValueError("Review required: panel selection needs a verified main Figure")
        # Reject a wrong key or wider plan before opening any proposed donor.
        frozen_panel = bind_artwork_panel(expected_panel, state["panels"], request, state)
    if set(request.get("documents", {})) - state["documents"].keys():
        raise ValueError("Unknown document")
    word_pdfs = request.get("word_pdfs", [])
    if (not isinstance(word_pdfs, list)
            or any(not isinstance(n, str) or n not in state["documents"]
                   or Path(n).suffix.lower() != ".docx" for n in word_pdfs)
            or len(set(word_pdfs)) != len(word_pdfs)):
        raise ValueError("word_pdfs must select distinct registered Word outputs")
    # Take the snapshot before parsing the slide so an in-flight edit cannot be missed.
    sources = {manifest, changes, (folder / state["base"]).resolve(strict=True)}
    if state.get("entity_graph"):
        graph_path = Path(state["entity_graph"]["source"]).resolve(strict=True)
        sources.add(graph_path)
    sources.update(
        (folder / item["source"]).resolve(strict=True)
        for item in state["documents"].values()
    )
    formatting = {}
    for name, choice in request.get("word_styles", {}).items():
        if name not in state["documents"] or not name.lower().endswith(".docx"):
            raise ValueError("Select registered DOCX outputs for word_styles")
        if not isinstance(choice, str) or not choice.strip():
            raise ValueError("Supply a profile name or JSON file per Word output")
        if choice.lower().endswith(".json"):
            path = (changes.parent / choice).resolve(strict=True)
            sources.add(path)
            formatting[name] = {"spec": path}
        else:
            from manuscript_spec import load_spec

            load_spec(name=choice)
            formatting[name] = {"profile": choice}
    replacements = request.get("artwork", {})
    if not isinstance(replacements, dict) or replacements.keys() - state["panels"].keys():
        raise ValueError("Select artwork by registered panel key")
    for key, row in replacements.items():
        if isinstance(row, dict) and "image" in row:
            _fields(row, ("image",), ("source_sha256", "fit"))
            field = "image"
        else:
            _fields(row, ("native",), ("source_sha256", "source_slide", "compact_native"))
            field = "native"
        path = (changes.parent / row[field]).resolve(strict=True)
        row[field] = str(path)
        sources.add(path)
    if ("donor" in request) != bool(request.get("panels")):
        raise ValueError("Specify donor with an explicit map of changed panels")
    palette_update = None
    palette_path = None
    if "semantic_palette" in request:
        palette_update, palette_path = _palette_record(
            request["semantic_palette"], changes.parent
        )
    data_updates = {}
    if "origin_data" in request:
        from origin_panel_data import read_updates

        if "donor" in request or "panels" in request:
            raise ValueError("Select a donor or origin_data for this round")
        data_updates = read_updates(
            request["origin_data"], changes.parent, state["panels"]
        )
        sources.update(
            item[k] for item in data_updates.values() for k in ("project", "data")
        )
    if "donor" in request:
        donor = (changes.parent / request["donor"]).resolve(strict=True)
        sources.add(donor)
    for spec in request.get("chemdraw", {}).values():
        path = (changes.parent / spec["donor"]).resolve(strict=True)
        sources.add(path)
        spec["donor"] = str(path)
    if palette_path is not None:
        sources.add(palette_path)
    registered_palette = state.get("semantic_palette")
    registered_path = None
    if palette_update is None and registered_palette:
        registered_source = registered_palette.get("source")
        if registered_source and registered_source != "inline":
            registered_path = Path(registered_source).resolve(strict=True)
            sources.add(registered_path)
    pins = {p: _pin(p) for p in sources}
    if pins[manifest] != manifest_pin or pins[changes] != request_pin:
        raise ValueError("The request changed during parsing")
    identity = None
    if expected_figure is not None:
        from linked_figure_identity import verify

        if pins[(folder / state["base"]).resolve()] != state["sha256"]:
            raise ValueError("Review required: registered Figure artwork changed; verify before selecting by number")
        identity = verify(folder, state["documents"], expected_figure)
    if palette_path is not None and pins[palette_path] != palette_update["sha256"]:
        raise ValueError("The updated semantic palette changed during parsing")
    if registered_path is not None and pins[registered_path] != registered_palette["sha256"]:
        raise ValueError("Registered semantic palette changed; submit an explicit update")
    registered_graph = state.get("entity_graph")
    if registered_graph:
        graph_path = Path(registered_graph["source"]).resolve(strict=True)
        if pins[graph_path] != registered_graph.get("sha256"):
            raise ValueError("Registered entity graph changed; submit an explicit update")
    active_palette = palette_update if palette_update is not None else registered_palette
    auto = None
    deck, page, panels, docs, findings = _inspect(state, folder)
    if frozen_panel is not None:
        panel = bind_artwork_panel(expected_panel, panels, request, state)
        if panel != frozen_panel or any(pins[path] != state["documents"][n]["sha256"] for n, path in docs.items()):
            raise ValueError("Review required: panel or dependent document changed; register the approved version")
        row = replacements[panel["key"]]
        kind = "image" if "image" in row else "native"
        panel.update(source_kind=kind, source_sha256=pins[Path(row[kind])])
        if kind == "native":
            panel["source_slide"] = row.get("source_slide", 1)
        identity["panel"] = panel
    if "sample_aliases" in request:
        from material_identity import alias_index

        alias_index(request["sample_aliases"])
        state["sample_aliases"] = request["sample_aliases"]
    if "palette_bindings" in request:
        state["explicit_palette_bindings"] = request["palette_bindings"]
    if request.get("auto_bind_manuscript") is True:
        from paper_entities import plan

        if request.get("auto_bind_semantics"):
            raise ValueError("Choose one automatic binding method")
        if state["sha256"] != pins[deck] or findings:
            raise ValueError("Re-register the current figure before automatic discovery")
        manual = state.setdefault("explicit_palette_bindings", state.get("palette_bindings", []))
        if not isinstance(manual, list) or any(
            not isinstance(b, dict) or not {"select", "entity"} <= b.keys() for b in manual
        ):
            raise ValueError("Invalid explicit palette bindings")
        overrides = request.get("origin_palette", state.get("explicit_origin_palette", {}))
        if not isinstance(overrides, dict) or any(not isinstance(v, dict) for v in overrides.values()):
            raise ValueError("Invalid explicit Origin bindings")
        state["explicit_origin_palette"] = overrides
        auto = plan(deck, page, panels, docs, active_palette,
                    read_inventory(deck, slide=page)["slides"][0]["shapes"],
                    sample_aliases=state.get("sample_aliases"), explicit_shapes=manual,
                    explicit_origin=overrides)
        if active_palette != auto["palette"]:
            active_palette, _ = _palette_record(auto["palette"], changes.parent)
            palette_update = active_palette
        request["palette_bindings"] = [*manual, *auto["palette_bindings"]]
        if overrides or auto["origin_changes"]:
            request["origin_palette"] = {
                key: {**auto["origin_changes"].get(key, {}), **overrides.get(key, {})}
                for key in sorted(overrides.keys() | auto["origin_changes"].keys())
            }
    if "origin_palette" in request:
        from origin_panel_data import bind_colors

        if "donor" in request:
            raise ValueError("Use embedded Origin palette bindings or a donor, not both")
        bind_colors(request["origin_palette"], state["panels"], active_palette, data_updates)
    locked_entities = _guard_locked_palette(registered_palette, palette_update) if palette_update is not None else []
    bindings = request.get("palette_bindings", state.get("palette_bindings", []))
    if not isinstance(bindings, list):
        raise ValueError("palette_bindings must be a list")
    original_deck = deck
    if state["sha256"] != pins[original_deck]:
        state.pop("artwork_sources", None)
    unsafe = [
        f
        for f in findings
        if f["field"] not in {"name", "label", "also", "manual_edits", "manual_artwork"}
    ]
    if unsafe:
        raise ValueError(
            f"Changed bindings. Inspect and register the latest approved files: {unsafe}"
        )
    order = request.get("order", state["order"])
    if (
        not isinstance(order, list)
        or len(order) != len(panels)
        or set(order) != panels.keys()
    ):
        raise ValueError("Supply each panel key once")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as td:
        temp = Path(td)
        renames = request.get("rename", {})
        if not isinstance(renames, dict) or renames.keys() - panels.keys():
            raise ValueError("Rename by registered panel key")
        label_names = request.get("rename_labels", {})
        if not isinstance(label_names, dict) or label_names.keys() - panels.keys():
            raise ValueError("Rename labels by registered panel key")
        rename_ops = [
            {"slide": page, "shape_id": panels[k]["ids"][i], "rename": v}
            for i, names in enumerate((renames, label_names))
            for k, v in names.items()
        ]
        if rename_ops:
            renamed = temp / "renamed.pptx"
            patch_pptx(deck, renamed, rename_ops)
            renamed_panels = _snapshot(renamed, page, panels)
            if any(
                renamed_panels[k]
                != dict(
                    v,
                    name=renames.get(k, v["name"]),
                    label=label_names.get(k, v["label"]),
                )
                for k, v in panels.items()
            ):
                raise ValueError("Panel identities changed during rename")
            deck, panels = renamed, renamed_panels
        edits = request.get("native_edits", [])
        if not isinstance(edits, list) or any(
            "reflow" in e or "rename" in e for e in edits
        ):
            raise ValueError("Use the order and rename fields to preserve bindings")
        if "order" in request or "layout" in request:
            layout = request.get("layout", state["layout"])
            if not isinstance(layout, dict) or layout.keys() & {"panels", "relabel"}:
                raise ValueError("Supply layout options without panel definitions")
            state["layout"] = layout
            layout, order = _series_layout(layout, panels, order, explicit="order" in request)
            members = [
                {
                    field: v
                    for field, v in panels[k].items()
                    if field in {"name", "label", "also", "span", "break_before", "compact_native"}
                }
                for k in order
            ]
            edits = [
                {"slide": page, "reflow": dict(layout, panels=members, relabel=True)},
                *edits,
            ]
        palette_plan = None
        if bindings or request.get("auto_bind_semantics"):
            palette_plan = _palette_plan(deck, page, active_palette, bindings,
                                         auto_bind=bool(request.get("auto_bind_semantics", False)))
            edits = [*edits, *palette_plan["operations"]]
        spec = {
            "base": str(deck),
            "native_edits": edits,
            "preview_slide": page,
            "width_px": state["width_px"],
            "chemdraw": request.get("chemdraw", {}),
        }
        artwork = {}
        native_sources = {}
        for key, row in replacements.items():
            target = panels[key]
            expected = state["panels"][key].get("artwork_sha256")
            if not expected or target.get("artwork_sha256") != expected or key in state.get("manual_artwork", []):
                raise ValueError(f"{key}: panel content changed or needs registration")
            is_image = "image" in row
            if target["types"][0] != ("pic" if is_image else "grpSp"):
                raise ValueError(f"{key}: keep the registered artwork type")
            path = Path(row["image" if is_image else "native"])
            if row.get("source_sha256", pins[path]) != pins[path]:
                raise ValueError(f"{key}: artwork source fingerprint changed")
            if is_image and pins[path] == expected and "fit" not in row:
                continue
            if not is_image:
                row.setdefault("compact_native", target.get("compact_native", False))
                row.setdefault("source_slide", 1)
                if (type(row["compact_native"]) is not bool or type(row["source_slide"]) is not int
                        or row["source_slide"] < 1):
                    raise ValueError("Use a positive source_slide and boolean compact_native")
                native_sources[key] = {
                    "source_sha256": pins[path], "source_slide": row["source_slide"],
                    "compact_native": row["compact_native"],
                }
                if (state["sha256"] == pins[original_deck]
                        and state.get("artwork_sources", {}).get(key) == native_sources[key]):
                    continue
            artwork[f"{page}/{target['name']}"] = dict(
                row, expected_sha256=expected, source_sha256=pins[path]
            )
        if artwork:
            spec["artwork"] = artwork
        if "print_figure" in request:
            spec["print_figure"] = request["print_figure"]
        data_records = {}
        if data_updates:
            from origin_panel_data import stage_updates

            donor, pairs, data_records = stage_updates(
                deck, page, panels, data_updates, temp / "origin-data"
            )
            selected = {
                row["panel"]: panels[key]["origin"] for key, row in data_records.items()
            }
            # The revised source keeps the original graph geometry. Retain the exact
            # frame or fail; fitting a new geometry would invalidate this operation.
            spec.update(donor=str(donor), panels=pairs, pins=selected)
        elif "donor" in request:
            pairs = {}
            expected = {}
            for key, source in request["panels"].items():
                if key not in panels or "origin" not in panels[key]:
                    raise ValueError("Select a registered Origin panel")
                name = f"{page}/{panels[key]['name']}"
                pairs[name] = source
                expected[name] = panels[key]["origin"]
            spec.update(
                donor=str(donor), panels=_fit(deck, donor, pairs), pins=expected
            )
        _save(temp / "request.json", spec)
        stage = temp / "result"
        prior_png = folder / "figure.png"
        if (
            not edits
            and not artwork
            and "print_figure" not in spec
            and not rename_ops
            and not spec["chemdraw"]
            and "donor" not in spec
            and state["sha256"] == pins[deck]
            and prior_png.is_file()
            and _pin(prior_png) == state.get("png_sha256")
        ):
            pins[prior_png] = state["png_sha256"]
            stage.mkdir()
            (stage / "figure.pptx").write_bytes(deck.read_bytes())
            (stage / "figure.png").write_bytes(prior_png.read_bytes())
            result = {
                "figure": "figure.pptx",
                "source_sha256": {str(deck): pins[deck]},
                "figure_sha256": pins[deck],
                "preview": {"file": "figure.png", "slide": page, "reused": True},
            }
            _save(stage / "revision.json", result)
        else:
            options = {"_session_stack": _session_stack} if _session_stack is not None else {}
            result = revise(temp / "request.json", stage, **options)
        figure = stage / "figure.pptx"
        if palette_plan is not None and edits:
            # Also catch mutations from other operations affecting the bindings.
            verified = _palette_plan(figure, page, active_palette, bindings,
                                     auto_bind=bool(request.get("auto_bind_semantics", False)))
            before_ids = {(r["role"], r["shape_id"]) for r in palette_plan["objects"]}
            after_ids = {(r["role"], r["shape_id"]) for r in verified["objects"]}
            if before_ids != after_ids or verified["operations"]:
                raise ValueError("The revision changed the identity or style of palette bindings")
        new = _snapshot(figure, page, panels)
        if any(
            new[k]["ids"] != panels[k]["ids"] or new[k]["types"] != panels[k]["types"]
            for k in panels
        ):
            raise ValueError("Changed bound shape type or identity")
        if sorted(order, key=lambda k: new[k]["mark"].lower()) != order:
            raise ValueError("Resulting labels do not agree with the declared order")
        if expected_panel is not None:
            key = identity["panel"]["key"]
            if any(new[k] != panels[k] for k in panels if k != key):
                raise ValueError("Review required: a non-target panel changed during the artwork revision")
            identity["panel"]["after_artwork_sha256"] = new[key]["artwork_sha256"]
        previous = state["panels"]
        # Keep a manual edit unapproved across unrelated rounds. A later donor
        # cannot claim the user's hand-edited children as its own baseline.
        pending_artwork = set(state.get("manual_artwork", []))
        pending_artwork.update(f["panel"] for f in findings if f["field"] == "manual_artwork")
        if pending_artwork:
            state["manual_artwork"] = sorted(pending_artwork)
        previous_palette = state.get("semantic_palette")
        report = {
            "round": state["round"] + 1,
            "previous_manifest_sha256": pins[manifest],
            "inputs": {str(p): pin for p, pin in sorted(pins.items())},
            "detected": findings,
            "documents": {},
            "review": [],
            "panels": {
                k: {"before": previous[k], "after": new[k]}
                for k in order
                if new[k] != previous[k]
            },
        }
        if identity is not None:
            report["figure_identity"] = identity
        if auto:
            report["manuscript_bindings"] = auto
            report["review"].extend(auto["review"])
        if palette_update is not None or "palette_bindings" in request or (
            palette_plan and palette_plan["operations"]
        ):
            report["semantic_palette"] = {
                "before": previous_palette,
                "after": active_palette,
                "applied": "explicit native shape bindings" if bindings else "manifest metadata only",
                "bindings": bindings,
                "operations": palette_plan["operations"] if palette_plan else [],
                "locked_entities": locked_entities or (active_palette or {}).get("locked_entities", []),
            }
            if active_palette is not None:
                state["semantic_palette"] = active_palette
            if "palette_bindings" in request:
                state["palette_bindings"] = bindings
        if data_records:
            projects = stage / "origin-projects"
            projects.mkdir()
            for item in data_records.values():
                source = item["project"]
                saved = projects / source.name
                copyfile(source, saved)
                item["project"] = saved.relative_to(stage).as_posix()
                item["project_sha256"] = _pin(saved)
            report["origin_data"] = data_records
        for key in order:
            if previous[key].get("origin") != new[key].get("origin"):
                report["review"].append(
                    {"panel": key, "reason": "origin_changed_check_scientific_claims"}
                )
        if spec["chemdraw"]:
            report["review"].append(
                {"drawings": list(spec["chemdraw"]), "reason": "check_chemical_claims"}
            )
        pending = state.setdefault("pending", {})
        resolved = request.get("resolved", {})
        if (
            not isinstance(resolved, dict)
            or resolved.keys() - pending.keys()
            or any(
                not isinstance(note, str) or not note.strip()
                for note in resolved.values()
            )
        ):
            raise ValueError("Resolve known review IDs with explicit author notes")
        for issue in resolved:
            del pending[issue]
        scientific_findings = report["review"][:]
        for i, (name, doc) in enumerate(state["documents"].items()):
            source_hash = doc["sha256"]
            detail = _document(
                docs[name],
                stage / name,
                doc,
                temp / f"doc-{i}",
                figure,
                page,
                new,
                order,
                stage / "figure.png",
                request.get("documents", {}).get(name, {}),
                formatting=formatting.get(name),
            )
            if expected_panel is not None and any(link["updated"] for link in detail["links"]):
                raise ValueError("Review required: artwork replacement would also change registered panel text")
            report["documents"][name] = detail
            detail["status"] = ("review" if detail["review"] else
                                "updated" if detail["changed_parts"] else "unchanged")
            detail["source_sha256"] = source_hash
            detail["sha256"] = doc["sha256"]
            report["review"].extend(dict(f, document=name) for f in detail["review"])
        if expected_panel is not None:
            identity["panel"]["updated_image_documents"] = [
                name for name, detail in report["documents"].items()
                if (image := detail.get("figure_image")) and image["before_sha256"] != image["after_sha256"]
            ]
        if formatting:
            from manuscript_lint import lint_index
            from manuscript_semantics import build_index

            indexes = {name: build_index(stage / name) for name in state["documents"]
                       if name.lower().endswith(".docx")}
            for name, index in indexes.items():
                index["source"] = name
                check = lint_index(index, companions=[v for k, v in indexes.items() if k != name])
                report["documents"][name]["lint"] = check
                if check["findings"]:
                    report["review"].append({"document": name, "reason": "manuscript_lint"})
        if data_records:
            checks = _origin_claims(data_records, stage, new, state["documents"])
            report["quantity_checks"] = checks
            findings = [
                {
                    "panel": item["panel"],
                    "claim": item["id"],
                    "reason": "origin_data_quantity_needs_review",
                    "observations": [
                        obs for obs in item["observations"] if obs["status"] != "found"
                    ],
                }
                for item in checks
                if item["status"] != "found"
            ]
            report["review"].extend(findings)
            scientific_findings.extend(findings)
        for i, item in enumerate(scientific_findings, 1):
            pending[f"{report['round']}-{i}"] = item
        report.update(pending=pending, resolved=resolved)
        state.update(
            round=report["round"],
            base=figure.name,
            sha256=_pin(figure),
            panels=new,
            order=order,
            png_sha256=_pin(stage / "figure.png"),
        )
        if "print_figure" in spec:
            report["print_figure"] = result["print_figure"]
        if word_pdfs:
            report["word_pdfs"] = _word_pdfs(stage, word_pdfs)
        if native_sources and not edits:
            state["artwork_sources"] = native_sources
        elif state.get("artwork_sources") and state["sha256"] != pins[original_deck]:
            state.pop("artwork_sources")
        if artwork:
            report["artwork"] = result["artwork"]
        report["reused_render"] = result["preview"].get("reused", False)
        _save(stage / "series.json", state)
        _save(stage / "changes.json", report)
        if rename_ops:
            # The virtual renamed input is a reproducible intermediate.
            result["rename"] = {
                "source": str(original_deck),
                "operations": rename_ops,
                "intermediate_sha256": result["source_sha256"].pop(str(deck)),
            }
            result["source_sha256"][result["rename"]["source"]] = pins[
                Path(result["rename"]["source"])
            ]
        if data_records:
            result["origin_data"] = data_records
            result["origin_data_donor_sha256"] = result["source_sha256"].pop(str(donor))
            result["source_sha256"].update(
                (str(row[key]), pins[row[key]])
                for row in data_updates.values()
                for key in ("project", "data")
                if key in row
            )
        if rename_ops or data_records:
            (stage / "revision.json").write_text(
                json.dumps(result, indent=2, ensure_ascii=False), "utf8"
            )
        if any(_pin(path) != pin for path, pin in pins.items()):
            raise ValueError("A source changed during the revision")
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)
    return report


def audit(manifest, bindings, previous=None):
    """Resolve document aliases, Origin names and panel references for this round."""
    import re
    from manuscript_review import evaluate

    manifest = Path(manifest).resolve(strict=True)
    bindings = Path(bindings).resolve(strict=True)
    state = _load(manifest)
    cfg = _load(bindings)
    deck, page, panels, docs, findings = _inspect(state, manifest.parent)
    for doc in cfg["documents"].values():
        name = doc["source"]
        if name not in docs or docs[name].suffix.lower() != ".docx":
            raise ValueError(f"Select a registered Word document for {name}")
        doc["source"] = str(docs[name])
    for obj in cfg["objects"].values():
        if "origin" in obj:
            key = obj["origin"]
            if not isinstance(key, str) or "origin" not in panels.get(key, {}):
                raise ValueError(
                    "Use a stable Origin panel key for each origin binding"
                )
            obj["origin"] = {
                "deck": str(deck),
                "panel": f"{page}/{panels[key]['name']}",
            }

    def mark(match):
        key = match[1]
        if key not in panels:
            raise ValueError(f"Unknown panel key in reference: {key}")
        return panels[key]["mark"]

    for check in cfg.get("quantities", []):
        for obs in check["observations"]:
            for key in ("prefix", "suffix"):
                if key in obs:
                    obs[key] = re.sub(r"{mark:([^{}]+)}", mark, obs[key])
    info = evaluate(
        cfg, root=bindings.parent, previous=_load(previous) if previous else None
    )
    info.update(
        round=state["round"], pending=state.get("pending", {}), detected=findings
    )
    for f in findings:
        if f["field"] in {"manual_edits","name","label","also"}:continue
        if f["field"].startswith("native_chart_"):
            # Exact part hashes stay once in detected; don't repeat them in
            # each nested review/manuscript summary.
            info["review"].append({k:f[k] for k in ("panel","field","slide","slide_id","shape_id","components")} |
                                  {"word_images_for_review":[w["document"] for w in f["registered_word_images_for_review"]],
                                   "details":"see detected; no render or Word update verified"})
        else:info["review"].append(f)
    marks = {k: v["mark"] for k, v in panels.items()}
    for name, item in state["documents"].items():
        for rule in item.get("links", []):
            result = update(docs[name], None, rule, marks, marks, state["order"])
            info["review"].extend(
                dict(issue, document=name) for issue in result["review"]
            )
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    add = sub.add_parser("register")
    add.add_argument("recipe", type=Path)
    add.add_argument("manifest", type=Path)
    check = sub.add_parser("inspect")
    check.add_argument("manifest", type=Path)
    check_series = sub.add_parser("audit")
    check_series.add_argument("manifest", type=Path)
    check_series.add_argument("bindings", type=Path)
    check_series.add_argument("--previous", type=Path)
    check_series.add_argument("--output", type=Path)
    run = sub.add_parser("step")
    run.add_argument("manifest", type=Path)
    run.add_argument("changes", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--quick", action="store_true", help="Windows: publish after all document checks, keep a cleanup receipt")
    args = parser.parse_args()
    if args.action == "register":
        data = register(args.recipe, args.manifest)
    elif args.action == "audit":
        data = audit(args.manifest, args.bindings, args.previous)
        if args.output:
            _save(args.output, data)
    elif args.action == "inspect":
        _, page, panels, _, findings = _inspect(
            _load(args.manifest), args.manifest.resolve().parent
        )
        data = {
            "slide": page,
            "panels": panels,
            "review": findings,
            "pending": _load(args.manifest).get("pending", {}),
        }
    elif args.quick:
        from figure_panels import quick_preview

        data = quick_preview(args.manifest, args.output, _series=str(args.changes))
    else:
        data = step(args.manifest, args.changes, args.output)
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
