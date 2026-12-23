# SPDX-License-Identifier: MIT
"""Apply a paper palette to explicit SVG or ChemDraw CDXML object IDs."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from lxml import etree as ET

from semantic_palette import palette_colors


def _bindings(config, kind):
    folder = Path.cwd()
    if isinstance(config, (str, Path)):
        path = Path(config)
        folder = path.parent
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict) or set(config) != {
        "semantic_palette",
        "palette_bindings",
    }:
        raise ValueError("Supply semantic_palette and palette_bindings")
    source = config["semantic_palette"]
    colors = palette_colors(folder / source if isinstance(source, str) else source)
    bindings = config["palette_bindings"]
    if not isinstance(bindings, list) or not bindings:
        raise ValueError("Supply a nonempty palette_bindings array")
    fields = ("fill", "stroke") if kind == "svg" else ("color",)
    result = {}
    for binding in bindings:
        if not isinstance(binding, dict) or binding.keys() - {"entity", "id", "field"}:
            raise ValueError("Expected id, entity and optional field")
        identity = binding.get("id")
        entity = binding.get("entity")
        field = binding.get("field", fields[0])
        if not isinstance(identity, str) or not identity.strip() or field not in fields:
            raise ValueError(f"Supply a string object ID and field from {fields}")
        if not isinstance(entity, str) or entity not in colors:
            raise ValueError(f"Unknown palette entity {entity}")
        if (identity, field) in result:
            raise ValueError(f"Repeated binding for {identity} {field}")
        result[identity, field] = dict(
            id=identity, field=field, entity=entity, color=colors[entity]
        )
    return list(result.values())


def _svg_paint(node, field, color, shared):
    from svg_import import _DEFAULT_STYLE, _GEOMETRY, _properties, _tag
    from svg_paint import parse_color

    tag = _tag(node)
    if tag not in _GEOMETRY and tag not in ("text", "tspan"):
        raise ValueError("Select an SVG geometry or text object")
    if (tag == "line" and field == "fill") or (
        tag in ("text", "tspan") and field == "stroke"
    ):
        raise ValueError("Select a line stroke or text fill")
    style = _DEFAULT_STYLE
    for target in [*reversed(list(node.iterancestors())), node]:
        name = _tag(target)
        if name in ("defs", "clipPath") or target.get("id") in shared:
            raise ValueError(
                "Cannot recolor shared SVG geometry or a definition locally"
            )
        style = _properties(target, style, text=name in ("text", "tspan"))
    if style[field].lower() == "none":
        raise ValueError("Cannot recolor absent SVG paint")
    # Keep embedded alpha separate from fill/stroke opacity, including inheritance.
    _, alpha = parse_color(style[field], style["color"])
    if alpha != 1:
        rgb = ",".join(map(str, bytes.fromhex(color[1:])))
        color = f"rgba({rgb},{alpha})"
    declarations = node.get("style", "").split(";")
    for index in reversed(range(len(declarations))):
        key, _, _ = declarations[index].partition(":")
        if key.strip() == field:
            declarations[index] = key + ":" + color
            node.set("style", ";".join(declarations))
            break
    else:
        node.set(field, color)


def _cdxml_table(root):
    tables = root.findall(".//colortable")
    if len(tables) > 1 or (tables and tables[0].getparent() is not root):
        raise ValueError("Require one document-level CDXML color table")
    table = tables[0] if tables else ET.Element("colortable")
    if not tables:
        root.insert(0, table)
        for value in ("1", "0"):
            ET.SubElement(table, "color", r=value, g=value, b=value)
    lookup = {}
    # CDXML reserves 0 and 1 for foreground and background. Never renumber
    # table entries or silently change the meaning of an unresolved old index.
    for index, entry in enumerate(table.findall("color"), start=2):
        rgb = tuple(float(entry.get(k, "nan")) for k in "rgb")
        if not all(0 <= value <= 1 for value in rgb):
            raise ValueError("Invalid CDXML color table")
        if set(entry.attrib) == set("rgb"):
            lookup.setdefault(tuple(round(v * 65535) for v in rgb), index)
    size = len(table.findall("color")) + 2
    for attr in root.xpath("//@color | //@bgcolor | //@fgcolor"):
        if not 0 <= int(attr) < size:
            raise ValueError("Unresolved CDXML color index")

    def index_for(color):
        nonlocal size
        rgb = bytes.fromhex(color[1:])
        key = tuple(v * 257 for v in rgb)
        if key not in lookup:
            if size > 65535:
                raise ValueError("CDXML color table full")
            ET.SubElement(table, "color", {k: str(v / 255) for k, v in zip("rgb", rgb)})
            lookup[key] = size
            size += 1
        return str(lookup[key])

    return index_for


def recolor(source, config, kind, *, compile_svg=False):
    """Return edited XML and the resolved binding record. No file writes."""
    if kind not in ("svg", "cdxml"):
        raise ValueError("Use SVG or CDXML")
    if kind == "svg":
        from svg_import import MAX_BYTES, XLINK_HREF, _tag, import_svg

        if len(source) > MAX_BYTES:
            raise ValueError("SVG exceeds input budget")
    parser = ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        root = ET.fromstring(source, parser)
    except ET.XMLSyntaxError as exc:
        raise ValueError(f"Invalid {kind} input") from exc
    tree = root.getroottree()
    dtd = tree.docinfo.internalDTD
    if dtd is not None and (kind == "svg" or dtd.name != "CDXML" or dtd.entities()):
        raise ValueError("Unsupported XML document type or internal entities")
    bindings = _bindings(config, kind)
    objects = {}
    for node in root.iter():
        identity = node.get("id")
        if identity:
            if identity in objects:
                raise ValueError(f"Duplicate document ID {identity}")
            objects[identity] = node
    if kind == "svg":
        if _tag(root) != "svg":
            raise ValueError("Expected an SVG document")
        shared = {
            (node.get("href") or node.get(XLINK_HREF, ""))[1:]
            for node in root.iter()
            if isinstance(node.tag, str) and _tag(node) == "use"
        }
    else:
        if root.tag != "CDXML":
            raise ValueError("Expected a ChemDraw CDXML document")
        index_for = _cdxml_table(root)
        assigned = set()
    for binding in bindings:
        node = objects.get(binding["id"])
        if node is None:
            raise ValueError(f"Unknown object ID {binding['id']}")
        if kind == "svg":
            _svg_paint(node, binding["field"], binding["color"], shared)
        else:
            if node.tag not in ("n", "b", "t", "graphic", "arrow"):
                raise ValueError("Select a CDXML atom, bond, label, graphic or arrow")
            color_index = index_for(binding["color"])
            # An atom label and its rich text runs may override the node color.
            for target in [
                node,
                *node.findall("t"),
                *node.findall("t/s"),
                *node.findall("s"),
            ]:
                if target in assigned:
                    raise ValueError("Overlapping CDXML atom and label bindings")
                target.set("color", color_index)
                assigned.add(target)
    result = ET.tostring(tree, encoding="utf-8", xml_declaration=True)
    if kind == "svg" and not compile_svg:
        # The compile CLI validates with its own viewport and clipping options.
        import_svg(result, gradient_mode="native-approximation")
    return result, {
        "source_sha256": sha256(source).hexdigest(),
        "output_sha256": sha256(result).hexdigest(),
        "bindings": bindings,
    }


def apply(source, config, output):
    source, output = Path(source), Path(output)
    if source.suffix.lower() != output.suffix.lower():
        raise ValueError("Input and output extensions must match")
    if output.exists():
        raise FileExistsError(output)
    result, report = recolor(source.read_bytes(), config, source.suffix[1:].lower())
    with NamedTemporaryFile(dir=output.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(result)
            stream.close()
            os.link(temporary, output)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)
    return report


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("config", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args(argv)
    print(json.dumps(apply(args.source, args.config, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
