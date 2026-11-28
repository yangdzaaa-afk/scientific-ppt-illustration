# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Parameterised native contours for schematic material architectures.

The helpers in this module deliberately return ordinary 2D DrawingML path
commands.  PowerPoint can therefore reopen every cell, cap, shell, core and
cut-face as a native editable shape.  The resulting drawings are fixed-view
schematics; they do not model a CAD boolean or a physical lattice solver.
"""

from math import cos, pi, radians, sin, sqrt

from drawingml import finite_numbers
from contour_geometry import annular_sector_path


def _validated_center(center, label='center'):
    try:
        values = tuple(center)
    except TypeError as error:
        raise ValueError(f'{label} must contain two coordinates') from error
    if len(values) != 2:
        raise ValueError(f'{label} must contain two coordinates')
    finite_numbers(values, label)
    return values


def _hex_points(cx, cy, radius, rotation_deg):
    return tuple(
        (cx + radius * cos(radians(rotation_deg + index * 60)),
         cy + radius * sin(radians(rotation_deg + index * 60)))
        for index in range(6)
    )


def regular_hexagon_path(cx, cy, radius, *, rotation_deg=-90):
    """Return one closed regular hexagon with pointy-top default orientation."""
    finite_numbers((cx, cy, radius, rotation_deg), 'regular hexagon')
    if radius <= 0:
        raise ValueError('radius must be positive')
    points = _hex_points(cx, cy, radius, rotation_deg)
    return [('M', *points[0])] + [('L', *point) for point in points[1:]] + [('Z',)]


def hollow_hexagon_path(cx, cy, outer_radius, wall, *, rotation_deg=-90):
    """Return an outer hexagon plus a reversed inner contour.

    ``wall`` is a perpendicular wall thickness.  For a regular hexagon the
    inner circumradius is ``outer_radius - 2*wall/sqrt(3)``; using that
    apothem relation keeps the six walls even.  The reversed inner contour is
    an actual compound aperture when consumed by ``Canvas.path``.
    """
    finite_numbers((cx, cy, outer_radius, wall, rotation_deg), 'hollow hexagon')
    if outer_radius <= 0 or wall <= 0:
        raise ValueError('outer_radius and wall must be positive')
    inner_radius = outer_radius - 2 * wall / sqrt(3)
    if inner_radius <= 0:
        raise ValueError('wall is too thick for the requested outer_radius')
    outer = _hex_points(cx, cy, outer_radius, rotation_deg)
    inner = tuple(reversed(_hex_points(cx, cy, inner_radius, rotation_deg)))
    return ([('M', *outer[0])] + [('L', *point) for point in outer[1:]] + [('Z',)] +
            [('M', *inner[0])] + [('L', *point) for point in inner[1:]] + [('Z',)])


def honeycomb_centers(row_lengths=(6, 6, 6, 5), *, radius=28, origin=(0, 0), gap=0):
    """Tile pointy-top cells using alternating half-row offsets.

    A default 6/6/6/5 layout gives 23 independently editable cells.  With
    ``gap=0`` adjacent outer hexagons meet at shared edges; a positive gap is
    useful when the cells are shown as separate tubes for editability.
    """
    center = _validated_center(origin, 'origin')
    finite_numbers((radius, gap), 'honeycomb')
    if radius <= 0 or gap < 0:
        raise ValueError('radius must be positive and gap non-negative')
    try:
        lengths = tuple(row_lengths)
    except TypeError as error:
        raise ValueError('row_lengths must be an iterable of positive integers') from error
    if not lengths or any(isinstance(value, bool) or not isinstance(value, int) or value < 1
                          for value in lengths):
        raise ValueError('row_lengths must contain positive integers')
    horizontal = sqrt(3) * radius + gap
    vertical = 1.5 * radius + gap
    result = []
    for row, length in enumerate(lengths):
        offset = (horizontal / 2) if row % 2 else 0
        for column in range(length):
            result.append((center[0] + offset + column * horizontal,
                           center[1] + row * vertical))
    return tuple(result)


def cap_array_positions(*, rows=4, columns=6, center=(0, 0), spacing=(48, 42)):
    """Return an ordered rectangular array of native cap centres.

    The default is the 24-unit, four-row by six-column arrangement used by the
    example.  Each returned centre is intended to become its own ellipse so a
    user can edit one cap without ungrouping a compound path.
    """
    cx, cy = _validated_center(center)
    finite_numbers((spacing[0], spacing[1]), 'cap spacing')
    if (isinstance(rows, bool) or isinstance(columns, bool) or
            not isinstance(rows, int) or not isinstance(columns, int) or
            rows < 1 or columns < 1):
        raise ValueError('rows and columns must be positive integers')
    if spacing[0] <= 0 or spacing[1] <= 0:
        raise ValueError('cap spacing must be positive')
    x_step, y_step = spacing
    x0 = cx - (columns - 1) * x_step / 2
    y0 = cy - (rows - 1) * y_step / 2
    return tuple((x0 + column * x_step, y0 + row * y_step)
                 for row in range(rows) for column in range(columns))


def _radial_face(cx, cy, radius, angle_deg):
    angle = radians(angle_deg)
    return (cx + radius * cos(angle), cy + radius * sin(angle))


def core_shell_section_paths(cx, cy, outer_radius, interface_radius, *,
                             start_deg=0, sweep_deg=270):
    """Build a fixed-view core/shell section from editable 2D regions.

    The shell is an annular sector with reversed inner boundary, the core is a
    nested sector, and two independent quadrilaterals expose the radial cut
    faces.  These regions are deliberately separate shapes: the construction
    communicates editability and does not claim a 3D shell boolean.
    """
    finite_numbers((cx, cy, outer_radius, interface_radius, start_deg, sweep_deg),
                   'core-shell section')
    if not 0 <= interface_radius < outer_radius or not 0 < abs(sweep_deg) <= 360:
        raise ValueError('require 0<=interface<outer and 0<abs(sweep)<=360 degrees')
    shell = annular_sector_path(cx, cy, outer_radius, interface_radius,
                                start_deg=start_deg, sweep_deg=sweep_deg)
    core = annular_sector_path(cx, cy, interface_radius, 0,
                               start_deg=start_deg, sweep_deg=sweep_deg)
    end_deg = start_deg + sweep_deg
    start_outer = _radial_face(cx, cy, outer_radius, start_deg)
    start_inner = _radial_face(cx, cy, interface_radius, start_deg)
    end_outer = _radial_face(cx, cy, outer_radius, end_deg)
    end_inner = _radial_face(cx, cy, interface_radius, end_deg)
    cut_start = [('M', *start_inner), ('L', *start_outer),
                 ('L', cx, cy), ('Z',)]
    cut_end = [('M', *end_inner), ('L', *end_outer),
               ('L', cx, cy), ('Z',)]
    return {'shell': shell, 'core': core, 'cut_start': cut_start,
            'cut_end': cut_end, 'outer_radius': outer_radius,
            'interface_radius': interface_radius, 'start_deg': start_deg,
            'sweep_deg': sweep_deg}

