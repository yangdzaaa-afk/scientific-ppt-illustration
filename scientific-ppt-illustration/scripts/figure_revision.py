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


def _read_request(path):
    request = json.loads(path.read_text(encoding="utf-8-sig"))
    _fields(
        request,
        ("base",),
        ("donor", "origin_build", "panels", "pins", "chemdraw", "native_edits", "preview_slide", "width_px", "documents"),
    )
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
    slide = request.get("preview_slide")
    if slide is not None and (
        type(slide) is not int
        or slide < 1
        or any(key.partition("/")[0] != str(slide) for key in panels.keys() | chemical.keys())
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
    names = set()
    for name, item in documents.items():
        if (
            Path(name).name != name
            or Path(name).suffix.lower() != ".docx"
            or name.casefold() in names
            or ":" in name
            or "/" in name
            or "\\" in name
        ):
            raise ValueError("Use distinct plain DOCX output filenames")
        names.add(name.casefold())
        _fields(item, ("source",), ("image", "replacements", "review"))
        if "image" in item:
            _fields(item["image"], ("expected_sha256",), ("part", "bookmark"))
            if len(item["image"].keys() & {"part", "bookmark"}) != 1:
                raise ValueError("Select one Word image part or bookmark")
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


def revise(config, output):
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
    docs = {
        name: (config.parent / item["source"]).resolve(strict=True)
        for name, item in request.get("documents", {}).items()
    }
    if any(path.suffix.lower() != ".pptx" for path in (base, donor, *chemical_donors.values())) or any(
        path.suffix.lower() != ".docx" for path in docs.values()
    ):
        raise ValueError("Use PPTX base/donor and DOCX manuscript sources")
    sources = {
        path: digest(path.read_bytes()) for path in {base, donor, *declared, *chemical_donors.values(), *docs.values()}
    }
    before = scan(base)
    for key, expected in request.get("pins", {}).items():
        if key not in before or before[key]["contents_sha256"] != expected:
            raise ValueError(f"{key}: original Origin graph changed")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".figure-revision-", dir=output.parent) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        figure = stage / "figure.pptx"
        native_edits = request.get("native_edits", [])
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
        if native_edits:
            from edit_native import patch_pptx

            native_report = patch_pptx(combined, figure, native_edits)
        else:
            figure.write_bytes(combined.read_bytes())
        if (native_edits or chemical) and scan(figure) != after:
            raise ValueError("A neighbouring Origin panel changed")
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
            report["native_edits"] = native_report["changes"]
        if chemical:
            report["chemdraw"] = chemical_report
        if build_config:
            report["origin_build"] = {"config": str(build_config), "projects": projects}
        if request.get("preview_slide") is not None:
            from figure_panels import preview

            number = request["preview_slide"]
            render = preview(
                figure,
                Path(temp) / "render",
                slides=[number],
                width=request.get("width_px", 2400),
            )
            png = stage / "figure.png"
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
                if "bookmark" in image:
                    from manuscript_objects import media_part

                    image["part"] = media_part(source, image.pop("bookmark"))
                edits["images"] = [image]
            if edits["replacements"] or edits.get("images"):
                details = edit_text(source, edits, stage / name)
                details["output"] = name
                final = stage / name
            else:
                details = {"output": None, "changed_parts": []}
                final = source
            details["review"] = _review(final, item.get("review", []))
            report["documents"][name] = details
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
    args = parser.parse_args()
    result = revise(args.request, args.output)
    print(
        json.dumps(
            {
                "panels": len(result["panels"]),
                "documents": len(result["documents"]),
                "review_findings": sum(
                    len(item["review"]) for item in result["documents"].values()
                ),
            }
        )
    )


if __name__ == "__main__":
    main()
