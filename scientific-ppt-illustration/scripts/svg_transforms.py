# SPDX-License-Identifier: MIT
"""Finite SVG affine transforms and bounded root viewBox mapping.

Matrices are ``(a,b,c,d,e,f)`` with x'=a*x+c*y+e, y'=b*x+d*y+f.
Only meet/none viewports are supported; slice needs geometric clipping.
https://www.w3.org/TR/SVG2/coords.html#ComputingAViewportsTransform
Transform attribute lists use comma/whitespace separators as specified in
https://www.w3.org/TR/SVG11/coords.html#TransformAttribute
"""
from math import cos,hypot,isfinite,radians,sin,tan
import re


IDENTITY=(1.0,0.0,0.0,1.0,0.0,0.0)
COORDINATE_LIMIT=27273042316900/10160
_NUMBER=re.compile(r'[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?')
_NAME=re.compile(r'[A-Za-z]+')
_WSP=' \t\r\n\f'


def _number(value,label='number'):
    if isinstance(value,bool) or not isinstance(value,(int,float)):
        raise ValueError('SVG transform '+label+' must be finite numeric data')
    try:result=float(value)
    except (ValueError,OverflowError) as error:
        raise ValueError('SVG transform '+label+' exceeds numeric range') from error
    if not isfinite(result) or abs(result)>COORDINATE_LIMIT:
        raise ValueError('SVG transform '+label+' exceeds bounded numeric range')
    return result


def _matrix(value):
    if not isinstance(value,(tuple,list)) or len(value)!=6:
        raise ValueError('SVG transform matrix requires six numbers')
    result=tuple(_number(item,'matrix coefficient') for item in value)
    a,b,c,d,_,_=result
    determinant=a*d-b*c
    if not isfinite(determinant) or determinant==0:
        raise ValueError('SVG transform matrix must be invertible at numeric precision')
    return result


def multiply(left,right):
    """Return left @ right; the right matrix acts on points first."""
    a,b,c,d,e,f=_matrix(left);g,h,i,j,k,l=_matrix(right)
    return _matrix((a*g+c*h,b*g+d*h,a*i+c*j,b*i+d*j,a*k+c*l+e,b*k+d*l+f))


def _arguments(text):
    values=[];index=0
    while index<len(text) and text[index] in _WSP:index+=1
    if index==len(text):return ()
    while True:
        match=_NUMBER.match(text,index)
        if match is None:raise ValueError('SVG transform requires a number')
        literal=match.group();index=match.end()
        value=_number(float(literal))
        if value==0 and any(character in '123456789' for character in re.split('[eE]',literal)[0]):
            raise ValueError('SVG transform number underflows numeric range')
        values.append(value)
        if len(values)>6:raise ValueError('SVG transform has too many arguments')
        before=index
        while index<len(text) and text[index] in _WSP:index+=1
        separated=index>before
        if index==len(text):return tuple(values)
        if text[index]==',':
            index+=1
            while index<len(text) and text[index] in _WSP:index+=1
            if index==len(text) or text[index]==',':raise ValueError('SVG transform has a malformed comma')
        elif not separated:
            raise ValueError('SVG transform numbers require comma or whitespace separators')


def parse_transform(text):
    """Parse at most 64 SVG transform functions in 4096 characters.

    Supports matrix, translate, scale, rotate (including a pivot), skewX and
    skewY. Input lists accumulate by postmultiplication, as SVG requires.
    Empty/whitespace lists yield the identity. Singular transforms are refused.
    """
    if not isinstance(text,str) or len(text)>4096:
        raise ValueError('SVG transform list must be text within 4096 characters')
    result=IDENTITY;index=0;count=0
    while index<len(text) and text[index] in _WSP:index+=1
    if index==len(text):return result
    while True:
        match=_NAME.match(text,index)
        if match is None:raise ValueError('SVG transform requires a function name')
        name=match.group();index=match.end()
        while index<len(text) and text[index] in _WSP:index+=1
        if index==len(text) or text[index]!='(':raise ValueError('SVG transform requires parentheses')
        end=text.find(')',index+1)
        if end<0:raise ValueError('SVG transform has an unclosed function')
        values=_arguments(text[index+1:end]);index=end+1;count+=1
        if count>64:raise ValueError('SVG transform operation budget exceeded')
        if name=='matrix' and len(values)==6:matrix=values
        elif name=='translate' and len(values) in (1,2):
            matrix=(1,0,0,1,values[0],values[1] if len(values)==2 else 0)
        elif name=='scale' and len(values) in (1,2):
            matrix=(values[0],0,0,values[-1],0,0)
        elif name=='rotate' and len(values) in (1,3):
            angle=radians(values[0]%360);cp,sp=cos(angle),sin(angle)
            matrix=(cp,sp,-sp,cp,0,0)
            if len(values)==3:
                cx,cy=values[1:]
                matrix=multiply((1,0,0,1,cx,cy),multiply(matrix,(1,0,0,1,-cx,-cy)))
        elif name in ('skewX','skewY') and len(values)==1:
            slope=_number(tan(radians(values[0]%180)),'skew slope')
            matrix=(1,0,slope,1,0,0) if name=='skewX' else (1,slope,0,1,0,0)
        else:raise ValueError('SVG transform has an unsupported function or argument count')
        result=multiply(result,matrix)
        before=index
        while index<len(text) and text[index] in _WSP:index+=1
        separated=index>before
        if index==len(text):return result
        if text[index]==',':
            index+=1
            while index<len(text) and text[index] in _WSP:index+=1
            if index==len(text) or text[index]==',':raise ValueError('SVG transform has a malformed comma')
        elif not separated:
            raise ValueError('SVG transform functions require comma or whitespace separators')


def viewport_transform(viewbox,width,height,preserve='xMidYMid meet'):
    """Map a root viewBox into its width/height viewport without clipping.

    Supports the nine xMin/xMid/xMax and YMin/YMid/YMax meet alignments and
    ``none`` (optional ``meet``). Slice is rejected even with none so callers
    cannot accidentally request a clipping behavior which this module lacks.
    """
    if not isinstance(viewbox,(tuple,list)) or len(viewbox)!=4:
        raise ValueError('SVG viewBox requires four numbers')
    vx,vy,vw,vh=(_number(value,'viewBox value') for value in viewbox)
    width,height=_number(width,'viewport width'),_number(height,'viewport height')
    if min(vw,vh,width,height)<=0:raise ValueError('SVG viewBox and viewport sizes must be positive')
    if not isinstance(preserve,str) or len(preserve)>64:
        raise ValueError('SVG preserveAspectRatio must be bounded text')
    parts=re.split(r'[ \t\r\n\f]+',preserve.strip(_WSP))
    if not parts or len(parts)>2:raise ValueError('SVG preserveAspectRatio is unsupported')
    align=parts[0];mode=parts[1] if len(parts)==2 else 'meet'
    if mode!='meet':raise ValueError('SVG slice or other viewport mode is unsupported without clipping')
    sx,sy=width/vw,height/vh
    if align=='none':return _matrix((sx,0,0,sy,-vx*sx,-vy*sy))
    match=re.fullmatch(r'x(Min|Mid|Max)Y(Min|Mid|Max)',align)
    if match is None:raise ValueError('SVG preserveAspectRatio alignment is unsupported')
    scale=min(sx,sy);fractions={'Min':0,'Mid':.5,'Max':1}
    tx=-vx*scale+(width-vw*scale)*fractions[match.group(1)]
    ty=-vy*scale+(height-vh*scale)*fractions[match.group(2)]
    return _matrix((scale,0,0,scale,tx,ty))


def similarity_scale(matrix,*,allow_affine=False):
    """Return the scale of a rotation/reflection similarity, else reject.

    SVG strokes can be emitted with one width only for matrices whose columns
    have equal nonzero norms and are orthogonal within relative tolerance 1e-10.
    """
    a,b,c,d,_,_=_matrix(matrix)
    first,second=hypot(a,b),hypot(c,d)
    if first==0 or second==0:raise ValueError('SVG stroked transform is singular')
    if abs(first-second)>1e-10*max(first,second):
        if allow_affine:return None
        raise ValueError('SVG stroked transform must have uniform scale')
    if abs((a/first)*(c/second)+(b/first)*(d/second))>1e-10:
        if allow_affine:return None
        raise ValueError('SVG stroked transform cannot contain shear')
    return _number((first+second)/2,'similarity scale')
