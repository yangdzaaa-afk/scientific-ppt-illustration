# SPDX-License-Identifier: MIT
"""Learn and apply explicit PowerPoint style profiles.

The learner records only properties that are explicit and uniform across the
selected source objects. A mixed role is reported for review and is never
silently flattened. The resulting profile is a small JSON document that can be
audited before applying it to another deck.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from edit_native import N, _load, _parse, _shapes, patch_pptx, read_inventory
from figure_styles import _matches, _sample, _style, _text_runs, template_inventory

FIELDS = ("font", "font_pt", "text_rgb", "line_pt", "line_rgb", "fill_rgb")


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _fields(value):
    if (
        not isinstance(value, list)
        or not value
        or any(field not in FIELDS for field in value)
    ):
        raise ValueError("fields must list one or more supported style fields")
    if len(set(value)) != len(value):
        raise ValueError("fields must be distinct")
    return value


def _rules(rules):
    if not isinstance(rules, list) or not rules:
        raise ValueError("Supply at least one named template role")
    seen = set()
    for rule in rules:
        if (
            not isinstance(rule, dict)
            or rule.keys() - {"role", "slides", "select", "fields"}
            or not isinstance(rule.get("role"), str)
            or not rule["role"].strip()
            or rule["role"] in seen
            or "select" not in rule
        ):
            raise ValueError("Each role needs a unique name and selector")
        seen.add(rule["role"])
        _fields(rule.get("fields", list(FIELDS)))


def _run_fonts(node, fonts, master, defaults, *, theme_override):
    """Read direct and inherited Latin faces for ordinary slide textboxes."""
    theme_aliases = {"+mj-lt":"majorFont", "+mn-lt":"minorFont"}
    values = []
    for run in _text_runs(node):
        paragraph = run.getparent()
        paragraph_props = paragraph.find("a:pPr", N)
        level = int(paragraph_props.get("lvl", "0")) + 1 if paragraph_props is not None else 1
        level_path = f"a:lvl{level}pPr/a:defRPr/a:latin"
        nodes = [
            run.find("a:rPr/a:latin", N),
            paragraph.find("a:pPr/a:defRPr/a:latin", N),
            node.find("p:txBody/a:lstStyle/"+level_path, N),
            node.find("p:txBody/a:lstStyle/a:defPPr/a:defRPr/a:latin", N),
        ]
        face = next((item.get("typeface") for item in nodes if item is not None), None)
        if face is None:
            if node.find("p:nvSpPr/p:nvPr/p:ph", N) is not None:
                # Layout placeholders can supply additional inherited run properties.
                return []
            reference = node.find("p:style/a:fontRef", N)
            token = reference.get("idx") if reference is not None else None
            if token in {"major","minor"}:
                face = "+mj-lt" if token == "major" else "+mn-lt"
            else:
                for parent in (master.find("p:txStyles/p:otherStyle", N), defaults):
                    if parent is None:
                        continue
                    font = parent.find(level_path, N)
                    if font is None:
                        font = parent.find("a:defPPr/a:defRPr/a:latin", N)
                    if font is not None:
                        face = font.get("typeface")
                        break
                if face is None:
                    face = "+mn-lt"
        if face.startswith("+"):
            face = None if theme_override else fonts.get(theme_aliases.get(face))
        if not face:
            return []
        values.append(face)
    return list(dict.fromkeys(values))


def learn(source, rules):
    """Extract a reviewable profile from explicitly selected objects."""
    _rules(rules)
    source = Path(source).resolve(strict=True)
    from pptx import Presentation

    data, _, members, _, slides = _load(source)
    inventory = {index: list(_shapes(root)) for index, _, root in slides}
    result = {
        "version": 1,
        "source": str(source),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "masters": template_inventory(source),
        "roles": [],
    }
    if result["masters"]["source_sha256"] != result["source_sha256"]:
        raise ValueError("Template source changed during learning")
    presentation = Presentation(BytesIO(data))
    themes = dict(zip(
        (master.part.partname for master in presentation.slide_masters),
        (row.get("fonts", {}) for row in result["masters"]["masters"]),
        strict=True,
    ))
    defaults = _parse(members["ppt/presentation.xml"]).find("p:defaultTextStyle",N)
    font_context = {}
    for page, slide in enumerate(presentation.slides, 1):
        layout = slide.slide_layout
        master = layout.slide_master
        override = any(rel.reltype.endswith("/themeOverride")
                       for part in (slide.part,layout.part) for rel in part.rels.values())
        font_context[page] = themes[master.part.partname],master._element,defaults,override
    for rule in rules:
        pages = rule.get("slides", list(inventory))
        if (
            not isinstance(pages, list)
            or not pages
            or any(type(page) is not int or page not in inventory for page in pages)
            or len(set(pages)) != len(pages)
        ):
            raise ValueError(f"{rule['role']}: choose existing, distinct slides")
        matches = [
            (page, row, node)
            for page in pages
            for row, node in inventory[page]
            if _matches(row, rule["select"])
        ]
        fields = rule.get("fields", list(FIELDS))
        role = {
            "role": rule["role"],
            "slides": pages,
            "select": rule["select"],
            "fields": fields,
            "matched": len(matches),
            "values": {},
            "conflicts": [],
            "samples": [],
        }
        for page, row, node in matches:
            actual = _sample(row, node)
            fonts,master,default,override = font_context[page]
            resolved = _run_fonts(node, fonts, master, default, theme_override=override)
            if resolved:
                actual["font"] = resolved
            role["samples"].append(
                {
                    "slide": page,
                    "shape_id": row["shape_id"],
                    "name": row["name"],
                    "styles": actual,
                }
            )
        if not matches:
            role["review"] = "no_match"
            result["roles"].append(role)
            continue
        for field in fields:
            values = [
                tuple(sample["styles"].get(field, [])) for sample in role["samples"]
            ]
            if not any(values) and "fields" not in rule:
                continue
            unique = {value for choices in values for value in choices}
            if not all(values) or len(unique) != 1:
                role["conflicts"].append({
                    "field": field,
                    "reason": "missing_or_inherited" if not all(values) else "mixed_values",
                    "values": [list(v) for v in dict.fromkeys(values)],
                })
                continue
            role["values"][field] = next(iter(unique))
        if role["conflicts"]:
            role["review"] = "conflicting_or_inherited_fields"
        result["roles"].append(role)
    return result


def apply_profile(source, profile, output, *, overrides=None):
    """Apply only uniform learned fields or explicit approved overrides."""
    source = Path(source).resolve(strict=True)
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if not isinstance(profile, dict) or profile.get("version") != 1:
        raise ValueError("Unsupported template profile")
    template = profile.get("source")
    if not isinstance(template, str) or profile.get("source_sha256") != _hash(template):
        raise ValueError("Template source changed since learning")
    overrides = overrides or {}
    if not isinstance(overrides, dict):
        raise ValueError("overrides must be a role map")
    review = []
    for role in profile.get("roles", []):
        values = dict(role.get("values", {}))
        approved = overrides.get(role["role"], {})
        if not isinstance(approved, dict):
            raise ValueError("Each role override must be a style map")
        values.update(approved)
        conflict_fields = {item.get("field") for item in role.get("conflicts", [])}
        if conflict_fields - set(approved):
            review.append({"role": role["role"], "reason": "approval_required",
                           "fields": sorted(conflict_fields - set(approved))})
        if role.get("review") == "no_match" and not approved:
            review.append({"role":role["role"],"reason":"no_template_sample"})
        if values:
            _style(values)
    inventory = read_inventory(source)
    max_slide = len(inventory.get("slides", []))
    if review:
        return {"source_sha256": _hash(source), "operations": [], "review": review}
    # figure_styles.plan already validates selectors, print size and explicit
    # style fields. Convert profile selections into its role plan.
    from figure_styles import plan

    rules = [
        {
            "role": role["role"],
            "slides": role.get("slides", list(range(1, max_slide + 1))),
            "select": role["select"],
            "set": dict(role.get("values", {}), **overrides.get(role["role"], {})),
        }
        for role in profile.get("roles", [])
        if role.get("values") or overrides.get(role["role"])
    ]
    if not rules:
        return {"source_sha256": _hash(source), "operations": [], "review": [],
                "no_style_fields": True}
    report = plan(source, {"roles": rules})
    if report["review"] or not report["operations"]:
        return report
    report["revision"] = patch_pptx(
        source, output, report["operations"], report["source_sha256"]
    )
    return report


def compare_masters(target, profile):
    """Compare target master metadata with a learned profile."""
    if not isinstance(profile, dict) or profile.get("version") != 1:
        raise ValueError("Unsupported template profile")
    expected = profile.get("masters", {}).get("masters")
    if not isinstance(expected, list) or not expected:
        raise ValueError("Profile has no master inventory")
    actual = template_inventory(Path(target).resolve(strict=True))
    found = actual.get("masters", [])
    review = []
    if len(found) != len(expected):
        review.append({"field": "master_count", "expected": len(expected), "actual": len(found)})
    for index, (want, got) in enumerate(zip(expected, found, strict=False)):
        for field in ("name", "theme", "fonts", "colors"):
            if want.get(field) != got.get(field):
                review.append({"master": index, "field": field,
                               "expected": want.get(field), "actual": got.get(field)})
        want_layouts = [row.get("name") for row in want.get("layouts", [])]
        got_layouts = [row.get("name") for row in got.get("layouts", [])]
        if want_layouts != got_layouts:
            review.append({"master": index, "field": "layouts",
                           "expected": want_layouts, "actual": got_layouts})
    return {"compatible": not review, "review": review,
            "profile_source_sha256": profile.get("source_sha256"),
            "target_sha256": _hash(target)}


def reuse_master(template, source, output):
    """Apply a PowerPoint template to a copied presentation in a private host."""
    template = Path(template).resolve(strict=True)
    source = Path(source).resolve(strict=True)
    output = Path(output).absolute()
    if template.suffix.lower() != ".potx" or source.suffix.lower() != ".pptx" or output.suffix.lower() != ".pptx":
        raise ValueError("Use a POTX template, a PPTX source and a new PPTX output")
    if output.exists() or output.is_symlink() or template == source:
        raise ValueError("Output must be new and template must differ from source")
    from office_output import write

    source_data, template_data = source.read_bytes(), template.read_bytes()
    before = hashlib.sha256(source_data).hexdigest()
    template_pin = hashlib.sha256(template_data).hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".template-", dir=output.parent) as folder:
        staged = Path(folder) / "source.pptx"
        saved = Path(folder) / "styled.pptx"
        staged.write_bytes(source_data)
        template_copy = Path(folder) / template.name
        template_copy.write_bytes(template_data)
        from office_session import powerpoint_session

        with powerpoint_session() as app:
            presentation = app.Presentations.Open(str(staged), False, False, False)
            try:
                if presentation.ReadOnly:
                    raise RuntimeError("PowerPoint opened the copied presentation read-only")
                presentation.ApplyTemplate(str(template_copy))
                presentation.SaveAs(str(saved))
            finally:
                presentation.Close()
                presentation = None
        if not saved.is_file():
            raise RuntimeError("PowerPoint did not produce a template copy")
        masters = template_inventory(saved)
        if _hash(source) != before or _hash(template) != template_pin:
            raise RuntimeError("Source or template changed during PowerPoint processing")
        write(saved.read_bytes(), output, edited=False)
    return {"template_sha256": template_pin, "source_sha256": before,
            "output_sha256": masters["source_sha256"], "masters": masters}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    learn_parser = sub.add_parser("learn")
    learn_parser.add_argument("source", type=Path)
    learn_parser.add_argument("rules", type=Path)
    learn_parser.add_argument("output", type=Path)
    apply_parser = sub.add_parser("apply")
    apply_parser.add_argument("source", type=Path)
    apply_parser.add_argument("profile", type=Path)
    apply_parser.add_argument("output", type=Path)
    apply_parser.add_argument("--overrides", type=Path)
    check_parser = sub.add_parser("check")
    check_parser.add_argument("target", type=Path)
    check_parser.add_argument("profile", type=Path)
    reuse_parser = sub.add_parser("reuse-master")
    reuse_parser.add_argument("template", type=Path)
    reuse_parser.add_argument("source", type=Path)
    reuse_parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "learn":
        result = learn(args.source, json.loads(args.rules.read_text("utf-8-sig")))
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    elif args.action == "check":
        result = compare_masters(args.target, json.loads(args.profile.read_text("utf-8-sig")))
    elif args.action == "reuse-master":
        result = reuse_master(args.template, args.source, args.output)
    else:
        result = apply_profile(
            args.source,
            json.loads(args.profile.read_text("utf-8-sig")),
            args.output,
            overrides=json.loads(args.overrides.read_text("utf-8-sig"))
            if args.overrides
            else None,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
