# SPDX-License-Identifier: MIT
"""Source-bound replacement of one simple native text-box label, never inferred chemistry."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re


def group_literal(text):
    """Explicit parent + descendant object names, never a caption search or a page-wide first match."""
    if not isinstance(text,str) or len(text)>4096 or '组' not in text or '标签' not in text:return None
    from named_native_grouping import PAGE,PREFIX,Q
    # Mask quoted content before recognizing an edit verb; labels can contain instructions.
    masked=re.sub(r'“[^“”\r\n]*”|"[^"\r\n]*"','~',text)
    noun=r'(?:原生)?(?:组合|组)'
    inside=r'\s*(?:里|内|中)(?:的)?\s*(?:原生)?标签\s*'
    if not re.search(noun+r'\s*(?:~\s*)?'+inside,masked) or not re.search(r'(?:文字|文本)\s*(?:改为|改成|设为|换成)',masked):return None
    quoted=r'(?:“[^“”"\r\n]{1,256}”|"[^"\r\n]{1,256}")'
    tail=r'\s*(?:的)?(?:文字|文本)\s*(?:改为|改成|设为|换成)\s*('+quoted+r')(?:[，,]\s*(?:保留原格式|保持原格式不变|其余不变|其他不变))?[。.]?\s*'
    for owner in (r'('+Q+r')\s*'+noun,noun+r'\s*('+Q+r')'):
        m=re.fullmatch(PREFIX+PAGE+owner+inside+'('+Q+')'+tail,text)
        if m:return dict(slide=int(m[1]),within_group=m[2][1:-1],label=m[3][1:-1],text=m[4][1:-1])
    return {'within_group':None,'issue':'只指定一页、一组和组内一个带引号原名的标签，以及一次完整的文字替换。'}


def group_request(text):
    from scoped_label_position import requested as position
    return position(text) or group_literal(text)


def requested_edit(text):
    from saved_slide_title import requested as saved_title
    scoped=saved_title(text) or group_request(text)
    if scoped:return scoped
    # Consume the entire instruction. A literal label needs quoted new text;
    # native scripts require their own explicit intent and finite braced input.
    prefix=r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:第([1-9]\d{0,3})页(?:的)?)?\s*'
    ident=r'(?:[“"]([^”"\r\n]{1,128})[”"])?'
    verb=r'\s*(?:改为|改成|设为|换成)\s*'
    quoted=r'(?:“([^“”\r\n]{1,256})”|"([^"\r\n]{1,256})")'
    plain=re.fullmatch(prefix+r'标签\s*'+ident+r'\s*(?:的)?(?:文字|文本)'+verb+quoted+
                       r'(?:[，,]\s*(?:保留原格式|保持原格式不变))?[。.]?\s*',text)
    if plain:
        pg,name,curved,ascii_=plain.groups()
        return {'slide':int(pg) if pg else None,'label':name,'text':curved if curved is not None else ascii_}
    formula=re.fullmatch(prefix+r'(?:标签\s*)?'+ident+r'\s*(?:的公式)?'+verb+r'([^，,。\s]{1,256})\s*[，,]\s*使用原生上下标[。.]?\s*',text)
    if formula:
        pg,name,markup=formula.groups()
        return {'slide':int(pg) if pg else None,'label':name,'formula':markup}
    # The visible old wording must be explicit: never treat a missing object name
    # as a request to search text, nor interpret this as a substring replacement.
    current=re.fullmatch(prefix+r'(?:文字|内容)(?:为|是)'+quoted+r'的(?:原生)?文本框'+verb+quoted+
                         r'(?:[，,]\s*(?:保留原格式|其他不变|其余不变))?[。.]?\s*',text)
    if current:
        pg,old_c,old_a,new_c,new_a=current.groups()
        return {'slide':int(pg) if pg else None,'text_equals':old_c or old_a,'text':new_c or new_a}
    from named_script_digit import requested as script_digit
    run=script_digit(text)
    if run:return run
    from named_label_move import requested_move
    return requested_move(text,prefix)


def _explicit_formula(markup):
    # Keep author-supplied normal glyphs, including Greek and the Unicode minus,
    # exactly as written. An explicit marker can only follow a visible base.
    # Only two additional authored symbols: an isolated transition-state
    # double dagger in an explicit superscript; a literal prime attached to a
    # base letter (e.g. G′_{gel}), not an ASCII quote or a second baseline.
    letters='A-Za-zΑ-Ωα-ωϕϑµ'
    ordinary=rf'[{letters}0-9()+−-]'
    base=rf'(?:[{letters}]′|{ordinary})'
    script=rf'(?:[_^]\{{{ordinary}+\}}|\^\{{‡\}})'
    if not re.fullmatch(base+'+(?:'+script+base+'*)+',markup):
        raise ValueError('Use explicit base text and complete _{sub}/^{sup} markers; no inferred chemistry, Unicode-script conversion or nested markup')


def _literal_periodic_source_label(node, text):
    """Recognize the intact, single-run periodic display, not arbitrary markup."""
    from edit_native import N, _identity, _metadata
    from periodic_structure import PeriodicStructure
    md=_metadata(_identity(node)); site=md.get('source_site'); cell=md.get('cell')
    if (md.get('role')!='atom_label' or not isinstance(site,dict)
            or not re.fullmatch('[0-9a-f]{64}',str(md.get('source_sha256','')))
            or not isinstance(cell,list) or len(cell)!=3 or any(type(i) is not int for i in cell)):
        return False
    ident=site.get('identity');occ=site.get('occupancy')
    if (not isinstance(ident,str) or ident!=md.get('periodic_site') or
            not any(v in ident for v in ('_{','^{')) or type(occ) not in (int,float)):
        return False
    parent=node.getparent()
    if parent is None or parent.tag!='{'+N['p']+'}grpSp':return False
    owner=_metadata(_identity(parent)); record=owner.get('periodic_structure')
    if owner.get('role')!='periodic_structure' or owner.get('periodic_protocol')!=1:return False
    try: structure=PeriodicStructure.from_record(record)
    except (ValueError,TypeError):return False
    if (structure.source_format not in ('cif1-p1','cif1-expanded') or
            structure.source_sha256!=md['source_sha256'] or site not in record['sites']):return False
    expected=f"{site.get('element')}:{ident} occ={occ:g} [{','.join(map(str,cell))}]"
    if 'label_callout' not in md:return text==expected
    seq,rank=md['label_callout'],md.get('front_to_back_rank')
    if type(seq) is not int or type(rank) is not int:return False
    name=f"{_identity(parent).get('name')} / site label leader {seq}"
    guides=[_metadata(_identity(s)) for s in parent.findall('p:sp',N) if _identity(s).get('name')==name]
    if len(guides)!=1 or guides[0].get('role')!='periodic_site_label_leader' or guides[0].get('source_sha256')!=md['source_sha256']:return False
    members=guides[0].get('front_to_back')
    if not isinstance(members,list) or not 1<=rank<=len(members)<=24:return False
    member=members[rank-1]
    if not isinstance(member,dict) or (member.get('site'),member.get('cell'),member.get('front_to_back_rank'))!=(ident,cell,rank):return False
    if len(members)>1:
        tag='near' if rank==1 else 'far' if rank==len(members) else 'depth'
        expected+=f'  [{tag} {rank}/{len(members)}]'
    return text==expected


def _preflight(node,op,field):
    from lxml import etree as E
    from edit_native import N,_replace_runs
    from native_scripts import has_scripts,scientific_segments
    A='{'+N['a']+'}'
    box=node.find('p:nvSpPr/p:cNvSpPr',N)
    body=node.find('p:txBody',N)
    if box is None or box.get('txBox') not in ('true','1') or body is None or node.find('p:nvSpPr/p:nvPr/p:ph',N) is not None:
        raise ValueError('Choose a native text box, not a placeholder, chart, grouped graphic or shape caption')
    if node.xpath('.//a:hlinkClick|.//a:hlinkMouseOver',namespaces=N):
        raise ValueError('A hyperlinked label requires a reviewed run-specific edit')
    paras=body.findall('a:p',N)
    if len(paras)!=1 or any(el.tag not in {A+'bodyPr',A+'lstStyle',A+'p'} for el in body):
        raise ValueError('Whole-label replacement requires one ordinary paragraph')
    para=paras[0];runs=para.findall('a:r',N)
    if (not 1<=len(runs)<=32 or any(el.tag not in {A+'pPr',A+'endParaRPr',A+'r'} for el in para)
            or (field=='text' and len(runs)!=1)):
        raise ValueError('Mixed runs, breaks, fields or structured text: retain the author’s work and inspect individual runs')
    source_runs=[];rp_nodes=[]
    for r in runs:
        ts=r.findall('a:t',N);rps=r.findall('a:rPr',N);rp=rps[0] if rps else None
        if (len(ts)!=1 or not ts[0].text or not ts[0].text.strip() or len(rps)>1 or r.attrib or
                any(el.tag not in {A+'t',A+'rPr'} for el in r) or len(ts[0]) or has_scripts(ts[0].text)
                or (any(s in ts[0].text for s in ('_{','^{'))
                    and not (field=='text' and len(runs)==1 and _literal_periodic_source_label(node,ts[0].text)))):
            raise ValueError('Existing scientific scripts, run metadata or structured text require a reviewed run-specific edit')
        if rp is not None:rp_nodes.append(rp)
        source_runs.append((ts[0].text,rp.get('baseline') if rp is not None else None))
    if sum(len(t) for t,_ in source_runs)>256:
        raise ValueError('Whole-label edits are limited to 256 existing glyphs; inspect a long text box separately')
    if field=='formula':
        # Duplicating a font-style node for each new scientific run is safe
        # only for ordinary fonts/paint; never duplicate relationship-bearing
        # rich content or arbitrary extensions in a whole-formula conversion.
        simple={'latin','ea','cs','sym','noFill','solidFill'}
        if any(c.tag not in {A+name for name in simple} for rp in rp_nodes for c in rp):
            raise ValueError('Advanced run styling cannot be duplicated safely; retain the original and edit a reviewed run')
    if (any(el not in rp_nodes for el in body.xpath('.//*[@baseline]'))
            or body.xpath('.//a:extLst',namespaces=N) or any(base not in (None,'-25000','30000') for _,base in source_runs)
            or source_runs[0][1] is not None):
        raise ValueError('Unrecognized or inherited text baselines/metadata; preserve them for a run-specific edit')
    canonical=lambda x:E.tostring(x,method='c14n')
    if len(runs)>1:
        # A request to replace a whole formula is not permission to flatten a
        # rich label. Recover only actual glyphs and the two supported native
        # levels. The reconstructed *old* formula must round-trip to exactly
        # this entire existing shape tree with its original run styles.
        if not any(base for _,base in source_runs):
            raise ValueError('Multiple ordinary runs are not a verified native formula')
        old_markup=''.join(t if base is None else ('_{' if base=='-25000' else '^{')+t+'}' for t,base in source_runs)
        _explicit_formula(old_markup)
        matching=deepcopy(node);_replace_runs(matching,{**op,'formula':old_markup})
        if canonical(matching)!=canonical(deepcopy(node)):
            raise ValueError('Existing formula has hand-modified or noncanonical runs; preserve them')
    original=''.join(t for t,_ in source_runs);desired=op[field]
    if not desired.strip() or len(desired)>256 or any(ord(c)<32 or 127<=ord(c)<160 or c in ('\u2028','\u2029') for c in desired):
        raise ValueError('The replacement must be explicit, nonempty single-line text (at most 256 characters)')
    if field=='formula':_explicit_formula(desired)
    elif has_scripts(desired) or any(s in desired for s in ('_{','^{')):
        raise ValueError('Script notation is not a plain-label edit; specify explicit native superscript/subscript formatting')
    # Call the actual low-level writer on a detached node, then independently
    # verify each glyph, original style template and all untouched XML. E.g.
    # normalize_runs may otherwise interpret a literal V_RHE behind the scenes.
    before=deepcopy(node);candidate=deepcopy(node);_replace_runs(candidate,op)
    old_runs=before.findall('p:txBody/a:p/a:r',N);old=old_runs[0];out=candidate.findall('p:txBody/a:p/a:r',N)
    segs=list(scientific_segments(desired)) if field=='formula' else [(desired,None)]
    if len(segs)!=len(out) or not 1<=len(segs)<=32:
        raise ValueError('The requested text cannot be represented as declared without changing or normalizing other runs')
    preview=[]
    for (value,base),each in zip(segs,out):
        expected=deepcopy(old);expected.find('a:t',N).text=value
        if base:
            rp=expected.find('a:rPr',N)
            if rp is None:rp=E.Element(A+'rPr');expected.insert(0,rp)
            rp.set('baseline',str(base))
        if canonical(deepcopy(each))!=canonical(expected):
            raise ValueError('Native candidate would alter literal glyphs or selected text styling')
        preview.append({'text':value,'baseline':base or 0})
    parent=out[0].getparent();idx=parent.index(out[0]);parent[idx:idx+len(out)]=[deepcopy(r) for r in old_runs]
    if canonical(candidate)!=canonical(before):raise ValueError('Native edit would change non-target content')
    return original,preview,[{'text':v,'baseline':int(b) if b else 0} for v,b in source_runs]


def bind_saved_label(source,edit):
    from edit_native import N,_patch_input,_SlideIndex,_local,_identity
    if edit.get('issue'):raise ValueError(edit['issue'])
    by_text='text_equals' in edit
    if by_text and (not edit.get('slide') or set(edit)-{'named_slide_title'}!={'slide','text_equals','text'}):
        raise ValueError('Specify one slide, complete current label text and one literal replacement')
    if not by_text and (not edit.get('slide') or not edit.get('label')):
        raise ValueError('Specify one explicit slide and one quoted native label name or semantic ID')
    page=edit['slide'];name=edit['text_equals'] if by_text else edit['label'];data=Path(source).read_bytes()
    parts,pages=_patch_input(data,[{'slide':page}]);_,_,root=pages[0]
    group_scope=None
    hits={}
    try:
        idx=_SlideIndex(root)
        if 'within_group' in edit:
            if set(edit) not in ({'slide','within_group','label','text'},{'slide','within_group','label','move_mm'}):
                raise ValueError('One group-member label edit required')
            from scoped_shape_fill import resolve
            row,node,group_scope=resolve(idx,root,edit['within_group'],name)
            hits[node]=row
        else:
            for key in (('text_equals',) if by_text else ('name','semantic_id')):
                for row,node in idx.candidates({key:name}):hits[node]=row
    except TypeError as err:
        raise ValueError('Invalid shape identity or missing native coordinates') from err
    if len(hits)!=1:
        if by_text:raise ValueError('Need one unique complete current text on the selected slide; no partial or first match')
        raise ValueError('No unique native label name/semantic ID on the selected slide')
    node,row=next(iter(hits.items()))
    if row['type']!='sp' or len(idx.ids[row['shape_id']])!=1:
        raise ValueError('Unique native text box required; target is not an unambiguous shape')
    if root.get('show','1') not in ('1','true') or any(
            _identity(n).get('hidden','0') not in ('0','false') for n in (node,*node.iterancestors())
            if _local(n) in ('sp','grpSp') and _identity(n) is not None):
        raise ValueError('Hidden label, group or slide; no visible label was bound')
    if 'named_slide_title' in edit:
        from saved_slide_title import check_role
        if not by_text or edit['named_slide_title'] is not True:raise ValueError('An exact saved title selector is required')
        check_role(root,node)
    if 'script_digit' in edit:
        from named_script_digit import bind
        op,target=bind(root,node,row,edit)
        return {'operations':[op],'source_sha256':sha256(data).hexdigest(),'parameters':dict(edit),
                'target_count':1,'targets':[target]}
    key='name' if row['name']==name else 'semantic_id'
    if 'move_mm' in edit:
        from named_label_move import preflight_label_move
        op=({'slide':page,'move_connected':[{'select':{key:name},'delta_mm':edit['move_mm']}]}
            if edit.get('follow_leader') else {'slide':page,key:name,'move_mm':edit['move_mm']})
        if group_scope:op={'slide':page,'shape_id':row['shape_id'],'move_mm':edit['move_mm']}
        target=preflight_label_move(root,node,row,idx,parts,op,scoped=bool(group_scope))
        if group_scope:target['scope']=group_scope
        target.update(shape_id=row['shape_id'],name=row['name'],semantic_id=row.get('semantic_id'))
        return {'operations':[op],'source_sha256':sha256(data).hexdigest(),'parameters':dict(edit),
                'target_count':1,'targets':[target]}
    field='formula' if 'formula' in edit else 'text'
    if by_text or group_scope:
        # No authority to change a source-bound identity/description by visible
        # text alone. Keep the authored name and every other semantic binding.
        from edit_native import _metadata
        owners=[n for n in (node,*node.iterancestors()) if _local(n) in ('sp','grpSp')]
        if any(v not in ('0','false') for n in owners for v in
               n.xpath('./p:nvSpPr/p:cNvSpPr/a:spLocks/@noTextEdit | '
                       './p:nvSpPr/p:cNvSpPr/a:spLocks/@noSelect | '
                       './p:nvGrpSpPr/p:cNvGrpSpPr/a:grpSpLocks/@noSelect',namespaces=N)):
            raise ValueError('Locked label: preserve the lock and inspect the actual source object')
        if any(_metadata(_identity(n)) or _identity(n).get('descr') for n in owners):
            if any(_metadata(_identity(n)).get('scene_id') for n in owners):
                raise ValueError('Source-described scene label: use the matching original Scene IR and baseline PPTX with scene_workflow; inspect the exact scene ID and keep the native edit guard')
            raise ValueError('Source-described label: inspect the actual named source object and its owner workflow')
        current=row['text']
        if current==edit['text']:raise ValueError('The requested text is already present')
        op={'slide':page,'shape_id':row['shape_id'],'text_equals':current,'text':edit['text']}
    else:
        op={'slide':page,key:name,field:edit[field]}
    old,preview,previous_runs=_preflight(node,op,field)
    return {'operations':[op],'source_sha256':sha256(data).hexdigest(),'parameters':dict(edit),'target_count':1,
            'targets':[{'shape_id':row['shape_id'],'name':row['name'],'semantic_id':row.get('semantic_id'),
                        **({'scope':group_scope} if group_scope else {}),
                        'format':'authored native scripts' if field=='formula' else 'literal single run',
                        'previous_text':old,'previous_runs':previous_runs,'proposed_runs':preview}]}
