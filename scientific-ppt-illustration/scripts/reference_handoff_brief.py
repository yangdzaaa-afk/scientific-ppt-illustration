# SPDX-License-Identifier: MIT
"""A blocked CLI result is a handoff, not an invitation to print the entire catalog."""
from itertools import islice


_TEMPLATES = ("plan_template", "chart_plan_template", "advanced_plan_template")
_ROWS = ("blocks", "swatch_candidates", "round_candidates", "cuts", "cut_hypotheses",
         "shared_band_hypotheses")


def _candidate_summary(scene):
    # The image measurements are hypotheses, never scientific entity counts.
    # Preserve status/reason/limits (including fields added by future detectors).
    out = dict(scene)
    counts = {key: len(out.pop(key)) for key in _ROWS if key in out}
    if "circular_arc_hints" in out:
        arc = dict(out["circular_arc_hints"])
        if "candidates" in arc:
            counts["circular_arc_hints"] = len(arc.pop("candidates"))
        out["circular_arc_hints"] = arc
    regions = out.pop("review_regions", {})
    out["review_regions_count"] = len(regions)
    out["first_review_regions_px"] = dict(islice(regions.items(), 3))
    out["candidate_row_counts_not_objects"] = counts
    return out


def compact(packet):
    """Preserve decisions/exceptions; factor starter plans instead of forcing a second call."""
    result = dict(packet)
    result["schema"] = "scientific-reference-handoff-brief-v1"
    if "scene_candidates" in result:
        result["observation_summary"] = _candidate_summary(result.pop("scene_candidates"))
    if all(isinstance(result.get(k), dict) for k in _TEMPLATES):
        options = {k: result.pop(k) for k in _TEMPLATES}
        first = options[_TEMPLATES[0]]
        common = {k: v for k, v in first.items() if all(k in t and t[k] == v for t in options.values())}
        result["reviewed_plan_starters"] = {
            "use": "Merge common with ONE variant, then supply reviewed objects/data; an empty template is not a plan.",
            "common": common,
            "variants": {name: {k:v for k,v in opt.items() if k not in common} for name,opt in options.items()},
        }
    if "capability_handoffs" in result:
        guides = result.pop("capability_handoffs")
        # Only list active docs; deferred optics on a flat image must stay deferred.
        result["available_guides_not_detections"] = list(dict.fromkeys(
            g["doc"] for g in guides if "doc" in g))
        # Scientific phase conventions, framing and occlusion appear only for a
        # signed-field request. Do not discard these request-specific obligations.
        scoped = [g for g in guides if "review_in_scene_metadata" in g]
        if scoped:
            result["request_specific_guides"] = scoped
    if "optional_for_changed_style_or_separate_data" in result:
        result["deferred_for_changed_style_or_separate_data"] = len(
            result.pop("optional_for_changed_style_or_separate_data"))
    result["full_handoff"] = ("For all measured coordinates, methods and unit/label contracts: use the same "
                              "--brief --request and --source without --execute or --output. Read reference_inspection. "
                              "This only inspects; it does not build a deck.")
    return result

def reviewed_scene(config, spec, source_hash, plan_hash, checked=None):
    """A stage receipt for bound native geometry, not visual or scientific approval."""
    from reference_reconstruction import _normalise_request
    from reference_scene_bridge import plan_scene_reference
    from scene_compiler import SceneCompiler
    from scene_registry import extended_registry, scene_font_faces
    normalized=_normalise_request(spec)
    if normalized["delivery_mode"]!="Native":return None
    check=checked if checked is not None else plan_scene_reference(config,normalized)
    scene=normalized["scene_ir"]
    # A recognized kind is not sufficient: its geometry/parameters must
    # also be accepted by the same native scene preparer (no emission).
    try:
        SceneCompiler(extended_registry(fonts=scene_font_faces(scene) or {})).prepare(scene)
    except (ImportError, TypeError, IndexError) as exc:
        raise ValueError(f"Cannot validate the supplied scene geometry: {exc}") from exc
    if not set(check["selected_generator_kinds"])-{"group"}:
        raise ValueError("Provide an authored scene with actual drawable objects, not just empty groups")
    if check["source_sha256"]!=source_hash:raise ValueError("Reference changed during plan inspection")
    return {"stage":"reviewed_plan_bound","source":check["source"],"sha256":source_hash,
            "plan":config.name,"plan_sha256":plan_hash,"plan_kind":"scene_ir",
            "delivery_mode":"Native","object_count_including_groups":check["object_count"],
            "next_action":"To build, reuse the same request and both sources; append --execute --output <new-directory>. "
                          "No deck has been written, rendered or visually accepted."}
