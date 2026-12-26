# SPDX-License-Identifier: MIT
"""Translate one explicitly named, saved native group; no regrouping or rerouting."""
from hashlib import sha256
from pathlib import Path
import re


def requested_move(text):
    match = re.fullmatch(
        r'\s*(?:请)?(?:只)?(?:将|把)?\s*(?:第([1-9]\d{0,3})页(?:的)?)?\s*(?:原生)?(?:组|组合)\s*'
        r'(?:(?:名为|名称为|语义ID为)?\s*[“"]([^”"\n]{1,128})[”"])?\s*(?:整体)?'
        r'(?:向|往)([左右上下])(?:平移|移动)\s*(\d{1,4}(?:\.\d{1,5})?)\s*(?:mm|毫米)\s*[。.]?\s*',
        text, re.I)
    if not match:
        # A common saved-copy form: a single exact source group (including the
        # author's bare SVG ID), one translation and an unchanged-other-objects
        # guard. Do not partially execute read-only or compound requests.
        match=re.fullmatch(
            r'\s*(?:请)?(?:在(?:已保存的?)?\s*(?:PPTX?|PowerPoint)\s*副本中[，,]\s*)?(?:只)?(?:把|将)\s*'
            r'第\s*([1-9]\d{0,3})\s*页(?:的)?\s*([A-Za-z_][A-Za-z0-9_.:-]{0,127})\s*(?:组|组合)\s*'
            r'(?:整体)?(?:向|往)([左右上下])(?:平移|移动)\s*(\d{1,4}(?:\.\d{1,5})?)\s*(?:mm|毫米)'
            r'(?:[，,]\s*(?:其他|其余)(?:对象|内容)(?:保持)?不变)?\s*[。.]?\s*',text,re.I)
        if not match:return None
    page, name, direction, raw = match.groups()
    axis = {'左': (-1, 0), '右': (1, 0), '上': (0, -1), '下': (0, 1)}[direction]
    return {'slide': int(page) if page else None, 'group': name,
            'move_mm': [k * float(raw) for k in axis]}


def bind_saved_group(source, edit):
    from edit_native import N, _SlideIndex, _edit, _identity, _patch_input
    if not edit['slide'] or not edit['group']:
        raise ValueError('Specify a slide and one quoted native group name or semantic ID')
    if not any(edit['move_mm']):
        raise ValueError('Specify a nonzero translation in mm')
    data = Path(source).read_bytes()
    _, pages = _patch_input(data, [{'slide': edit['slide']}])
    root = pages[0][2]
    try:
        index = _SlideIndex(root)
        evidence = None
        if edit.get("coordination"):
            from coordination_group_move import select
            shape_id, evidence = select(data, edit)
            hits = {node: row for row, node in index.candidates({"shape_id": shape_id})}
        else:
            hits = {node: row for key in ('name', 'semantic_id')
                    for row, node in index.candidates({key: edit['group']})}
            # Native SVG imports already expose exact source IDs as "svg:<id>".
            # Users usually quote the actual author-supplied group ID, not our
            # prefix. Union candidates (never precedence or substring matching).
            if not edit['group'].startswith('svg:'):
                for svgrow,svgnode in index.candidates({'semantic_id':'svg:'+edit['group']}):
                    if svgrow['group']:hits[svgnode]=svgrow
    except TypeError as err:
        # A missing ID or position in a supplied file is not a CLI crash.
        raise ValueError('Invalid native group identity or coordinate transform') from err
    if len(hits) != 1:
        raise ValueError('No unique saved native group matches that name or semantic ID')
    node, row = next(iter(hits.items()))
    if not row['group'] or len(index.ids[row['shape_id']]) != 1:
        raise ValueError('A unique native group is required, not individual shapes or an image')
    if evidence is None and row.get("semantic_role") in ("coordination schematic", "coordination bridge"):
        from coordination_group_move import guard_bridges
        guard_bridges(root)  # an exact display name is not permission to sever a scientific bridge
    group_tag = '{' + N['p'] + '}grpSp'
    for g in (node, *node.iterancestors(group_tag)):
        ident = _identity(g)
        locks = g.find('p:nvGrpSpPr/p:cNvGrpSpPr/a:grpSpLocks', N)
        if (ident.get('hidden', '0') not in ('0', 'false') or
                (locks is not None and locks.get('noMove', '0') not in ('0', 'false'))):
            raise ValueError('Hidden or movement-locked group or ancestor; no move made')
    if root.get('show', '1') not in ('1', 'true'):
        raise ValueError('Hidden slide; no move made')
    members = [r for r,_ in index.entries if node in r.iterancestors(group_tag)]
    if not members:
        raise ValueError('Empty or unrecognized native group contents')
    ids = {str(row['shape_id']), *(_identity(r).get('id') for r in members)}
    if any(n.get('spid') in ids for n in root.findall('.//p:animMotion//p:spTgt', N)):
        raise ValueError('Group or descendant has a motion path; do not silently change animated geometry')
    offset = node.find('p:grpSpPr/a:xfrm/a:off', N)
    if offset is None or any(offset.get(k) is None for k in ('x', 'y')):
        raise ValueError('Missing native group offset')
    before = [int(offset.get(k)) for k in ('x', 'y')]
    op = {'slide': edit['slide'], 'shape_id': row['shape_id'], 'move_mm': edit['move_mm']}
    # root is parsed from saved bytes solely for binding. Keep ancestors and
    # connectors in place: a detached group alone cannot validate page-space motion.
    try:
        _edit(node, row, op)
    except (TypeError, OverflowError) as err:
        raise ValueError('Invalid native parent or group coordinate transform') from err
    after = [int(offset.get(k)) for k in ('x', 'y')]
    if before == after:
        raise ValueError('Requested distance rounds to zero in this group coordinate system')
    target = {'shape_id': row['shape_id'], 'name': row['name'], 'semantic_id': row.get('semantic_id'),
              'descendant_count': len(members), 'before_local_offset_emu': before,
              'after_local_offset_emu': after}
    if evidence is not None:
        target["authored_coordination"] = evidence
    return {'operations': [op], 'source_sha256': sha256(data).hexdigest(),
            'parameters': dict(edit), 'targets': [target], 'target_count': 1}
