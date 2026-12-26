# SPDX-License-Identifier: MIT
"""Presentation-only receipt for a completed, unchanged entity-source scan."""
from collections import Counter, deque

_LIMIT = 8
_STATUSES = ("ambiguous", "pending", "unique")


def compact(report):
    """Keep all source fingerprints and counts, but not two copies of every evidence row."""
    sources, queues, overflow = [], {s: [] for s in _STATUSES}, []
    for index, src in enumerate(report["sources"], 1):
        counts = Counter()
        first = {s: deque() for s in _STATUSES}
        repeats = {s: deque() for s in _STATUSES}
        locations = {s: set() for s in _STATUSES}
        for ordinal, row in enumerate(src["candidates"], 1):
            status = row["status"]
            counts[status] += 1
            if status in first and len(first[status]) < _LIMIT:
                # Ambiguous contexts can contribute several rows at the same locus.
                # Prefer different evidence locations; retain repeats for genuinely small reports.
                locus = (tuple(sorted(row["object"].items())), row.get("label"))
                if locus not in locations[status]:
                    locations[status].add(locus)
                    first[status].append((index,ordinal,row))
                elif len(repeats[status]) < _LIMIT:
                    repeats[status].append((index,ordinal,row))
        sources.append({k:v for k,v in src.items() if k!="candidates"} |
                       {"index":index, "candidate_rows":sum(counts.values()), "by_status":dict(counts)})
        for status, buffered in first.items():
            if buffered:
                queues[status].append(buffered)
            if repeats[status]:overflow.append(repeats[status])
    # One row per source/status before taking a second. Put unresolved evidence first;
    # all exact counts are independent of sampling, even if sources outnumber examples.
    ordered = [q for s in _STATUSES for q in queues[s]]
    examples = []
    while len(examples)<_LIMIT and (any(ordered) or overflow):
        if not any(ordered):
            ordered, overflow = overflow, []
        for q in ordered:
            if not q or len(examples)==_LIMIT:
                continue
            index, ordinal, original = q.popleft()
            ex = {k:original[k] for k in ("status","entity","reason","label") if k in original}
            ex.update(source_index=index, candidate_row=ordinal)
            clipped = False
            def shorten(value, n):
                nonlocal clipped
                if isinstance(value,str) and len(value)>n:
                    clipped=True;return value[:n-1]+"…"
                return value
            for k,limit in (("matched_aliases",4),("candidates",6)):
                values=original.get(k,[])
                if len(values)>limit:clipped=True
                ex[k]=[shorten(v,100) for v in values[:limit]]
            ex["object"]={k:shorten(v,180) for k,v in original["object"].items()}
            ex["evidence"]=shorten(original.get("evidence"),180)
            for k in ("entity","label"):
                if k in ex:ex[k]=shorten(ex[k],100)
            if clipped:ex["fields_shortened"]=True
            examples.append(ex)
    total=report["summary"]["candidate_count"]
    return {"schema":"scientific-entity-source-brief-v1", "full_schema":report["schema"],
            "summary":dict(report["summary"]), "sources":sources, "examples":examples,
            "omitted_candidate_rows":total-len(examples), "automatic_confirmation":False,
            "details":"Counts are candidate rows, not confirmed samples or distinct locations. Omit --brief for the complete evidence and every candidate row."}
