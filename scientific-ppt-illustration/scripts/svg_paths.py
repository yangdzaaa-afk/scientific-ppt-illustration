# SPDX-License-Identifier: MIT
"""Strict, bounded SVG path-data conversion to absolute native path commands.

Supports SVG M/L/H/V/C/S/Q/T/A/Z (and relative forms). Elliptical arcs are
approximated by cubic segments with a configurable maximum angular span;
this is not a guaranteed screen-space error tolerance. Empty paths return ().
Malformed input is rejected in full rather than partially rendered.

Grammar and arc endpoint conversion follow:
https://www.w3.org/TR/SVG2/paths.html
https://www.w3.org/TR/SVG/implnote.html#ArcImplementationNotes
"""
from __future__ import annotations

from math import asin,atan2,ceil,cos,hypot,isfinite,pi,radians,sin,sqrt,tan
import re


COORDINATE_LIMIT=27273042316900/10160
MAX_INPUT_BYTES=1000000
MAX_COMMANDS=20000
_COMMANDS=frozenset('MmLlHhVvCcSsQqTtAaZz')
_NUMBER=re.compile(r'[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?')
_WSP=' \t\r\n\f'


def _bounded(value,label='coordinate'):
    if not isfinite(value) or abs(value)>COORDINATE_LIMIT:
        raise ValueError('SVG '+label+' exceeds finite coordinate range')
    return value


class _Scanner:
    def __init__(self,data):self.data=data;self.index=0

    def whitespace(self):
        start=self.index
        while self.index<len(self.data) and self.data[self.index] in _WSP:self.index+=1
        return self.index>start

    def separator(self,allow_comma,required=False):
        separated=self.whitespace()
        if self.index<len(self.data) and self.data[self.index]==',':
            if not allow_comma:raise ValueError('SVG unexpected leading comma')
            self.index+=1;self.whitespace();separated=True
        if required and not separated:raise ValueError('SVG arc rotation requires a separator before flags')

    def number(self,*,allow_comma=True,required_separator=False,flag=False):
        self.separator(allow_comma,required_separator)
        if flag:
            if self.index>=len(self.data) or self.data[self.index] not in '01':
                raise ValueError('SVG arc flags must be single 0 or 1 characters')
            value=int(self.data[self.index]);self.index+=1;return value
        match=_NUMBER.match(self.data,self.index)
        if match is None:raise ValueError('SVG path requires a number at offset '+str(self.index))
        literal=match.group();self.index=match.end()
        try:value=float(literal)
        except (ValueError,OverflowError) as error:raise ValueError('SVG invalid finite number') from error
        _bounded(value,'number')
        if value==0 and any(character in '123456789' for character in re.split('[eE]',literal)[0]):
            raise ValueError('SVG number underflows floating-point range')
        return value


def _arc(start,end,rx,ry,rotation,large,sweep,max_degrees):
    """Endpoint arcs to cubics; normalize before squaring to avoid overflow."""
    if start==end:return ()
    rx,ry=abs(rx),abs(ry)
    if rx==0 or ry==0:return (('L',*end),)
    phi=radians(rotation%360);cp,sp=cos(phi),sin(phi)
    dx,dy=(start[0]-end[0])/2,(start[1]-end[1])/2
    xp,yp=cp*dx+sp*dy,-sp*dx+cp*dy
    try:ux,uy=xp/rx,yp/ry
    except (OverflowError,ZeroDivisionError) as error:
        raise ValueError('SVG arc radius ratio exceeds numerical range') from error
    correction=hypot(ux,uy)
    if not isfinite(correction) or correction==0:
        raise ValueError('SVG arc endpoint/radius ratio exceeds numerical range')
    corrected=correction>1
    if corrected:
        rx=_bounded(rx*correction,'corrected arc radius');ry=_bounded(ry*correction,'corrected arc radius')
        ux,uy=xp/rx,yp/ry
    q=hypot(ux,uy)
    if not isfinite(q) or q==0:raise ValueError('SVG arc span is below numerical range')
    # Radius correction puts both endpoints exactly opposite in normalized
    # coordinates. Preserve that invariant rather than introducing a spurious
    # center offset from a rounded hypot just below one.
    q=1.0 if corrected else min(q,1.0)
    sign=-1 if large==sweep else 1
    radius_factor=sqrt(max(0.0,1-q*q))
    # Compute the normalized center directly. This avoids an overflowing
    # coefficient (sqrt(1-q*q)/q) for tiny but representable endpoint chords.
    cnx=sign*(uy/q)*radius_factor;cny=-sign*(ux/q)*radius_factor
    cx=cp*(rx*cnx)-sp*(ry*cny)+(start[0]+end[0])/2
    cy=sp*(rx*cnx)+cp*(ry*cny)+(start[1]+end[1])/2
    theta=atan2(uy-cny,ux-cnx)
    minor=2*asin(q);delta=(2*pi-minor if large else minor)*(1 if sweep else -1)
    # Avoid an extra segment when a nominal exact boundary is a few ulps above
    # its integer ratio (e.g. a quarter-circle divided into two 45-degree arcs).
    count=max(1,ceil(abs(delta)/radians(max_degrees)-1e-12))
    step=delta/count;alpha=4*tan(step/4)/3

    def point(angle):
        return (cx+rx*cp*cos(angle)-ry*sp*sin(angle),
                cy+rx*sp*cos(angle)+ry*cp*sin(angle))

    def derivative(angle):
        return (-rx*cp*sin(angle)-ry*sp*cos(angle),
                -rx*sp*sin(angle)+ry*cp*cos(angle))

    result=[];before=start
    for index in range(count):
        a,b=theta+index*step,theta+(index+1)*step
        after=end if index==count-1 else point(b)
        da,db=derivative(a),derivative(b)
        first=(before[0]+alpha*da[0],before[1]+alpha*da[1])
        second=(after[0]-alpha*db[0],after[1]-alpha*db[1])
        row=('C',*first,*second,*after)
        for value in row[1:]:_bounded(value,'arc control coordinate')
        result.append(row);before=after
    return tuple(result)


def parse_svg_path(d,*,max_commands=MAX_COMMANDS,arc_max_degrees=45):
    """Return immutable absolute Canvas M/L/C/Q/Z commands from SVG path data.

    ``max_commands`` (1..20000) bounds both parsed argument groups and emitted
    commands, including moveto/close. ``arc_max_degrees`` is in [1,90]. Numeric
    inputs and resulting coordinates are bounded to the native logical range.
    This function parses geometry only: no SVG XML, CSS, transforms or fill rule.
    """
    if not isinstance(d,str):raise ValueError('SVG path data must be text')
    if len(d)>MAX_INPUT_BYTES:raise ValueError('SVG path data exceeds 1 MB input budget')
    try:encoded_size=len(d.encode('utf-8'))
    except UnicodeError as error:raise ValueError('SVG path data must contain valid Unicode text') from error
    if encoded_size>MAX_INPUT_BYTES:
        raise ValueError('SVG path data exceeds 1 MB input budget')
    if isinstance(max_commands,bool) or not isinstance(max_commands,int) or not 1<=max_commands<=MAX_COMMANDS:
        raise ValueError('SVG max_commands must be an integer in [1,20000]')
    if (isinstance(arc_max_degrees,bool) or not isinstance(arc_max_degrees,(int,float)) or
            not 1<=arc_max_degrees<=90):
        raise ValueError('SVG arc_max_degrees must be in [1,90]')
    scanner=_Scanner(d);result=[];current=(0.0,0.0);subpath=None
    active=None;previous=None;cubic_control=None;quadratic_control=None;groups=0

    def emit(row):
        if len(result)>=max_commands:raise ValueError('SVG emitted command budget exceeded')
        for value in row[1:]:_bounded(value)
        result.append(tuple(row))

    while True:
        scanner.whitespace()
        if scanner.index==len(d):break
        char=d[scanner.index];explicit=char in _COMMANDS
        if explicit:
            active=char;scanner.index+=1
            if subpath is None and active not in 'Mm':raise ValueError('SVG path must begin with moveto')
            if active in 'Zz':
                groups+=1
                if groups>max_commands:raise ValueError('SVG parsed command budget exceeded')
                emit(('Z',));current=subpath;previous='Z';active=None
                cubic_control=quadratic_control=None
                continue
        elif active is None:
            raise ValueError('SVG path requires a command at offset '+str(scanner.index))
        groups+=1
        if groups>max_commands:raise ValueError('SVG parsed command budget exceeded')
        op=active.upper();relative=active.islower()
        # First argument after an explicit command cannot begin with a comma.
        first=True
        def number(*,flag=False,required_separator=False):
            nonlocal first
            value=scanner.number(allow_comma=not (explicit and first),flag=flag,
                                 required_separator=required_separator)
            first=False;return value
        def pair():
            x,y=number(),number()
            return (_bounded(x+current[0]),_bounded(y+current[1])) if relative else (x,y)
        if op in ('M','L'):
            end=pair();emit((op,*end));current=end
            if op=='M':subpath=end;active='l' if relative else 'L'
        elif op=='H':
            x=number();end=(_bounded(x+current[0]) if relative else x,current[1])
            emit(('L',*end));current=end
        elif op=='V':
            y=number();end=(current[0],_bounded(y+current[1]) if relative else y)
            emit(('L',*end));current=end
        elif op=='C':
            a,b,end=pair(),pair(),pair();emit(('C',*a,*b,*end));current=end;cubic_control=b
        elif op=='S':
            a=tuple(_bounded(2*x-y) for x,y in zip(current,cubic_control)) if previous in ('C','S') else current
            b,end=pair(),pair();emit(('C',*a,*b,*end));current=end;cubic_control=b
        elif op=='Q':
            a,end=pair(),pair();emit(('Q',*a,*end));current=end;quadratic_control=a
        elif op=='T':
            a=tuple(_bounded(2*x-y) for x,y in zip(current,quadratic_control)) if previous in ('Q','T') else current
            end=pair();emit(('Q',*a,*end));current=end;quadratic_control=a
        elif op=='A':
            rx,ry,rotation=number(),number(),number()
            large=number(flag=True,required_separator=True);sweep=number(flag=True)
            end=pair()
            for row in _arc(current,end,rx,ry,rotation,large,sweep,arc_max_degrees):emit(row)
            current=end
        else:raise ValueError('SVG unsupported path command')
        if op not in ('C','S'):cubic_control=None
        if op not in ('Q','T'):quadratic_control=None
        previous=op
    return tuple(result)
