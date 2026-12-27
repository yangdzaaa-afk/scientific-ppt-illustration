# SPDX-License-Identifier: MIT
"""Bind one static author palette. Not a stylesheet engine; never load a resource."""
import re

_IDENT = r'[A-Za-z_][A-Za-z0-9_-]{0,63}'
_RULE = re.compile(r'\s*\.('+_IDENT+r')\s*\{([^{}]*)\}', re.ASCII)
_NUMBER = r'(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)'
_VALUES = {
    'fill': r'(?:#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?|none)',
    'stroke': r'(?:#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?|none)',
    'stroke-width': _NUMBER+r'(?:px)?',
    'stroke-linecap': r'butt|round|square',
    'font-size': _NUMBER+r'px',
    'font-family': r'[A-Za-z][A-Za-z0-9-]*(?: [A-Za-z0-9-]+)*',
}
_TARGETS = {'g','rect','circle','ellipse','line','path','polygon','polyline','text'}
_SPACE=' \t\r\n'

def prepare(root, tag, check, max_elements):
    """Operate on the private parsed DOM; keep the original bytes/hash untouched."""
    sheets=[c for c in root if isinstance(c.tag,str) and tag(c)=='style']
    if not sheets:return {},None
    if len(sheets)!=1:raise ValueError('SVG palette requires exactly one local root stylesheet')
    sheet=sheets[0];check(sheet,'style',{'type'})
    raw=sheet.text or ''
    text=raw.strip(_SPACE)
    if (len(sheet) or sheet.get('type','text/css')!='text/css' or not text or not text.isascii()
            or len(raw)>8192 or any(ord(c)<32 and c not in _SPACE for c in text)):
        raise ValueError('SVG palette requires bounded plain text/css rules')
    rules={};i=0
    while i<len(text):
        match=_RULE.match(text,i)
        if not match or len(rules)>=32:raise ValueError('SVG palette permits only bounded single-class rules')
        name,body=match.groups();i=match.end()
        if name in rules:raise ValueError('SVG palette class must have a unique definition')
        props={}
        for field in body.split(';'):
            if not field.strip(_SPACE):continue
            key,sep,val=field.partition(':');key=key.strip(_SPACE);val=val.strip(_SPACE)
            if (not sep or key not in _VALUES or key in props or len(val)>96
                    or not re.fullmatch(_VALUES[key],val)
                    or (key=='font-size' and float(val[:-2])<=0)
                    or val.lower() in ('inherit','initial','unset','revert','revert-layer','default')):
                raise ValueError('Unsupported or duplicate SVG palette declaration: '+key[:64])
            props[key]=val
        if not props:raise ValueError('Empty SVG palette rule')
        rules[name]=props
    bound={};usage={k:0 for k in rules}
    for n,el in enumerate(root.iter(),1):
        if n>max_elements:raise ValueError('SVG element budget exceeded in author palette')
        if not isinstance(el.tag,str):continue
        kind=tag(el)
        if kind in ('defs','symbol','use') or (kind=='style' and el is not sheet):
            raise ValueError('SVG palette supports direct artwork, not definitions, instances or nested stylesheets')
        cls=el.get('class')
        if cls is None:continue
        cls=cls.strip(_SPACE)
        if cls not in rules or kind not in _TARGETS or not el.get('id','').strip():
            raise ValueError('SVG palette member needs one declared class and an explicit source object ID')
        # A class declaration outranks presentation attributes. Existing local
        # inline style still wins, through the ordinary SVG property resolver.
        del el.attrib['class']
        for key,val in rules[cls].items():
            fallback=el.get(key)
            if fallback is not None and not re.fullmatch(_VALUES[key],fallback.strip(_SPACE)):
                raise ValueError('Unsupported original presentation fallback for SVG palette member')
            el.set(key,val)
        bound[el]=cls;usage[cls]+=1
    if not all(usage.values()):raise ValueError('SVG palette has a class with no bound source object')
    root.remove(sheet)
    return bound,{'class_member_counts':usage,'source_members':len(bound),
                  'boundary':'Static per-object paint and type, not a live shared CSS class; use the original source ID for a local edit.'}
