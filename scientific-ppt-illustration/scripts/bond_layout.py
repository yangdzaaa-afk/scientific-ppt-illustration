# SPDX-License-Identifier: MIT
"""Generic explicit bond-order layout helpers.

The module never infers aromaticity or changes chemistry. It only uses the
explicit integer bond orders and supplied coordinates to choose a readable
parallel-rod layout. Ring-aware offsets are geometric presentation choices.
"""
from collections import deque
from math import sqrt


def bond_order_counts(structure):
    counts = {}
    for bond in structure.bonds:
        if bond.order not in (1, 2, 3):
            raise ValueError("explicit bond orders must be 1, 2 or 3")
        counts[bond.order] = counts.get(bond.order, 0) + 1
    return {str(order): counts[order] for order in sorted(counts)}


def _shortest_ring(structure, bond):
    """Return one alternate path and whether the shortest path is unique."""
    adjacency = {}
    for edge in structure.bonds:
        if (edge.a, edge.b) in ((bond.a, bond.b), (bond.b, bond.a)):
            continue
        adjacency.setdefault(edge.a, []).append(edge.b)
        adjacency.setdefault(edge.b, []).append(edge.a)
    queue = deque([bond.a])
    parent = {bond.a: None}
    depth = {bond.a: 0}
    unique = {bond.a: True}
    while queue:
        node = queue.popleft()
        if node == bond.b:
            # All nodes one level closer have now contributed. An earlier
            # fork may have rejoined before b, so propagate multiplicity.
            path = [node]
            while parent[path[-1]] is not None:
                path.append(parent[path[-1]])
            return path[::-1], unique[node]
        for neighbor in sorted(adjacency.get(node, ())):
            if neighbor not in parent:
                parent[neighbor] = node
                depth[neighbor] = depth[node] + 1
                unique[neighbor] = unique[node]
                queue.append(neighbor)
            elif depth[neighbor] == depth[node] + 1:
                unique[neighbor] = False
    return None, False


def ring_path(structure, bond):
    """Return a representative shortest explicit cycle, not a preferred side."""
    return _shortest_ring(structure, bond)[0]


def _path_centroid(structure, path):
    atoms = {atom.index: atom for atom in structure.atoms}
    points = [atoms[index].position for index in path]
    n = float(len(points))
    return tuple(sum(point[i] for point in points) / n for i in range(3))


def ring_centroid(structure, bond):
    """Only a unique shortest cycle supplies an inward layout reference."""
    path, unique = _shortest_ring(structure, bond)
    return _path_centroid(structure, path) if unique else None


def screen_perpendicular(axis, viewer):
    """Return a unit offset perpendicular to the bond and camera direction.

    Multiple cylinders are then separated in the image plane rather than only
    in depth. If the bond is end-on, use a deterministic transverse fallback,
    since no nonzero image-plane perpendicular to its projected axis exists.
    """
    axis_length = sqrt(sum(value * value for value in axis))
    viewer_length = sqrt(sum(value * value for value in viewer))
    if axis_length <= 1e-12 or viewer_length <= 1e-12:
        raise ValueError("bond axis and viewer must be nonzero vectors")
    axis = tuple(value / axis_length for value in axis)
    viewer = tuple(value / viewer_length for value in viewer)
    side = (viewer[1] * axis[2] - viewer[2] * axis[1],
            viewer[2] * axis[0] - viewer[0] * axis[2],
            viewer[0] * axis[1] - viewer[1] * axis[0])
    side_length = sqrt(sum(value * value for value in side))
    if side_length <= 1e-10:
        ref = (0.0, 1.0, 0.0) if abs(axis[1]) < .88 else (1.0, 0.0, 0.0)
        side = (axis[1] * ref[2] - axis[2] * ref[1],
                axis[2] * ref[0] - axis[0] * ref[2],
                axis[0] * ref[1] - axis[1] * ref[0])
        side_length = sqrt(sum(value * value for value in side))
    return tuple(value / side_length for value in side)


def bond_offsets(structure, bond, radius, multiple_spacing, side, *, endpoint_radius=None):
    """Place rods across the image, respecting both endpoint discs.

    Bias a ring doublet inward only as far as its smaller sphere permits.
    If that cannot fit the whole bias, slide the pair towards symmetric
    placement, keeping the full centre spacing and both rods.
    """
    spacing = 2 * radius * multiple_spacing
    if radius <= 0 or multiple_spacing <= 1 or bond.order not in (1, 2, 3):
        raise ValueError("expected separated rods of positive radius and explicit order 1–3")
    extent = (bond.order - 1) * spacing / 2
    margin = float("inf") if endpoint_radius is None else endpoint_radius - radius - extent
    if margin <= 1e-8:
        raise ValueError(f"bond {bond.index} endpoint cylinder disc must lie strictly inside both display spheres")
    path, unique = _shortest_ring(structure, bond) if bond.order == 2 else (None, False)
    bias = 0.
    if unique:
        centroid = _path_centroid(structure, path)
        atoms = {atom.index: atom.position for atom in structure.atoms}
        a, b = atoms[bond.a], atoms[bond.b]
        inward = sum((centroid[i] - (a[i] + b[i]) / 2) * side[i] for i in range(3))
        # Keep some sphere material around the outermost disc for a clean join.
        bias = min(extent, margin * .8, abs(inward) * .4)
        if inward < 0:
            bias = -bias
    offsets = tuple(bias + i * spacing - extent for i in range(bond.order))
    if path is not None and not unique:
        # No distinguished ring interior. Keep a centred pair, and keep each
        # named strand on the same side if the source reverses an undirected
        # edge or renumbers its atoms (side reverses with the endpoint axis).
        positions = {atom.index: atom.position for atom in structure.atoms}
        if positions[bond.a] > positions[bond.b]:
            offsets = offsets[::-1]
    return offsets, path is not None


def triplet_plane_view(structure, indices):
    """Native-frame observer normal to A–vertex–C. No inferred chemistry.

    Both arms retain their true lengths and enclosed angle in orthographic
    projection. Opposite endpoint order selects the opposite observer.
    Refuse a numerically ill-conditioned plane rather than choosing a view.
    """
    from math import atan2, degrees, hypot
    if not isinstance(indices, (list, tuple)) or len(indices) != 3 or any(
            type(i) is not int or not 1 <= i <= len(structure.atoms) for i in indices
    ) or len(set(indices)) != 3:
        raise ValueError("face_triplet requires three distinct existing 1-based atom indices")
    a, vertex, c = (structure.atoms[i-1].position for i in indices)
    def arm(point):
        d = tuple(x-y for x, y in zip(point, vertex))
        length = hypot(*d)
        if length == 0:
            raise ValueError("face_triplet has a zero-length arm")
        return tuple(x / length for x in d)
    u, v = arm(a), arm(c)
    nx, ny, nz = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
    if hypot(nx, ny, nz) <= 1e-8:
        raise ValueError("face_triplet needs three noncollinear sites for a stable plane")
    return degrees(atan2(nx, nz)), degrees(atan2(ny, hypot(nx, nz)))


def automatic_view(structure):
    """Score orthographic directions by the worst and mean bond foreshortening."""
    from math import atan2, degrees, hypot
    import numpy as np  # installed with either Shapely or PyVista

    xyz = np.asarray([a.position for a in structure.atoms], dtype=float)
    if len(xyz) < 2:
        return 0., 0.
    centered = xyz - xyz.mean(axis=0)
    # Diagonalize a 3x3 matrix without allocating a full N x N SVD.
    _, axes = np.linalg.eigh(centered.T @ centered)
    normal, middle, major = axes.T
    view = normal
    if structure.bonds:
        points = {a.index: a.position for a in structure.atoms}
        vectors = np.array([points[b.b] for b in structure.bonds]) - np.array(
            [points[b.a] for b in structure.bonds])
        lengths = np.linalg.norm(vectors, axis=1)
        if np.any(lengths < 1e-12):
            raise ValueError("bond has coincident coordinates")
        units = vectors / lengths[:, None]
        target = np.array([.85 if b.order > 1 else .55 for b in structure.bonds])

        def score(v):
            ratios = np.sqrt(np.maximum(0., 1 - (units @ v)**2))
            loss = np.maximum(0., target - ratios)
            return 4 * loss.max() + loss.mean() + .12 * abs(abs(v @ normal) - .95)

        choices = (normal + u * middle + v * major
                   for u in (.33, -.33, 0., .7, -.7) for v in (0., .33, -.33, .7, -.7))
        view = min((v / np.linalg.norm(v) for v in choices), key=score)
    x, y, z = view
    return degrees(atan2(x, z)), degrees(atan2(y, hypot(x, z)))
