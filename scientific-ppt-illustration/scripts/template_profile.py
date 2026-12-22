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
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from edit_native import _load, patch_pptx, read_inventory
from figure_styles import _matches, _sample, _style, template_inventory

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


def learn(source, rules):
    """Extract a reviewable profile from explicitly selected objects."""
    _rules(rules)
    source = Path(source).resolve(strict=True)
    data, _, _, _, slides = _load(source)
    inventory = {
        index: list(_iter)
        for index, _, root in slides
        for _iter in [[(row, node) for row, node in _shape_rows(root)]]
    }
    # The comprehension above intentionally keeps the XML node beside its
    # inventory row. It avoids selecting by a display name after the snapshot.
    result = {
        "version": 1,
        "source": str(source),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "masters": template_inventory(source),
        "roles": [],
    }
    theme_fonts = result["masters"]["masters"][0].get("fonts", {}) if result["masters"]["masters"] else {}
    inherited_font = theme_fonts.get("minorFont") or theme_fonts.get("majorFont")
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
            if "font" not in actual and inherited_font and row.get("text"):
                actual["font"] = [inherited_font]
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
            values = [value for value in values if value]
            if not values:
                role["conflicts"].append(
                    {"field": field, "reason": "missing_or_inherited"}
                )
                continue
            counts = Counter(values)
            if len(counts) != 1:
                role["conflicts"].append(
                    {"field": field, "values": [list(v) for v in counts]}
                )
                continue
            role["values"][field] = (
                values[0][0] if len(values[0]) == 1 else list(values[0])
            )
        if role["conflicts"]:
            role["review"] = "conflicting_or_inherited_fields"
        result["roles"].append(role)
    return result


def _shape_rows(root):
    from edit_native import _shapes

    return _shapes(root)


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
        if not values:
            continue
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
    report = plan(source, {"roles": rules})
    if report["review"]:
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
    before = _hash(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".template-", dir=output.parent) as folder:
        staged = Path(folder) / "source.pptx"
        saved = Path(folder) / "styled.pptx"
        staged.write_bytes(source.read_bytes())
        from office_session import powerpoint_session

        with powerpoint_session() as app:
            presentation = app.Presentations.Open(str(staged), False, False, False)
            try:
                if presentation.ReadOnly:
                    raise RuntimeError("PowerPoint opened the copied presentation read-only")
                presentation.ApplyTemplate(str(template))
                presentation.SaveAs(str(saved))
            finally:
                presentation.Close()
                presentation = None
        if _hash(source) != before or not saved.is_file():
            raise RuntimeError("Source changed or PowerPoint did not produce a template copy")
        # Re-open through python-pptx before publishing. It catches malformed
        # package output while the private COM host is already closed.
        from pptx import Presentation

        Presentation(saved)
        saved.replace(output)
    return {"template_sha256": _hash(template), "source_sha256": before,
            "output_sha256": _hash(output),
            "masters": template_inventory(output)}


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
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf8"
        )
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
