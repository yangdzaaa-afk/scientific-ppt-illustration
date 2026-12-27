# SPDX-License-Identifier: MIT
"""Register only newly authored paragraph styles in the main document's saved effects variant."""
from copy import deepcopy
from collections import defaultdict
from native_chart_evidence import PackageEvidence
from office_output import xml
from manuscript_semantics import W, _properties

_STYLES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
_EFFECTS = "http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects"


def _ids(root):
    rows = defaultdict(list)
    for s in root.findall(W+"style"):
        rows[s.get(W+"styleId")].append(s)
    return rows


class EffectsStyles:
    def __init__(self, path, root, primary):
        self.path, self.root = path, root
        self.originals, self.primary = _ids(root), _ids(primary)
        self.reserved = set(self.originals)
        self.names = {x.get(W+"val", "").casefold() for s in root.findall(W+"style")
                      for x in s.findall(W+"name")}
        self.checked = set()
        self.defaults = [_properties(r.find(W+"docDefaults"), defaults=True) for r in (primary, root)]

    def append(self, style):
        key = style.get(W+"styleId")
        if key in self.originals or style.get(W+"type") != "paragraph":
            raise ValueError("Conflicting native effects style ID")
        # Do not copy a possibly different existing base, 'repair' the user's
        # definitions, or derive a toggle/size from an unproved style cascade.
        base = style.find(W+"basedOn").get(W+"val")
        toggles = tuple(t for t in ("b", "i") if style.find(W+"rPr/"+W+t) is not None)
        self._shared_ancestry(base, toggles)
        self.root.append(deepcopy(style))

    def primary_only_custom_base(self, key):
        """A direct paragraph override must never invent a missing effects style."""
        if key in self.originals:
            return False
        seen=set()
        while key not in self.originals:
            row=self.primary.get(key,())
            if (key in seen or len(row)!=1 or row[0].get(W+"type")!="paragraph"
                    or row[0].get(W+"customStyle","0") not in {"1","on","true"}):
                return False
            seen.add(key)
            parent=row[0].findall(W+"basedOn")
            if len(parent)!=1 or not (key:=parent[0].get(W+"val")):
                return False
        self._shared_ancestry(key, ())
        return True

    def _shared_ancestry(self, base, toggles):
        def matching_toggles(a, b):
            return all(a.get(t) == b.get(t) for t in toggles)
        if not matching_toggles(*self.defaults):
            raise ValueError("Unverified Word style toggle defaults")
        seen = set()
        while base is not None and (base, toggles) not in self.checked:
            a, b = self.primary.get(base, ()), self.originals.get(base, ())
            if (base in seen or len(a) != 1 or len(b) != 1 or
                    any(s.get(W+"type") != "paragraph" for s in (a[0], b[0])) or
                    (toggles and not matching_toggles(_properties(a[0]), _properties(b[0])))):
                raise ValueError("Unverified paragraph style base in Word stylesWithEffects")
            seen.add(base)
            parents = [[v.get(W+"val") for v in s.findall(W+"basedOn")] for s in (a[0], b[0])]
            if parents[0] != parents[1] or len(parents[0]) > 1 or None in parents[0]:
                raise ValueError("Inconsistent Word style inheritance across saved variants")
            base = next(iter(parents[0]), None)
        self.checked.update((key, toggles) for key in seen)


def linked(archive, primary):
    names = archive.namelist()
    reader = PackageEvidence(archive.read, set(names), lambda p: archive.getinfo(p).file_size)
    if len(names) != len(reader.names):
        raise ValueError("Duplicate DOCX package parts")
    rels = reader._relations("word/document.xml")
    # The main formatter handles the ordinary main styles part; do not edit a
    # namesake orphan when a different part is referenced.
    def target(kind, required):
        links = [r for r in rels.values() if r.get("Type") == kind]
        if not links and not required:
            return None
        if len(links) != 1:
            raise ValueError("Ambiguous or missing main-document styles relationship")
        return reader._target("word/document.xml", links[0].get("Id"), kind)
    if target(_STYLES, True) != "word/styles.xml":
        raise ValueError("Unproved main Word styles part")
    path = target(_EFFECTS, False)
    if path is None:
        return None
    if reader._type(path) != "application/vnd.ms-word.stylesWithEffects+xml":
        raise ValueError("Unexpected content type for Word stylesWithEffects")
    root = xml(reader._read(path, 16*1024**2))
    if root.tag != W+"styles":
        raise ValueError("Unexpected Word stylesWithEffects root")
    return EffectsStyles(path, root, primary)
