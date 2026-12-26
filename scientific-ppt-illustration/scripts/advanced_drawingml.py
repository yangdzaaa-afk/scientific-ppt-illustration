# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Focused native geometry, strokes and simple effects for scientific drawings.

Canvas coordinates are logical pixels (90 px/in). Stroke widths and effect
lengths use points, angles use degrees, and opacity uses 0--100 percent.
These writers preserve editable DrawingML; actual Office appearance and the
adjustment-handle behavior must be checked in PowerPoint separately.

DrawingML sources (Microsoft Open XML SDK):
https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.customgeometry
https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.adjusthandlexy
https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.effectlist
"""
from collections.abc import Mapping

from drawingml import finite_numbers
from pptx_primitives import A, color as color_node, el, fill_node

EMU_PER_PT = 12700
CAPS = {'flat': 'flat', 'round': 'rnd', 'square': 'sq', 'rnd': 'rnd', 'sq': 'sq'}
JOINS = frozenset(('round', 'bevel', 'miter'))
DASHES = frozenset(('solid', 'dot', 'dash', 'lgDash', 'dashDot', 'lgDashDot',
                    'lgDashDotDot', 'sysDash', 'sysDot', 'sysDashDot', 'sysDashDotDot'))
COMPOUNDS = frozenset(('sng', 'dbl', 'thickThin', 'thinThick', 'tri'))
ENDS = frozenset(('none', 'triangle', 'stealth', 'diamond', 'oval', 'arrow'))
END_SIZES = frozenset(('sm', 'med', 'lg'))
# Thousandths of a percent of native stroke width. Bound the sequence and
# individual values to avoid an unbounded/visually useless dash declaration.
MAX_CUSTOM_DASH = 10_000_000  # 100 times the stroke width.


def _custom_dash_values(value):
    if (not isinstance(value, (list, tuple)) or len(value) not in (2, 4)
            or any(type(item) is not int or not 1 <= item <= MAX_CUSTOM_DASH
                   for item in value)):
        raise ValueError('custom line dash requires one or two positive integer dash/space pairs in [1,10000000]')
    # Rendering review: some Office-compatible renderers discard the third
    # dash and per-pair gaps. Accept the verified subset, rather than quietly
    # writing an XML-valid pattern that displays a different scientific mark.
    if len(value) == 4 and value[1] != value[3]:
        raise ValueError('custom line dash requires equal spaces in two-pair patterns')
    return tuple(value)


def _custom_dash_fill(color, line_width):
    fill = _checked_fill(color)
    if (line_width <= 0 or fill.tag != '{' + A + '}solidFill' or
            any(int(alpha.get('val')) <= 0 for alpha in fill.iter('{' + A + '}alpha'))):
        raise ValueError('custom line dash requires an explicit visible solid stroke and positive native line width')
    return fill


def _enum(value, allowed, label):
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f'Invalid {label}: {value!r}')
    return value


def _length(value, label):
    finite_numbers((value,), label)
    if not 0 <= value <= 27273042316900 / EMU_PER_PT:
        raise ValueError(f'{label} is outside the DrawingML positive-coordinate range')
    return round(value * EMU_PER_PT)


def _opacity(value, label):
    finite_numbers((value,), label)
    if not 0 <= value <= 100:
        raise ValueError(f'{label} must be in [0, 100]')
    return value


def _rgb(value):
    if not isinstance(value, str):
        raise ValueError('Color must be a six-digit RGB string')
    # The shared constructor validates the actual hexadecimal value.
    return color_node(value)


_THEME_FILL_NAMES = frozenset(('dk1', 'lt1', 'dk2', 'lt2', 'accent1', 'accent2', 'accent3',
                               'accent4', 'accent5', 'accent6', 'hlink', 'folHlink',
                               'tx1', 'bg1', 'tx2', 'bg2'))

def _checked_fill(value):
    """Validate Canvas/paint fill syntax before touching the destination."""
    if value is None:
        return fill_node(None)
    if isinstance(value, str):
        if value not in _THEME_FILL_NAMES:
            _rgb(value)
    elif isinstance(value, tuple):
        if len(value) != 2:
            raise ValueError('Color tuple must contain RGB and opacity')
        if value[0] not in _THEME_FILL_NAMES:
            _rgb(value[0])
        _opacity(value[1], 'color opacity')
    elif isinstance(value, dict):
        if set(value) - {'stops', 'angle', 'path', 'focus', 'world'}:
            raise ValueError('Unsupported gradient option')
        stops = value.get('stops')
        if not isinstance(stops, (list, tuple)) or len(stops) < 2:
            raise ValueError('Gradient needs at least two stops')
        for stop in stops:
            if not isinstance(stop, (list, tuple)) or len(stop) != 3:
                raise ValueError('Gradient stop must contain position, RGB and opacity')
            _opacity(stop[0], 'gradient position')
            if not (isinstance(stop[1], str) and stop[1] in _THEME_FILL_NAMES):
                _rgb(stop[1])
            _opacity(stop[2], 'gradient opacity')
        if 'world' in value:
            world = value['world']
            if not isinstance(world, dict) or not {'center'} <= set(world) or set(world) - {'center', 'radius', 'scale', 'rotation'}:
                raise ValueError('world gradient needs center and optional radius/scale/rotation')
            finite_numbers((*world['center'], world.get('radius', 1.0), *world.get('scale', (1.0, 1.0)),
                            world.get('rotation', 0.0)), 'world gradient')
            if len(world['center']) != 2 or world.get('radius', 1.0) <= 0 or min(world.get('scale', (1.0, 1.0))) <= 0:
                raise ValueError('world gradient center/scale must be 2D and radius positive')
        finite_numbers((value.get('angle', 0),), 'gradient angle')
        if 'path' in value:
            if value['path'] != 'circle':
                raise ValueError('Only the shared circular path gradient is supported')
            focus = value.get('focus')
            if not isinstance(focus, (list, tuple)) or len(focus) != 2:
                raise ValueError('Circular gradient needs a two-coordinate focus')
            finite_numbers(focus, 'gradient focus')
            if any(not 0 <= number <= 1 for number in focus):
                raise ValueError('Gradient focus must be in [0, 1]')
    else:
        raise ValueError('Unsupported fill value')
    return fill_node(value)


def _properties(shape):
    properties = shape._element.find('{http://schemas.openxmlformats.org/presentationml/2006/main}spPr')
    if properties is None:
        raise ValueError('Target must be a native shape or connector with spPr')
    return properties


def adjustable_frame(canvas, name, x, y, w, h, wall_fraction=.15,
                     fill='A7C4CC', stroke='526976'):
    """Create one hollow rectangle with a native XY wall-thickness handle.

    wall_fraction is 0.03--0.45 of the shorter side. Its guide ``wallAdj``
    remains in custGeom/avLst, with a constrained ahXY handle and four outer
    edge connection sites. Width/height changes re-evaluate the guide against
    DrawingML's ``ss`` (shortest side). This is a native adjustable contour,
    not a fixed freeform and not a general CAD constraint solver.

    Example: adjustable_frame(c, 'Cell / gasket', 80, 80, 240, 160, .12)
    """
    finite_numbers((x, y, w, h, wall_fraction), 'frame geometry')
    if min(w, h) <= 0 or not .03 <= wall_fraction <= .45:
        raise ValueError('Positive frame dimensions and wall_fraction in [.03, .45] are required')
    if not isinstance(name, str) or not name:
        raise ValueError('Frame name must be non-empty text')
    _checked_fill(fill); _checked_fill(stroke)
    geometry = el('custGeom')
    adjustments = el('avLst')
    adjustments.append(el('gd', name='wallAdj', fmla=f'val {round(wall_fraction * 100000)}'))
    guides = el('gdLst')
    for guide, formula in (('wallSafe', 'pin 3000 wallAdj 45000'),
                           ('wall', '*/ ss wallSafe 100000'),
                           ('innerRight', '+- w 0 wall'),
                           ('innerBottom', '+- h 0 wall')):
        guides.append(el('gd', name=guide, fmla=formula))
    handles = el('ahLst'); handle = el('ahXY', gdRefX='wallAdj', minX=3000, maxX=45000)
    handle.append(el('pos', x='wall', y='vc')); handles.append(handle)
    connections = el('cxnLst')
    for angle, px, py in ((0, 'r', 'vc'), (5400000, 'hc', 'b'),
                           (10800000, 'l', 'vc'), (16200000, 'hc', 't')):
        connection = el('cxn', ang=angle); connection.append(el('pos', x=px, y=py))
        connections.append(connection)
    paths = el('pathLst'); path = el('path')
    # Omitted path w/h uses shape coordinates, so ss keeps equal wall width
    # for non-square frames. Opposite winding makes the inner loop a real hole.
    for points in (((0, 0), ('w', 0), ('w', 'h'), (0, 'h')),
                   (('wall', 'wall'), ('wall', 'innerBottom'),
                    ('innerRight', 'innerBottom'), ('innerRight', 'wall'))):
        for index, (px, py) in enumerate(points):
            command = el('moveTo' if index == 0 else 'lnTo')
            command.append(el('pt', x=px, y=py)); path.append(command)
        path.append(el('close'))
    paths.append(path)
    geometry.extend((adjustments, guides, handles, connections,
                     el('rect', l='wall', t='wall', r='innerRight', b='innerBottom'), paths))
    shape = canvas.rect(name, x, y, w, h, fill, stroke)
    properties = _properties(shape)
    previous = properties.find('{' + A + '}prstGeom')
    properties.replace(previous, geometry)
    return shape


def set_stroke(shape, color='526976', *, width=1.0, cap='flat', join='round',
               dash='solid', head='none', tail='none', compound='sng',
               head_width='med', head_length='med', tail_width='med', tail_length='med'):
    """Replace only the shape's line, keeping geometry, fill and 3D/effects.

    width uses pt. Color accepts Canvas/paint fill syntax, including transparent
    and gradient lines; None means no line fill. cap accepts flat/round/square
    (or DrawingML rnd/sq); dash, compound, end types and end sizes use the
    DrawingML enum strings listed in this module. Alternatively dash accepts
    one or two pairs of positive integers (dash, space), equal spaces for two pairs,
    each at most 10000000,
    in thousandths of a percent of stroke width (100000 = 1 stroke width).
    Custom dashes require a visible solid stroke on native path geometry.
    Apply after paint(), since
    paint() intentionally replaces the entire line on its next call.

    Example: set_stroke(s, '526976', width=1.3, cap='round', tail='triangle')
    """
    line_width = _length(width, 'stroke width')
    if line_width > 20116800:
        raise ValueError('Stroke width exceeds the DrawingML line-width range')
    _enum(cap, CAPS, 'line cap'); _enum(join, JOINS, 'line join')
    custom = _custom_dash_values(dash) if isinstance(dash, (list, tuple)) else None
    if custom is None:
        _enum(dash, DASHES, 'line dash')
    _enum(compound, COMPOUNDS, 'compound line')
    _enum(head, ENDS, 'head end'); _enum(tail, ENDS, 'tail end')
    for option in (head_width, head_length, tail_width, tail_length):
        _enum(option, END_SIZES, 'arrow size')
    line = el('ln', w=line_width, cap=CAPS[cap], cmpd=compound)
    properties = _properties(shape)
    if custom is not None:
        # Never silently style preset shapes, connectors or un-stroked path
        # outlines. Validate the complete custom stroke before touching spPr.
        paths = properties.findall('./{' + A + '}custGeom/{' + A + '}pathLst/{' + A + '}path')
        if (not paths or any(path.get('stroke') in ('0','false') for path in paths)
                or not any(item.tag.rsplit('}', 1)[-1] in ('lnTo','quadBezTo','cubicBezTo','arcTo','close')
                           for path in paths for item in path)):
            raise ValueError('custom line dash requires a stroked native path geometry')
        line.append(_custom_dash_fill(color, line_width))
        custom_node = el('custDash')
        for d, sp in zip(custom[::2], custom[1::2]):
            custom_node.append(el('ds', d=d, sp=sp))
        line.append(custom_node)
    else:
        line.append(_checked_fill(color)); line.append(el('prstDash', val=dash))
    line.append(el(join, **({'lim': 800000} if join == 'miter' else {})))
    line.append(el('headEnd', type=head, w=head_width, len=head_length))
    line.append(el('tailEnd', type=tail, w=tail_width, len=tail_length))
    previous = properties.find('{' + A + '}ln')
    if previous is not None:
        properties.replace(previous, line)
    else:
        index = next((i for i, node in enumerate(properties)
                      if node.tag.rsplit('}', 1)[-1] in
                      ('effectLst', 'effectDag', 'scene3d', 'sp3d', 'extLst')), len(properties))
        properties.insert(index, line)
    return shape


def _effect_options(value, allowed, label):
    if not isinstance(value, Mapping) or set(value) - allowed:
        raise ValueError(f'{label} must contain only {sorted(allowed)}')
    return value


def set_effects(shape, *, shadow=None, glow=None, soft_edge=0):
    """Replace the simple effect list, preserving geometry, fill, line and 3D.

    shadow: optional dict color='000000', opacity=22, blur=3, distance=3,
      angle=45, rotate_with_shape=False. glow: optional dict color='66B9CF',
      opacity=30, radius=3. Lengths use pt, angles use clockwise degrees.
    soft_edge uses pt; zero disables it. None omits shadow/glow. This writer
    replaces any prior effectLst/effectDag as a complete effect-style change;
    it does not implement physical lighting, AO, refraction or an effect DAG.

    Example: set_effects(s, shadow={'opacity': 18, 'blur': 3, 'distance': 2})
    """
    radius = _length(soft_edge, 'soft edge')
    effects = el('effectLst')
    if glow is not None:
        options = _effect_options(glow, {'color', 'opacity', 'radius'}, 'glow')
        node = el('glow', rad=_length(options.get('radius', 3), 'glow radius'))
        rgb = options.get('color', '66B9CF'); _rgb(rgb)
        node.append(color_node(rgb, _opacity(options.get('opacity', 30), 'glow opacity')))
        effects.append(node)
    if shadow is not None:
        options = _effect_options(shadow, {'color', 'opacity', 'blur', 'distance',
                                          'angle', 'rotate_with_shape'}, 'shadow')
        angle = options.get('angle', 45); finite_numbers((angle,), 'shadow angle')
        rotate = options.get('rotate_with_shape', False)
        if not isinstance(rotate, bool):
            raise ValueError('rotate_with_shape must be bool')
        node = el('outerShdw', blurRad=_length(options.get('blur', 3), 'shadow blur'),
                  dist=_length(options.get('distance', 3), 'shadow distance'),
                  dir=round(angle % 360 * 60000) % 21600000,
                  algn='ctr', rotWithShape='1' if rotate else '0')
        rgb = options.get('color', '000000'); _rgb(rgb)
        node.append(color_node(rgb, _opacity(options.get('opacity', 22), 'shadow opacity')))
        effects.append(node)
    if radius:
        effects.append(el('softEdge', rad=radius))
    properties = _properties(shape)
    for node in tuple(properties):
        if node.tag.rsplit('}', 1)[-1] in ('effectLst', 'effectDag'):
            properties.remove(node)
    index = next((i for i, node in enumerate(properties)
                  if node.tag.rsplit('}', 1)[-1] in ('scene3d', 'sp3d', 'extLst')), len(properties))
    properties.insert(index, effects)
    for reference in shape._element.xpath('p:style/a:effectRef'):
        reference.set('idx', '0')
    return shape
