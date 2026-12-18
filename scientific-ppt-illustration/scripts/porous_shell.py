# SPDX-License-Identifier: MIT
"""Editable cutaway shell of revolution with independent inner and outer profiles."""

from math import cos, isfinite, radians, sin

from spatial_geometry import Mesh


def porous_shell(profile, *, segments=48, start_deg=0, sweep_deg=360):
    """Rows are (height, inner radius, outer radius). Angles run from +X toward +Z."""
    points = tuple(profile)
    if (
        type(segments) != int
        or not 3 <= segments <= 360
        or len(points) < 2
        or not isfinite(start_deg)
        or not 0 < sweep_deg <= 360
        or len(points) * (segments + 1) > 5000
    ):
        raise ValueError("Check sweep, profile and segment budget")
    for i, (y, r, R) in enumerate(points):
        if (
            not all(map(isfinite, (y, r, R)))
            or not 0 < r < R
            or i
            and y <= points[i - 1][0]
        ):
            raise ValueError("Require increasing heights and positive wall thickness")
    closed = sweep_deg == 360
    count = segments if closed else segments + 1
    vertices = []
    for y, r, R in points:
        for j in range(count):
            angle = radians(start_deg + sweep_deg * j / segments)
            vertices.extend((a * cos(angle), y, a * sin(angle)) for a in (r, R))

    def index(i, j):
        return 2 * (i * count + j % count)

    faces = []
    for j in range(segments):
        for i in range(len(points) - 1):
            a, b, c, d = (
                index(i, j),
                index(i + 1, j),
                index(i + 1, j + 1),
                index(i, j + 1),
            )
            faces.extend([(a, d, c, b), (a + 1, b + 1, c + 1, d + 1)])
        for i in (0, len(points) - 1):
            a, b = index(i, j), index(i, j + 1)
            rim = (a, a + 1, b + 1, b)
            faces.append(rim if i == 0 else rim[::-1])
    if not closed:
        for i in range(len(points) - 1):
            for j in (0, segments):
                a, b = index(i, j), index(i + 1, j)
                cut = (a, b, b + 1, a + 1)
                faces.append(cut if j == 0 else cut[::-1])
    return Mesh(tuple(vertices), tuple(faces))


def shell_layers(mesh, *, outer, inner, section):
    """Separate the wall and section faces while retaining a common depth sort."""
    from spatial_geometry import MeshLayer

    regions = {"exterior": [], "lumen": [], "section": []}
    for f in mesh.faces:
        sides = {i % 2 for i in f}
        regions[
            "exterior" if sides == {1} else "lumen" if sides == {0} else "section"
        ].append(f)
    return [
        MeshLayer(name, Mesh(mesh.vertices, tuple(faces)), color)
        for (name, faces), color in zip(
            regions.items(), (outer, inner, section), strict=True
        )
    ]
