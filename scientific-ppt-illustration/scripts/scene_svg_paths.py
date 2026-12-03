# SPDX-License-Identifier: MIT
"""SVG path-data geometry adapter; external SVG documents are not imported.

The optional six-value matrix transforms geometry only. Scene styles and their
own inherited uniform scale retain the existing compiler semantics.
"""
from math import isfinite


def register_svg_path(registry,prepare_path):
    """Reuse the existing path preflight, precision checks and resource count."""
    def prepare(geometry,context):
        if (not isinstance(geometry,dict) or 'd' not in geometry or
                set(geometry)-{'d','matrix','arc_max_degrees'}):
            raise ValueError('svg_path geometry has unknown or missing fields')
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
        points=[row[index:index+2] for row in prepared.payload for index in range(1,len(row),2)]
        for axis in (0,1):
            extent=max(point[axis] for point in points)-min(point[axis] for point in points)
            if 0<extent<.1:
                raise ValueError('svg_path nonzero extent is smaller than the Canvas .1 px path viewport')
        return prepared

    return registry.register('svg_path',prepare,
        lambda canvas,name,payload,style:canvas.path(name,list(payload),style['fill'],style['stroke'],style['line_width']))
