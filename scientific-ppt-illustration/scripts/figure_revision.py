# SPDX-License-Identifier: MIT
"""Revise native scientific panels and their copies in a manuscript."""

import argparse
import json
from shutil import copy2
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from office_text import count_terms, edit_text
from origin_package import digest, replace, scan


def _fields(value, required, optional=()):
    if (
        not isinstance(value, dict)
        or set(required) - value.keys()
        or value.keys() - set(required) - set(optional)
    ):
        raise ValueError(
            f"Expected fields {', '.join(required)} and optional {', '.join(optional)}"
        )


def _owner_files(path):
    """Return Office owner files (~$name) that exist beside an open document."""
    names = {f"~${path.name}"}
    if len(path.name) > 8:
        # Word replaces the first two characters of long names with ~$.
        names.add(f"~${path.name[2:]}")
    return sorted(
        candidate
        for candidate in (path.parent / name for name in names)
        if candidate.exists() or candidate.is_symlink()
    )


def _ensure_closed(paths):
    """Refuse to revise sources that Word or PowerPoint currently has open."""
    found = [owner for path in paths for owner in _owner_files(path)]
    if found:
        names = ", ".join(sorted({owner.name for owner in found}))
        raise ValueError(
            "Close the open Office document before revising "
            f"({names}); save or discard pending edits, then retry"
        )


def _read_request(path):
    request = json.loads(path.read_text(encoding="utf-8-sig"))
    _fields(
        request,
        ("base",),
        ("donor", "origin_build", "panels", "pins", "chemdraw", "artwork", "native_edits", "preview_slide", "width_px", "documents", "print_figure"),
    )
    if "print_figure" in request:
        _fields(request["print_figure"], (), ("width_mm", "restore"))
        if request.get("preview_slide") is None:
            raise ValueError("print_figure requires preview_slide")
    panels = request.setdefault("panels", {})
    chemical = request.get("chemdraw", {})
    if not isinstance(panels, dict):
        raise ValueError("Map existing PPT Origin panels to donor panel keys")
    donor_fields = request.keys() & {"donor", "origin_build"}
    if (panels and len(donor_fields) != 1) or ("origin_build" in request and not panels):
        raise ValueError("Select a donor deck or an Origin build for the requested panels")
    if "origin_build" in request:
        _fields(request["origin_build"], ("config",), ("inputs", "keep_projects"))
        spec = request["origin_build"]
        if not isinstance(spec.get("inputs", []), list) or type(spec.get("keep_projects", False)) is not bool:
            raise ValueError("Use a list of Origin inputs and a boolean keep_projects")
    if not isinstance(chemical, dict) or panels.keys() & chemical.keys():
        raise ValueError("Map distinct ChemDraw and Origin frames")
    for item in chemical.values():
        _fields(item, ("donor", "drawing", "expected"), ("expected_ole_sha256", "bond_pt"))
    artwork = request.get("artwork", {})
    if not isinstance(artwork, dict) or artwork.keys() & (panels.keys() | chemical.keys()):
        raise ValueError("Use distinct artwork and OLE panel names")
    for key, row in artwork.items():
        page, _, name = key.partition("/")
        if not page.isascii() or not page.isdecimal() or page.startswith("0") or not name.strip():
            raise ValueError("Select a panel by slide number and name, e.g. 1/mechanism")
        if isinstance(row, dict) and "image" in row:
            _fields(row, ("image", "expected_sha256"), ("source_sha256", "fit"))
        else:
            _fields(row, ("native", "expected_sha256"), ("source_sha256", "source_slide", "compact_native"))
    slide = request.get("preview_slide")
    if slide is not None and (
        type(slide) is not int
        or slide < 1
        or any(key.partition("/")[0] != str(slide) for key in panels.keys() | chemical.keys() | artwork.keys())
    ):
        raise ValueError("All updated panels must be on preview_slide")
    edits = request.get("native_edits", [])
    if not isinstance(edits, list) or any(
        not isinstance(row, dict) or (slide is not None and row.get("slide") != slide)
        for row in edits
    ):
        raise ValueError("Native edits must be an operation list for preview_slide")
    pins = request.get("pins", {})
    if not isinstance(pins, dict) or pins.keys() - request["panels"].keys():
        raise ValueError("A pinned graph must be a selected panel")
    documents = request.get("documents", {})
    if not isinstance(documents, dict):
        raise ValueError("Map document output names to revision specifications")
    names = {"figure.pptx"}
    for name, item in documents.items():
        if (
            Path(name).name != name
            or Path(name).suffix.lower() not in {".docx", ".pptx"}
            or name.casefold() in names
            or ":" in name
            or "/" in name
            or "\\" in name
        ):
            raise ValueError("Use distinct plain DOCX or PPTX output filenames")
        names.add(name.casefold())
        _fields(
            item,
            ("source",),
            ("image", "replacements", "review", "panel_review", "manuscript_edits"),
        )
        if Path(name).suffix.lower() == ".pptx":
            _fields(item, ("source", "image"), ("replacements",))
            _fields(item["image"], ("slide", "name", "expected_sha256"), ("fit", "isolate"))
            if slide is None:
                raise ValueError("A talk picture requires preview_slide")
            continue
        if "panel_review" in item:
            rule = item["panel_review"]
            _fields(rule, ("mentions",), ("bookmark",))
            if slide is None or not any("reflow" in op for op in edits):
                raise ValueError("Panel review requires preview_slide and a reflow operation")
            if ("bookmark" in rule and (not isinstance(rule["bookmark"], str) or not rule["bookmark"])
                    or not isinstance(rule["mentions"], dict) or not rule["mentions"]
                    or any(not name or not isinstance(template, str) or template.count("{mark}") != 1
                           for name, template in rule["mentions"].items())):
                raise ValueError("Map panel names to literal phrases containing one {mark}")
        if "image" in item:
            _fields(item["image"], ("expected_sha256",), ("part", "bookmark", "name", "isolate"))
            if len(item["image"].keys() & {"part", "bookmark", "name"}) != 1:
                raise ValueError("Select one Word image part, drawing name or bookmark")
            if slide is None:
                raise ValueError("Word figure refresh requires preview_slide")
        if "review" in item:
            if not isinstance(item["review"], list):
                raise ValueError("Document review must be a list")
            for rule in item["review"]:
                _fields(rule, ("find", "expected"), ("match",))
                if type(rule["expected"]) is not int or rule["expected"] < 0:
                    raise ValueError("Review counts must be nonnegative integers")
    return request


def _review(source, rules):
    queries = [{"find": row["find"], "match": row.get("match", "whole_word")} for row in rules]
    return [
        {"text": row["find"], "expected": row["expected"], "observed": count}
        for row, count in zip(rules, count_terms(source, queries), strict=True)
        if count != row["expected"]
    ]


def _panel_checks(source, rule, changes, figure, slide):
    """Check final PowerPoint labels against declared Word phrases and captions."""
    from collections import Counter
    from figure_reflow import panel_mark
    from edit_native import read_inventory
    from manuscript_objects import inspect

    shapes = read_inventory(figure, slide=slide)["slides"][0]["shapes"]
    by_id = {row["shape_id"]: row for row in shapes if not row["parent_path"]}
    bindings = {}
    for change in changes:
        for panel in change.get("panels", []):
            label = panel.get("label")
            if label:
                bindings[panel["members"][0]["shape_id"]] = label["shape_id"]
    marks = {}
    for panel_id, label_id in bindings.items():
        mark = panel_mark(by_id.get(label_id, {}).get("text"))
        if mark:
            marks[panel_id] = mark
    frequencies = Counter(mark.lower() for mark in marks.values())
    caption = None
    if "bookmark" in rule:
        matches = [
            item
            for item in inspect(source)["objects"]
            if item["kind"] == "Figure"
            and rule["bookmark"].casefold()
            in {name.casefold() for name in item["bookmarks"]}
        ]
        if len(matches) != 1:
            return [
                {"bookmark": rule["bookmark"], "status": "missing_or_ambiguous_caption"}
            ]
        caption = matches[0]["caption"]
    results = []
    queries = []
    for name, template in rule["mentions"].items():
        ids = [key for key in bindings if key in by_id and by_id[key]["name"] == name]
        label = by_id.get(bindings[ids[0]]) if len(ids) == 1 else None
        text = (label or {}).get("text") or ""
        if (
            len(ids) != 1
            or ids[0] not in marks
            or frequencies[marks[ids[0]].lower()] != 1
        ):
            results.append(
                {"panel": name, "status": "missing_or_ambiguous_panel_label"}
            )
            continue
        mark = marks[ids[0]]
        phrase = template.replace("{mark}", mark)
        row = {"panel": name, "mark": mark, "label": text, "phrase": phrase}
        results.append(row)
        queries.append((row, {"find": phrase, "match": "whole_word"}))
    if caption is not None:
        from office_text import _plain, _rules

        counts = [
            len(list(_rules([query])[1].finditer(_plain(caption))))
            for _, query in queries
        ]
    else:
        counts = count_terms(source, [query for _, query in queries])
    for (row, _), count in zip(queries, counts, strict=True):
        row.update(
            observed=count,
            status="found" if count == 1 else "missing_or_ambiguous_mention",
        )
    return results


def _check_origin_positions(expected, actual, edits):
    """Allow only explicitly reflowed frames to change position and size."""
    positions = {
        f"{change['slide']}/{member['name']}": [v / 36000 for v in member["after_emu"]]
        for change in edits
        for panel in change.get("panels", [])
        for member in panel["members"]
        if member["type"] == "graphicFrame"
    }
    revised = {
        key: dict(value, box_mm=positions.get(key, value["box_mm"]))
        for key, value in expected.items()
    }
    if actual != revised:
        raise ValueError("A neighbouring Origin panel changed")


def revise(config, output, *, _session_stack=None):
    """Create a new revision directory from a request and an authored donor."""
    config, output = Path(config).resolve(strict=True), Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    request = _read_request(config)
    base = (config.parent / request["base"]).resolve(strict=True)
    donor = (config.parent / request["donor"]).resolve(strict=True) if "donor" in request else base
    build_spec = request.get("origin_build")
    build_config = (config.parent / build_spec["config"]).resolve(strict=True) if build_spec else None
    declared = {(config.parent / name).resolve(strict=True) for name in build_spec.get("inputs", [])} if build_spec else set()
    if build_config:
        declared.add(build_config)
        if build_config.suffix.lower() == ".json":
            recipe = json.loads(build_config.read_text(encoding="utf-8-sig"))
            for sheet in recipe.get("figures", []):
                for panel in sheet.get("panels", []):
                    for field in ("source", "image", "native", "template"):
                        if isinstance(panel.get(field), str):
                            declared.add((build_config.parent / panel[field]).resolve(strict=True))
            for field in ("preset", "style_source", "learn_from"):
                if isinstance(recipe.get(field), str):
                    declared.add((build_config.parent / recipe[field]).resolve(strict=True))
    chemical = request.get("chemdraw", {})
    chemical_donors = {
        key: (config.parent / row["donor"]).resolve(strict=True)
        for key, row in chemical.items()
    }
    artwork = request.get("artwork", {})
    artwork_paths = {
        key: (config.parent / (row["native"] if "native" in row else row["image"])).resolve(strict=True)
        for key, row in artwork.items()
    }
    declared.update(artwork_paths.values())
    docs = {
        name: (config.parent / item["source"]).resolve(strict=True)
        for name, item in request.get("documents", {}).items()
    }
    if any(path.suffix.lower() != ".pptx" for path in (base, donor, *chemical_donors.values())) or any(
        path.suffix.lower() != Path(name).suffix.lower() for name, path in docs.items()
    ):
        raise ValueError("Use PPTX base/donor and matching manuscript or talk formats")
    watched = [base, donor, *declared, *chemical_donors.values(), *docs.values()]
    _ensure_closed(watched)
    try:
        sources = {
            path: digest(path.read_bytes()) for path in {*watched}
        }
    except PermissionError as exc:
        raise ValueError(
            f"{Path(exc.filename).name if exc.filename else 'A source file'} is open or locked; close it and retry"
        ) from exc
    native_panels, pictures = [], []
    for key, row in artwork.items():
        number, _, name = key.partition("/")
        path = artwork_paths[key]
        if row.get("source_sha256", sources[path]) != sources[path]:
            raise ValueError(f"{key}: donor fingerprint changed")
        if "native" in row:
            spec = dict(row, native=str(path), source_sha256=sources[path])
            native_panels.append({"slide": int(number), "name": name, "replace_panel": spec})
        else:
            spec = {"slide": int(number), "name": name, "source": str(path),
                    "expected_sha256": row["expected_sha256"], "isolate": True}
            if "fit" in row:
                spec["fit"] = row["fit"]
            pictures.append(spec)
    before = scan(base)
    for key, expected in request.get("pins", {}).items():
        if key not in before or before[key]["contents_sha256"] != expected:
            raise ValueError(f"{key}: original Origin graph changed")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".figure-revision-", dir=output.parent) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        figure = stage / "figure.pptx"
        native_edits = [*native_panels, *request.get("native_edits", [])]
        projects = []
        if build_config:
            from origin_figures import build

            built = Path(temp) / "origin-build"
            build(build_config, built)
            donor = built / "figures.pptx"
            if build_spec.get("keep_projects"):
                for project in sorted((built / "projects").glob("*.opju")):
                    relative = Path("origin-projects") / project.name
                    (stage / relative.parent).mkdir(exist_ok=True)
                    copy2(project, stage / relative)
                    projects.append(relative.as_posix())
        combined, after = base, before
        if request["panels"]:
            combined = Path(temp) / "origin.pptx"
            after = replace(base, donor, request["panels"], combined)
        chemical_report = {}
        if chemical:
            from chemdraw_update import frame_info, transplant

            def embedding(path, key):
                ole = frame_info(path, key)[3]
                with ZipFile(path) as package:
                    return digest(package.read(ole))

            for i, (key, row) in enumerate(chemical.items()):
                start = embedding(combined, key)
                if row.get("expected_ole_sha256", start) != start:
                    raise ValueError(f"{key}: original ChemDraw drawing changed")
                candidate = Path(temp) / f"drawing-{i}.pptx"
                candidate.write_bytes(transplant(
                    combined, key, chemical_donors[key], row["expected"], row.get("bond_pt"),
                    donor_key=row["drawing"],
                ))
                chemical_report[key] = {"before": start, "after": embedding(candidate, key)}
                combined = candidate
        picture_report = None
        if pictures:
            candidate = Path(temp) / "pictures.pptx" if native_edits else figure
            picture_report = edit_text(combined, {"images": pictures}, candidate)
            combined = candidate
        changes = []
        if native_edits:
            from edit_native import patch_pptx

            changes = patch_pptx(combined, figure, native_edits)["changes"]
        elif combined != figure:
            copy2(combined, figure)
        if native_edits or chemical or pictures:
            _check_origin_positions(after, scan(figure), changes)
        report = {
            "source_sha256": {
                str(path): hash_value for path, hash_value in sources.items()
            },
            "figure": "figure.pptx",
            "figure_sha256": digest(figure.read_bytes()),
            "panels": {
                key: {
                    "before": before[key]["contents_sha256"],
                    "after": after[key]["contents_sha256"],
                }
                for key in request["panels"]
            },
            "documents": {},
        }
        if native_edits:
            report["native_edits"] = changes
        if artwork:
            report["artwork"] = {
                key: {"kind": "image" if "image" in row else "native",
                      "before": row["expected_sha256"], "source_sha256": sources[artwork_paths[key]]}
                for key, row in artwork.items()
            }
            if picture_report is not None:
                report["image_parts"] = picture_report["images"]
        if chemical:
            from chemdraw_update import identity_review
            from check_chemdraw import inspect_presentation
            report["chemdraw"] = chemical_report
            # Recheck after all replacements; intermediate duplicates may be transient.
            report.update(identity_review(inspect_presentation(base, edited=True),
                                          inspect_presentation(figure, edited=True), chemical_report))
        if build_config:
            report["origin_build"] = {"config": str(build_config), "projects": projects}
        if request.get("preview_slide") is not None:
            from figure_panels import preview

            number = request["preview_slide"]
            png = stage / "figure.png"
            width = request.get("width_px", 2400)
            if "print_figure" in request:
                # The manuscript image must depict the exact submitted page.
                import pymupdf
                from figure_print import print_figures

                report["print_figure"] = print_figures(
                    figure, stage / "print", slides=[number], **request["print_figure"],
                    **({"_session_stack": _session_stack} if _session_stack is not None else {}),
                )
                with pymupdf.open(stage / "print" / f"page-{number}.pdf") as doc:
                    if len(doc) != 1 or type(width) is not int or not 1 <= width <= 24000:
                        raise ValueError("Expected one print page and valid preview width")
                    scale = width / doc[0].rect.width
                    if width * scale * doc[0].rect.height > 70_000_000:
                        raise ValueError("Excessive preview dimensions")
                    doc[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale)).save(png)
                render = {"renderer": "PowerPoint PDF / PyMuPDF"}
            else:
                render = preview(
                    figure, Path(temp) / "render", slides=[number], width=width,
                    **({"_session_stack": _session_stack} if _session_stack is not None else {}),
                )
                (Path(temp) / "render" / f"page-{number}.png").rename(png)
            report["preview"] = {
                "file": png.name,
                "slide": number,
                "renderer": render["renderer"],
            }
        for name, item in request.get("documents", {}).items():
            source = docs[name]
            edits = {"replacements": item.get("replacements", [])}
            if "image" in item:
                image = dict(item["image"], source=str(png))
                edits["images"] = [image]
            if edits["replacements"] or edits.get("images"):
                target = Path(temp) / name if "manuscript_edits" in item else stage / name
                details = edit_text(source, edits, target)
                details["output"] = name
                final = target
            else:
                details = {"output": None, "changed_parts": []}
                final = source
            if "manuscript_edits" in item:
                from manuscript_objects import apply

                details["manuscript"] = apply(final, item["manuscript_edits"], stage / name)
                final = stage / name
                details["output"] = name
            if final == source:
                details["changed_parts"] = []
            else:
                # Report the exact member diff against the source, including metadata
                # that the text editor stamps and any media part forked by isolation.
                with ZipFile(source) as old, ZipFile(final) as new:
                    prior, current = set(old.namelist()), set(new.namelist())
                    details["changed_parts"] = sorted(
                        (prior ^ current) | {key for key in prior & current if old.read(key) != new.read(key)}
                    )
            details["review"] = _review(final, item.get("review", []))
            if "panel_review" in item:
                checks = _panel_checks(final, item["panel_review"], changes, figure, request["preview_slide"])
                details["panel_checks"] = checks
                details["review"].extend(row for row in checks if row["status"] != "found")
            report["documents"][name] = details
        _ensure_closed(watched)
        if any(
            digest(path.read_bytes()) != hash_value
            for path, hash_value in sources.items()
        ):
            raise ValueError("A source file changed during the figure revision")
        (stage / "revision.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--quick", action="store_true", help="Windows: publish before owned PowerPoint cleanup finishes")
    args = parser.parse_args()
    if args.quick:
        from figure_panels import quick_preview

        print(json.dumps(quick_preview(args.request, args.output, _revision=True)))
        return
    result = revise(args.request, args.output)
    print(
        json.dumps(
            {
                "panels": len(result["panels"]) + len(result.get("artwork", {})),
                "documents": len(result["documents"]),
                "review_findings": sum(
                    len(item["review"]) for item in result["documents"].values()
                ),
            }
        )
    )


if __name__ == "__main__":
    main()
