# SPDX-License-Identifier: MIT
"""Query the maintained capability/technique catalog without loading every reference."""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from cli_runtime import configure_utf8_output
from scientific_entities import REGISTRY

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {'implemented', 'partial', 'workflow', 'planned', 'experimental'}

_STRONG_RECONSTRUCTION_TERMS = (
    '按参考图', '照着这张图', '照着参考图', '图片转可编辑', '参考图复刻', '拆成可编辑',
    '参考图重建', '科研图复刻', '可拆分编辑', '可编辑科研图', '原生 ppt 对象',
    '可编辑科研机理图', '图片转成可编辑', '整张图片转成可编辑', '整图转可编辑',
    '不要只放图片', '拆分成文字', '重建成 ppt',
    '重绘文章图稿', '重绘文章图表', '重绘文章图标',
    '根据附件ppt重绘', '参考附件ppt',
)


# Kept here so catalog discovery and primary routing obey the same restrictions.
_NEGATION = r"(?:不需要|不要|不用|不能|无需|禁止|别|不)"
_REDRAW = r"(?:重绘|重画|重新绘制|复刻|重建|复原|还原)"
_REFERENCE = r"(?:附件(?:中|里)?(?:的)?(?:参考图|图片|图稿|图)|参考图|这张图)"
_FORBIDDEN = {
    "reference_figure_reconstruction": (
        _NEGATION + r"(?:再)?(?:(?:按|照着?|根据|把)?(?:" + _REFERENCE + r"|附件|图))?" + _REDRAW
        + "|" + _NEGATION + r"(?:按|照着?|根据)" + _REFERENCE
    ),
    "image_placement": _NEGATION + r"(?:再)?(?:插入图片|整页图片|把图片放到ppt|把整页变成图片)",
    "localized_style_edit": _NEGATION + r"(?:修改|改|换|重新配)(?:任何|所有)?(?:原子|基底|分子)?(?:颜色|色)",
    "figure_local_revision": _NEGATION + r"(?:修改|改动|改|碰|动)(?:figure|图稿|图版|图[0-9])",
    "origin_curve_analysis": _NEGATION + r"(?:用|使用|打开|启动)?origin",
    "scientific_data_plot": _NEGATION + r"(?:用|使用|打开|启动)?origin",
    "figure_reflow": _NEGATION + r"(?:重排|重新排列|重新排版|改变布局)|保持原布局",
    "paper_linked_revision": (
        _NEGATION + r"(?:同步|联动|(?:更新|修改|改|碰|动)(?:正文|si|补充材料))"
        r"|(?:正文|si|补充材料)" + _NEGATION + r"(?:动|改|同步|更新)|(?:仅|只)修改图稿"
    ),
    "chemdraw_revision": _NEGATION + r"(?:改|修改|动|用|使用|打开)?chemdraw|chemdraw" + _NEGATION + r"(?:改|动)",
    "vesta_batch_si": _NEGATION + r"(?:用|使用|打开|启动)?vesta",
    "research_talk": _NEGATION + r"(?:做|制作|生成)?(?:文献|学术|组会|答辩|开题)?汇报",
}


def route_constraints(compact):
    return {route: hits for route, pattern in _FORBIDDEN.items()
            if (hits := re.findall(pattern, compact))}


def origin_pie_request(compact, blocked):
    return ("scientific_data_plot" not in blocked and "origin" in compact
            and any(word in compact for word in ("饼图", "饼状图", "piechart"))
            and not re.search(_NEGATION + r"(?:再)?(?:重绘|重画|重新绘制)", compact)
            and not re.search(_NEGATION + r"(?:再)?(?:画|绘制|用|做|重绘)(?:立体|3d)?饼", compact))


def route_task(text, *, _blocked=None):
    """Return a deterministic top-level route for high-risk PPT requests.

    Strong phrases deliberately route before broad capability search. This
    prevents a generic image-placement helper from silently satisfying a
    request for an editable reconstruction.
    """
    source = unicodedata.normalize('NFKC', str(text or '')).casefold()
    compact = re.sub(r'\s+', '', source)
    blocked = route_constraints(compact) if _blocked is None else _blocked
    reconstruction_negated = 'reference_figure_reconstruction' in blocked
    matched = []
    for phrase in _STRONG_RECONSTRUCTION_TERMS:
        normalized = phrase.casefold()
        if normalized in source or normalized.replace(' ', '') in compact:
            matched.append(phrase)
    if "pptskill" in compact and any(t in compact for t in ("这个图", "这张图", "参考图", "复刻")):
        matched.append("pptskill")
    if re.search(_REFERENCE + _REDRAW + "|" + _REDRAW + r"(?:这份|这张)?" + _REFERENCE
                 + r"|(?:按|照着?|根据)附件复刻|把图" + _REDRAW + r"成可编辑", compact):
        matched.append("reference-redraw")
    if (not origin_pie_request(compact, blocked)
            and any(word in compact for word in ("重绘", "重新组织", "整理"))
            and any(word in compact for word in ("文章", "图稿", "图表", "图标"))
            and any(word in compact for word in ("附件", "参考", "ppt", "pptx", "论文", "文章"))):
        matched.append("article-figure-rebuild")
    if matched and not reconstruction_negated and "图表目录" not in compact:
        return {
            'route': 'reference_figure_reconstruction',
            'entry': 'scripts/reference_reconstruction.py',
            'required_mode': 'native_or_hybrid',
            'forbid_full_slide_picture': True,
            'matched_terms': list(dict.fromkeys(matched)),
            'review_required': True,
            'doc': 'references/figure-reconstruction.md',
            'check': 'Compare panel-specific geometry, material, arrows, labels and legend in exported preview',
            'secondary_routes': ['scripts/paper_series.py', 'scripts/evidence_layout.py'],
        }
    if 'image_placement' not in blocked and any(term in source or term.replace(' ', '') in compact
           for term in ('把图片放到ppt', '插入图片', '整页图片', 'image placement')):
        return {
            'route': 'image_placement',
            'entry': 'scripts/graphical_abstract.py',
            'required_mode': 'rendered_allowed',
            'forbid_full_slide_picture': False,
            'matched_terms': ['image placement'],
            'review_required': False,
        }
    if reconstruction_negated:
        return {
            'route': 'scientific_ppt_illustration',
            'entry': 'scripts/query_capabilities.py',
            'required_mode': 'task_dependent',
            'forbid_full_slide_picture': False,
            'matched_terms': ['negated-reconstruction'],
            'review_required': False,
            'negated_route': 'reference_figure_reconstruction',
        }
    return {
        'route': 'scientific_ppt_illustration',
        'entry': 'scripts/query_capabilities.py',
        'required_mode': 'task_dependent',
        'forbid_full_slide_picture': False,
        'matched_terms': [],
        'review_required': False,
    }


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
            with candidate.open(encoding='utf-8') as stream:
                # Windows may report creation time via stat and change time
                # via fstat. Track each clock against its own API only.
                named = os.stat(candidate)
                opened = os.fstat(stream.fileno())
                stamp = _stat_stamp(named)
                handle_stamp = _stat_stamp(opened)
                if not os.path.samestat(named, opened) or stamp[:2] != handle_stamp[:2]:
                    raise ValueError('PowerPoint evidence changed during validation; retry: ' + relative)
                proof = json.load(stream)
                if _stat_stamp(os.fstat(stream.fileno())) != handle_stamp:
                    raise ValueError('PowerPoint evidence changed during validation; retry: ' + relative)
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise ValueError('Invalid PowerPoint evidence JSON: '+identity) from error
        proofs[relative] = (proof.get('cases') if isinstance(proof, dict) else None, stamp)
    cases, _stamp = proofs[relative]
    if not isinstance(cases, dict):
        raise ValueError('PowerPoint evidence must contain a cases mapping: '+identity)
    for case_id in selected:
        case = cases.get(case_id)
        if not isinstance(case, dict):
            raise ValueError('Missing PowerPoint evidence case: '+identity+' / '+case_id)
        for stage in ('render', 'visual_inspection', 'save_reopen'):
            if case.get(stage) != 'pass':
                raise ValueError('PowerPoint evidence stage is not pass: '+identity+' / '+case_id+' / '+stage)


def _check_reference(root, relative, listings):
    """Resolve each directory once per read. Explicitly resolve aliases and links."""
    path = root / relative
    key = str(path.parent)
    if key not in listings:
        parent = path.parent.resolve()
        if not parent.is_relative_to(root) or not parent.is_dir():
            raise ValueError('Missing or out-of-package reference: ' + relative)
        with os.scandir(parent) as entries:
            listings[key] = {e.name for e in entries
                                     if e.is_file(follow_symlinks=False) and not e.is_symlink()}
    if path.name not in listings[key]:
        candidate = path.resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise ValueError('Missing or out-of-package reference: ' + relative)


def _read_catalog_uncached(root, catalog_bytes):
    root = Path(root).resolve()
    checked, proofs, listings = set(), {}, {}
    data = json.loads(catalog_bytes.decode('utf-8'))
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
        cues = record.get("workflow_cues", [])
        if not isinstance(cues, list):
            raise ValueError("Expected a list of workflow cues for " + identity)
        for cue in cues:
            if (not isinstance(cue, dict) or cue.keys() - {"all", "entry", "command", "doc"}
                    or not isinstance(cue.get("all"), list) or not cue["all"]
                    or any(not isinstance(group, list) or not group or any(
                        not isinstance(word, str) or not word.strip() for word in group
                    ) for group in cue["all"])):
                raise ValueError("Invalid workflow cue for " + identity)
            for key in ("entry", "doc"):
                if key in cue and cue[key].partition(":")[0] not in record["implementation"]:
                    raise ValueError("Workflow cue must reference a registered file for " + identity)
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
                _check_reference(root, relative, listings)
                checked.add(relative)
    return records, {root / key: stamp for key, (_, stamp) in proofs.items()}


# Catalog validation checks source/document references and parses cited evidence.
# Results are cached per package root and re-checked with
# cheap os.stat fingerprints, so a warm lookup avoids reparsing the catalog
# while any changed, deleted or relocated reference forces full validation.
@dataclass(frozen=True)
class _Snapshot:
    catalog_stamp: tuple
    files: tuple
    records: list
    digest: str
    generation: object


_VALIDATION_CACHE: dict[str, _Snapshot] = {}
_CACHE_LIMIT = 8


def _stat_stamp(info):
    return (info.st_mtime_ns, info.st_size, info.st_ctime_ns, info.st_ino)


def _fingerprint(path):
    return _stat_stamp(os.stat(path))


def _resource_stamp(path, observed):
    if path not in observed:
        return _fingerprint(path)
    try:
        current = _fingerprint(path)
    except OSError as exc:
        raise ValueError('PowerPoint evidence changed during validation; retry: ' + str(path)) from exc
    if current != observed[path]:
        raise ValueError('PowerPoint evidence changed during validation; retry: ' + str(path))
    return current


def _catalog_digest(catalog):
    """Content digest of the catalog itself; guards against same-stat rewrites."""
    import hashlib

    return hashlib.sha256(Path(catalog).read_bytes()).hexdigest()


def _record_paths(records, root):
    """Absolute paths of every package file that validated these records."""
    found, seen = [], set()

    def add(relative):
        if not isinstance(relative, str) or not relative or relative in seen:
            return
        seen.add(relative)
        candidate = Path(relative)
        found.append(Path(candidate if candidate.is_absolute() else root / candidate))

    for row in records:
        for key in ("implementation", "examples"):
            for relative in row.get(key, ()) or ():
                add(relative)
        doc = row.get("doc")
        if doc is not None:
            add(doc)
        proofs = []
        if isinstance(row.get("evidence"), dict):
            proofs.append(row["evidence"])
        for item in row.get("additional_evidence", ()) or ():
            if isinstance(item, dict):
                proofs.append(item)
        for part in row.get("subcapabilities", ()) or ():
            if isinstance(part, dict) and isinstance(part.get("evidence"), dict):
                proofs.append(part["evidence"])
        for proof in proofs:
            add(proof.get("path"))
    return found


def _validated_snapshot(root, name, loader):
    """Keep the validated records private and invalidate all their dependents together."""
    root = Path(root).resolve()
    catalog = root / "assets" / (name + ".json")
    key = str(catalog)
    entry = _VALIDATION_CACHE.get(key)
    if entry is not None:
        try:
            if (_fingerprint(catalog) == entry.catalog_stamp
                    and all(_fingerprint(path) == stamp for path, stamp in entry.files)
                    and _catalog_digest(catalog) == entry.digest):
                return entry
        except OSError:
            pass
        _VALIDATION_CACHE.pop(key, None)

    # Hash the very bytes we parse. Reopening here could bind a later catalog's
    # digest to records validated from the earlier bytes.
    import hashlib
    stamp = _fingerprint(catalog)
    catalog_bytes = catalog.read_bytes()
    records, observed = loader(root, catalog_bytes)
    try:
        files = tuple((p, _resource_stamp(p, observed)) for p in _record_paths(records, root))
        if _fingerprint(catalog) != stamp:
            return _Snapshot((), (), records, "", object())
        entry = _Snapshot(stamp, files, records, hashlib.sha256(catalog_bytes).hexdigest(), object())
    except OSError:
        # A resource changed after validation. Do not cache this snapshot or reuse plans.
        return _Snapshot((), (), records, "", object())
    if len(_VALIDATION_CACHE) >= _CACHE_LIMIT:
        _VALIDATION_CACHE.pop(next(iter(_VALIDATION_CACHE)))
    _VALIDATION_CACHE[key] = entry
    return entry


def catalog_generation(root=ROOT, *, with_reader=False):
    """Check freshness now; optionally bind a lazy, isolated reader to that generation."""
    snapshot = _validated_snapshot(root, "capabilities", _read_catalog_uncached)
    if with_reader:
        return snapshot.generation, lambda: copy.deepcopy(snapshot.records)
    return snapshot.generation


def read_catalog(root=ROOT):
    """Read a validated catalog, isolated from other callers even for nested values."""
    return copy.deepcopy(_validated_snapshot(root, "capabilities", _read_catalog_uncached).records)


def read_techniques(root=ROOT):
    return copy.deepcopy(_validated_snapshot(root, "techniques", _read_techniques_uncached).records)


def _read_techniques_uncached(root, catalog_bytes):
    root = Path(root).resolve()
    proofs = {}
    records = json.loads(catalog_bytes.decode('utf-8'))['techniques']
    for record in records:
        doc = record.get('doc')
        if doc is not None:
            path = (root / doc).resolve()
            if not path.is_relative_to(root) or path.suffix != '.md' or not path.is_file():
                raise ValueError('Invalid technique documentation: '+record['id'])
        if record.get('validation') == 'powerpoint-case-passed':
            _validate_powerpoint_evidence(record, root, proofs)
    return records, {root / key: stamp for key, (_, stamp) in proofs.items()}


def _term_in(term, value):
    value = str(value).casefold()
    if term.isascii() and any(char.isalnum() for char in term):
        return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", value) is not None
    return term in value


def _route_score(row, route_hints):
    text = ' '.join(str(row.get(key, '')) for key in (
        'id', 'name', 'description', 'aliases', 'entry', 'command',
        'implementation', 'examples')).casefold()
    score = 0
    for hint in route_hints:
        groups = {
            'origin-analysis': ('origin', 'xps', 'curve', 'analysis'),
            'cross-document-figure-link': ('word', 'si', '联动', 'synchronize', 'document'),
            'vesta-batch-si': ('vesta', 'batch', 'si', '构型'),
            'native-local-edit': ('local', '局部', '原子', 'edit', '修改'),
        }.get(hint, ())
        score += sum(term in text for term in groups)
    return score


def _relevance(row, terms, entity_context=(), route_hints=()):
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
    alias = any(phrase == word.casefold() for word in row.get("aliases", []))
    searchable = ' '.join(str(row.get(key, '')) for key in (
        'id', 'name', 'category', 'description', 'aliases', 'entry',
        'command', 'implementation', 'limitations', 'examples', 'trigger',
        'subcapabilities')).casefold()
    entity_hits = sum(_term_in(entity, searchable) for entity in entity_context)
    return (phrase == name, phrase == identity, alias, _route_score(row, route_hints), entity_hits, matches, status + 10 * verified, verified)


def _rank(rows, terms, entity_context=(), route_hints=()):
    if terms:
        rows.sort(key=lambda r: r['id'])
        rows.sort(key=lambda r: _relevance(r, terms, entity_context, route_hints), reverse=True)
    return rows


def _summary(row, terms):
    """Return bounded pointers. Full limitations and evidence stay in --full."""
    fields = ('id', 'name', 'implementation_status', 'entry', 'validation', 'example', 'command',
              'matched_terms', 'matched_entities', 'route_hints', 'execution_boundary')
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


def _expanded_terms(text):
    """Return residual natural-language terms after recognizing entity aliases."""
    source = unicodedata.normalize("NFKC", text).casefold()
    residual = source
    found = []
    for alias in sorted(REGISTRY["aliases"], key=len, reverse=True):
        if not alias:
            continue
        if alias.isascii():
            match = re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", residual)
            if not match:
                continue
        elif alias not in residual:
            continue
        residual = residual.replace(alias, " ")
        found.append(REGISTRY["aliases"][alias].casefold())
    # Domain words are deliberately small and deterministic. They help a
    # compound request route to an existing capability when the user uses a
    # Chinese label that is absent from the catalog record itself.
    synonyms = {
        "分峰": "xps",
        "自由能": "free energy",
        "吸脱附": "bet",
        "小波": "wavelet",
        "电解池": "electrochemical cell",
        "构型": "adsorption structure",
        "组图": "multi-panel",
        "同步": "linked workflow",
        "替换": "local edit",
        "路径文字": "path text",
        "尺寸标注": "dimension annotation",
    }
    stopwords = {"用", "对", "把", "并", "和", "的", "做", "画", "帮", "我", "请", "并且", "the", "a", "an", "to", "with", "this", "that", "is", "are", "and", "for", "please", "only"}
    terms = [term for term in residual.split() if term not in stopwords and any(c.isalnum() for c in term)]
    for source_word, expanded in synonyms.items():
        if source_word in source:
            terms.extend(expanded.split())
    return list(dict.fromkeys(terms)), found


def _route_hints(text, top_route):
    source = unicodedata.normalize("NFKC", text).casefold()
    hints = []
    if "origin" in source and any(word in source for word in ("xps", "分峰", "curve", "曲线")):
        hints.append("origin-analysis")
    if (any(word in source for word in ("ppt", "figure", "图稿", "组图")) and
            any(word in source for word in ("word", "正文", "si", "同步", "替换"))) or \
            ("正文" in source and any(word in source for word in ("图", "替换", "更新"))):
        hints.append("cross-document-figure-link")
    if ("vesta" in source and any(word in source for word in ("batch", "批量", "si"))) or \
            ("构型" in source and "si" in source) or \
            (source[:1].isdigit() and "si" in source):
        hints.append("vesta-batch-si")
    if (any(word in source for word in ("替", "滻", "换")) and
            any(word in source for word in ("图", "ͼ", "figure")) and any(char.isdigit() for char in source)):
        hints.append("cross-document-figure-link")
    if any(word in source for word in ("local", "局部", "原子", "颜色", "改色")):
        hints.append("native-local-edit")
    if top_route['route'] == 'reference_figure_reconstruction':
        hints.append('reference-figure-reconstruction')
    return list(dict.fromkeys(hints))


def _workflows(records, text):
    """Require a match in each cue group. Do not conflate subjects with actions."""
    source = unicodedata.normalize("NFKC", text).casefold()
    compact = "".join(source.split())
    for row in records:
        if row.get("implementation_status") == "planned":
            continue
        for cue in row.get("workflow_cues", ()):
            matches = []
            for alternatives in cue["all"]:
                hit = next((word for word in alternatives if (
                    _term_in(word.casefold(), source) if word.isascii()
                    else "".join(word.casefold().split()) in compact
                )), None)
                if not hit:
                    break
                matches.append(hit)
            else:
                details = {k: v for k, v in cue.items() if k != "all"}
                yield dict(row, **details, matched_terms=list(dict.fromkeys(matches)))
                break


def _scoped_native_pointer(text):
    """Reuse executor intent checks: a native request must not recommend a VTK bitmap.

    This names a possible executable entry only. The unified brief still checks
    attachments/parameters; no query can certify acceptance or execute a plan.
    """
    if re.search(r"球棍|ball[- ]",text,re.I):
        from molecular_file_request import candidate,parse
        if candidate(text):
            try:parse(text)
            except ValueError:pass
            else:return ("C019","finite_molecule_file","references/ball-stick-scene.md",
                         "tests/test_molecular_file_request.py","scripts/molecular_file_request.py",
                         "明确单位的单记录 3D V2000 SDF/MOL 或单帧 XYZ + 原始 SHA 绑定键表；不猜键、不生成构象。")
    if "材质样" in text:
        from native_material_swatch import requested
        parsed = requested(text)
        if parsed and "issue" not in parsed:
            return ("C027", "native_material_swatch", "references/material-compiler.md",
                    "tests/test_native_material_swatch.py", "scripts/material_compiler.py",
                    "只绘制明确几何、基色和配方的独立示意样块；不是参考图重建或实测材质。")
    if re.search(r"场景|绘图方案|图形方案|scene|drawing plan", text, re.I):
        from authored_scene_input import requested
        if requested(text) is True:
            return ("C077", "authored_native_scene", "references/scene-compiler.md",
                    "tests/test_authored_scene_input.py", "scripts/scene_compiler.py",
                    "只按附件中的原生场景方案生成；须在统一入口绑定文件，不从图片推测结构。")
    return None


def query(records, *, text='', category=None, status=None, identity=None, verified=False, exact=False, _top_route=None):
    """Keep parent qualification and a matching child's evidence independent."""
    if text and not (category or status or identity or verified or exact):
        pointer = _scoped_native_pointer(text)
        if pointer:
            identity_, mode, doc, example, executor, boundary = pointer
            records = tuple(records)  # Also preserve a one-pass input if this catalog subset lacks the pointer.
            record = next((r for r in records if r["id"] == identity_ and r["implementation_status"] != "planned"), None)
            if record is not None:
                entry = "scripts/scientific_ppt.py"
                # Preserve catalog identity, status and validation. Restrict
                # this intent's *pointers* to the actionable native workflow.
                return [dict(record, intent_binding_mode=mode, entry=entry, doc=doc,
                             command='python scripts/scientific_ppt.py --brief --request "..."' +
                                     (" --source path/to/scene.json" if mode=="authored_native_scene" else
                                      (" --source path/to/structure.xyz --source path/to/bonds.json" if re.search(r"XYZ",text,re.I) else
                                       " --source path/to/structure.sdf" if re.search(r"(?<![a-z])(?:sdf|sdfile)(?![a-z])",text,re.I) else " --source path/to/structure.mol") if mode=="finite_molecule_file" else ""),
                             execution_boundary="仅为可执行入口；validation 是目录历史证据，不代表本请求已运行或通过桌面验收。",
                             examples=[example], implementation=[entry, executor, doc], limitations=boundary)]
    terms, entity_context = _expanded_terms(text)
    top_route = _top_route or route_task(text)
    route_hints = _route_hints(text, top_route)
    result=[]
    eligible=[]
    for row in records:
        parent_text=' '.join(str(row.get(key,'')) for key in
                             ('id','name','category','description','aliases','entry','command','implementation','limitations','examples','trigger')).casefold()
        parts=row.get('subcapabilities',[])
        searchable=parent_text+' '+str(parts).casefold()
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
        eligible.append((row, searchable))
        if not text.strip() or (terms and all(_term_in(term, searchable) for term in terms)):
            result.append(row)
    # Compound natural-language requests often distribute their words across
    # an analysis entry and a document-link entry. If strict matching finds no
    # record, return the strongest bounded partial matches with route hints.
    used_partial = False
    if (not result and (terms or entity_context) and not verified and not exact and
            category is None and status is None and identity is None):
        used_partial = True
        scored = []
        for row, searchable in eligible:
            hits = sum(_term_in(term, searchable) for term in terms)
            entity_hits = sum(_term_in(entity, searchable) for entity in entity_context)
            route_hits = _route_score(row, route_hints)
            if hits or entity_hits or route_hits:
                scored.append((hits + 2 * entity_hits + 3 * route_hits, row))
        scored.sort(key=lambda item: (-item[0], item[1]['id']))
        result = [row for score, row in scored[:3] if score > 0]
    ranked = _rank(result, terms, entity_context, route_hints if used_partial else ())
    unfiltered = not (verified or exact or category or status or identity)
    if unfiltered and text:
        # Prefer multi-part domain cues. Reuse the catalog's short aliases when a
        # broad fallback only matched a generic word such as "workflow".
        targeted = list(_workflows((r for r, _ in eligible), text))
        if not targeted and entity_context and not terms:
            targeted = [row.copy() for row, _ in eligible if row["id"] == "C125"]
        if not targeted and used_partial and not route_hints:
            targeted = suggest([r for r, _ in eligible if r.get("implementation_status") != "planned"], text)
        if targeted:
            if not used_partial:
                for row in targeted:
                    row.pop("matched_terms", None)
            priority = {r["id"] for r in targeted}
            ranked = (targeted + [r for r in ranked if r["id"] not in priority])[:3]
    if (top_route["route"] == "reference_figure_reconstruction" and
            not (verified or exact or category or status or identity)):
        # The dedicated reconstruction pipeline is the executable primary even
        # for explicit attachments. Keep C041 available as a complementary guide.
        compact_request = "".join(unicodedata.normalize("NFKC", text).casefold().split())
        if "参考附件" in compact_request or "附件ppt" in compact_request:
            preferred_ids = ["C128", "C041"]
        else:
            preferred_ids = ["C128"]
        if "article-figure-rebuild" in top_route.get("matched_terms", ()):
            preferred_ids += ["C118", "C124"]
        preferred = [r for r, _ in eligible if r["id"] in preferred_ids]
        preferred.sort(key=lambda r: preferred_ids.index(r["id"]))
        ranked = preferred + [r for r in ranked if r["id"] not in preferred_ids]
    if entity_context or used_partial or top_route['route'] != 'scientific_ppt_illustration':
        ranked = [dict(row) for row in ranked]
        for row in ranked:
            row.setdefault("matched_terms", list(dict.fromkeys([*terms, *entity_context]))[:12])
            row["matched_entities"] = entity_context
            row["route_hints"] = route_hints
            row['top_level_route'] = top_route['route']
            row['delivery_contract'] = top_route['required_mode']
    return ranked


def suggest(records, text):
    """Offer bounded workflow hints only when a complete keyword query misses."""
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
    return [item[2] for item in result[:3] if item[0]*2 >= result[0][0]]


# The strict query above carries the project's entity and workflow rules.  This
# bounded semantic fallback is only used by the unified entry and never changes
# exact or verified query semantics.
_DISCOVERY_CJK = re.compile(r'[\u3400-\u9fff]+')
_DISCOVERY_ASCII = re.compile(r'[a-z0-9][a-z0-9_.+/-]*')
_DISCOVERY_STOP = {
    '帮我', '请', '给我', '把', '将', '对', '从', '在', '中', '的', '和', '与', '以及',
    '并', '同时', '进行', '完成', '生成', '绘制', '画', '修改', '统一', '调整', '图',
    '图片', '图稿', '文件', '所有', '全部', '对应', '保持', '保留', '不变', '需要',
    '已有', '一下', '科学', '科研', '内容', '结果', '数据', '文章', '正文', '最新版',
}
_DISCOVERY_GENERIC = {'ppt', 'pptx', 'word', 'pdf', 'ole', 'si'}


def _discovery_units(value):
    source = unicodedata.normalize('NFKC', str(value)).casefold()
    units = set(_DISCOVERY_ASCII.findall(source))
    for chunk in _DISCOVERY_CJK.findall(source):
        if len(chunk) >= 2 and chunk not in _DISCOVERY_STOP:
            units.add(chunk)
        for width in (2, 3, 4):
            if len(chunk) >= width:
                units.update(chunk[i:i + width] for i in range(len(chunk) - width + 1))
    return {unit for unit in units if unit not in _DISCOVERY_STOP and len(unit) >= 2}


@lru_cache(maxsize=2048)
def _catalog_units(content):
    """Only index catalog strings. User requests and mutable rows are never cached."""
    return frozenset(_discovery_units(content))


def _discovery_fragments(row):
    return _catalog_units(' '.join(str(row.get(key, '')) for key in (
        'id', 'name', 'category', 'description', 'trigger', 'aliases',
        'implementation', 'examples', 'subcapabilities')))


def _semantic_candidates(records, text):
    request_units = _discovery_units(text)
    if not request_units:
        return []
    ranked = []
    for row in records:
        overlap = request_units & _discovery_fragments(row)
        meaningful = overlap - _DISCOVERY_GENERIC
        if not meaningful:
            continue
        aliases = [str(alias) for alias in row.get('aliases', [])]
        explicit = [alias for alias in aliases if _catalog_units(alias) & request_units]
        score = sum(min(8, len(unit)) for unit in meaningful) + 8 * len(explicit)
        if any(str(row.get('name', '')).casefold().find(unit) >= 0 for unit in request_units):
            score += 4
        score += {'implemented': 3, 'partial': 2, 'workflow': 1,
                  'experimental': 1, 'planned': -3}.get(row.get('implementation_status'), 0)
        if score <= 2 or row.get('implementation_status') == 'planned':
            continue
        matched = sorted(set(explicit) | meaningful, key=lambda item: (-len(item), item))[:6]
        ranked.append((score, row['id'], dict(row, matched_terms=matched,
                                              _discovery_score=score)))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    if not ranked:
        return []
    threshold = max(4, ranked[0][0] - 5)
    return [row for score, _, row in ranked if score >= threshold][:3]


def discover(records, text, *, category=None, status=None, identity=None, verified=False,
             prioritize_query=False, _top_route=None):
    """Combine the full query with bounded semantic candidates for first-pass routing."""
    strict = query(records, text=text, category=category, status=status,
                   identity=identity, verified=verified, _top_route=_top_route)
    if strict and strict[0].get("intent_binding_mode"):
        return strict  # Do not send an explicit native handoff back into raster-oriented fuzzy search.
    fuzzy = _semantic_candidates(records, text)
    if prioritize_query and not (category or status or identity or verified):
        # Keep cue-specific commands and order. Fuzzy fragments can add options
        # but must not displace a task-specific entry for the same capability.
        ids = {row["id"] for row in strict}
        return strict + [row for row in fuzzy if row["id"] not in ids]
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
    result.sort(key=lambda row: (row.get('_discovery_rank', 0),
                                _relevance(row, row.get('matched_terms', text.casefold().split())),
                                row['id']), reverse=True)
    for row in result:
        row.pop('_discovery_rank', None)
        row.pop('_discovery_score', None)
    return result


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
            output=query(rows,text=args.query,category=args.category,status=args.status,identity=args.id,verified=args.verified,exact=(args.exact or args.full))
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
