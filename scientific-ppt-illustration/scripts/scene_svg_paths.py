# SPDX-License-Identifier: MIT
"""SVG path-data geometry adapter; external SVG documents are not imported.

The optional six-value matrix transforms geometry only. Scene styles and their
own inherited uniform scale retain the existing compiler semantics.
"""
from math import isfinite, ulp


def literal_minimum_line(data, commands, axis, first, last, style):
    # One ULP triggers proof only. Read the original two absolute endpoints;
    # never infer an exact span from rounded relative/arc/control coordinates.
    span=abs(last-first)
    if (not 0<span<.1 or .1-span>max(ulp(first),ulp(last),ulp(.1)) or
        len(commands)!=2 or commands[1][0]!='L' or any(c in data for c in 'mlHhVvCcSsQqTtAaZz')):
        return False
    from drawingml import EMU_PER_LOGICAL_PX
    if (not isinstance(style.get('stroke'),str) or style.get('line_dash') is not None or
        round(style.get('line_width',0)*EMU_PER_LOGICAL_PX)<=0):return False
    from fractions import Fraction
    from svg_paths import _NUMBER
    tokens=_NUMBER.findall(data)
    if len(tokens)!=4 or any(len(t)>64 for t in tokens):return False
    # The ordinary parser already rejects nonzero underflow. Do not expand an
    # arbitrary exponent on a literal zero.
    u,v=(Fraction(t) if float(t) else 0 for t in tokens[axis::2])
    return abs(v-u)==Fraction(1,10)


def register_svg_path(registry,prepare_path):
    """Reuse the existing path preflight, precision checks and resource count."""
    def prepare(geometry,context):
        if (not isinstance(geometry,dict) or 'd' not in geometry or
                set(geometry)-{'d','matrix','arc_max_degrees','literal_translation_line'}):
            raise ValueError('svg_path geometry has unknown or missing fields')
        literal=geometry.get('literal_translation_line',False)
        if type(literal) is not bool:raise ValueError('literal_translation_line must be boolean')
        matrix=geometry.get('matrix',[1,0,0,1,0,0])
        if not isinstance(matrix,list) or len(matrix)!=6:
            raise ValueError('svg_path matrix must contain six numbers')
        a,b,c,d,e,f=(context.numeric(value) for value in matrix)
        determinant=a*d-b*c
        if not isfinite(determinant) or determinant==0:
            raise ValueError('svg_path matrix must be finite and invertible')
        from svg_paths import parse_svg_path
        commands=parse_svg_path(geometry['d'],arc_max_degrees=context.numeric(geometry.get('arc_max_degrees',45)))
        current=None;start=None;drawable=False
        for op,*values in commands:
            if op=='M':current=start=tuple(values)
            elif op=='Z':current=start
            else:
                drawable=drawable or any(tuple(values[index:index+2])!=current for index in range(0,len(values),2))
                current=tuple(values[-2:])
        if not drawable:raise ValueError('svg_path requires drawable geometry')
        transformed=[]
        for op,*values in commands:
            row=[op]
            for index in range(0,len(values),2):
                x,y=values[index:index+2]
                px,py=a*x+c*y+e,b*x+d*y+f
                if not isfinite(px) or not isfinite(py):raise ValueError('svg_path matrix output must remain finite')
                row.extend((px,py))
            transformed.append(row)
        prepared=prepare_path({'commands':transformed},context)
        for axis in (0,1):
            values=[v for row in prepared.payload for v in row[1+axis::2]]
            lo,hi=min(values),max(values)
            if 0<hi-lo<.1:
                # A persisted SVG provenance flag is not permission to bypass
                # the guard: check the active transform, literals and paint again.
                if (literal and (a,b,c,d)==(1,0,0,1) and context.scale==1 and
                    literal_minimum_line(geometry['d'],commands,axis,lo,hi,context.style or {})):
                    continue
                raise ValueError('svg_path nonzero extent is smaller than the Canvas .1 px path viewport')
        return prepared

    return registry.register('svg_path',prepare,
        lambda canvas,name,payload,style:canvas.path(name,list(payload),style['fill'],style['stroke'],style['line_width']))
