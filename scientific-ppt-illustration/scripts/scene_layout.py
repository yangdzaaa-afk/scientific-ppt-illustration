# SPDX-License-Identifier: MIT
"""Pure translation-only anchor layout over declared scene bounds.

Bounds and offsets use global Canvas logical pixels. Each binding moves one
root and all of its descendants; dependency order never changes object order.
No visible, text, stroke, or projected 3D footprint is inferred here.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from heapq import heapify, heappop, heappush
from math import isfinite
from types import MappingProxyType


_EMU_PER_PIXEL = 10160  # Canvas uses 90 logical pixels/inch.
_MAX_EMU = 27273042316900
_ANCHOR_NAMES = (
    'center', 'left', 'right', 'top', 'bottom',
    'top_left', 'top_right', 'bottom_left', 'bottom_right',
)


@dataclass(frozen=True)
class LayoutResolution:
    """Immutable translations, dependencies, and resolved per-object geometry."""
    translations: Mapping  # root id -> (dx, dy)
    dependencies: Mapping  # root id -> () or (target root id,)
    anchors: Mapping  # object id -> named resolved (x, y) positions
    bounds: Mapping  # object id -> resolved (left, top, right, bottom)


def _finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(label + ' must be a finite number')
    try:
        result = float(value)
    except (ValueError, OverflowError) as error:
        raise ValueError(label + ' must be a finite number') from error
    if not isfinite(result):
        raise ValueError(label + ' must be a finite number')
    return result


def _bounds(value):
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        raise ValueError('layout bounds must contain left, top, right, bottom')
    left, top, right, bottom = (_finite(x, 'layout bound') for x in value)
    width, height = right - left, bottom - top
    for coordinate in (left, top, right, bottom, width, height):
        emu = coordinate * _EMU_PER_PIXEL
        if not isfinite(emu) or abs(emu) > _MAX_EMU:
            raise ValueError('layout bounds exceed DrawingML coordinate range')
    if width <= 0 or height <= 0 or min(round(width * _EMU_PER_PIXEL),
                                      round(height * _EMU_PER_PIXEL)) < 1:
        raise ValueError('layout bounds are nonpositive or collapse in EMU')
    return left, top, right, bottom


def _anchors(box):
    left, top, right, bottom = box
    cx, cy = (left + right) / 2, (top + bottom) / 2
    return {
        'center': (cx, cy), 'left': (left, cy), 'right': (right, cy),
        'top': (cx, top), 'bottom': (cx, bottom),
        'top_left': (left, top), 'top_right': (right, top),
        'bottom_left': (left, bottom), 'bottom_right': (right, bottom),
    }


def resolve_layout(bounds_by_id, root_owner, bindings, numeric, *, max_depth=64):
    """Resolve root bindings against baseline bounds without changing input.

    ``root_owner`` names the root for every object, with each root owning itself.
    ``bindings`` maps root IDs to ``target`` and optional ``self_anchor``,
    ``target_anchor``, and ``offset`` fields. Anchors default to center and offsets
    to [0, 0]. The supplied numeric callable resolves offset values only.

    The dependency depth counts binding edges: an unbound root has depth zero.
    Every output mapping retains the corresponding input order. Resolved anchors
    and bounds include descendants as well as roots.
    """
    if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth < 1:
        raise ValueError('layout max_depth must be a positive integer')
    if not all(isinstance(value, Mapping) for value in (bounds_by_id, root_owner, bindings)):
        raise ValueError('layout bounds, root owners, and bindings must be mappings')
    if not callable(numeric):
        raise ValueError('layout numeric resolver must be callable')
    if any(not isinstance(identity, str) or not identity.strip() for identity in bounds_by_id):
        raise ValueError('layout object IDs must be nonempty text')
    if set(root_owner) != set(bounds_by_id):
        raise ValueError('layout root owners must cover exactly the bounded objects')

    baseline = {identity: _bounds(box) for identity, box in bounds_by_id.items()}
    roots = [identity for identity in baseline if root_owner[identity] == identity]
    root_set = set(roots)
    for owner in root_owner.values():
        if not isinstance(owner, str) or owner not in root_set:
            raise ValueError('layout object has a dangling or nonroot owner')
    if any(identity not in root_set for identity in bindings):
        raise ValueError('layout source must be a known root object')

    dependencies = {identity: () for identity in roots}
    parsed = {}
    for source, binding in bindings.items():
        if (not isinstance(binding, Mapping) or
                set(binding) - {'target', 'self_anchor', 'target_anchor', 'offset'} or
                'target' not in binding):
            raise ValueError('layout binding has unknown or missing fields')
        target = binding['target']
        if not isinstance(target, str) or target not in baseline:
            raise ValueError('layout target is a dangling object reference')
        target_root = root_owner[target]
        if target_root == source:
            raise ValueError('layout cannot target its own root or descendant')
        self_anchor = binding.get('self_anchor', 'center')
        target_anchor = binding.get('target_anchor', 'center')
        if self_anchor not in _ANCHOR_NAMES or target_anchor not in _ANCHOR_NAMES:
            raise ValueError('layout anchor name is unsupported')
        offset = binding.get('offset', [0, 0])
        if not isinstance(offset, list) or len(offset) != 2:
            raise ValueError('layout offset must contain two numeric values')
        offset = tuple(_finite(numeric(value), 'layout offset') for value in offset)
        dependencies[source] = (target_root,)
        parsed[source] = target, self_anchor, target_anchor, offset

    baseline_anchors = {identity: _anchors(box) for identity, box in baseline.items()}
    indices = {identity: index for index, identity in enumerate(roots)}
    dependents = {identity: [] for identity in roots}
    indegrees = {identity: len(dependencies[identity]) for identity in roots}
    for identity in roots:
        for dependency in dependencies[identity]:
            dependents[dependency].append(identity)
    ready = [indices[identity] for identity in roots if not indegrees[identity]]
    heapify(ready)
    resolved = {}
    depths = {}
    while ready:
        source = roots[heappop(ready)]
        if source in parsed:
            target, self_anchor, target_anchor, offset = parsed[source]
            target_root = root_owner[target]
            depths[source] = depths[target_root] + 1
            if depths[source] > max_depth:
                raise ValueError('layout dependency depth exceeds budget')
            target_point = baseline_anchors[target][target_anchor]
            source_point = baseline_anchors[source][self_anchor]
            resolved[source] = tuple(
                _finite(target_point[axis] + resolved[target_root][axis] +
                        offset[axis] - source_point[axis], 'layout translation')
                for axis in (0, 1)
            )
        else:
            resolved[source] = (0.0, 0.0)
            depths[source] = 0
        for dependent in dependents[source]:
            indegrees[dependent] -= 1
            if not indegrees[dependent]:
                heappush(ready, indices[dependent])
    if len(resolved) != len(roots):
        raise ValueError('cyclic layout root dependencies')

    shifted = {}
    for identity, box in baseline.items():
        dx, dy = resolved[root_owner[identity]]
        shifted[identity] = _bounds((box[0] + dx, box[1] + dy,
                                    box[2] + dx, box[3] + dy))
    return LayoutResolution(
        MappingProxyType({identity: resolved[identity] for identity in roots}),
        MappingProxyType(dependencies),
        MappingProxyType({identity: MappingProxyType(_anchors(box))
                          for identity, box in shifted.items()}),
        MappingProxyType(shifted),
    )
