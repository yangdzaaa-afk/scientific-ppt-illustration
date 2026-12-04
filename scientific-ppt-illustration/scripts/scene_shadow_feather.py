# SPDX-License-Identifier: MIT
"""Explicit Scene adapter composing the existing bounded planar-shadow parser."""
from dataclasses import asdict

from planar_shadows import ShadowBudget
from scene_planar_shadows import register_planar_shadow_scene
from shadow_feather import ShadowFeatherOptions, prepare_shadow_feather, emit_shadow_feather


def register_shadow_feather_scene(registry, PreparedGeometry, *, kind='shadow_feather',
                                   budget=ShadowBudget(), options=ShadowFeatherOptions()):
    """Opt in to a separate kind. Radius is final page px, independent of scale.

    The original adapter handles world geometry, numeric expressions, common
    camera transformation and source budgets. It is registered in a private
    registry so callers' kinds/defaults remain untouched.
    """
    from scene_compiler import GeneratorRegistry
    if type(options) is not ShadowFeatherOptions:
        raise ValueError('expected ShadowFeatherOptions')
    ShadowFeatherOptions(**asdict(options))
    private = GeneratorRegistry()
    register_planar_shadow_scene(private, PreparedGeometry, budget=budget)
    base = private.get('planar_shadows')

    def prepare(geometry, context):
        if not isinstance(geometry, dict):
            raise ValueError('expected shadow feather geometry object')
        raw = geometry.get('feather', {})
        if not isinstance(raw, dict) or set(raw) - {'radius_page_px', 'min_core_area_fraction'}:
            raise ValueError('unknown shadow feather fields')
        data = asdict(options)
        data.update({k:context.numeric(v) for k, v in raw.items()})
        if data['min_core_area_fraction'] < options.min_core_area_fraction:
            raise ValueError('scene cannot lower registered component core threshold')
        plan = base.prepare({k:v for k, v in geometry.items() if k != 'feather'}, context)
        wrapped = prepare_shadow_feather(plan.payload, options=ShadowFeatherOptions(**data))
        return PreparedGeometry(wrapped, wrapped.bounds, wrapped.path_commands, wrapped.shape_count)

    def emit(canvas, identity, payload, style):
        return emit_shadow_feather(canvas, identity, payload)

    registry.register(kind, prepare, emit)
    return registry
