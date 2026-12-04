# SPDX-License-Identifier: MIT
"""Explicit native softEdge around one same-source directional hard shadow.

The radius is a page-space art control, not a world emitter size. Geometry,
RGB and fill alpha are the original hard plan. Actual effect alpha is a
PowerPoint renderer result and is not certified by the source polygon.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import isfinite

from lxml import etree
from advanced_drawingml import set_effects
from planar_geometry import PolygonRegion
from planar_shadows import (PreparedPlanarShadows, CoverageLayer,
                            prepare_planar_shadows, emit_planar_shadows)


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(label + ' must be finite numeric')
    return float(value)


@dataclass(frozen=True)
class ShadowFeatherOptions:
    radius_page_px: float = 0
    min_core_area_fraction: float = .5
    max_effects: int = 127

    def __post_init__(self):
        radius = _number(self.radius_page_px, 'radius_page_px')
        fraction = _number(self.min_core_area_fraction, 'min_core_area_fraction')
        if not 0 <= radius <= 4:
            raise ValueError('radius_page_px must be in [0,4]')
        if not .5 <= fraction <= 1:
            raise ValueError('min_core_area_fraction must be in [.5,1], only stricter')
        if type(self.max_effects) is not int or not 1 <= self.max_effects <= 127:
            raise ValueError('max_effects must be an integer in [1,127], only reducible')
        if radius and round(radius * 10160) == 0:
            raise ValueError('nonzero softEdge radius collapses in native EMU')
        object.__setattr__(self, 'radius_page_px', radius)
        object.__setattr__(self, 'min_core_area_fraction', fraction)


@dataclass(frozen=True)
class FeatherComponent:
    index: int
    native_area_px2: float
    eroded_area_px2: float
    core_area_fraction: float
    core_components: int
    holes: int


@dataclass(frozen=True)
class PreparedShadowFeather:
    baseline: PreparedPlanarShadows
    options: ShadowFeatherOptions
    components: tuple
    effect_count: int
    radius_emu: int
    source_sha256: str

    @property
    def bounds(self):
        return self.baseline.bounds

    @property
    def shape_count(self):
        return self.baseline.cost.shapes

    @property
    def path_commands(self):
        return self.baseline.cost.commands

    def record(self):
        return asdict(self)


def _replay(baseline):
    if (type(baseline) is not PreparedPlanarShadows or type(baseline.layers) is not tuple
            or any(type(layer) is not CoverageLayer for layer in baseline.layers)):
        raise ValueError('expected immutable PreparedPlanarShadows baseline')
    expected = prepare_planar_shadows(
        baseline.receiver, PolygonRegion.from_polygons(baseline.domain), baseline.occluders,
        baseline.camera, light=baseline.light, style=baseline.style, budget=baseline.budget,
        min_feature=baseline.min_feature, min_light_cosine=baseline.min_light_cosine,
        min_view_cosine=baseline.min_view_cosine)
    if expected != baseline:
        raise ValueError('shadow baseline integrity replay failed')


def prepare_shadow_feather(baseline, *, options=ShadowFeatherOptions()):
    """Wrap a fully prepared baseline; zero radius preserves its exact emitter.

    Nonzero radius permits exactly one light direction and one effect per
    already-unioned hard-shadow island. A negative-buffer diagnostic uses the
    actual quantized page polygons, without modifying the emitted geometry.
    It is a conservative admission heuristic, not a model of Office softEdge.
    """
    if type(options) is not ShadowFeatherOptions:
        raise ValueError('expected ShadowFeatherOptions')
    options = ShadowFeatherOptions(**asdict(options))
    _replay(baseline)
    radius = options.radius_page_px
    if radius and baseline.cost.samples != 1:
        raise ValueError('nonzero feather requires exactly one directional sample')
    count = len(baseline.layers) if radius else 0
    if count > options.max_effects:
        raise ValueError('shadow feather effect budget exceeded')
    components = []
    if radius:
        # One bounded diagnostic per original output island; original shadow
        # budgets cap both layer count and total native path vertices.
        for index, layer in enumerate(baseline.layers):
            geometry = PolygonRegion.from_polygons(layer.quantized_polygons).to_geometry()
            core = geometry.buffer(-radius, quad_segs=1, join_style='mitre', mitre_limit=2)
            parts = tuple(core.geoms) if core.geom_type == 'MultiPolygon' else (() if core.is_empty else (core,))
            fraction = core.area / geometry.area
            if not core.is_valid or core.is_empty or core.geom_type not in ('Polygon', 'MultiPolygon'):
                raise ValueError('shadow feather erases a native component core: ' + str(index))
            if len(parts) != len(layer.quantized_polygons):
                raise ValueError('shadow feather changes component core topology: ' + str(index))
            if fraction < options.min_core_area_fraction:
                raise ValueError('shadow feather excessive component core area loss: ' + str(index))
            components.append(FeatherComponent(index, geometry.area, core.area, fraction, len(parts),
                                               sum(len(p[1]) for p in layer.quantized_polygons)))
    identity = {'baseline':baseline.source_sha256, 'options':asdict(options),
                'effect_count':count, 'radius_emu':round(radius * 10160),
                'components':[asdict(c) for c in components], 'policy':'native-softedge-art-v1'}
    digest = sha256(json.dumps(identity, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    return PreparedShadowFeather(baseline, options, tuple(components), count, round(radius * 10160), digest)


def _raw_text(node):
    return node.text if isinstance(node, (etree._Comment, etree._ProcessingInstruction)) else etree._Element.text.__get__(node)


def _snapshot(node):
    return (node, node.tag, dict(node.attrib), _raw_text(node),
            etree._Element.tail.__get__(node), tuple(_snapshot(c) for c in node),
            node.target if isinstance(node, etree._ProcessingInstruction) else None)


def _restore(state):
    node, tag, attrs, raw, tail, children, target = state
    if node.tag != tag:
        node.tag = tag
    if isinstance(node, etree._ProcessingInstruction):
        node.target = target
    node.attrib.clear(); node.attrib.update(attrs)
    if isinstance(node, (etree._Comment, etree._ProcessingInstruction)):
        node.text = raw
    else:
        etree._Element.text.__set__(node, raw)
    etree._Element.tail.__set__(node, tail)
    for child in tuple(node):
        node.remove(child)
    for child in children:
        _restore(child); node.append(child[0])


def _unchanged(state, tree, group):
    node, tag, attrs, raw, tail, children, target = state
    expected = tuple(c[0] for c in children) + ((group,) if node is tree else ())
    return (node.tag == tag and dict(node.attrib) == attrs
            and _raw_text(node) == raw and etree._Element.tail.__get__(node) == tail
            and (not isinstance(node, etree._ProcessingInstruction) or node.target == target)
            and tuple(node) == expected and all(_unchanged(c, tree, group) for c in children))


def emit_shadow_feather(canvas, name, prepared):
    """Append one original shadow group; add native effects only to its leaves.

    Replays the baseline/options/diagnostics before Canvas calls. Protects
    existing slide XML and every original element identity through effect
    application; does not extend to relationships or a filesystem transaction.
    """
    if type(prepared) is not PreparedShadowFeather or type(prepared.components) is not tuple:
        raise ValueError('expected immutable PreparedShadowFeather')
    if prepare_shadow_feather(prepared.baseline, options=prepared.options) != prepared:
        raise ValueError('shadow feather plan integrity replay failed')
    if not prepared.effect_count:
        return emit_planar_shadows(canvas, name, prepared.baseline)
    state = _snapshot(canvas.slide._element)
    tree = canvas.slide.shapes._spTree
    try:
        group = emit_planar_shadows(canvas, name, prepared.baseline)
        if len(group.shapes) != prepared.effect_count:
            raise ValueError('emitted feather effect count mismatch')
        for shape in group.shapes:
            set_effects(shape, soft_edge=prepared.options.radius_page_px * .8)
        if not _unchanged(state, tree, group._element):
            raise ValueError('shadow feather emission mutated existing slide content')
        return group
    except BaseException:
        _restore(state)
        raise
