# SPDX-License-Identifier: MIT
"""One explicitly raised/lowered numeric run within a named saved rich label."""
from copy import deepcopy
import re
from named_native_grouping import Q,PAGE,PREFIX

HELP='Name one slide and quoted label, the existing complete superscript/subscript numeral and its replacement. Do not combine another edit.'
BOUNDARY='Only the exact digits of one existing explicitly raised/lowered native run change. No inferred formula, format, geometry, linked data or leader edit; new glyphs may occupy different ink.'
NUM=r'[0-9]{1,8}'
ZH=re.compile(PREFIX+PAGE+r'(?:原生)?标签\s*('+Q+r')\s*(?:里|内|中)?(?:的)?\s*(?:现有|已有)?(上标|下标)(?:数字)?\s*(?:从|由)?\s*('+NUM+r')\s*(?:改为|改成|改回|换成)\s*('+NUM+r')(.*)')
EN=re.compile(r'(?:please\s+)?on\s+slide\s+([1-9]\d{0,3})\s*,\s*change\s+(?:only\s+)?(?:the\s+)?(superscript|subscript)\s+('+NUM+r')\s+in\s+(?:(?:the\s+)?label\s+)?('+Q+r')\s+(?:back\s+)?to\s+('+NUM+r')(.*)',re.I)
# Optional keep-clauses are finite *negative* scope. Never drop arbitrary text
# (another edit, conflicting protection, or an output/inspection request).
ZH_TERM=r'(?:原(?:来)?(?:的)?(?:文字)?格式|格式|引线|(?:正常|普通)(?:正文|文字|数字)?\s*[0-9]*|(?:其他|其它|其余)(?:对象|文字|内容|标签)|另一个标签|(?:上标|下标)\s*[0-9]+)'
EN_TERM=r'(?:(?:its |all |the )?(?:formatting|format|leader|other label)|(?:the )?normal(?:[- ]text)?(?: [0-9]+)?|(?:superscript|subscript) [0-9]+)'

def _keep(tail,level,old,zh):
    tail=tail.strip().rstrip('。.' if zh else '.').strip()
    if not tail:return True
    if tail[0] not in ',，.。':return False
    tail=tail[1:].strip()
    if not tail:return False
    if zh:
        for clause in re.split('[，,]',tail):
            m=re.fullmatch(r'(?:保留|保持)(.+)|(.+?)(?:保持)?不变',clause.strip())
            if not m:return False
            terms=re.split(r'和|与|及|、',m[1] or m[2])
            if not all(re.fullmatch(ZH_TERM,t.strip()) for t in terms):return False
            if any(re.fullmatch(('上标' if level=='superscript' else '下标')+r'\s*'+old,t.strip()) for t in terms):return False
    else:
        for clause in re.split(r'\s+and\s+(?=leave\b)',tail.lower()):
            m=re.fullmatch(r'(?:preserve|preserving|keep) (.+)|leave (.+) (?:untouched|unchanged)',clause)
            if not m:return False
            terms=re.split(r'\s*,\s*(?:and )?|\s+and\s+',m[1] or m[2])
            if not all(re.fullmatch(EN_TERM,t) for t in terms) or level+' '+old in terms:return False
    return True

def requested(text):
    if not isinstance(text,str) or len(text)>4096:return None
    if not ('上标' in text or '下标' in text or 'script' in text.lower()):return None
    # A *literal* whole-box replacement can contain quoted snippets resembling
    # our grammar. Mask the full outer literal, including other quote styles.
    mask=re.sub(r'“[^“”\r\n]*”|"[^"\r\n]*"','#',text)
    if not (re.search(r'标签\s*#\s*(?:里|内|中)?(?:的)?\s*(?:现有|已有)?(?:上标|下标)',mask)
            or re.search(r'\b(?:superscript|subscript)\s+[0-9]+\s+in\s+(?:(?:the\s+)?label\s+)?#',mask,re.I)):
        return None
    text=text.strip();m=ZH.fullmatch(text);zh=bool(m)
    if m:
        page,name,role,old,new,tail=m.groups();level='superscript' if role=='上标' else 'subscript'
    else:
        m=EN.fullmatch(text)
        if not m:return {'script_digit':{},'issue':HELP}
        page,level,old,name,new,tail=m.groups();level=level.lower()
    if not name[1:-1].strip() or old==new or not _keep(tail,level,old,zh):return {'script_digit':{},'issue':HELP}
    return {'slide':int(page),'label':name[1:-1],'script_digit':{'level':level,'old':old,'new':new}}


def bind(root,node,row,edit):
    from lxml import etree as E
    from edit_native import N,_identity,_metadata,_replace_runs
    d=edit['script_digit'];old,new,level=d['old'],d['new'],d['level']
    if (level not in ('superscript','subscript') or not all(isinstance(s,str) and re.fullmatch(NUM,s) for s in (old,new)) or old==new):
        raise ValueError(HELP)
    A='{'+N['a']+'}';body=node.find('p:txBody',N);box=node.find('p:nvSpPr/p:cNvSpPr',N)
    if (body is None or box is None or box.get('txBox') not in ('1','true') or node.find('p:nvSpPr/p:nvPr/p:ph',N) is not None
            or root.find('.//{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent') is not None):
        raise ValueError('Select one ordinary saved text box, not a placeholder or alternate representation')
    if root.find('p:timing',N) is not None or node.xpath('.//a:hlinkClick|.//a:hlinkMouseOver',namespaces=N):
        raise ValueError('Animated slide or linked label: do not change the saved text directly')
    from named_label_move import _guard_extensions
    _guard_extensions(node)
    for item in (node,*node.iterancestors('{'+N['p']+'}grpSp')):
        ident=_identity(item)
        if _metadata(ident).keys()-{'id','role'} or ident.getparent().xpath('.//*[@noTextEdit="1" or @noTextEdit="true" or @noSelect="1" or @noSelect="true"]'):
            raise ValueError('Locked or source-bound label: use its owner workflow')
    paras=body.findall('a:p',N)
    if len(paras)!=1 or body.xpath('.//a:fld|.//a:br|.//a:extLst|.//a:hlinkClick|.//a:hlinkMouseOver|.//a:defRPr[@baseline]',namespaces=N):
        raise ValueError('Cannot bind a literal digit in fields, inherited scripts, links or multiple paragraphs')
    runs=paras[0].findall('a:r',N)
    if not 2<=len(runs)<=64 or any(x.tag not in {A+'pPr',A+'endParaRPr',A+'r'} for x in paras[0]):
        raise ValueError('Requires one existing rich native label with separate ordinary runs')
    values=[];signs=[];bases=[]
    for r in runs:
        ts=r.findall('a:t',N);ps=r.findall('a:rPr',N)
        if len(ts)!=1 or ts[0].text is None or len(ps)>1 or any(x.tag not in {A+'t',A+'rPr'} for x in r):
            raise ValueError('Ambiguous saved rich-text run')
        raw=ps[0].get('baseline') if ps else None
        if raw is not None and not re.fullmatch(r'[+-]?[0-9]{1,8}',raw):
            raise ValueError('Unqualified saved script baseline')
        b=int(raw) if raw is not None else None
        if b is not None and abs(b)>100000:raise ValueError('Script baseline outside the qualified range')
        values.append(ts[0].text);bases.append(b);signs.append(None if b is None else (b>0)-(b<0))
    wanted=1 if level=='superscript' else -1
    hits=[i for i,v in enumerate(values) if v==old and signs[i]==wanted]
    if len(hits)!=1 or any(v==old and s is None for v,s in zip(values,signs)):
        raise ValueError('Expected one complete matching digit run with an explicit '+level+' baseline; do not guess an inherited, missing or duplicated digit')
    i=hits[0]
    if ((i and signs[i-1] in (None,wanted) and re.search(r'[0-9]$',values[i-1])) or
            (i+1<len(runs) and signs[i+1] in (None,wanted) and re.match(r'[0-9]',values[i+1]))):
        raise ValueError('The selected digits may continue across adjacent runs; no partial numeral edit')
    op={'slide':edit['slide'],'shape_id':row['shape_id'],'run':i+1,'text':new}
    # Only a:t may change; corroborate the real low-level implementation before publishing.
    candidate=deepcopy(node);_replace_runs(candidate,op);expected=deepcopy(node)
    expected.findall('p:txBody/a:p/a:r',N)[i].find('a:t',N).text=new
    if E.tostring(candidate,method='c14n')!=E.tostring(expected,method='c14n'):
        raise ValueError('Candidate would change more than the selected run text')
    return op,{'shape_id':row['shape_id'],'name':row['name'],'run':i+1,'run_count':len(runs),'baseline':bases[i],**d}
