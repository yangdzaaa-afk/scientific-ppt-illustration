# SPDX-License-Identifier: MIT
"""A bounded literal subset of the legacy Athena wire grammar, never Perl/Python evaluation."""
import re
from athena_stored import SIG,ID,number,unique

# Flat metadata values are common; nested literal metadata (titles, detectors) is discarded,
# but its braces and quote boundaries are still parsed so it cannot masquerade as a scalar key.
TOK=re.compile(r"""\s*(=>|[()\[\]{},]|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|undef\b|[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)""")
def specs(body):
    if len(body)>196608:raise ValueError('Legacy metadata exceeds supported size')
    tokens=[];pos=0;body=body.strip()
    while pos<len(body):
        m=TOK.match(body,pos)
        if not m or len(tokens)>16000:raise ValueError('Unsupported nonliteral Athena metadata; re-save as JSON in Athena')
        tokens.append(m[1]);pos=m.end()
    def seq(i,close,depth):
        if depth>12:raise ValueError('Nested Athena metadata exceeds limit')
        out=[];want=True
        while i<len(tokens):
            t=tokens[i];i+=1
            if t==close:return out,i
            if want:
                if t in ('[','(','{'):
                    _,i=seq(i,{'[':']','(':')','{':'}'}[t],depth+1);out.append(None)
                elif t.startswith("'"):out.append(re.sub(r"\\(['\\])",r'\1',t[1:-1]))
                elif t.startswith('"'):
                    value=t[1:-1]
                    # Only a top-level, literal source locator may be discarded. It does not
                    # identify the stored arrays and must not be decoded, read or reported.
                    if (depth==0 and len(out)%2==1 and out[-1]=='source'
                            and re.fullmatch(r'[A-Za-z]:\\[^"<>|?*:$@\x00-\x1f]{1,1024}',value)):
                        out.append(None)
                    else:
                        if re.search(r'[\\$@]',value):raise ValueError('Unsupported escaped/interpolated legacy metadata')
                        out.append(value)
                elif t=='undef':out.append(None)
                elif t not in (']','}',')',',','=>'):out.append(t)
                else:raise ValueError('Unexpected Athena metadata delimiter')
                want=False
            elif t not in (',','=>'):raise ValueError('Invalid Athena metadata separators')
            else:want=True
        raise ValueError('Unterminated Athena metadata')
    if not tokens or tokens[0]!='(':raise ValueError('Missing Athena argument list')
    values,end=seq(1,')',0)
    if end!=len(tokens) or len(values)%2 or not all(isinstance(v,str) for v in values[::2]):raise ValueError('Invalid Athena argument pairs')
    return unique(zip(values[::2],values[1::2]))
def records(text):
    if text.count('\n')>100000:raise ValueError('Excessive legacy project line count')
    lines=text.splitlines()
    if not lines or not SIG.match(lines[0]):raise ValueError('Not a supported Athena project')
    groups=[];seen=set();group=None;g={};loc={}
    for line_no,raw in enumerate(lines[1:],2):
        line=raw.strip()
        if not line or line.startswith('#'):continue
        if re.fullmatch(r'\[record\](?:\s*#.*)?',line):
            if group is None:raise ValueError('Unbound Athena record terminator')
            groups.append((group,g,loc));group=None;g={};loc={};continue
        m=re.fullmatch(r"\$old_group\s*=\s*'("+ID+r")'\s*;",line)
        if m:
            group_id=m[1]
            if group is not None or group_id in seen or len(seen)>=128:raise ValueError('Duplicate, unclosed or excessive Athena group')
            group=group_id;seen.add(group);continue
        if group is None and (line=='1;' or re.fullmatch(r'@journal\s*=\s*\(.*\);',line)):continue
        m=re.fullmatch(r'@(args|x|y|i0|signal|stddev)\s*=\s*(\(.*\))\s*;',line)
        if m and group is not None:
            key,body=m.groups()
            if key in g:raise ValueError('Duplicate stored array or metadata')
            if key=='args':g[key]=specs(body)
            else:
                if body.count(',')>=100000:raise ValueError('Too many stored values')
                items=body[1:-1].split(',')
                values=[]
                for it in items:
                    it=it.strip()
                    if it and it[:1] in ("'",'"') and it[-1:]==it[:1]:it=it[1:-1]
                    values.append(number(it))
                g[key]=values;loc[key]='record '+str(len(groups)+1)+', line '+str(line_no)+', @'+key
            continue
        # XDI dictionary is not used to label or reconstruct arrays. Do not evaluate it.
        if group is not None and re.fullmatch(r'\$xdi\s*=\s*\{.*\};',line):continue
        raise ValueError(f'Unsupported Athena legacy record at line {line_no}; save a JSON project or export the chosen stored columns')
    if group is not None or not groups:raise ValueError('Incomplete or empty Athena project')
    return groups
