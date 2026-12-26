# SPDX-License-Identifier: MIT
"""Inspect saved visibility of selected ordinary Word quantity text, not its rendering."""
from collections import defaultdict
import posixpath

from native_scripts import W
from office_output import xml

_FLAGS = ("vanish", "webHidden")
_ON, _OFF = {"1", "true", "on"}, {"0", "false", "off"}
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
_INVALID = object()
_RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"


def _val(parent, path):
    nodes = parent.findall("/".join(W + k for k in path.split("/")))
    if not nodes:
        return None
    return (nodes[0].get(W + "val") or _INVALID) if len(nodes) == 1 else _INVALID


def _flags(props):
    if props is not None:
        for name in _FLAGS:
            nodes = props.findall(W + name)
            if nodes:
                v = nodes[0].get(W + "val", "1") if len(nodes) == 1 else None
                yield name, True if v in _ON else False if v in _OFF else None


def _apply(state, props, source, *, style=False, conditional=False):
    for name, val in _flags(props):
        if conditional and val is False and name not in state:
            continue
        if val is None or conditional:
            state[name] = ("unresolved", source)
        elif style and name == "vanish":
            # Style-level true toggles; false leaves inheritance unchanged.
            if val:
                previous = state.get(name)
                if previous is None:
                    state[name] = ("on", source)
                elif previous[0] == "on":
                    # Even when the style cascade nominally cancels, native
                    # readers disagree on display. Don't certify this scalar.
                    state[name] = ("style_toggle_cancellation_unverified", source)
        elif val:
            state[name] = ("on", source)
        else:
            state.pop(name, None)


class WordQuantityVisibility:
    def __init__(self, archive):
        self.styles = defaultdict(list)
        self.defaults = defaultdict(list)
        self.initial = {}
        self.cache = {}
        rel_part = "word/_rels/document.xml.rels"
        if rel_part not in archive.namelist():
            return
        rels = [r for r in xml(archive.read(rel_part)).findall(_RELS) if r.get("Type") == _REL]
        if not rels:
            return
        target = posixpath.normpath(posixpath.join("word", rels[0].get("Target", ""))).lstrip("/")
        if len(rels) != 1 or rels[0].get("TargetMode", "Internal") != "Internal" or target not in archive.namelist():
            self.initial = {n: ("unresolved", "styles relationship") for n in _FLAGS}
            return
        root = xml(archive.read(target))
        if root.tag != W+"styles":
            self.initial = {n: ("unresolved", "styles part") for n in _FLAGS}
            return
        _apply(self.initial, root.find(W+"docDefaults/"+W+"rPrDefault/"+W+"rPr"), "docDefaults")
        for s in root.findall(W+"style"):
            kind, key = s.get(W+"type"), s.get(W+"styleId")
            self.styles[kind, key].append(s)
            if s.get(W+"default") in _ON:
                self.defaults[kind].append(key)

    def _inherit(self, state, kind, key):
        if key is None:
            defaults = self.defaults[kind]
            if not defaults:
                return
            key = defaults[0] if len(defaults) == 1 else None
        visited, chain = set(), []
        while True:
            nodes = self.styles.get((kind, key), ())
            if not key or key in visited or len(nodes) != 1:
                state.update({n: ("unresolved", kind+" style:"+("ambiguous" if key is _INVALID else str(key))) for n in _FLAGS})
                break
            visited.add(key)
            chain.append(nodes[0])
            key = _val(nodes[0], "basedOn")
            if key is None:
                break
        for s in reversed(chain):
            source = kind+" style:"+s.get(W+"styleId")
            _apply(state, s.find(W+"rPr"), source, style=True)
            # Do not interpret Word's table band/conditional-selection layout.
            if kind == "table":
                for region in s.findall(W+"tblStylePr"):
                    _apply(state, region.find(W+"rPr"), source+" condition", conditional=True)

    def inspect(self, paragraph, runs, start, end):
        """Return the first at-risk glyph run intersecting [start,end) only."""
        table = next(paragraph.iterancestors(W+"tbl"), None)
        tbl = _val(table, "tblPr/tblStyle") if table is not None else None
        para = _val(paragraph, "pPr/pStyle")
        offset = 0
        for run in runs:
            next_offset = offset + len(run.findtext(W+"t"))
            if offset < end and start < next_offset:
                char = _val(run, "rPr/rStyle")
                key = table is not None, tbl, para, char
                if key not in self.cache:
                    state = self.initial.copy()
                    if table is not None:
                        self._inherit(state, "table", tbl)
                    self._inherit(state, "paragraph", para)
                    self._inherit(state, "character", char)
                    self.cache[key] = state
                state = self.cache[key].copy()
                _apply(state, run.find(W+"rPr"), "direct run")
                if state:
                    return [{"property": "w:"+n, "state": value, "source": source}
                            for n, (value, source) in state.items()]
            if next_offset >= end:
                break
            offset = next_offset
        return None
