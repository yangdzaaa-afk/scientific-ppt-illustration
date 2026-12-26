# SPDX-License-Identifier: MIT
"""Inspect saved WordprocessingML markup; never accept/reject changes or certify a filing."""
from collections import Counter
from posixpath import normpath
from urllib.parse import unquote
from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WX = "{http://schemas.microsoft.com/office/word/2010/wordml}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
SETTINGS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
KINDS = {W + k for k in (
    "ins del moveFrom moveTo pPrChange rPrChange sectPrChange tblPrChange tblPrExChange "
    "tblGridChange trPrChange tcPrChange numberingChange cellDel cellIns cellMerge "
    "moveFromRangeStart moveFromRangeEnd moveToRangeStart moveToRangeEnd "
    "customXmlInsRangeStart customXmlInsRangeEnd customXmlDelRangeStart customXmlDelRangeEnd "
    "customXmlMoveFromRangeStart customXmlMoveFromRangeEnd customXmlMoveToRangeStart customXmlMoveToRangeEnd"
).split()} | {WX + "conflictIns", WX + "conflictDel"}


def inspect(archive, main_root):
    parts = etree.fromstring(archive.read("[Content_Types].xml"))
    counted, authors, stories = Counter(), Counter(), []
    settings, comments = [], 0
    for part in parts.findall(CT + "Override"):
        typ = part.get("ContentType", "")
        if "wordprocessingml." not in typ or not typ.endswith("+xml"):
            continue
        key = part.get("PartName", "").lstrip("/")
        root = main_root if key == "word/document.xml" else etree.fromstring(archive.read(key))
        if typ.endswith(".settings+xml"):
            # Glossary documents may have their own settings. Only the main
            # settings part is a source for the main document tracking toggle.
            settings.append((key, root))
        local = Counter()
        for el in root.iter():
            if el.tag in KINDS:
                local[etree.QName(el).localname] += 1
                if el.get(W + "author"):
                    authors[el.get(W + "author")] += 1
            elif el.tag == W + "comment":
                comments += 1
        if local:
            stories.append({"part": key, "elements": sum(local.values())})
            counted.update(local)
    # Find the settings attached to this main document, not a glossary's or
    # an orphan's. Do not follow external relationships or open external files.
    relpart = "word/_rels/document.xml.rels"
    rels = (etree.fromstring(archive.read(relpart)).findall(REL + "Relationship")
            if relpart in archive.namelist() else [])
    links = [r for r in rels if r.get("Type") == SETTINGS_REL]
    toggle = "absent" if not links and not settings else "unknown"
    if len(links) == 1 and links[0].get("TargetMode", "Internal") == "Internal":
        path = unquote(links[0].get("Target", ""))
        target = normpath(path.lstrip("/") if path.startswith("/") else "word/" + path)
        matches = [root for key, root in settings if key == target and root.tag == W + "settings"]
        if len(matches) == 1:
            el = matches[0].findall(W + "trackRevisions")
            if not el:
                toggle = "absent"
            elif len(el) == 1:
                val = el[0].get(W + "val", "true")
                toggle = "on" if val in ("true", "1", "on") else "off" if val in ("false", "0", "off") else "unknown"
    n = sum(counted.values())
    return {"track_changes_setting": toggle, "unresolved_revision_elements": n,
            "revision_elements_by_kind": dict(sorted(counted.items())),
            "revision_elements_by_author": dict(sorted(authors.items())), "parts_with_revisions": stories,
            "comments": comments, "submission_markup_status":
            "annotated_review_copy" if n or comments else
            "tracking_enabled" if toggle == "on" else "unknown_settings" if toggle == "unknown" else "no_detected_markup",
            "submission_readiness": "not_certified",
            "boundary": "Declared WordprocessingML XML parts, recognized revision elements and comments only. Not Word's UI edit count, visibility test, or hidden-information inspection. No changes accepted/rejected."}
