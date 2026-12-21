# SPDX-License-Identifier: MIT
"""Revise declared Origin panels and their copies in a scientific manuscript."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from office_text import edit_text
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
        ("base", "donor", "panels"),
        ("pins", "native_edits", "preview_slide", "width_px", "documents"),
    )
    if not isinstance(request["panels"], dict) or not request["panels"]:
        raise ValueError("Map existing PPT Origin panel keys to donor panel keys")
    slide = request.get("preview_slide")
    if slide is not None and (
        type(slide) is not int
        or slide < 1
        or any(key.partition("/")[0] != str(slide) for key in request["panels"])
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
            _fields(item["image"], ("part", "expected_sha256"))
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
    findings = []
    for rule in rules:
        find = rule["find"]
        count = edit_text(
            source, [{"find": find, "match": rule.get("match", "whole_word")}]
        )["replacements"][find]
        if count != rule["expected"]:
            findings.append(
                {"text": find, "expected": rule["expected"], "observed": count}
            )
    return findings


def revise(config, output):
    """Create a new revision directory from a request and an authored donor."""
    config, output = Path(config).resolve(strict=True), Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    request = _read_request(config)
    base = (config.parent / request["base"]).resolve(strict=True)
    donor = (config.parent / request["donor"]).resolve(strict=True)
    docs = {
        name: (config.parent / item["source"]).resolve(strict=True)
        for name, item in request.get("documents", {}).items()
    }
    if any(path.suffix.lower() != ".pptx" for path in (base, donor)) or any(
        path.suffix.lower() != ".docx" for path in docs.values()
    ):
        raise ValueError("Use PPTX base/donor and DOCX manuscript sources")
    sources = {
        path: digest(path.read_bytes()) for path in {base, donor, *docs.values()}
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
        combined = Path(temp) / "origin.pptx" if native_edits else figure
        after = replace(base, donor, request["panels"], combined)
        if native_edits:
            from edit_native import patch_pptx

            patch_pptx(combined, figure, native_edits)
            if scan(figure) != after:
                raise ValueError("Native edits affected an embedded Origin panel")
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
                edits["images"] = [item["image"] | {"source": str(png)}]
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
