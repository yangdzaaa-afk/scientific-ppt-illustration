# SPDX-License-Identifier: MIT
"""Query the maintained capability/technique catalog without loading every reference."""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

from cli_runtime import configure_utf8_output

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {'implemented', 'partial', 'workflow', 'planned', 'experimental'}
_CJK = re.compile(r'[\u3400-\u9fff]+')
_ASCII_WORD = re.compile(r'[a-z0-9][a-z0-9_.+/-]*')
# Very common request words carry little routing information.  Keeping this
# list short avoids turning fuzzy discovery into a broad "everything that is a
# figure" result while still allowing domain terms such as "箭头" and "线宽".
_NATURAL_STOPWORDS = {
    '帮我', '请', '帮忙', '给我', '把', '将', '对', '从', '在', '中', '的', '和', '与',
    '以及', '并', '同时', '进行', '完成', '生成', '绘制', '画', '修改', '统一', '调整',
    '图', '图片', '图稿', '文件', '所有', '全部', '对应', '保持', '不变', '需要', '一下',
    '科学', '科研', '内容', '结果', '数据', '最新版', '文章', '正文', '用户提供', '保留', '已有',
}
_GENERIC_PLATFORM_ALIASES = {'ppt', 'pptx', 'word', 'pdf', 'ole', 'si'}


def _validate_powerpoint_evidence(record, root, proofs):
    """A passed claim must point to selected, bounded in-package case results."""
    identity = record['id']
    evidence = record.get('evidence')
    if not isinstance(evidence, dict):
        raise ValueError('PowerPoint pass requires evidence: '+identity)
    relative, selected = evidence.get('path'), evidence.get('cases')
    if (not isinstance(relative, str) or not relative.strip() or
            not isinstance(selected, list) or not selected or
            any(not isinstance(case, str) or not case.strip() for case in selected)):
        raise ValueError('PowerPoint evidence requires a path and nonempty case IDs: '+identity)
    reference = Path(relative)
    if relative not in proofs:
        candidate = (root/reference).resolve()
        if (reference.is_absolute() or reference.suffix.lower() != '.json' or
                not candidate.is_relative_to(root) or not candidate.is_file()):
            raise ValueError('Missing or out-of-package PowerPoint evidence JSON: '+identity)
        try:
            proof = json.loads(candidate.read_text(encoding='utf-8'))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise ValueError('Invalid PowerPoint evidence JSON: '+identity) from error
        proofs[relative] = proof.get('cases') if isinstance(proof, dict) else None
    cases = proofs[relative]
    if not isinstance(cases, dict):
        raise ValueError('PowerPoint evidence must contain a cases mapping: '+identity)
    for case_id in selected:
        case = cases.get(case_id)
        if not isinstance(case, dict):
            raise ValueError('Missing PowerPoint evidence case: '+identity+' / '+case_id)
        for stage in ('render', 'visual_inspection', 'save_reopen'):
            if case.get(stage) != 'pass':
                raise ValueError('PowerPoint evidence stage is not pass: '+identity+' / '+case_id+' / '+stage)


def read_catalog(root=ROOT):
    root = Path(root).resolve()
    checked, proofs = set(), {}
    data = json.loads((root/'assets/capabilities.json').read_text(encoding='utf-8'))
    records = data['capabilities']
    seen = set()
    for record in records:
        identity = record['id']
        if identity in seen:
            raise ValueError('Duplicate capability: '+identity)
        seen.add(identity)
        if record['implementation_status'] not in STATUSES:
            raise ValueError('Unknown implementation status: '+identity)
        if record['implementation_status']=='planned' and record['validation']=='powerpoint-case-passed':
            raise ValueError('Planned capability cannot claim a passed case: '+identity)
        if record['validation']=='powerpoint-case-passed':
            _validate_powerpoint_evidence(record, root, proofs)
        additional = record.get('additional_evidence', [])
        if not isinstance(additional, list):
            raise ValueError('Additional PowerPoint evidence must be a list: '+identity)
        for index, evidence in enumerate(additional):
            _validate_powerpoint_evidence(
                {'id':f'{identity} additional_evidence[{index}]', 'evidence':evidence}, root, proofs)
        slices = record.get('subcapabilities', [])
        if not isinstance(slices, list):
            raise ValueError('Subcapabilities must be a list: '+identity)
        slice_ids = set()
        for part in slices:
            if (not isinstance(part, dict) or not isinstance(part.get('id'), str) or
                    not part['id'].startswith(identity+'.') or part['id'] == identity+'.' or
                    part['id'] in slice_ids or part.get('status') not in STATUSES or
                    not isinstance(part.get('scope'), str) or not part['scope'].strip()):
                raise ValueError('Invalid or duplicate bounded subcapability: '+identity)
            slice_ids.add(part['id'])
            if 'evidence' in part:
                if part['status'] == 'planned':
                    raise ValueError('Planned subcapability cannot claim passed evidence: '+part['id'])
                _validate_powerpoint_evidence(part, root, proofs)
        for relative in record['implementation']+record['examples']:
            if relative not in checked:
                candidate = (root/relative).resolve()
                if not candidate.is_relative_to(root) or not candidate.is_file():
                    raise ValueError('Missing or out-of-package reference: '+relative)
                checked.add(relative)
    return records


def read_techniques(root=ROOT):
    root = Path(root).resolve()
    proofs = {}
    records = json.loads((root/'assets/techniques.json').read_text(encoding='utf-8'))['techniques']
    for record in records:
        doc = record.get('doc')
        if doc is not None:
            path = (root / doc).resolve()
            if not path.is_relative_to(root) or path.suffix != '.md' or not path.is_file():
                raise ValueError('Invalid technique documentation: '+record['id'])
        if record.get('validation') == 'powerpoint-case-passed':
            _validate_powerpoint_evidence(record, root, proofs)
    return records


def _term_in(term, value):
    value = str(value).casefold()
    if term.isascii() and any(char.isalnum() for char in term):
        return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", value) is not None
    return term in value


def _relevance(row, terms):
    """Prioritize exact names and entry points over incidental mentions."""
    phrase = ' '.join(terms)
    name = row.get('name', '').casefold()
    identity = row['id'].casefold()
    fields = [
        (160, name), (120, identity),
        (100, str(row.get('entry', '')).casefold()),
        (90, str(row.get('tags', [])).casefold()),
        (90, str(row.get('aliases', [])).casefold()),
        (80, str(row.get('implementation', [])).casefold()),
        (45, str(row.get('category', '')).casefold()),
        (35, str(row.get('subcapabilities', [])).casefold()),
        (25, str(row.get('description', '')).casefold()),
        (15, str(row.get('examples', row.get('example', ''))).casefold()),
    ]
    # Use the best field per term so long records do not win by repetition.
    matches = sum(max((w for w, value in fields if _term_in(t, value)), default=0) for t in terms)
    status = {'implemented': 12, 'partial': 5, 'planned': -10}.get(row.get('implementation_status'), 0)
    verified = row.get('validation') == 'powerpoint-case-passed'
    alias = len(terms) == 1 and any(phrase == word.casefold() for word in row.get("aliases", []))
    # A composite natural-language hit should outrank one generic alias. Exact
    # name and identity matches remain strongest, while the alias flag breaks
    # ties after the number and quality of matched terms.
    return (phrase == name, phrase == identity, matches, alias, status + 10 * verified, verified)


def _rank(rows, terms):
    if terms:
        rows.sort(key=lambda r: r['id'])
        rows.sort(
            key=lambda r: (r.get('_strict_match', False),
                           _relevance(r, r.get('_rank_terms', terms))),
            reverse=True,
        )
        for row in rows:
            row.pop('_rank_terms', None)
            row.pop('_strict_match', None)
    return rows


def _summary(row, terms):
    """Return bounded pointers. Full limitations and evidence stay in --full."""
    fields = ('id', 'name', 'implementation_status', 'entry', 'validation', 'example', 'command', 'matched_terms')
    result = {k: row[k] for k in fields if k in row}
    def hits(path):
        return sum(t in path.casefold() for t in terms)

    paths = sorted(row.get('implementation', []), key=hits, reverse=True)
    examples = sorted(row.get('examples', []), key=hits, reverse=True)
    if 'implementation' in row:
        result['implementation'] = [p for p in paths if p.endswith('.py')][:2] or paths[:1]
        if examples:
            result['example'] = next((p for p in examples if p.endswith(('.py', '.json'))), examples[0])
    document = row.get('doc') or next((p for p in paths + examples if p.endswith('.md')), None)
    if not document and row.get('entry'):
        entry = Path(row['entry'].split(':')[0])
        stem = entry.stem.replace('_', '-')
        candidates = [entry.as_posix()] if entry.suffix == '.md' else [
            f'references/{stem}.md', f'references/{stem}s.md']
        document = next((doc for doc in candidates if (ROOT/doc).is_file()),
                        'references/techniques.md')
    result['doc'] = document or 'references/capabilities.md'
    limits = row.get('limitations', '')
    if limits:
        result['limitations'] = limits if len(limits) <= 100 else limits[:97] + '...'
    return result


def query(records, *, text='', category=None, status=None, identity=None, verified=False,
          allow_alias=True):
    """Keep parent qualification and a matching child's evidence independent."""
    terms = text.casefold().split()
    source = unicodedata.normalize("NFKC", text).casefold()
    compact = "".join(source.split())
    result=[]
    for row in records:
        parent_text=' '.join(str(row.get(key,'')) for key in
                             ('id','name','category','description','aliases','entry','command','implementation','limitations','examples','trigger')).casefold()
        parts=row.get('subcapabilities',[])
        searchable=parent_text+' '+str(parts).casefold()
        strict_match = bool(terms) and all(_term_in(term, searchable) for term in terms)
        if terms and not strict_match:
            # Chinese requests often contain no spaces.  Treat explicit aliases
            # found inside the request as a natural-language qualification while
            # retaining the strict all-term match for ordinary spaced queries.
            alias_hits = _matched_aliases(row, source, compact) if allow_alias else []
            if not alias_hits:
                continue
            if category and all(str(alias).casefold() in _GENERIC_PLATFORM_ALIASES for alias in alias_hits):
                continue
            row = dict(row, matched_terms=alias_hits[:6], _rank_terms=alias_hits[:6])
        elif terms:
            row = dict(row, _strict_match=True)
        if category and row['category']!=category:
            continue
        if status and row['implementation_status']!=status:
            continue
        if identity and row['id'].casefold()!=identity.casefold():
            continue
        if verified and row['validation']!='powerpoint-case-passed':
            continue
        if verified and not all(term in parent_text for term in terms):
            # read_catalog already checks every child's selected evidence stages.
            # A parent's older proof cannot qualify an unmatched child, nor can
            # terms spread across separate children borrow one child's proof.
            if not any(part.get('status')!='planned' and part.get('evidence') and
                       all(_term_in(term, parent_text+' '+str(part).casefold()) for term in terms)
                       for part in parts):
                continue
        result.append(row)
    return _rank(result, terms)


def _matched_aliases(row, source, compact):
    """Return explicit aliases present in a natural-language request."""
    found = []
    for alias in row.get("aliases", []):
        key = unicodedata.normalize("NFKC", str(alias)).casefold().strip()
        if len(key) < 2:
            continue
        if key.isascii() and any(char.isalnum() for char in key):
            if re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", source) is None:
                continue
        elif key not in source and "".join(key.split()) not in compact:
            continue
        found.append(alias)
    return [alias for alias in found if not any(
        str(alias).casefold() in str(other).casefold() and len(str(other)) > len(str(alias))
        for other in found
    )]


def _natural_units(value):
    """Extract robust routing units from mixed Chinese and English requests.

    This is deliberately a small deterministic fallback.  It is used only
    after the strict catalog query misses, so exact capability ranking keeps its
    existing behavior.  Chinese bigrams and trigrams let a request such as
    “统一所有箭头线宽” discover the existing arrow capability even when the
    caller did not use a pre-registered phrase.
    """
    source = unicodedata.normalize('NFKC', str(value)).casefold()
    units = set(_ASCII_WORD.findall(source))
    for chunk in _CJK.findall(source):
        if chunk not in _NATURAL_STOPWORDS and len(chunk) >= 2:
            units.add(chunk)
        for width in (2, 3, 4):
            if len(chunk) < width:
                continue
            units.update(chunk[index:index + width] for index in range(len(chunk) - width + 1))
    return {unit for unit in units if unit not in _NATURAL_STOPWORDS and len(unit) >= 2}


def _catalog_fragments(row):
    fields = (
        row.get('id', ''), row.get('name', ''), row.get('category', ''),
        row.get('description', ''), row.get('trigger', ''), row.get('aliases', []),
        row.get('implementation', []), row.get('examples', []),
        row.get('subcapabilities', []),
    )
    return _natural_units(' '.join(str(value) for value in fields))


def _fuzzy_suggest(records, text):
    request_units = _natural_units(text)
    if not request_units:
        return []
    ranked = []
    for row in records:
        fragments = _catalog_fragments(row)
        overlap = request_units & fragments
        if not overlap:
            continue
        meaningful_overlap = overlap - _GENERIC_PLATFORM_ALIASES
        if not meaningful_overlap:
            continue
        aliases = [str(alias) for alias in row.get('aliases', [])]
        explicit = [alias for alias in aliases if _natural_units(alias) & request_units]
        # Exact multi-character aliases and names carry more signal than a
        # shared generic fragment.  The deterministic tie-breaker is the ID.
        score = sum(min(8, len(unit)) for unit in meaningful_overlap)
        score += 8 * len(explicit)
        if any(str(row.get('name', '')).casefold().find(unit) >= 0 for unit in request_units):
            score += 4
        score += {'implemented': 3, 'partial': 2, 'workflow': 1, 'experimental': 1,
                  'planned': -3}.get(row.get('implementation_status'), 0)
        if score <= 2 or row.get('implementation_status') == 'planned':
            continue
        matched = sorted(set(explicit) | meaningful_overlap, key=lambda item: (-len(item), item))[:6]
        ranked.append((score, row['id'], dict(
            row, matched_terms=matched, _discovery_score=score,
            _discovery_terms=sorted(meaningful_overlap),
        )))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    if not ranked:
        return []
    threshold = max(4, ranked[0][0] - 5)
    return [row for score, _, row in ranked if score >= threshold][:3]


def discover(records, text, *, category=None, status=None, identity=None, verified=False):
    """Combine strict, alias and semantic-fragment discovery deterministically.

    ``query`` remains the strict API used by callers that need exact filtering.
    This higher-level entry is for an agent's first pass. It keeps exact catalog
    matches ahead of generic aliases, then adds bounded fragment candidates so
    a weak alias cannot hide a more specific existing workflow.
    """
    strict = query(
        records, text=text, category=category, status=status, identity=identity,
        verified=verified,
    )
    fuzzy = _fuzzy_suggest(records, text)
    combined = {}
    for row in strict:
        combined[row['id']] = dict(row, _discovery_rank=100 if row.get('matched_terms') else 1000)
    for row in fuzzy:
        if category and row.get('category') != category:
            continue
        if status and row.get('implementation_status') != status:
            continue
        if identity and row.get('id', '').casefold() != identity.casefold():
            continue
        if verified and row.get('validation') != 'powerpoint-case-passed':
            continue
        candidate = dict(row, _discovery_rank=200 + row.get('_discovery_score', 0))
        current = combined.get(row['id'])
        if current is None or candidate['_discovery_rank'] > current['_discovery_rank']:
            combined[row['id']] = candidate
    result = list(combined.values())
    result.sort(key=lambda row: (
        row.get('_discovery_rank', 0),
        _relevance(row, row.get('matched_terms', text.casefold().split())),
        row['id'],
    ), reverse=True)
    for row in result:
        row.pop('_discovery_rank', None)
        row.pop('_discovery_score', None)
        row.pop('_discovery_terms', None)
    return result


def suggest(records, text):
    """Offer bounded hints after strict matching, including unseen phrasing.

    Explicit aliases remain the first source of truth.  The fragment fallback
    only uses terms already present in the catalog and never creates a new
    implementation claim or a new entry point.
    """
    source = unicodedata.normalize("NFKC", text).casefold()
    compact = "".join(source.split())
    if not source:
        return []
    result = []
    for row in records:
        terms = row.get("aliases", [])
        found = []
        for alias in terms:
            key = alias.casefold()
            if len(key) < 2 or key not in source:
                compact_key = "".join(key.split())
                if len(compact_key) < 2 or compact_key not in compact:
                    continue
                # Compact matching is intended for Chinese natural-language
                # requests such as “H 型电解池” or “图 3 替换”. Keep ASCII
                # aliases subject to word boundaries to avoid matching a
                # short abbreviation inside an unrelated identifier.
                if key.isascii() and not re.search(
                    r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", source
                ):
                    continue
            elif key.isascii() and not re.search(
                r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", source
            ):
                continue
            found.append(alias)
        words = [
            s
            for s in found
            if not any(
                s.casefold() in other.casefold() and len(other) > len(s)
                for other in found
            )
        ]
        if not words or (
            len(words) == 1
            and (
                len(words[0]) < 3
                or words[0].casefold() in {"ppt", "pptx", "word", "pdf", "ole", "si"}
            )
        ):
            continue
        score = sum(min(8, len(s)) for s in words)
        result.append((score, row["id"], dict(row, matched_terms=words[:6])))
    result.sort(key=lambda item: (-item[0], item[1]))
    explicit = [item[2] for item in result[:3] if result and item[0] * 2 >= result[0][0]]
    if explicit:
        return explicit
    return _fuzzy_suggest(records, text)


def native_enumerations():
    """Enumerate installed helpers, not an assertion about every Office build."""
    from drawingml import BEVEL_PRESETS, CAMERA_PRESETS, LIGHT_RIGS, MATERIAL_PRESETS
    from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
    return {'scope':'Installed python-pptx enum and package DrawingML allowlists; not exhaustive Office schema or rendering proof',
            'shapes':[{'name':item.name,'value':item.value} for item in MSO_AUTO_SHAPE_TYPE],
            'bevels':sorted(BEVEL_PRESETS),'cameras':sorted(CAMERA_PRESETS),
            'lights':sorted(LIGHT_RIGS),'materials':sorted(MATERIAL_PRESETS)}


def main(argv=None):
    configure_utf8_output()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query',default='')
    parser.add_argument('--category')
    parser.add_argument('--status',choices=sorted(STATUSES))
    parser.add_argument('--id')
    parser.add_argument('--verified',action='store_true')
    parser.add_argument('--exact', action='store_true',
                        help='Require all words, without workflow suggestions on a miss')
    parser.add_argument('--full',action='store_true')
    parser.add_argument('--techniques',action='store_true')
    parser.add_argument('--enumerate-native',action='store_true')
    parser.add_argument('--validate',action='store_true')
    parser.add_argument('--limit',type=int,default=8,
                        help='maximum matching records returned unless --full is used')
    args=parser.parse_args(argv)
    if args.limit < 1:
        parser.error('--limit must be positive')
    if args.enumerate_native:
        output=native_enumerations()
    elif args.techniques:
        rows=read_techniques()
        output=[row for row in rows if not args.query or
                all(term in json.dumps(row,ensure_ascii=False).casefold() for term in args.query.casefold().split())]
        terms=args.query.casefold().split()
        if args.verified:
            output = [r for r in output if r.get('validation') == 'powerpoint-case-passed']
        if args.id:
            output = [r for r in output if r['id'].casefold() == args.id.casefold()]
        if args.category:
            output = [r for r in output if r.get('category') == args.category]
        _rank(output, terms)
    else:
        rows=read_catalog()
        if args.validate:
            read_techniques()
            output={'valid':True,'count':len(rows),'implementation_status':dict(Counter(row['implementation_status'] for row in rows)),
                    'note':'Capability count is a requirements inventory, not a supported-function count.'}
        else:
            output=query(rows,text=args.query,category=args.category,status=args.status,identity=args.id,
                         verified=args.verified, allow_alias=not (args.full or args.exact))
    if isinstance(output, list) and not args.full:
        if not output and args.query and not (args.verified or args.id or args.exact):
            eligible = [row for row in rows
                        if (not args.category or row.get('category') == args.category)
                        and (not args.status or row.get('implementation_status') == args.status)
                        and row.get('implementation_status') != 'planned']
            output = suggest(eligible, args.query)
        terms = args.query.casefold().split()
        output = [_summary(row, terms) for row in output[:args.limit]]
    print(json.dumps(output, ensure_ascii=False, indent=2 if args.full else None))


if __name__=='__main__':
    main()
