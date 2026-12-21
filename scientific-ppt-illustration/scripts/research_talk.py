# SPDX-License-Identifier: MIT
"""Plan a source-linked academic presentation in the author's chosen order."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import academic_talk
from manuscript_objects import MAIN, _archive, _structure, _visible
from native_scripts import W, M
from office_output import xml


SECTIONS = {
    "literature": {
        "question": "研究问题",
        "method": "研究方法",
        "results": "主要结果",
        "discussion": "讨论与局限",
    },
    "group": {
        "question": "研究问题",
        "progress": "工作进展",
        "results": "实验结果",
        "next": "下一步计划",
    },
    "proposal": {
        "background": "研究背景",
        "question": "科学问题",
        "method": "技术路线",
        "feasibility": "可行性",
        "next": "研究计划",
    },
    "defense": {
        "background": "研究背景",
        "question": "科学问题",
        "method": "研究方法",
        "results": "研究结果",
        "conclusion": "结论与展望",
    },
}


def _word(path, bookmark, scope, cache):
    """Read one existing bookmark or its enclosing paragraph without inferring facts."""
    if path not in cache:
        _, _, package = _archive(path)
        with package:
            nodes, _, _, bookmarks = _structure(xml(package.read(MAIN)))
        cache[path] = (
            nodes,
            bookmarks,
            {p: i for i, p in enumerate((n for n in nodes if n.tag == W + "p"), 1)},
        )
    nodes, bookmarks, paragraphs = cache[path]
    target = bookmarks.get(bookmark.casefold())
    if target is None:
        raise ValueError(f"Unknown or ambiguous bookmark {bookmark!r}")
    _, start, end = target
    paragraph = next(nodes[start].iterancestors(W + "p"), None)
    if paragraph is None or paragraph is not next(
        nodes[end].iterancestors(W + "p"), None
    ):
        raise ValueError("Choose a bookmark contained in one paragraph")
    selected = (
        list(_visible(paragraph)) if scope == "paragraph" else nodes[start + 1 : end]
    )
    fragments = []
    for n in selected:
        if n.tag in {
            M + "oMath",
            M + "t",
            W + "drawing",
            W + "pict",
            W + "object",
            W + "sym",
            W + "footnoteReference",
            W + "endnoteReference",
        }:
            raise ValueError(
                "Provide a text bookmark without equations, pictures or symbols"
            )
        if n.tag in {W + "tab", W + "br", W + "cr"}:
            fragments.append(" ")
        if n.tag != W + "t":
            continue
        text = n.text or ""
        if any(p.tag in {W + "ins", W + "moveTo"} for p in n.iterancestors()):
            raise ValueError("Resolve revisions in the selected text first")
        props = n.getparent().find(W + "rPr")
        if props is not None:
            if props.find(W + "vanish") is not None:
                raise ValueError("Cannot quote hidden text")
            style = props.find(W + "vertAlign")
            script = style.get(W + "val") if style is not None else None
            if script in ("superscript", "subscript"):
                if "{" in text or "}" in text:
                    raise ValueError("Use a plain scientific index")
                text = ("^" if script == "superscript" else "_") + "{" + text + "}"
        fragments.append(text)
    result = "".join(fragments).strip()
    if not result:
        raise ValueError("Empty Word excerpt")
    return result, paragraphs[paragraph]


def _dump(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def compile_plan(config):
    config = Path(config).resolve(strict=True)
    files = {}
    cache = {}

    def source(path):
        path = path.resolve(strict=True)
        if str(path) not in files:
            files[str(path)] = academic_talk._digest(path)
        return path

    request = json.loads(source(config).read_text("utf-8-sig"))
    if not isinstance(request, dict) or not {
        "mode",
        "bindings",
        "slides",
    } <= request.keys() <= {
        "mode",
        "bindings",
        "slides",
        "artwork",
        "citations",
        "template",
        "master",
        "layout",
        "font",
    }:
        raise ValueError("Provide mode, bindings and slides")
    mode = request["mode"]
    roles = SECTIONS.get(mode) if isinstance(mode, str) else None
    if not roles or not isinstance(request["slides"], list) or not request["slides"]:
        raise ValueError(
            "Choose literature, group, proposal or defense and order the slides"
        )
    bindings = source(config.parent / request["bindings"])
    manifest = json.loads(bindings.read_text("utf-8-sig"))
    if not isinstance(manifest, dict):
        raise ValueError("Use a manuscript review manifest")
    sources, docs, objects = (
        manifest.get(k) for k in ("sources", "documents", "objects")
    )
    art = request.get("artwork", {})
    citations = request.get("citations", {})
    if not all(
        isinstance(group, dict) for group in (sources, docs, objects, art, citations)
    ):
        raise ValueError(
            "Provide named sources, documents, objects, artwork and citations"
        )
    if (art.keys() | citations.keys()) - objects.keys() or any(
        not isinstance(c, str) or not c.strip() for c in citations.values()
    ):
        raise ValueError("Bind artwork and citation text to declared object IDs")
    plan = {key: request[key] for key in ("master", "layout", "font") if key in request}
    if "template" in request:
        plan["template"] = str(source(config.parent / request["template"]))
    plan["slides"] = []
    report = {"mode": mode, "source_sha256": files, "slides": [], "review": []}
    for number, item in enumerate(request["slides"], 1):
        if not isinstance(item, dict) or item.keys() - {
            "section",
            "title",
            "bullets",
            "artwork",
            "notes",
            "appear",
            "citation",
        }:
            raise ValueError(
                "Choose section, title, bullets, artwork, citation, notes or appear"
            )
        section = item.get("section")
        if section is not None and section not in roles:
            raise ValueError(f"Choose one of {list(roles)} for {mode}")
        title = item.get("title", roles.get(section))
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Give this slide a title or choose a section")
        slide = {"title": title, "bullets": [], "artwork": []}
        log = {"position": number, "section": section, "objects": {}, "excerpts": []}

        def bind(key):
            if not isinstance(key, str) or key not in objects:
                raise ValueError(f"Unknown scientific object {key!r}")
            obj = objects[key]
            if not isinstance(obj, dict):
                raise ValueError("Use a manuscript object binding")
            inputs = obj.get("inputs")
            if (
                not isinstance(inputs, list)
                or not inputs
                or any(dep not in sources for dep in inputs)
            ):
                raise ValueError(f"{key}: select declared data inputs")
            if key not in log["objects"]:
                log["objects"][key] = {
                    "inputs": {
                        dep: str(source(bindings.parent / sources[dep]))
                        for dep in inputs
                    }
                }
            return obj

        if any(not isinstance(item.get(k, []), list) for k in ("bullets", "artwork")):
            raise ValueError("Bullets and artwork must be ordered arrays")
        for index, bullet in enumerate(item.get("bullets", []), 1):
            if isinstance(bullet, str) and bullet.strip():
                slide["bullets"].append(bullet)
                continue
            if not isinstance(bullet, dict) or not {"object"} <= bullet.keys() <= {
                "object",
                "scope",
            }:
                raise ValueError(
                    "Use an authored bullet or a Word object and optional scope"
                )
            key = bullet["object"]
            spec = bind(key).get("word", {})
            doc = docs.get(spec.get("document"))
            scope = bullet.get("scope", "bookmark")
            if (
                not doc
                or not isinstance(spec.get("bookmark"), str)
                or scope not in ("bookmark", "paragraph")
            ):
                raise ValueError(f"{key}: verify the Word binding and excerpt scope")
            path = source(bindings.parent / doc["source"])
            text, paragraph = _word(path, spec["bookmark"], scope, cache)
            slide["bullets"].append(text)
            log["excerpts"].append(
                {
                    "bullet": index,
                    "object": key,
                    "source": str(path),
                    "scope": scope,
                    "bookmark": spec["bookmark"],
                    "paragraph": paragraph,
                }
            )
        for key in item.get("artwork", []):
            obj = bind(key)
            if key in art:
                spec = art[key]
                if not isinstance(spec, dict) or not {"source"} <= spec.keys() <= {
                    "source",
                    "kind",
                    "slide",
                    "panel",
                    "label",
                }:
                    raise ValueError(
                        "Provide an artwork source and optional kind, label, slide or panel"
                    )
                row = dict(
                    spec, id=key, source=str(source(config.parent / spec["source"]))
                )
            else:
                origin = obj.get("origin", {})
                if not {"deck", "panel"} <= origin.keys():
                    raise ValueError(f"{key}: bind Origin or specify artwork")
                row = {
                    "id": key,
                    "kind": "origin",
                    "source": str(source(bindings.parent / origin["deck"])),
                    "panel": origin["panel"],
                }
            slide["artwork"].append(row)
            log["objects"][key]["artwork"] = row
        for key in ("notes", "appear"):
            if key in item:
                slide[key] = item[key]
        if not isinstance(item.get("citation", ""), str):
            raise ValueError("Use explicit citation text")
        refs = [item.get("citation", "")] + [
            citations[k] for k in log["objects"] if k in citations
        ]
        slide["citation"] = " · ".join(dict.fromkeys(s for s in refs if s))
        if not slide["citation"] and log["objects"]:
            report["review"].append({"position": number, "reason": "missing_citation"})
        if len(slide["bullets"]) > 5 or sum(map(len, slide["bullets"])) > (
            240 if slide["artwork"] else 500
        ):
            report["review"].append({"position": number, "reason": "check_text_fit"})
        report["slides"].append(log)
        plan["slides"].append(slide)
    return plan, report


def build(config, output, *, plan_only=False):
    """Publish the editable deck, reusable plan and evidence as one new directory."""
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    plan, report = compile_plan(config)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        _dump(stage / "plan.json", plan)
        if not plan_only:
            assembled = academic_talk.build(stage / "plan.json", stage / "talk.pptx")
            report["presentation"] = assembled
            offset = assembled["slides"] - len(report["slides"])
            for slide in report["slides"]:
                slide["slide"] = offset + slide["position"]
        if any(
            academic_talk._digest(Path(path)) != pin
            for path, pin in report["source_sha256"].items()
        ):
            raise ValueError("A bound source changed during assembly")
        _dump(stage / "sources.json", report)
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            build(args.request, args.output, plan_only=args.plan_only),
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
