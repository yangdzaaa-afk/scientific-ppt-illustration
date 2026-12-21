# SPDX-License-Identifier: MIT
"""Query the maintained capability/technique catalog without loading every reference."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {'implemented', 'partial', 'workflow', 'planned', 'experimental'}


def _validate_powerpoint_evidence(record, root):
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
    candidate = (root/reference).resolve()
    if (reference.is_absolute() or reference.suffix.lower() != '.json' or
            not candidate.is_relative_to(root.resolve()) or not candidate.is_file()):
        raise ValueError('Missing or out-of-package PowerPoint evidence JSON: '+identity)
    try:
        proof = json.loads(candidate.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError('Invalid PowerPoint evidence JSON: '+identity) from error
    cases = proof.get('cases') if isinstance(proof, dict) else None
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
    root = Path(root)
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
            _validate_powerpoint_evidence(record, root)
        additional = record.get('additional_evidence', [])
        if not isinstance(additional, list):
            raise ValueError('Additional PowerPoint evidence must be a list: '+identity)
        for index, evidence in enumerate(additional):
            _validate_powerpoint_evidence(
                {'id':f'{identity} additional_evidence[{index}]', 'evidence':evidence}, root)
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
                _validate_powerpoint_evidence(part, root)
        for relative in record['implementation']+record['examples']:
            candidate = (root/relative).resolve()
            if not candidate.is_relative_to(root.resolve()) or not candidate.is_file():
                raise ValueError('Missing or out-of-package reference: '+relative)
    return records


def read_techniques(root=ROOT):
    root = Path(root)
    records = json.loads((root/'assets/techniques.json').read_text(encoding='utf-8'))['techniques']
    for record in records:
        if record.get('validation') == 'powerpoint-case-passed':
            _validate_powerpoint_evidence(record, root)
    return records


def query(records, *, text='', category=None, status=None, identity=None, verified=False):
    """Keep parent qualification and a matching child's evidence independent."""
    terms = text.casefold().split()
    result=[]
    for row in records:
        parent_text=' '.join(str(row.get(key,'')) for key in
                             ('id','name','category','description','aliases','implementation','limitations')).casefold()
        parts=row.get('subcapabilities',[])
        searchable=parent_text+' '+str(parts).casefold()
        if terms and not all(term in searchable for term in terms):
            continue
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
                       all(term in parent_text+' '+str(part).casefold() for term in terms)
                       for part in parts):
                continue
        result.append(row)
    return result


def native_enumerations():
    """Enumerate installed helpers, not an assertion about every Office build."""
    from drawingml import BEVEL_PRESETS,CAMERA_PRESETS,LIGHT_RIGS,MATERIAL_PRESETS
    from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
    return {'scope':'Installed python-pptx enum and package DrawingML allowlists; not exhaustive Office schema or rendering proof',
            'shapes':[{'name':item.name,'value':item.value} for item in MSO_AUTO_SHAPE_TYPE],
            'bevels':sorted(BEVEL_PRESETS),'cameras':sorted(CAMERA_PRESETS),
            'lights':sorted(LIGHT_RIGS),'materials':sorted(MATERIAL_PRESETS)}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query',default='')
    parser.add_argument('--category')
    parser.add_argument('--status',choices=sorted(STATUSES))
    parser.add_argument('--id')
    parser.add_argument('--verified',action='store_true')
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
        if not args.full:
            output=output[:args.limit]
    else:
        rows=read_catalog()
        if args.validate:
            read_techniques()
            output={'valid':True,'count':len(rows),'implementation_status':dict(Counter(row['implementation_status'] for row in rows)),
                    'note':'Capability count is a requirements inventory, not a supported-function count.'}
        else:
            output=query(rows,text=args.query,category=args.category,status=args.status,identity=args.id,verified=args.verified)
            if not args.full:
                output=[{key:row[key] for key in ('id','name','implementation_status','implementation','validation','limitations')} for row in output]
                output=output[:args.limit]
    print(json.dumps(output,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
