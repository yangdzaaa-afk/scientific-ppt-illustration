# SPDX-License-Identifier: MIT
"""Plan and apply role-specific changes to authored research slides."""

import argparse
import hashlib
import json
from pathlib import Path

from lxml import etree as E

from edit_native import (
    N,
    _load,
    _patch_input,
    _shapes,
    _select,
    _edit,
    _metadata_filter,
    _metadata_matches,
    _rgb,
    _number,
    _local,
    _identity,
    IDENTITY_PATHS,
)

TEXT = {"font", "font_pt", "text_rgb"}
STROKE = {"line_rgb", "line_pt"}
KEYS = TEXT | STROKE | {"fill_rgb"}
COLORS = {"fill_rgb", "line_rgb", "text_rgb"}


def _style(values):
    if not isinstance(values, dict) or not values or values.keys() - KEYS:
        raise ValueError(
            "Supply font, font_pt, text_rgb, line_pt, line_rgb or fill_rgb"
        )
    out = {}
    for key, v in values.items():
        if key.endswith("_rgb"):
            v = _rgb(v, key)
        elif key == "font":
            if (
                not isinstance(v, str)
                or not v.strip()
                or v.startswith("+")
                or any(ord(c) < 32 for c in v)
            ):
                raise ValueError("Specify an explicit font family")
        elif key == "font_pt":
            if not 1 <= _number(v, key) <= 4000:
                raise ValueError("Use 1–4000 pt")
            v = round(v * 100) / 100
        elif not 1 / 12700 <= _number(v, key) <= 1584:
            raise ValueError("Invalid stroke width")
        else:
            v = round(v * 12700) / 12700
        out[key] = v
    return out


def _runs(node):
    return node.findall("p:txBody/a:p/a:r", N)


def _text_runs(node):
    if node.xpath(
        "./p:txBody//a:fld|./p:txBody//a:hlinkClick|./p:txBody//a:hlinkMouseOver",
        namespaces=N,
    ):
        return []
    return _runs(node)


def _editable_fields(row, node, original):
    fields = set(original)
    runs = _text_runs(node)
    if runs:
        fields.update(("font","font_pt"))
        fill_nodes = [item for run in runs for props in run.findall("a:rPr",N)
                      for item in props if _local(item) in
                      {"noFill","solidFill","gradFill","blipFill","pattFill","grpFill"}]
        if all(_local(item) == "solidFill" and len(item) == 1
               and item.find("a:srgbClr", N) is not None for item in fill_nodes):
            fields.add("text_rgb")
    return fields


def _sample(row, node):
    """Only explicit, unambiguous properties are eligible for bulk styling."""
    values = {}
    runs = _text_runs(node)
    if runs:
        props = [r.find("a:rPr", N) for r in runs]
        if all(p is not None for p in props):
            fonts = [p.find("a:latin", N) for p in props]
            if all(
                f is not None
                and f.get("typeface")
                and not f.get("typeface").startswith("+")
                for f in fonts
            ):
                values["font"] = [f.get("typeface") for f in fonts]
            if all(p.get("sz") for p in props):
                values["font_pt"] = [int(p.get("sz")) / 100 for p in props]
            colors = [p.find("a:solidFill/a:srgbClr", N) for p in props]
            if all(c is not None and c.get("val") for c in colors):
                values["text_rgb"] = [c.get("val") for c in colors]
    if row["type"] == "sp" and row["fill"]["locally_editable_rgb"]:
        values["fill_rgb"] = [row["fill"]["rgb"]]
    line = row.get("line", {})
    if row["type"] in ("sp", "cxnSp") and node.find("p:spPr/a:ln/a:noFill", N) is None:
        if line.get("rgb"):
            values["line_rgb"] = [line["rgb"]]
        if line.get("width_pt"):
            values["line_pt"] = [line["width_pt"]]
    return {k: list(dict.fromkeys(v)) for k, v in values.items()}


def _add_property(parent, tag, successors=()):
    existing = parent.find("a:"+tag, N)
    if existing is not None:
        return existing
    node = E.Element("{"+N["a"]+"}"+tag)
    following = next((item for item in parent if _local(item) in successors), None)
    if following is None:
        parent.append(node)
    else:
        following.addprevious(node)
    return node


def apply_style(row, node, values):
    values = _style(values)
    original = _sample(row, node)
    if values.keys() - _editable_fields(row,node,original):
        raise ValueError("Cannot bulk-edit inherited, linked or protected properties")
    if values.keys() & TEXT:
        for run in _text_runs(node):
            props = _add_property(run, "rPr", ("t",))
            font_successors = ("ea","cs","sym","hlinkClick","hlinkMouseOver","rtl","extLst")
            if "font" in values:
                latin = _add_property(props, "latin", font_successors)
                latin.set("typeface", values["font"])
            if "font_pt" in values:
                props.set("sz", str(round(values["font_pt"] * 100)))
            if "text_rgb" in values:
                fill = _add_property(props, "solidFill", font_successors + (
                    "effectLst","effectDag","highlight","uLnTx","uLn","uFillTx","uFill","latin",
                ))
                _add_property(fill, "srgbClr").set("val", values["text_rgb"])
    native = values.keys() - TEXT
    if native:
        _edit(node, row, {key: values[key] for key in native})
    return {"previous": {k: original.get(k) for k in values}, "applied": values}


def stack(root, slide, selectors):
    """Sort selected siblings in their existing slots, including within a group."""
    if not isinstance(selectors, list) or len(selectors) < 2:
        raise ValueError("List two or more objects from back to front")
    rows = list(_shapes(root))
    nodes = []
    for sel in selectors:
        if not isinstance(sel, dict) or sel.keys() - {
            "name",
            "shape_id",
            "metadata",
            "semantic_id",
            "within",
        }:
            raise ValueError("Use one selector per layer")
        nodes.append(_select(rows, sel, slide)[1])
    parent = nodes[0].getparent()
    if len(set(nodes)) != len(nodes) or any(n.getparent() is not parent for n in nodes):
        raise ValueError("Select distinct siblings in the same group")
    if any(
        _local(n) not in IDENTITY_PATHS
        or n.xpath(".//*[@noMove='1' or @noMove='true']", namespaces=N)
        for n in nodes
    ):
        raise ValueError("Select unlocked layers")
    order = list(parent)
    slots = [i for i, n in enumerate(order) if n in nodes]

    def ids(items):
        return [int(_identity(n).get("id")) for n in items]

    previous = ids(order[i] for i in slots)
    for i, n in zip(slots, nodes, strict=True):
        order[i] = n
    parent[:] = order
    return {
        "slide": slide,
        "fields": ["stack"],
        "previous": previous,
        "shape_ids": ids(nodes),
    }


def _matches(row, sel):
    if (
        not isinstance(sel, dict)
        or not sel
        or sel.keys()
        - {"names", "suffix", "prefix", "metadata", "within", "semantic_id", "shape_id",
           "text_equals", "text_contains", "role"}
    ):
        raise ValueError(
            "Select by names, prefix, suffix, within, shape_id, semantic_id, text, role or metadata"
        )
    names = sel.get("names")
    if "names" in sel and (
        not isinstance(names, list)
        or not names
        or not all(isinstance(x, str) and x for x in names)
    ):
        raise ValueError("Expected a list of names")
    if any(
        not isinstance(sel[k], str) or not sel[k]
        for k in sel.keys() & {"prefix", "suffix", "within", "semantic_id",
                              "text_equals", "text_contains", "role"}
    ):
        raise ValueError("Use nonempty selectors")
    if "shape_id" in sel and type(sel["shape_id"]) is not int:
        raise ValueError("Invalid shape_id")
    return (
        (not names or row["name"] in names)
        and row["name"].startswith(sel.get("prefix", ""))
        and row["name"].endswith(sel.get("suffix", ""))
        and (
            "within" not in sel
            or any(p["name"] == sel["within"] for p in row["parent_path"])
        )
        and ("shape_id" not in sel or row["shape_id"] == sel["shape_id"])
        and (
            "semantic_id" not in sel or row["metadata"].get("id") == sel["semantic_id"]
        )
        and (
            "metadata" not in sel
            or _metadata_matches(row, _metadata_filter(sel["metadata"]))
        )
        and ("text_equals" not in sel or row.get("text") == sel["text_equals"])
        and ("text_contains" not in sel or sel["text_contains"] in (row.get("text") or ""))
        and ("role" not in sel or row["metadata"].get("role") == sel["role"])
    )


def _palette_rules(config):
    """Build explicit PPT style rules from a semantic palette and bindings."""
    if "semantic_palette" not in config:
        return [], None
    from semantic_palette import load_palette

    palette = load_palette(config["semantic_palette"])
    bindings = config.get("palette_bindings")
    if not isinstance(bindings, list) or not bindings:
        raise ValueError("semantic_palette requires a nonempty palette_bindings list")
    colors = palette["colors"]
    rules = []
    for index, binding in enumerate(bindings, 1):
        if not isinstance(binding, dict) or binding.keys() - {
            "entity", "select", "fields", "field", "slides", "except", "expected"
        }:
            raise ValueError(f"palette_bindings[{index}] has unsupported fields")
        entity = binding.get("entity")
        selector = binding.get("select")
        if not isinstance(entity, str) or not entity.strip() or entity not in colors:
            raise ValueError(f"palette_bindings[{index}] references an unknown entity")
        if not isinstance(selector, dict) or not selector:
            raise ValueError(f"palette_bindings[{index}] needs one explicit selector")
        if "field" in binding and "fields" in binding:
            raise ValueError(f"palette_bindings[{index}] uses field or fields, not both")
        fields = binding.get("fields", binding.get("field", "fill_rgb"))
        if isinstance(fields, str):
            fields = [fields]
        if (
            not isinstance(fields, list)
            or not fields
            or any(not isinstance(field, str) or field not in COLORS for field in fields)
        ):
            raise ValueError(
                f"palette_bindings[{index}] fields must use fill_rgb, line_rgb or text_rgb"
            )
        rule = {
            "role": f"semantic_palette:{entity}",
            "select": selector,
            "set": {field: colors[entity] for field in fields},
        }
        for key in ("slides", "except", "expected"):
            if key in binding:
                rule[key] = binding[key]
        rules.append(rule)
    return rules, palette


def template_inventory(source):
    """Describe actual master/layout indices and theme tokens without resolving overrides."""
    from io import BytesIO
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from edit_native import _parse

    raw = Path(source).read_bytes()
    prs = Presentation(BytesIO(raw))
    masters = []
    for i, master in enumerate(prs.slide_masters):
        layouts = [
            {
                "layout": j,
                "name": layout.name,
                "empty_content": all(
                    ph.placeholder_format.type in (13, 15, 16)
                    for ph in layout.placeholders
                ),
            }
            for j, layout in enumerate(master.slide_layouts)
        ]
        entry = {"master": i, "name": master.name, "layouts": layouts}
        if any(
            rel.reltype == RT.THEME and not rel.is_external
            for rel in master.part.rels.values()
        ):
            theme = _parse(master.part.part_related_by(RT.THEME).blob)
            entry["theme"] = theme.get("name")
            entry["fonts"] = {
                key: node.get("typeface")
                for key in ("majorFont", "minorFont")
                if (node := theme.find(".//a:" + key + "/a:latin", N)) is not None
            }
            entry["colors"] = {
                _local(token.getparent()): token.get("lastClr", token.get("val"))
                for token in theme.findall(".//a:clrScheme/*/*", N)
            }
        masters.append(entry)
    return {"source_sha256": hashlib.sha256(raw).hexdigest(), "masters": masters}


def plan(source, config, *, reference=None, slide=None):
    if (
        not isinstance(config, dict)
        or config.keys()
        - {"roles", "print_width_mm", "min_pt", "semantic_palette", "palette_bindings"}
        or not isinstance(config.get("roles", []), list)
        or (
            not config.get("roles")
            and not (config.get("semantic_palette") and config.get("palette_bindings"))
        )
    ):
        raise ValueError("Supply roles or semantic_palette with palette_bindings")
    palette_rules, palette = _palette_rules(config)
    if slide is None:
        data, _, members, _, slides = _load(Path(source))
    else:
        data = Path(source).read_bytes()
        members, slides = _patch_input(data, [{"slide": slide}])
    from edit_native import _parse

    width = (
        int(_parse(members["ppt/presentation.xml"]).find("p:sldSz", N).get("cx"))
        / 36000
    )
    scale = _number(config.get("print_width_mm", width), "print_width_mm") / width
    minimum = _number(config.get("min_pt", 6), "min_pt")
    if min(scale, minimum) <= 0:
        raise ValueError("Positive print width and type size required")
    inventory = {i: list(_shapes(root)) for i, _, root in slides}
    sample = inventory
    if reference:
        ref_data, _, _, _, ref_slides = _load(reference)
        sample = {i: list(_shapes(root)) for i, _, root in ref_slides}
    records, review, pending = [], [], {}
    for rule in [*config.get("roles", []), *palette_rules]:
        if (
            not isinstance(rule, dict)
            or rule.keys()
            - {"role", "slides", "select", "except", "expected", "set", "learn"}
            or not isinstance(rule.get("role"), str)
            or not rule["role"].strip()
            or "select" not in rule
        ):
            raise ValueError("Each role needs a name and selection")
        pages = rule.get("slides", list(inventory))
        if (
            not isinstance(pages, list)
            or not pages
            or any(type(i) is not int or i not in inventory for i in pages)
            or len(set(pages)) != len(pages)
        ):
            raise ValueError("Choose existing, distinct slide numbers")
        matches = [
            (i, row, node)
            for i in pages
            for row, node in inventory[i]
            if _matches(row, rule["select"])
            and not ("except" in rule and _matches(row, rule["except"]))
        ]
        if "expected" in rule and (
            type(rule["expected"]) is not int or rule["expected"] != len(matches)
        ):
            raise ValueError(
                f"{rule['role']}: matched {len(matches)} objects, check selection"
            )
        if not matches:
            review.append({"role": rule["role"], "reason": "no_match"})
        target = _style(rule["set"]) if "set" in rule else {}
        if "learn" in rule:
            ref = rule["learn"]
            if (
                not isinstance(ref, dict)
                or set(ref) != {"slide", "name", "fields"}
                or type(ref["slide"]) is not int
                or ref["slide"] not in sample
                or not isinstance(ref["fields"], list)
                or not ref["fields"]
            ):
                raise ValueError("Learn explicit fields from one named reference")
            original = _sample(*_select(sample[ref["slide"]], ref, ref["slide"]))
            for field in ref["fields"]:
                if field in target or len(original.get(field, [])) != 1:
                    raise ValueError(
                        "Choose a uniform, explicit sample without conflicting overrides"
                    )
                target[field] = original[field][0]
            target = _style(target)
        for page, row, node in matches:
            actual = _sample(row, node)
            editable = _editable_fields(row, node, actual)
            identity = {
                "role": rule["role"],
                "slide": page,
                "shape_id": row["shape_id"],
                "name": row["name"],
            }
            changes = {}
            for key, value in target.items():
                if key not in editable:
                    review.append(
                        dict(identity, field=key, reason="inherited_or_protected")
                    )
                else:
                    values = pending.setdefault((page, row["shape_id"]), {})
                    if key in values and values[key] != value:
                        raise ValueError(
                            "Conflicting role definitions for the same property"
                        )
                    values[key] = value
                    if actual.get(key) != [value]:
                        changes[key] = value
            sizes = (
                [changes["font_pt"]]
                if "font_pt" in changes
                else actual.get("font_pt", [])
            )
            printed = [round(v * scale, 3) for v in sizes]
            if printed and min(printed) < minimum:
                review.append(dict(identity, reason="small_print", min_pt=min(printed)))
            records.append(
                dict(identity, styles=actual, changes=changes, print_pt=printed)
            )
    ops = {}
    for record in records:
        if record["changes"]:
            key = (record["slide"], record["shape_id"])
            ops.setdefault(key, {}).update(record["changes"])
    report = {
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "reference_sha256": hashlib.sha256(ref_data).hexdigest() if reference else None,
        "objects": records,
        "review": review,
        "operations": [
            {"slide": i, "shape_id": sid, "style": style}
            for (i, sid), style in ops.items()
        ],
    }
    if palette is not None:
        report["semantic_palette"] = {
            "schema": palette["schema"],
            "colors": palette["colors"],
            "bindings": config["palette_bindings"],
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("config", type=Path, nargs="?")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--masters", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.masters:
        print(json.dumps(template_inventory(args.source), ensure_ascii=False, indent=2))
        return
    if not args.config:
        parser.error("Supply a role configuration or --masters")
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    if isinstance(config.get("semantic_palette"), str):
        config["semantic_palette"] = (
            args.config.parent / config["semantic_palette"]
        ).resolve(strict=True)
    report = plan(args.source, config, reference=args.reference)
    if args.output and report["operations"]:
        from edit_native import patch_pptx

        report["revision"] = patch_pptx(
            args.source, args.output, report["operations"], report["source_sha256"]
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
