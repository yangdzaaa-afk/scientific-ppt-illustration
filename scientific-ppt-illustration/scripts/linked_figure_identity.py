# SPDX-License-Identifier: MIT
"""Read a registered main manuscript's bound caption; never infer a Figure from a slide number."""
import re
from io import BytesIO
from zipfile import ZipFile

from manuscript_objects import _objects, _structure
from native_scripts import W
from office_output import xml
from office_pictures import locate
from origin_package import digest

# The whole artwork needs its own label boundary. An adjacent (a) can be
# the identity of a single subfigure, not punctuation for the whole Figure.
_LABEL = re.compile(r"^\s*(?:Figure\s*|Fig\.?\s*|图\s*)([1-9][0-9]*)(?=\s*(?:[。:：|、]|\.(?!\d)|$))", re.I)
_S_PREFIX=r"(?:Figure\s+|Fig(?:\.\s*|\s+)|图\s*)"
_S_LABEL=re.compile(r"^\s*"+_S_PREFIX+r"(S[1-9][0-9]*)(?=\s*(?:[。:：|、]|\.(?!\d)|$))",re.I)
_NUMBER = re.compile(r"[1-9][0-9]*")


def _ordinary(run):
    if run.tag != W + "r" or any(e.tag not in {W + "t", W + "rPr"} for e in run):
        return None
    props = run.find(W + "rPr")
    if props is not None and any(props.find(W + tag) is not None for tag in
                                 ("vanish", "webHidden", "specVanish", "vertAlign", "position")):
        return None
    return "".join(t.text or "" for t in run.findall(W + "t"))


def _caption(paragraph, *, supplemental=False):
    """Only an ordinary leading caption label or ordinary numeric SEQ; not prose mentioning a figure."""
    if paragraph is None or paragraph.tag != W + "p" or paragraph.getparent().tag != W + "body":
        return None
    label=_S_LABEL if supplemental else _LABEL
    prefix=r"\s*"+_S_PREFIX+"S" if supplemental else r"\s*(?:Figure|Fig\.?|图)\s*"
    text = ""
    for n in paragraph:
        if n.tag in (W + "bookmarkStart", W + "bookmarkEnd", W + "pPr"):
            continue
        if n.tag == W + "fldSimple":
            seq = re.fullmatch(r"SEQ\s+Figure(?:\s+\\r\s+([1-9][0-9]*))?(?:\s+\\\*\s+ARABIC)?",
                               n.get(W + "instr", "").strip(), re.I)
            if (not seq or set(n.attrib) != {W + "instr"} or len(n) != 1
                    or not re.fullmatch(prefix, text, re.I)):
                return None
            value = _ordinary(n[0])
            if not value or not _NUMBER.fullmatch(value) or (seq[1] and value != seq[1]):
                return None
        else:
            value = _ordinary(n)
            if value is None:
                return None
        text += value
        # Need a real separator, not a prefix of a split number (e.g. 1 + 2).
        match = label.match(text)
        if match and text[match.end():].strip() and not text.endswith("."):
            return match[1].upper()
    match = label.match(text)
    return match[1].upper() if match else None


def _caption_style(p):
    prop = p.find(W + "pPr/" + W + "pStyle") if p is not None and p.tag == W + "p" else None
    return prop is not None and prop.get(W + "val", "").casefold() == "caption"


def _read_bound(archive, document):
    # When registered, the real picture occurrence gives independent evidence;
    # its display name, slide/page number and source filename do not.
    adjacent = set()
    if document.get("image"):
        _, root, blip, _ = locate(archive, document["image"])
        owner = next(blip.iterancestors(W + "p"), None)
        if owner is not None:
            adjacent.update(n for n in (owner.getprevious(), owner.getnext()) if _caption_style(n))
    else:
        root = xml(archive.read("word/document.xml"))
    nodes, _, _, bookmarks = _structure(root)
    selected, checked = set(), set()
    for rule in document.get("links", []):
        key = rule.get("bookmark")
        if not key:
            continue
        target = bookmarks.get(key.casefold())
        if not target:
            raise ValueError("Review required: missing or ambiguous registered caption bookmark")
        p = nodes[target[1]].getparent()
        if p.tag != W + "p" or nodes[target[2]].getparent() != p:
            raise ValueError("Review required: registered caption bookmark spans structures")
        bound_sequence = any(n.tag == W + "fldSimple" and re.match(r"\s*SEQ\s+Figure\b", n.get(W + "instr", ""), re.I)
                             for n in nodes[target[1] + 1:target[2]])
        if rule.get("reorder") or _caption_style(p) or bound_sequence:
            selected.add(p)
            checked.add(key.casefold())
    if selected and adjacent and selected.isdisjoint(adjacent):
        raise ValueError("Review required: registered picture and caption bindings disagree")
    if not selected:
        # A sole adjacent caption is eligible; never scan other paragraphs
        # for a convenient match to the requested number.
        selected = adjacent
    if len(selected) != 1:
        raise ValueError("Review required: no unique registered main Figure caption")
    p = selected.pop()
    number = _caption(p)
    if not number:
        raise ValueError("Review required: registered main caption has no verified whole-Figure label (a panel label cannot identify the entire artwork)")
    from word_figure_label_style import require_label_style
    require_label_style(archive,root,p,number)
    # Do not select by number if two captions in this manuscript visibly claim it.
    if any(q is not p and (_caption_style(q) or q.find(W + "fldSimple") is not None) and _caption(q) == number
           for q in root.find(W + "body").findall(W + "p")):
        raise ValueError("Review required: duplicate main Figure caption number")
    checked.update(key for key, (_, a, b) in bookmarks.items()
                   if nodes[a].getparent() == p and nodes[b].getparent() == p)
    if any(ref["target"].casefold() in checked and ref["status"] == "stale_cache"
           for ref in _objects(root)["references"]):
        raise ValueError("Review required: registered main Figure REF cache is stale")
    return number


def verify(manifest_folder, documents, number):
    if not isinstance(number, str) or not _NUMBER.fullmatch(number):
        raise ValueError("Review required: select one numbered main Figure")
    actual = {}
    for name, doc in documents.items():
        if not name.lower().endswith(".docx") or doc.get("role", "main") != "main":
            continue
        source = (manifest_folder / doc["source"]).resolve(strict=True)
        data = source.read_bytes()
        if digest(data) != doc["sha256"]:
            raise ValueError("Review required: registered main document changed; verify the binding")
        with ZipFile(BytesIO(data)) as archive:
            actual[name] = _read_bound(archive, doc)
    if not actual:
        raise ValueError("Review required: no registered main manuscript to verify the Figure number")
    for name, found in actual.items():
        if found != number:
            raise ValueError(f"Review required: requested Figure {number}, but {name}'s registered main caption is Figure {found}")
    return {"requested": number, "main_document_captions": actual}


def bind_artwork_panel(mark, panels, request, state):
    """Resolve the current slide's label to an experiment key before staging any edits."""
    matches = [key for key, row in panels.items() if row["mark"].casefold() == mark]
    if len(matches) != 1:
        raise ValueError(f"Review required: no unique registered panel with current label {mark!r}")
    key = matches[0]
    if (set(request) != {"artwork"} or not isinstance(request["artwork"], dict)
            or set(request["artwork"]) != {key}):
        raise ValueError(f"Review required: panel {mark} is {key!r}; bind only its single artwork replacement")
    if state.get("palette_bindings") or any(doc.get("origin") for doc in state["documents"].values()):
        raise ValueError("Review required: single-panel artwork selection cannot authorize other registered edits")
    panel = panels[key]
    return {"key": key, "mark": panel["mark"], "slide_id": state["slide_id"],
            "shape_id": panel["ids"][0], "label_shape_id": panel["ids"][1],
            "before_artwork_sha256": panel.get("artwork_sha256")}
