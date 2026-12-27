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


# An identifier is literal text, not a formatting language. Recognize its whole
# visible token even when Word divided a URL/DOI/file name between styled runs.
_FILE_EXT = r"(?:docx|pptx|csv|txt|xlsx|opju|tiff?|png)"
_FILE_MARK = re.compile(rf"\.{_FILE_EXT}\b", re.I)
_FILE_END = re.compile(rf"\.{_FILE_EXT}\Z", re.I)
_WEB_MARK = re.compile(r"https?://|10\.\d{4,9}/", re.I)
_QUOTED = re.compile(r"""(?:"[^"\n]*"|'[^'\n]*'|“[^“”\n]*”|‘[^‘’\n]*’)""")


def _literal_ranges(text):
    # Scan each non-space token once: a long unbroken acquisition identifier
    # without an extension must not trigger a quadratic regexp search.
    spans = [m.span() for m in _QUOTED.finditer(text) if _FILE_END.search(m[0][1:-1])]
    for token in re.finditer(r"\S+", text):
        word = token[0]
        web = _WEB_MARK.search(word)
        if web:
            spans.append((token.start() + web.start(), token.end()))
        elif _FILE_MARK.search(word):
            spans.append(token.span())
    end = -1
    for start, stop in sorted(spans):
        if start > end:
            if end >= 0:
                yield begin, end
            begin = start
        end = max(end, stop)
    if end >= 0:
        yield begin, end


_ZERO_WIDTH = {W+n for n in ("pPr","proofErr","bookmarkStart","bookmarkEnd","commentRangeStart","commentRangeEnd")}


def _word_literal_spans(root, blocked):
    """Map paragraph-local lexical spans back to their exact original w:t nodes."""
    found = {}
    def collect(leaves):
        if not leaves: return
        text = "".join(n.text or "" for n in leaves)
        if "/" not in text and "." not in text: return
        matches = iter(_literal_ranges(text))
        match, offset = next(matches,None), 0
        for node in leaves:
            end = offset+len(node.text or "")
            while match is not None and match[0]<end:
                if match[1]>offset:
                    found.setdefault(node,[]).append((max(offset,match[0])-offset, min(end,match[1])-offset))
                if match[1]>end: break
                match=next(matches,None)
            offset=end
            if match is None: break
    def tokens(p):
        for node in p:
            if node.tag in _ZERO_WIDTH: continue
            if node.tag == W+"r":
                if node in blocked:
                    yield None
                    continue
                for leaf in node:
                    if leaf.tag != W+"rPr": yield leaf if leaf.tag==W+"t" else None
            elif node.tag in (W+"hyperlink",W+"smartTag",W+"customXml"):
                yield from tokens(node)
            else:
                # Do not join across a control, equation, break or unrelated
                # story. Inspect an unfamiliar wrapper only within its own
                # scope so a literal inside it cannot be accidentally rewritten.
                yield None
                if node.tag not in (W+"p", M+"oMath", M+"oMathPara"):
                    yield from tokens(node)
                yield None
    for para in root.iter(W+"p"):
        leaves=[]
        for node in tokens(para):
            if node is None:
                collect(leaves);leaves=[]
            else: leaves.append(node)
        collect(leaves)
    return found


def _word_segments(text, spans, braced):
    pos=0
    for start,end in spans:
        yield from _scientific_runs(text[pos:start],braced)
        yield text[start:end],None
        pos=end
    yield from _scientific_runs(text[pos:],braced)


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
    word_literals = _word_literal_spans(root,blocked)
    for run in list(root.iter(A+'r', W+'r')):
        ns = A if run.tag == A+'r' else W
        # Authored SVG text is display text, not a formula language.
        literal = literal_shapes and any(parent in literal_shapes for parent in run.iterancestors())
        if run in blocked or (ns==A and not literal and any(_IDENTIFIER.search(t.text or "") for t in run.findall(ns + 't'))):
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
        converted = False
        for child in run:
            if child is props:
                continue
            is_text = child.tag == ns+'t' and child.text
            if not is_text: pieces = [(None,None)]
            elif literal: pieces = segments(child.text)
            elif ns==W:
                protected=word_literals.get(child)
                if protected is None and not any(p.tag==W+"p" for p in child.iterancestors()):
                    protected=list(_literal_ranges(child.text))
                pieces = _word_segments(child.text,protected or (),braced)
            else: pieces = _scientific_runs(child.text,braced)
            for value, level in pieces:
                new = ET.Element(run.tag, attrib=run.attrib)
                if props is not None:
                    new.append(deepcopy(props))
                if level:
                    converted = True
                    _align(new[0] if len(new) else ET.SubElement(new, ns+'rPr'), ns, level)
                leaf = deepcopy(child)
                if is_text:
                    leaf.text = value
                    if ns == W and value != value.strip():
                        leaf.set(SPACE, 'preserve')
                new.append(leaf)
                replacements.append(new)
        if not converted:
            continue  # all apparent candidates were literal; preserve the entire original run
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
