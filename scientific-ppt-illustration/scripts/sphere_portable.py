# SPDX-License-Identifier: MIT
"""Read an opt-in, embedded *new issuance*; no sphere geometry generator import.

A checksum witnesses consistency, not author authentication. No adoption,
repair or colour authority can be granted by examining a legacy saved file.
"""

from base64 import b64decode
from copy import deepcopy
from hashlib import sha256
import json, re, zlib
from lxml import etree as E
from sphere_paint_replay import digest, raw, pigment, replay, MODEL

NS = "urn:scientific-ppt-illustration:native-sphere-paint:v1"
MAX_RAW = 2_000_000
MAX_PACKED = 512_000
MAX_SPHERES = 32
MAX_OWNERS = 16
N = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
P = "{" + N["p"] + "}"
A = "{" + N["a"] + "}"
B = "{" + NS + "}"
xml_hash = lambda n: sha256(E.tostring(n, method="c14n", exclusive=True, with_comments=True)).hexdigest()


def one(seq, message):
    if len(seq) != 1:
        raise ValueError(message)
    return seq[0]


def parse(rawbytes):
    def pairs(rows):
        d = {}
        for k, v in rows:
            if k in d:
                raise ValueError("Duplicate sphere receipt field")
            d[k] = v
        return d

    def bad(v):
        raise ValueError("Nonfinite sphere receipt data")

    return json.loads(rawbytes, object_pairs_hook=pairs, parse_constant=bad)


def ident(g):
    from edit_native import _identity

    n = _identity(g)
    if n is None:
        raise ValueError("Missing native sphere identity")
    return n


def sid(g):
    return int(ident(g).get("id"))


def meta(g):
    from edit_native import _metadata

    return _metadata(ident(g))


def objects(slide):
    t = slide.find("p:cSld/p:spTree", N)
    if t is None:
        raise ValueError("Missing native slide tree")
    return [n for n in t if n.tag in {P + k for k in ("sp", "grpSp", "pic", "cxnSp", "graphicFrame")}]


def order(slide):
    return [[n.tag.split("}")[-1], sid(n)] for n in objects(slide)]


def owner_pin(owner, core):
    return digest(
        {"owner": owner, **{k: core[k] for k in ("schema", "issue", "source_sha256", "size", "order")}}
    )


def attach(parent, node, tag, pin, token):
    ext = parent.find(tag + "extLst")
    if ext is None:
        ext = E.SubElement(parent, tag + "extLst")
    if any(x.get("uri") == NS for x in ext):
        raise ValueError("Duplicate portable issuance mark")
    item = E.SubElement(E.SubElement(ext, tag + "ext", uri=NS), B + node, nsmap={"spr": NS})
    item.set("pin", pin)
    item.set("issue", token)
    return item


def read(pres):
    outer = one(
        pres.xpath("./p:extLst/p:ext[@uri=$uri]", namespaces=N, uri=NS),
        "A complete new portable sphere issuance is required; no archive fallback",
    )
    mark = one(outer, "Incomplete embedded sphere receipt")
    if mark.tag != B + "receipt" or len(mark) or set(mark.attrib) != {"pin", "issue"}:
        raise ValueError("Unsupported portable receipt")
    text = mark.text or ""
    if len(text) > 4 * ((MAX_PACKED + 2) // 3):
        raise ValueError("Packed portable receipt too large")
    try:
        blob = b64decode(text, validate=True)
        if len(blob) > MAX_PACKED:
            raise ValueError("Packed portable receipt too large")
        dec = zlib.decompressobj()
        payload = dec.decompress(blob, MAX_RAW + 1)
        if len(payload) > MAX_RAW or not dec.eof or dec.unused_data or dec.unconsumed_tail:
            raise ValueError("Invalid bounded portable receipt")
        if sha256(payload).hexdigest() != mark.get("pin"):
            raise ValueError("Portable receipt digest mismatch")
        core = parse(payload)
        if (
            set(core) != {"schema", "issue", "source_sha256", "size", "order", "owners"}
            or core["schema"] != NS
            or core["issue"] != mark.get("issue")
            or not re.fullmatch(r"[0-9a-f]{32}", core["issue"])
            or not re.fullmatch(r"[0-9a-f]{64}", core["source_sha256"])
            or not 1 <= len(core["owners"]) <= MAX_OWNERS
            or sum(len(o["rows"]) for o in core["owners"]) > MAX_SPHERES
        ):
            raise ValueError("Unknown, mismatched or over-budget sphere issuance")
        return core
    except (KeyError, TypeError, RecursionError, zlib.error, UnicodeError) as err:
        raise ValueError("Invalid sphere receipt data") from err


def group_desc(p):
    return raw(
        {
            "kind": "sphere_material_component",
            "plan_sha256": digest(p),
            **{k: p[k] for k in ("model", "frame", "material", "cost", "source", "limits")},
        }
    ).decode()


def layer_desc(p, layer):
    return raw(
        {
            "kind": "sphere_material_layer",
            "role": layer["role"],
            "plan_sha256": digest(p),
            "source": layer["source"],
            "model": p["model"],
        }
    ).decode()


def _repaint(g, p, *, check):
    c = ident(g)
    desc = group_desc(p)
    if check and c.get("descr") != desc:
        raise ValueError("Current sphere metadata does not match the complete captured plan")
    if not check:
        c.set("descr", desc)
    layers = g.findall("p:sp", N)
    if len(layers) != len(p["layers"]):
        raise ValueError("Missing, added or reordered native sphere layers")
    for n, l in zip(layers, p["layers"]):
        c = ident(n)
        desc = layer_desc(p, l)
        if check and c.get("descr") != desc:
            raise ValueError("Native sphere layer identity or plan mismatch")
        if not check:
            c.set("descr", desc)
        stops = n.findall("p:spPr/a:gradFill/a:gsLst/a:gs", N)
        targets = l["fill"]["stops"]
        if len(stops) != len(targets):
            raise ValueError("Modified native sphere gradient stops")
        for s, (pos, rgb, _) in zip(stops, targets):
            if (
                s.get("pos") != str(round(pos * 1000))
                or len(s) != 1
                or s[0].tag != A + "srgbClr"
                or check
                and s[0].get("val") != rgb
            ):
                raise ValueError("Modified native sphere colour or stop position")
            if not check:
                s[0].set("val", rgb)


def components(g, owner):
    subs = {sid(n): n for n in ([g] if owner["kind"] == "sphere_material" else g.findall("p:grpSp", N))}
    if len(subs) != len(owner["rows"]) or set(subs) != {r["shape_id"] for r in owner["rows"]}:
        raise ValueError("Sphere component inventory mismatch")
    return subs


def verify_owner(parent, owner, core):
    if (
        meta(parent).get("scene_id") != owner["owner"]
        or meta(parent).get("scene_type") != owner["kind"]
        or meta(parent).get("source_sha256") != core["source_sha256"]
    ):
        raise ValueError("Wrong source scene or owner identity")
    anchor = one(
        ident(parent).xpath("./a:extLst/a:ext[@uri=$uri]", namespaces=N, uri=NS),
        "Missing or duplicate sphere owner issuance mark",
    )
    mark = one(anchor, "Incomplete native owner mark")
    if (
        mark.tag != B + "owner"
        or len(mark)
        or set(mark.attrib) != {"issue", "pin"}
        or mark.text
        or mark.get("issue") != core["issue"]
        or mark.get("pin") != owner_pin(owner, core)
    ):
        raise ValueError("Wrong owner receipt or immutable source")
    shadow = deepcopy(parent)
    groups = components(shadow, owner)
    states = {}
    for row in owner["rows"]:
        p = row["plan"]
        g = groups[row["shape_id"]]
        if not isinstance(p, dict) or p.get("model") != MODEL or digest(p) != row["plan_sha256"]:
            raise ValueError("Captured full plan digest mismatch")
        if owner["kind"] != "sphere_material" and (
            meta(g).get("identity") != row["atom"]
            or meta(g).get("source_sha256") != row["structure_sha256"]
        ):
            raise ValueError("Source structure/atom identity mismatch")
        rec = parse(ident(g).get("descr", "{}"))
        base = pigment(rec["material"]["base_rgb"])
        active = replay(p, row["dials"], base)
        _repaint(g, active, check=True)
        _repaint(g, p, check=False)
        states[row["shape_id"]] = (row, active)
    # Restore only the authorized RGB values and plan descriptions in memory.
    # The complete owner XML then covers path coordinates, opacity, gradient
    # geometry, annotations, depth/order/rod paths and every other attribute.
    anchor = one(
        ident(shadow).xpath("./a:extLst/a:ext[@uri=$uri]", namespaces=N, uri=NS),
        "Missing portable native mark",
    )
    anchor.getparent().remove(anchor)
    if xml_hash(shadow) != owner["native_sha256"]:
        raise ValueError("Native owner geometry, alpha, z-order or metadata changed since issuance")
    return states


def inspect(presentation_bytes, slide, which=None):
    try:
        pres = E.fromstring(presentation_bytes, E.XMLParser(resolve_entities=False, no_network=True))
        if pres.getroottree().docinfo.doctype:
            raise ValueError("DOCTYPE not allowed in portable drawing")
        c = read(pres)
        if (
            len(pres.findall("p:sldIdLst/p:sldId", N)) != 1
            or dict(pres.find("p:sldSz", N).attrib) != c["size"]
            or order(slide) != c["order"]
        ):
            raise ValueError("Page dimensions, top-level order or slide inventory changed")
        top = {sid(g): g for g in objects(slide) if g.tag == P + "grpSp"}
        found = {}
        registered = [o["id"] for o in c["owners"]]
        live = {
            i for i, g in top.items() if ident(g).xpath("./a:extLst/a:ext[@uri=$uri]", namespaces=N, uri=NS)
        }
        sphere_ids = [r["shape_id"] for o in c["owners"] for r in o["rows"]]
        if (
            len(registered) != len(set(registered))
            or live != set(registered)
            or len(sphere_ids) != len(set(sphere_ids))
            or any(
                o["kind"] not in ("sphere_material", "ball_stick", "cylinder_bonds") for o in c["owners"]
            )
        ):
            raise ValueError("Wrong portable owner or sphere inventory")
        owners = [o for o in c["owners"] if which is None or which in [r["shape_id"] for r in o["rows"]]]
        if which is not None:
            one(owners, "Selected group is not one uniquely issued sphere")
        for o in owners:
            g = top.get(o["id"])
            if g is None:
                raise ValueError("Portable sphere owner unavailable")
            states = verify_owner(g, o, c)
            actual = components(g, o)
            for i, (row, act) in states.items():
                if i in found:
                    raise ValueError("Duplicate portable sphere ID")
                found[i] = (actual[i], row, act, o["owner"])
        return c, found
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError, RecursionError) as err:
        raise ValueError("Inconsistent portable sphere receipt or native metadata") from err


def recolor(pres, slide, shape_id, rgb):
    rgb = pigment(rgb)
    core, found = inspect(pres, slide, shape_id)
    g, row, current, owner = found[shape_id]
    revised = replay(row["plan"], row["dials"], rgb)
    _repaint(g, revised, check=False)
    _, check = inspect(pres, slide, shape_id)
    if raw(check[shape_id][2]) != raw(revised):
        raise ValueError("Revised complete sphere state failed readback")
    return {
        "owner": owner,
        "atom": row["atom"],
        "previous_rgb": current["material"]["base_rgb"],
        "base_rgb": rgb,
        "original_plan_sha256": row["plan_sha256"],
        "previous_plan_sha256": digest(current),
        "plan_sha256": digest(revised),
        "scope": "new portable issuance; original native geometry and light, no geometry regeneration",
    }


def marked(shape, presentation_bytes):
    # A damaged owner marker must not silently delegate an issued deck to the
    # old generator. Either surviving issuance anchor is sufficient to refuse.
    if NS.encode("ascii") in presentation_bytes:
        root = E.fromstring(presentation_bytes, E.XMLParser(resolve_entities=False, no_network=True))
        if root.xpath("./p:extLst/p:ext[@uri=$uri]", namespaces=N, uri=NS):
            return True
    return any(
        ident(g).xpath("./a:extLst/a:ext[@uri=$uri]", namespaces=N, uri=NS)
        for g in (shape, *shape.iterancestors())
        if g.tag == P + "grpSp"
    )


def request_issue(text):
    return bool(
        re.fullmatch(
            r"\s*(?:请)?(?:把|将)?(?:这份)?(?:场景\s*JSON|Scene\s*IR)\s*编译(?:成|为)"
            r"(?:支持跨环境球体改色的|可跨环境改球体基色的)原生\s*PPTX[。.]?\s*",
            text,
            re.I,
        )
    )


def request_edit(text):
    prefix = r"\s*(?:请)?(?:只)?(?:把|将)?\s*(?:第([1-9]\d{0,3})页(?:的)?)?\s*"
    name = r'[“"]([^”"\r\n]{1,120})[”"]'
    # Explicit source index plus the optional element witness; never map by a similar paint.
    tagged=re.fullmatch(r'\s*(?:请)?(?:在(?:已保存的\s*)?PPTX\s*副本中[，,]\s*)?(?:只)?(?:把|将)第\s*([1-9]\d{0,3})\s*页\s*'+name+
                        r'组内源原子\s*([1-9]\d{0,6})\s*[（(]([A-Z][a-z]?)[)）]的基色(?:改为|改成|设为)\s*RGB\(\s*(\d{1,3}),\s*(\d{1,3}),\s*(\d{1,3})\s*\)(?:[，,]其他原子及所有键保持不变)?[。.]?\s*',text)
    if tagged:
        vals=[int(v) for v in tagged.groups()[-3:]]
        if max(vals)>255:return None
        return {'slide':int(tagged[1]),'owner':tagged[2],'atom':int(tagged[3]),'required_element':tagged[4],'rgb':bytes(vals).hex().upper()}
    colour = r"\s*(?:的)?基色\s*(?:改为|改成|设为)\s*#([0-9a-fA-F]{6})[。.]?\s*"
    m = re.fullmatch(prefix + r"球体\s*(?:" + name + r")?" + colour, text)
    if m:
        return {"slide": int(m[1]) if m[1] else None, "sphere": m[2], "rgb": m[3].upper()}
    m = re.fullmatch(prefix + name + r"(?:里|内)(?:的)?(?:第|编号)?([1-9]\d{0,6})号?原子" + colour, text)
    if m:
        return {"slide": int(m[1]) if m[1] else None, "owner": m[2], "atom": int(m[3]), "rgb": m[4].upper()}
    return None


def declared_source(path):
    from pathlib import Path

    p = Path(path)
    if p.suffix.lower() != ".json" or not p.is_file() or p.stat().st_size > 2_000_000:
        raise ValueError("Supply one bounded authored Scene IR JSON")
    return declared_scene(parse(p.read_text(encoding="utf-8-sig")))


def declared_scene(sc):
    """Inspect declared owner types only; actual serialized native plans are verified at issuance."""
    if not isinstance(sc, dict) or sc.get("schema_version") != 1 or not isinstance(sc.get("objects"), list):
        raise ValueError("An authored Scene IR is required")
    out = []

    def visit(n, depth):
        if depth > 16 or not isinstance(n, dict):
            raise ValueError("Invalid scene hierarchy")
        k = n.get("type")
        if k in ("sphere_material", "ball_stick", "cylinder_bonds"):
            if (
                depth
                or not isinstance(n.get("geometry"), dict)
                or k == "sphere_material"
                and "appearance" in n["geometry"]
            ):
                raise ValueError(
                    "Only top-level coordinated spheres or native atom/bond owners are supported"
                )
            out.append({"scene_id": n.get("id"), "type": k})
        elif k == "group":
            for ch in n.get("children", []):
                visit(ch, depth + 1)

    for n in sc["objects"]:
        visit(n, 0)
    if not 1 <= len(out) <= MAX_OWNERS:
        raise ValueError("No eligible top-level sphere owners, or owner budget exceeded")
    return out


def bind_saved_sphere(source, edit):
    from pathlib import Path
    from edit_native import _patch_input, _SlideIndex

    page = edit.get("slide")
    name = edit.get("owner") or edit.get("sphere")
    if page != 1 or not name:
        raise ValueError(
            "Specify slide 1 and a unique issued sphere, or a molecule and its explicit atom number"
        )
    data = Path(source).read_bytes()
    members, slides = _patch_input(data, [{"slide": page}])
    root = slides[0][2]
    idx = _SlideIndex(root)
    hits = {node: record for key in ("name", "semantic_id") for record, node in idx.candidates({key: name})}
    if len(hits) != 1:
        raise ValueError("No unique sphere or molecule matches this name/semantic ID")
    g, row = next(iter(hits.items()))
    if not row["group"] or len(idx.ids.get(row["shape_id"], ())) != 1:
        raise ValueError("The target must be an identifiable native sphere group")
    chosen = row["shape_id"]
    pres = members["ppt/presentation.xml"]
    if "owner" in edit:
        if "required_element" in edit:
            info=meta(g).get('metadata');info=info.get('authored_finite_molecule') if isinstance(info,dict) else None
            elements=info.get('source_elements') if isinstance(info,dict) else None
            if not isinstance(elements,list) or not 1<=edit['atom']<=len(elements) or elements[edit['atom']-1]!=edit['required_element']:
                raise ValueError('The supplied source atom number and element do not match this finite molecule')
        core = read(E.fromstring(pres, E.XMLParser(resolve_entities=False, no_network=True)))
        owner = one(
            [
                o
                for o in core["owners"]
                if o.get("id") == chosen and o.get("kind") in ("ball_stick", "cylinder_bonds")
            ],
            "No matching issued molecule",
        )
        chosen = one(
            [r["shape_id"] for r in owner["rows"] if r.get("atom") == edit["atom"]],
            "No unique issued atom number",
        )
    c, records = inspect(pres, root, chosen)
    target, orig, active, owner = records[chosen]
    if len(idx.ids.get(chosen, ())) != 1:
        raise ValueError("Ambiguous native sphere group ID")
    # Check the requested colour against all original stop grids before advising it.
    proposed = replay(orig["plan"], orig["dials"], edit["rgb"])
    return {
        "operations": [{"slide": 1, "shape_id": chosen, "portable_sphere_rgb": edit["rgb"]}],
        "source_sha256": sha256(data).hexdigest(),
        "parameters": dict(edit),
        "target_count": 1,
        "targets": [
            {
                "name": ident(target).get("name"),
                "shape_id": chosen,
                "owner": owner,
                "atom": orig["atom"],
                "current_rgb": active["material"]["base_rgb"],
                "issuer_scene_sha256": c["source_sha256"],
                "original_plan_sha256": orig["plan_sha256"],
                "current_plan_sha256": digest(active),
                "requested_plan_sha256": digest(proposed),
                "native_layer_roles": [l["role"] for l in active["layers"]],
            }
        ],
    }
