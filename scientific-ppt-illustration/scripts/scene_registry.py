# SPDX-License-Identifier: MIT
"""Extended Scene IR registries for the unified entry.

``scene_compiler.default_registry()`` stays deliberately small: it never loads
optional renderers (tests assert that importing the compiler loads no numpy,
scipy, shapely, vtk, pyvista or matplotlib).  This module is the explicit
opt-in used by ``workflow_actions`` and the ``scene_compile`` route: it adds
the existing scientific adapters that a JSON scene can then reference by
``type``.

Each adapter is registered by its own module; nothing here re-implements
geometry.  The set splits by what is available in the interpreter:

* core (no extra deps): periodic_structure, material, sphere_material,
  curved_sweep, hollow_revolution, hollow_surface, spatial_sweep,
  planar_shadows, shadow_feather, cylinder_bonds, label_scene,
  curve_arrow_scene, variable_arrow_scene, visual_region, process_graph.
* fonts (label/arrow adapters): a resolved sans face is required; without it
  these kinds refuse rather than silently drop labels.
* shapely-backed adapters (region/label routing/visual_region) raise
  ImportError lazily when their geometry backend is missing.
"""
from __future__ import annotations

from scene_compiler import PreparedGeometry, SceneCompiler, default_registry

# kind -> (module, registrar, needs_font_faces)
_REGISTRARS = (
    ("optical_vessel", "scene_optical", "register_optical_vessel", False),
    ("periodic_structure", "scene_periodic_structure", "register_periodic_structure_scene", False),
    ("material", "scene_material", "register_material_scene", False),
    ("projected_surface", "scene_projected_surface", "register_projected_surface_scene", False),
    ("sphere_material", "scene_sphere_material", "register_sphere_material_scene", False),
    ("oblique_tube", "scene_oblique_tube", "register_oblique_tube", False),
    ("curved_sweep", "scene_curved_sweep", "register_curved_sweep_scene", False),
    ("hollow_revolution", "scene_hollow_revolution", "register_hollow_revolution", False),
    ("hollow_surface", "scene_hollow_surface", "register_hollow_surface", False),
    ("spatial_sweep", "scene_spatial_sweep", "register_spatial_sweep_scene", False),
    ("planar_shadows", "scene_planar_shadows", "register_planar_shadow_scene", False),
    ("shadow_feather", "scene_shadow_feather", "register_shadow_feather_scene", False),
    ("cylinder_bonds", "scene_cylinder_bonds", "register_cylinder_bonds", False),
    ("label_scene", "scene_label", "register_label_scene", True),
    ("curve_arrow_scene", "scene_curve_arrows", "register_curve_arrow_scene", True),
    ("variable_arrow_scene", "scene_variable_arrows", "register_variable_arrow_scene", True),
    ("visual_region", "scene_visual", "register_visual_scene", False),
    ("process_graph", "scene_process_graph", "register_process_graph_scene", True),
)


def default_sans_faces(exact_family=None, *, exact_han_family=None):
    """Register portable font aliases, never silently substitute a named family.

    Registration makes a face *available*. label_scene still requires the
    author to select han as primary or list it explicitly among fallbacks.
    """
    from font_metrics import resolve_font
    if exact_han_family is not None:
        han=resolve_font(exact_han_family)
    else:
        try:
            han=resolve_font("Noto Sans CJK SC",fallback_families=(
                "Noto Sans SC","Microsoft YaHei","Hiragino Sans GB","PingFang SC"))
        except (ImportError,OSError,ValueError):
            han=None
    if exact_family is not None:
        sans=resolve_font(exact_family)
    else:
        try:
            sans=resolve_font("Arial",fallback_families=("Liberation Sans","DejaVu Sans"))
        except (ImportError,OSError,ValueError):
            if exact_han_family is not None:raise
            return None
    return {"sans":sans,**({"han":han} if han is not None else {})}


def scene_font_faces(scene):
    meta=scene.get('metadata',{})
    if not isinstance(meta,dict):raise ValueError('scene metadata must be a JSON object')
    return default_sans_faces(meta.get('registry_sans_family'),exact_han_family=meta.get('registry_han_family'))


def font_registry_receipt(faces):
    """Available families, not a claim that a particular glyph used them."""
    return {alias:{'family':f.family,'requested':f.requested_family,'fallback':f.fallback,
                   'style':f.style,'face_index':f.index} for alias,f in (faces or {}).items()}


def extended_registry(*, fonts=None, include_font_adapters=True):
    """Return a registry with the standard set plus the scientific adapters.

    ``fonts`` overrides the resolved sans face (a mapping ``{'sans': FontFace}``).
    A missing font only disables the text-layout adapters; the rest still work.
    """
    registry = default_registry()
    faces = default_sans_faces() if fonts is None else fonts
    for kind, module, name, needs_font in _REGISTRARS:
        if needs_font and (not include_font_adapters or not faces):
            continue
        try:
            mod = __import__(module)
        except ImportError:
            continue
        registrar = getattr(mod, name)
        try:
            if needs_font:
                registrar(registry, PreparedGeometry, font_faces=faces)
            else:
                registrar(registry, PreparedGeometry)
        except Exception:
            # An adapter whose backend is unavailable simply stays unregistered.
            continue
    return registry


def kinds():
    """Kinds available in the extended registry (sorted)."""
    return extended_registry().kinds


# These adapters create native objects from embedded, finite scene data.
# Rendered and externally supplied custom adapters are intentionally excluded:
# an update planner must not start a renderer just to inspect an unchanged node.
NATIVE_COMPONENT_MODULES = {row[0]: row[1] for row in _REGISTRARS}
NATIVE_COMPONENT_MODULES['ball_stick'] = 'scene_ball_stick'
# The mesh adapter already has a full, separate source-level comparison.
# On a slide, it also emits anonymous native face paths under one scene ID.
GENERATED_NATIVE_GROUP_KINDS = frozenset(NATIVE_COMPONENT_MODULES) | {'mesh_scene'}


def compiler_for_scene(source):
    """Use the same registry/font contract as the public scene compiler."""
    if not isinstance(source, dict) or not isinstance(source.get('metadata', {}), dict):
        raise ValueError('scene metadata must be a JSON object')
    return SceneCompiler(extended_registry(fonts=scene_font_faces(source) or {}))
