# SPDX-License-Identifier: MIT
"""Translate one explicitly named, saved native group; no regrouping or rerouting."""
from hashlib import sha256
from pathlib import Path
import re



# Whole-group movement in page units only. Capture literals, never pick a
# group from its displayed label or infer displacement from a screenshot.
_Q = r'(?:“([^”\r\n]{1,128})”|"([^"\r\n]{1,128})")'
_NUM = r'\d{1,4}(?:\.\d{1,5})?'
_UNIT = r'(?:pt|磅|mm|毫米)'
_G = r'(?:原生)?(?:组合|组)'
_AXIS = r'(?:向|往)?([左右上下])(?:平移|移动|移)\s*('+_NUM+r')\s*('+_UNIT+')'
_HEAD = re.compile(r'\s*(?:请)?(?:在(?:刚才复刻的|已保存的?|现有的?)?\s*(?:PPTX?|PowerPoint)\s*)?(?:只)?(?:把|将)?\s*第\s*([1-9]\d{0,3})\s*(?:张幻灯片|页)(?:中|的)?\s*[，,]?\s*(?:只)?(?:把|将)?(?:名称为|名为|语义ID为)?\s*(?:'+_G+r'\s*'+_Q+'|'+_Q+r'(?:的)?(?:整个)?'+_G+r')\s*(?:整体)?',re.I)
_BOTH = re.compile(_AXIS+r'\s*(?:[、，,]|和|并)\s*'+_AXIS,re.I)
_ANNOTATION = re.compile(r'[（(]\s*dx\s*=\s*([+-]?'+_NUM+r')\s*('+_UNIT+r')\s*[,，]\s*dy\s*=\s*([+-]?'+_NUM+r')\s*('+_UNIT+r')(?:\s*[；;]\s*对应逻辑坐标\s*([+-]?'+_NUM+r')\s*px\s*[、，,]\s*([+-]?'+_NUM+r')\s*px)?\s*[)）]',re.I)

def requested_vector(text):
    if len(text)>2048:return None
    veto=re.match(r'\s*(?:请)?(?:先)?(?:不要|不用|不必|禁止)\s*',text)
    if veto:text=text[veto.end():]
    from route_support import unquoted_text
    head=_HEAD.match(text)
    if not head:return None
    page,*names=head.groups(); name=next(n for n in names if n is not None)
    tail=text[head.end():].strip(); masked=unquoted_text(tail)
    if len(re.findall(r'[左右上下](?:平移|移动|移)',masked))<2:return None
    # Reserve this explicitly scoped form even if it has conflicting values or
    # an extra action; do not let separate --operations authorize a subset.
    issue={'issue':'Require one named group, one horizontal and one vertical displacement in pt/mm, consistent repetitions and no additional edits'}
    if veto:return issue
    from fractions import Fraction
    m=_BOTH.match(tail)
    if not m:return issue
    scale=lambda n,u: Fraction(n)*(12700 if u.lower() in ('pt','磅') else 36000)
    v={}
    for direction,num,unit in (m.groups()[:3],m.groups()[3:]):
        axis='x' if direction in '左右' else 'y'
        if axis in v or Fraction(num)==0:return issue
        v[axis]=scale(num,unit)*(-1 if direction in '左上' else 1)
    if any(round(value)==0 for value in v.values()):return issue
    tail=tail[m.end():].strip()
    if tail.startswith(('（','(')):
        note=_ANNOTATION.match(tail)
        if not note:return issue
        x,xu,y,yu,xp,yp=note.groups()
        if ((scale(x,xu),scale(y,yu))!=(v['x'],v['y']) or
            (xp and (Fraction(xp)*10160,Fraction(yp)*10160)!=(v['x'],v['y']))):return issue
        tail=tail[note.end():].strip()
    # Only allow complete preservation clauses; preserve punctuation inside
    # quoted group identifiers by splitting on the quote-masked text.
    result={'slide':int(page),'group':name,'move_mm':[float(v[k]/36000) for k in ('x','y')]}
    if tail and tail[0] not in '，,。；;.!！':return issue
    pos=0
    for sep in re.finditer(r'[，,。；;!！.]|$',unquoted_text(tail)):
        s=tail[pos:sep.start()].strip();pos=sep.end()
        if not s:continue
        if re.fullmatch(r'箭头(?:和|与)文字(?:一起|同步)(?:平移|移动)',s):result['arrow_label']=True;continue
        if re.fullmatch(r'(?:不拆散|不拆组|不缩放|不改色)(?:、(?:不拆散|不拆组|不缩放|不改色))*|(?:其他|其余)(?:所有)?(?:对象|内容)(?:全部)?(?:保持)?(?:不变|不动)',s):continue
        keep=re.fullmatch(r'(?:保持)?(?:([A-Za-z0-9甲乙丙丁])\s*面板中(?:同名文字对应的)?)?'+_Q+_G+r'(?:以及其他对象)?(?:全部)?(?:保持)?(?:不变|不动)',s)
        if not keep or 'fixed_group' in result:return issue
        panel,*names=keep.groups();fixed=next(n for n in names if n is not None)
        if panel:result["fixed_panel"]=panel
        if fixed==name:return issue
        result['fixed_group']=fixed
        if '同名文字对应的' in unquoted_text(s):result['same_label']=True
    return result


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
        if not match:return requested_vector(text)
    page, name, direction, raw = match.groups()
    axis = {'左': (-1, 0), '右': (1, 0), '上': (0, -1), '下': (0, 1)}[direction]
    return {'slide': int(page) if page else None, 'group': name,
            'move_mm': [k * float(raw) for k in axis]}


def _group_hits(index,name):
    hits = {node: row for key in ('name', 'semantic_id')
            for row, node in index.candidates({key: name})}
    # Native SVG imports already expose exact source IDs as "svg:<id>".
    # Users usually quote the actual author-supplied group ID, not our
    # prefix. Union candidates (never precedence or substring matching).
    if not name.startswith('svg:'):
        for svgrow,svgnode in index.candidates({'semantic_id':'svg:'+name}):
            if svgrow['group']:hits[svgnode]=svgrow
    return hits


def bind_saved_group(source, edit):
    from edit_native import N, _SlideIndex, _edit, _identity, _patch_input, _shape_text
    if edit.get('issue'):raise ValueError(edit['issue'])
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
            hits = _group_hits(index,edit['group'])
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
    if edit.get('fixed_group'):
        fixed=_group_hits(index,edit['fixed_group'])
        if len(fixed)!=1:raise ValueError('The explicitly fixed group must resolve uniquely on this slide')
        other,info=next(iter(fixed.items()))
        if (not info['group'] or len(index.ids[info['shape_id']])!=1 or other is node or
                other in node.iterancestors(group_tag) or node in other.iterancestors(group_tag)):
            raise ValueError('Moving and explicitly fixed native groups must be distinct and non-overlapping in the group hierarchy')
        if edit.get('fixed_panel'):
            # A panel qualifier cannot override (or contradict) the exact
            # group identifier. Do not guess panel membership from appearance.
            key=re.escape(edit['fixed_panel'])
            identities=[info['name'],*info.get('semantic_ids',()),*(a['name'] for a in info['parent_path'])]
            if not any(re.match(r'^(?:(?:Panel|面板)\s*)?'+key+r'(?:$|[ ._:/-])',v,re.I) for v in identities):
                raise ValueError('Protected panel qualifier is not corroborated by an authored group or ancestor name')
        if edit.get('same_label'):
            def labels(g):
                return [t for child,_ in index.entries if g in child.iterancestors(group_tag) and (t:=_shape_text(child))]
            a,b=labels(node),labels(other);shared=set(a)&set(b)
            if len(shared)!=1 or any(a.count(t)!=1 or b.count(t)!=1 for t in shared):raise ValueError('No unique shared native text label in the moving and fixed groups')
    if edit.get('arrow_label'):
        from reference_group_contract import verify_named
        verify_named(root,{'names':[row['name']],'separate_arrow_parts':True,'label_text':None})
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
    if edit.get('fixed_group'):
        target['verified_fixed_group']={'shape_id':info['shape_id'],'name':info['name']}
    if evidence is not None:
        target["authored_coordination"] = evidence
    return {'operations': [op], 'source_sha256': sha256(data).hexdigest(),
            'parameters': dict(edit), 'targets': [target], 'target_count': 1}
