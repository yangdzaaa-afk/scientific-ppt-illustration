# SPDX-License-Identifier: MIT
"""Normalize ordinary scientific text runs in PowerPoint and Word packages."""

import argparse
import json
import re
import unicodedata
from copy import deepcopy
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET

A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
SPACE = '{http://www.w3.org/XML/1998/namespace}space'


@lru_cache(maxsize=2048)
def script_char(ch):
    """Return normal glyph and native baseline. Avoid normalizing unrelated symbols."""
    if ch.isascii():
        return ch, None
    fields = unicodedata.decomposition(ch).split()
    if len(fields) == 2 and fields[0] in ('<sub>', '<super>'):
        normal = chr(int(fields[1], 16))
        if ch not in 'ªº' and (normal.isalnum() or normal in '+−=()'):
            return normal, -25000 if fields[0] == '<sub>' else 30000
    return ch, None


def has_scripts(text):
    return bool(text and not text.isascii() and any(script_char(c)[1] for c in text))


_REFERENCE_ELECTRODE = re.compile(r"(?<![\w./])V_(RHE|SHE|NHE|SCE|Ag/AgCl)(?![\w/]|[.]\w)")
_IDENTIFIER = re.compile(r"https?://|10\.\d{4,9}/|\S+\.(?:docx|pptx|csv|txt|xlsx|opju|tiff?|png)\b", re.IGNORECASE)


def _scientific_runs(text, braced):
    split = scientific_segments if braced else segments
    start = 0
    for match in _REFERENCE_ELECTRODE.finditer(text):
        yield from split(text[start:match.start()] + "V")
        yield match[1], -25000
        start = match.end()
    yield from split(text[start:])


def protected_runs(root, *, editing_revisions=False):
    """Protect complete multi-paragraph field results and tracked Word edits."""
    blocked = set()
    depth = 0
    tags = {W + name for name in ("ins", "del", "moveFrom", "moveTo", "fldSimple", "sdt")}
    for run in root.iter(W + "r", A + "r"):
        if depth or (not editing_revisions and any(parent.tag in tags for parent in run.iterancestors())):
            blocked.add(run)
        for marker in run.findall(W + "fldChar"):
            blocked.add(run)
            kind = marker.get(W + "fldCharType")
            depth += (kind == "begin") - (kind == "end")
            if depth < 0:
                raise ValueError("Field end without beginning")
    if depth:
        raise ValueError("Unclosed field in scientific text")
    return blocked


def segments(text):
    """Split only at changes in script level. Never infer meaning from ordinary digits."""
    chars, previous = [], None
    for char in text:
        normal, level = script_char(char)
        if chars and previous != level:
            yield ''.join(chars), previous
            chars = []
        chars.append(normal)
        previous = level
    if chars:
        yield ''.join(chars), previous


def scientific_segments(text):
    """Parse explicit braced indices, keeping ordinary identifiers (e.g. E_F) intact."""
    import re

    start = 0
    for m in re.finditer(r"([_^])\{([^{}]+)\}", text):
        yield from segments(text[start:m.start()])
        if has_scripts(m[2]):
            raise ValueError("Use normal characters inside script markers")
        yield m[2], -25000 if m[1] == "_" else 30000
        start = m.end()
    yield from segments(text[start:])


def _align(props, ns, level):
    if ns == A:
        props.set('baseline', str(level))
        return
    align = props.find(W+'vertAlign')
    if align is None:
        align = ET.Element(W+'vertAlign')
        # CT_RPr order places vertAlign before rtl, lang and revision properties.
        later = ('rtl', 'cs', 'em', 'lang', 'eastAsianLayout', 'specVanish', 'oMath', 'rPrChange')
        index = next((i for i, child in enumerate(props) if child.tag in
                      {W+t for t in later} or not str(child.tag).startswith(W)), len(props))
        props.insert(index, align)
    align.set(W+'val', 'superscript' if level > 0 else 'subscript' if level < 0 else 'baseline')


def count_scripts(root):
    return sum(has_scripts(node.text) for node in root.iter(A+'t', W+'t', M+'t'))


def apply_measured_run(run, metric, scale=1):
    """Keep the label's nominal size. A metric scale can estimate script ink."""
    from pptx.util import Pt
    run.text = metric.text
    run.font.name = metric.font.family
    size = metric.size / metric.scale if metric.baseline_shift else metric.size
    run.font.size = Pt(size * scale)
    props = run._r.get_or_add_rPr()
    if metric.baseline_shift:
        props.set('baseline', str(round(-metric.baseline_shift * 100000)))
    return props


def normalize_runs(root, *, braced=False, excluded=(), literal_shapes=()):
    """Split w:r or a:r in place. Keep non-text children once, in document order."""
    changed = 0
    blocked = protected_runs(root)
    blocked.update(excluded)
    for run in list(root.iter(A+'r', W+'r')):
        ns = A if run.tag == A+'r' else W
        # Authored SVG text is display text, not a formula language.
        literal = literal_shapes and any(parent in literal_shapes for parent in run.iterancestors())
        if run in blocked or (not literal and any(_IDENTIFIER.search(t.text or "") for t in run.findall(ns + 't'))):
            continue
        if not any(has_scripts(t.text) or (not literal and (_REFERENCE_ELECTRODE.search(t.text or "") or
                   (braced and t.text and ('_{' in t.text or '^{' in t.text)))) for t in run.findall(ns+'t')):
            continue
        if any(p.tag in (M+'oMath', M+'oMathPara') for p in run.iterancestors()):
            continue
        props = run.find(ns+'rPr')
        # Tracked formatting changes contain identity-bearing nodes.
        if props is not None and props.find(W+'rPrChange') is not None:
            continue
        replacements = []
        for child in run:
            if child is props:
                continue
            is_text = child.tag == ns+'t' and child.text
            pieces = (segments(child.text) if literal else _scientific_runs(child.text, braced)) if is_text else [(None, None)]
            for value, level in pieces:
                new = ET.Element(run.tag, attrib=run.attrib)
                if props is not None:
                    new.append(deepcopy(props))
                if level:
                    _align(new[0] if len(new) else ET.SubElement(new, ns+'rPr'), ns, level)
                leaf = deepcopy(child)
                if is_text:
                    leaf.text = value
                    if ns == W and value != value.strip():
                        leaf.set(SPACE, 'preserve')
                new.append(leaf)
                replacements.append(new)
        replacements[-1].tail = run.tail
        parent = run.getparent()
        pos = parent.index(run)
        parent[pos:pos+1] = replacements
        changed += 1
    return changed


def check_document(source, output=None, *, review=None, choices=None):
    """Return affected text-node counts. Explicit output creates a new corrected copy."""
    source = Path(source)
    if source.suffix.lower() not in ('.pptx', '.docx'):
        raise ValueError('expected .pptx or .docx')
    if output is not None and Path(output).suffix.lower() != source.suffix.lower():
        raise ValueError('keep the same file format')
    findings, updates = {}, {}
    candidates = {}
    if choices is not None and (not output or not isinstance(choices, dict)):
        raise ValueError('provide a decision map and new output path')
    with ZipFile(source) as src:
        if len(set(src.namelist())) != len(src.namelist()):
            raise ValueError('duplicate package members')
        if output and any(n.startswith('_xmlsignatures/') for n in src.namelist()):
            raise ValueError('cannot preserve a package signature after modification')
        for name in src.namelist():
            if not name.startswith(('word/', 'ppt/')) or not name.endswith('.xml'):
                continue
            tree = ET.parse(BytesIO(src.read(name)), ET.XMLParser(resolve_entities=False, no_network=True))
            count = sum(bool(has_scripts(t.text) or _REFERENCE_ELECTRODE.search(t.text or ""))
                        for t in tree.iter(W + "t", A + "t", M + "t"))
            fixed = False
            if review is not None or choices is not None:
                from script_review import review_part
                fixed = review_part(tree, name, src.read(name), candidates, choices or {})
            if count:
                findings[name] = count
            elif not fixed:
                continue
            if output is not None:
                changed = normalize_runs(tree)
                if not changed and not fixed and any(has_scripts(t.text) for t in tree.iter(M + "t")):
                    raise ValueError(f'{name}: review field, math or revision content in the native editor')
                if not changed and not fixed:
                    continue
                updates[name] = ET.tostring(tree, encoding='UTF-8', xml_declaration=True)
        if review is not None:
            review.update(candidates)
        if choices and choices.keys() - candidates.keys():
            raise ValueError('unknown or stale review decision')
        if output is not None:
            from office_output import write

            if not updates:
                write(Path(source).read_bytes(), output, edited=False)
                return findings
            buffer = BytesIO()
            with ZipFile(buffer, 'w') as dest:
                dest.comment = src.comment
                for info in src.infolist():
                    data = updates[info.filename] if info.filename in updates else src.read(info)
                    dest.writestr(deepcopy(info), data)
            with ZipFile(buffer) as check:
                if check.testzip() or check.namelist() != src.namelist():
                    raise ValueError('output package verification failed')
                for name in check.namelist():
                    if name not in updates and check.read(name) != src.read(name):
                        raise ValueError(f'unexpected change in {name}')
            write(buffer.getvalue(), output, source=source)
    return findings


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, help='convert to a new file')
    parser.add_argument('--review', action='store_true', help='list simulated script candidates')
    parser.add_argument('--decisions', type=Path, help='reviewed JSON mapping of IDs to sub or super')
    args = parser.parse_args()
    choices = json.loads(args.decisions.read_text(encoding='utf-8-sig')) if args.decisions else None
    candidates = {} if args.review else None
    report = check_document(args.source, args.output, review=candidates, choices=choices)
    if args.review:
        print(json.dumps(candidates, indent=2, ensure_ascii=False))
        raise SystemExit(0)
    print({'input_affected_text_nodes': report, 'output': str(args.output) if args.output else None})
    raise SystemExit(int(bool(report) and not args.output))
