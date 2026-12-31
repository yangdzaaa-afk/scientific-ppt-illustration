# Shared labels, contours and C1 arrows in Scene IR

Main acceptance now covers three strict native A/B pairs and one external-entity
composition in PowerPoint16.115.2: actual export/visual inspection, save and
independent reopen all passed. Reaction and device roots and head leaves were
also moved/recolored in disposable copies. See [the bounded record](../assets/validation/round9-curve-scene-macos.json)
and [public PPTX/PNG/source gallery](figure-gallery.md). Worker-only pending
statements later in this document are historical delivery scope.

`scene_curve_arrows.py` registers the explicit `curve_arrow_scene` kind. One
geometry object declares the canvas, real polygon obstacles/holes, forbidden
regions, font-based labels and directed route ports. Label layout runs once;
the same resolved contours, placed conservative text frames and leader ink
then protect visibility routing and C1 curve fitting. No manual polyline is an
input. Obstacles can be drawn directly from that one declaration, so a caller
does not need a second visual contour copy.

```python
from font_metrics import resolve_font
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_curve_arrows import register_curve_arrow_scene

registry = register_curve_arrow_scene(default_registry(), PreparedGeometry,
    font_faces={"sans": resolve_font("Arial")})
compiled = SceneCompiler(registry=registry).compile(scene)
```

This is opt-in. `default_registry()` and the old `label_scene` adapter keep
their existing behavior and native output. JSON cannot load modules, select
font files, or register Python callbacks. Import/registration work without
Shapely; preparation explicitly refuses an unavailable optional backend.

## One source and the compatible label hook

The base schema is the existing label-scene contract: `canvas`, `obstacles`,
`forbidden`, `labels`, `routes`, `leader_width` and lowerable `budgets`.
All local IDs are unique across these categories. Source/target IDs must refer
to declared label or obstacle/forbidden source IDs. Rings, holes, multipart
limits, font aliases, actual FontFace family/style checks, font SHA pinning,
bounded parameter expressions and label placement are parsed by the existing
adapter, rather than by a second font/label implementation.

The only old-module extension is `make_label_scene_preparer(...)` with trusted
optional data hooks. Its post-layout `preparation_hook` receives frozen `LabelRoutingPreparation`, which
exposes the already parsed local route requests, real local NamedObstacles
(including placed label rectangles), page-space leader paths, item/source map,
budgets and canvas. The hook receives the completed existing label payload
and context. With a hook, legacy straight-route solving is deferred to the
consumer; without it the previous code path and payload stay unchanged.
The pre-layout `layout_budget_hook` receives only validated
`(label_id, maximum_candidate_leader_calls)` rows so a consumer can reserve
the legacy label router's fixed work before it executes. It does not change
font selection, text parsing, the layout algorithm or its default limits.
The hook itself is Python-only. The new adapter consumes it, maps all shared
regions/ports to page space once and calls existing `route_paths` and
`curve_arrows`. It does not change their source or default protocol.

`draw_obstacles` defaults to `true`: every declared obstacle becomes one native
compound path, preserving holes and parts, using inherited fill/stroke. Set it
to `false` when another caller-owned visual representation already exists.
Before routing, drawn compound obstacles are mirrored onto the exact native
path/EMU grid and the resulting shell/hole/island topology is validated without
repair. Planning protects that actual encoded contour while retaining the
original declared contour for drawing/source evidence. Collapsed microholes
or newly touching rings refuse before Canvas. Forbidden zones and routing
protection rectangles are never drawn as bodies.
A non-drawn forbidden frame around the canvas prevents arrows from escaping
the requested local canvas. If an obstacle outline is visible, half the actual
page stroke width is added to the required centerline/curve clearance; this
also conservatively protects labels and other exclusions by that extra amount.

## Directed route requests and explicit candidate strategies

Each `routes` row retains all existing route fields and adds explicit
`source_direction`, `target_direction` and `strategies`. For example:

```json
{
  "id": "conversion", "source_id": "reaction:feed",
  "target_id": "reaction:product",
  "source_ports": [{"point": [35, 135]}],
  "target_ports": [{"point": [465, 135]}],
  "source_direction": [1, 0], "target_direction": [1, 0],
  "clearance": 3, "width": 1.8,
  "head_length": 10, "head_width": 7,
  "smoothing": 5, "lead_length": 14, "curve_tolerance": 0.1,
  "strategies": [{"routing_margin": 0}, {"routing_margin": 8}],
  "max_nodes": 250, "max_visibility_edges": 60000,
  "max_search_states": 30000
}
```

Distances and ports are local logical px; font sizes retain the existing
PowerPoint-point convention. Positive uniform context scale applies to all
lengths, widths, tolerances and obstacle/label positions; directions stay
unitless. Root layout/anchors trigger complete deterministic re-preparation
at the new translation, using the existing compiler contract. The root declares
a conservative canvas-based layout frame expanded for bounded curve/head
control reach and any drawn obstacles, rather than a route-choice-dependent
tight box. Its anchor frame is therefore translation covariant even when the
native-grid phase changes. Ports, derived direction stubs and tips outside
the declared canvas are explicit failed candidates.

A port's optional `arrow_tip` plus `obstacle_id` retains the old terminal
exemption contract: the tip must lie within its named target, and only the
head may enter that obstacle. No source exemption is supported: any
`arrow_tip` or `obstacle_id` key on a source port is rejected, including an
explicit null value. Fixed short
direction stubs of `lead_length` are derived from the declared ports before
visibility routing, then become part of the actual route. This guarantees
that the fitter checks the supplied endpoint tangents rather than inferring
a scientific direction from an arbitrary graph edge. The stubs, full shaft
and head are all rechecked against the shared contours and existing ink.

At most four explicit strategies are accepted. Each has a nonnegative
`routing_margin`, optional zero-based `source_port_index` and
`target_port_index`. Candidates are evaluated in exactly the listed order, then
the default `selection_policy="naturalness"` chooses the lowest measured score
among **all feasible permitted candidates**, using strategy index to break ties. An optional
per-route `max_attempts` can lower the number tried. Margins affect graph
inflation only; the original complete-ink clearance is never lowered. Source
and target port arrays remain bounded to 16 entries each, but only the
explicitly selected pair is routed per candidate. There is no hidden Cartesian
product search or fallback strategy.

Default new curve fields are `head_length=9`, `head_width=7`, `smoothing=3`,
`lead_length=14`, `curve_tolerance=.025`, endpoint-angle tolerance `8°`, and
RGB ink `365B70`. Directions must be nonzero finite vectors; angle tolerance
is at most `30°`. All nested unknown fields, bool numeric substitutions,
unresolved IDs/ports, invalid fonts and malformed geometry refuse.

## Complete ink, quantization and bounded work

Each candidate produces an actual RouteResult and then calls the existing C1
fitter. It checks adaptive-curve error, full shaft radius, triangle footprint,
endpoint direction, target passage, non-self-intersection and competing routes.
Previous label leaders retain full width plus their native displacement
allowance. Previous arrows contribute their full shaft width, flattening and
native allowances, plus a separately protected head polygon expanded for its
own native displacement. A later arrow cannot silently route through an
earlier arrowhead.

The new composition additionally mirrors the actual Canvas path-grid/EMU
mapping for every selected shaft control and head vertex. The Bernstein
convex-hull property bounds shaft displacement by maximum control movement.
That movement plus any increase in rounded stroke radius must fit the existing
fitter's `.002 px` native allowance. Rounded-zero stroke widths, collapsed
cubic endpoints/handles and collapsed/reversed triangle heads refuse before
Canvas. Native control/vertex errors and actual encoded width are recorded.
The mathematical prepared shaft is parametric C1. Independently rounded
DrawingML controls may have a small derivative-vector mismatch, measured
separately in the final-XML oracle; exact post-quantization C1 is not claimed.

The existing label budgets continue to apply to arrow candidate searches,
including `2000` route nodes, `1,000,000` visibility edges and reserved search states, `2000` shapes
and `20,000` output path commands. The compiler imposes its own aggregate
shape/path caps. New `curve_budgets` can only lower these defaults/hard caps:

| Key | Ceiling |
| --- | ---: |
| `max_arrows` | 32 |
| `max_attempts` | 128 |
| `max_curve_evaluations` | 2,000,000 |
| `max_curve_samples` | 32,768 |
| `max_curve_segments` | 8,192 |
| `max_curve_commands` | 32,768 |
| `max_quality_evaluations` | 2,000,000 |

Each candidate **pre-reserves disjoint** routing node/edge/state caps, quality
evaluation caps and curve evaluation/sample/segment/command caps. Defaults per candidate are 20,000 curve
evaluations, 256 samples, 64 segments and 512 commands; row fields can reduce
them or select bounded higher evaluation/segment/command limits. Failed
candidates consume their reservations. They cannot reset the overall budget.
Quality integration separately reserves 20,000 evaluations per candidate;
the per-route `max_quality_evaluations` can select `[256,200000]`, and the
aggregate ceiling above can only be lowered. The 256-sample cap also makes previous shafts valid bounded inputs to the
existing fitter's competing-route contract. Node and edge values returned by
the router are reported separately; state consumption and failed fitter work
are not exposed by the old kernels, so reservations are not presented as
measured expansions. Kernel node caps limit graph admission, not transient
ring-buffer allocation or process memory. Existing input-ring and attempt
limits still bound that work. These are algorithm budgets, not a wall-time/RSS
isolation policy.

Leader routing inside the legacy label optimizer is **independently** bounded
and pre-reserved. It may call its fixed router once for every candidate label
position, including unselected positions. Each potential call reserves the
actual unchanged kernel caps: 180 nodes, 12,000 visibility edges and 50,000
search states. The pre-layout hook computes one potential call for a fixed
label with a leader, or `max_candidates` for an automatic label with a leader;
no-leader labels reserve zero. This deliberately overcounts skipped/blocked
positions rather than reporting zero work. It is not a measured expansion count.

The new `leader_budgets` can lower independent ceilings of
`max_leader_route_calls=128`, `max_leader_route_nodes=23040`,
`max_leader_visibility_edges=1536000`, and
`max_leader_search_states=6400000`, including zero to disallow that work.
Insufficient reservation hard-refuses **before** label layout can route.
`leader_reservations` retains per-label potential calls and aggregate bounds;
`combined_reservations` adds all leader and arrow node/edge/state reservations
and separately discloses curve and quality evaluations. Lowering arrow route
caps alone does not change the legacy leader router. For example a single
fixed leader plus an arrow capped at 2 nodes/1 edge/1 state reports combined
182 nodes/12001 edges/50001 states, not 2/1/1. Its leader caps remain explicit.

After layout, this new adapter also rechecks **all** encoded leader widths
against **all** label protection frames, each actual inner native text frame,
and other full-width leaders. A leader may touch its own conservative frame
only at its proper endpoint; it may never overlap its own actual text.
This catches an earlier fixed label's leader passing through a later fixed
label, including cases where only thick ink reaches it. Infeasible final
label/leader combinations refuse explicitly; the adapter does not drop the
leader or move a pinned label. The old `label_scene` default is unchanged.

Every attempt records strategy, port indices, status, reason, RouteResult,
every feasible candidate's quality/weighted terms, and reservations. Budget
exhaustion has its own explicit status. If a total budget prevents evaluation
of a permitted candidate, the edge is unplaced even when an earlier candidate
was feasible; a partial search cannot claim the best declared candidate. Default
`failure_policy="reject"` refuses required unplaced edges before any output.
`"report"` returns a plan with explicit unplaced IDs and emits only labels,
declared bodies and successfully placed arrows. The label subgroup preserves
the unplaced/selected summary in native metadata; complete attempt evidence
is in the plan sidecar. Neither mode emits a substitute polyline.

## Executable naturalness policy and A/B evidence

Naturalness is a declared drawing objective, not an inference of reaction
energies or physically optimal transport. Each feasible candidate is evaluated
on its **native-grid cubic controls and actual encoded width/head**. Analytic
first and second derivatives give speed `|r′|`, curvature
`κ=|r′×r″|/|r′|³`, total turning `∫|κ|ds`, and bending `∫κ²ds`.
Control-polygon angles are not used as curvature. Small tangent jumps created
by native rounding are added to total turning as actual endpoint tangent
angles; prepared mathematical shafts remain C1 as before.

Integration starts with 16 parameter panels per actual cubic and uses bounded
adaptive Simpson refinement to depth 16, with absolute edge tolerance `1e-5`
for each local-unit integral and relative tolerance `1e-6` on each accepted
panel. Every derivative/point evaluation consumes the reserved quality cap.
The estimated Simpson residual, minimum sampled speed, maximum sampled
curvature, depth and evaluation count are recorded. Zero-speed samples,
unresolved depth or evaluation exhaustion produce an explicit `quality_refused`
attempt. If any geometrically feasible candidate lacks a resolved quality,
the edge is unplaced, including when another candidate already has a score;
an incomplete quality comparison does not publish a partial winner. These are
numerical estimates; they do not certify unsampled extrema or a global
quadrature bound. The A/B oracle independently uses saved XML, power-basis
derivatives and fixed 2048/4096-panel Simpson per cubic, and reports both
resolution sensitivity and differences from preparation.

Scoring uses local logical px, obtained by dividing page lengths by the uniform
context scale and multiplying inverse-length curvature by that scale. The
dimensionless score is the sum of these explicit terms:

| Term | Weighted contribution |
| --- | --- |
| Length | `(shaft arc length + head-axis length) / 100 local px` |
| Turning | `2 × total absolute turning in radians` |
| Bending | `.15 × 100 local px × ∫κ²ds` |
| Detour | `4 × max(0, path_length / endpoint_chord − 1)` |
| Text/other-ink proximity | `3 × Σ max(0, 1 − measured_gap / 20 local px)²` |

The proximity term measures the union of the current native shaft footprint
and triangle against every placed label frame, explicit forbidden region,
other leader/shaft and previous head. Its shaft distance uses 128 parameter
panels per cubic and the encoded full stroke width; the head is the exact
encoded triangle. This is a soft numerical preference only. Existing bounded
full-ink clearance checks remain hard conditions and are not weakened by a
better score. Head area and vertex footprint are exact for the decoded polygon;
curved stroke footprint distances/areas use measured dense centerlines and
finite circular-buffer discretization and are reported as such.

Edges are still solved in declared order. Each edge chooses the best evaluated
candidate relative to the already selected earlier ink. This is deterministic
sequential coordination, not a simultaneous/global network optimum.
`selection_policy="first_feasible"` provides an explicit comparison rule that
selects the first feasible index while evaluating the same permitted candidates
and consuming the same reservations. It is the old **selection rule**, not a
claim that the old early-stopping search cost is unchanged.

```sh
<geometry-python> -B \
  examples/build_curve_scene_ab_benchmark.py --out-dir /absolute/new/curve-ab
```

The three A/B pairs share exact input contours/holes, parameter text
`T = 298 K   p = 1 bar`, measured font frames, other leaders, background,
dimensions, ports and strategies. Only selection policy changes; the common
source hash and equal reservations are recorded. All outputs use native text.
The final-XML oracle independently checks actual contours/holes, parameters,
other leader full widths, shaft widths, triangle footprints, inter-arrow
separation, source/target tangents and exact native object/command counts.
Every feasible candidate retains its score terms; rejected candidates retain
their reasons. The manifest includes saved-XML arc length, total turning,
bending, sampled curvature, detour, proximity, shape/command/stop counts and
editable text/arrow-leaf counts. A plain solid arrow has zero gradient stops.
At least one B must change the selected feasible candidate and improve the
independently measured score, or generation fails. This does not establish a
universal aesthetic optimum or PowerPoint glyph calibration.

## Minimal composition with external entities and surface points

`external_curve_geometry(canvas=..., obstacle_regions=((id,source_id,
PolygonRegion),...), labels=..., routes=..., forbidden=...)` exports a finite
ordinary Scene IR geometry with `draw_obstacles=False`. The caller reuses its
existing region object; the adapter does not create a second body. Regions
must describe actual external ink footprints, including any external stroke;
no screen pixels or arbitrary shape bounds are inferred. Put additional
parameter strings into `labels`, so the same validated FreeType/RAQM
measurement supplies both native text and the conservative routing exclusion.
Use `forbidden` only for explicitly owned non-text exclusion contours.

For a port from an analytic surface, use an explicit
`SurfaceMap(...).evaluate(u,v).projected` in the same local coordinate system as
those regions and labels. Place the external entity and the curve adapter in
one ordinary Scene group. Its positive uniform transform and root anchor then
move both through the existing compiler once. If a surface mapping is already
in global page coordinates, keep the adapter/group transform identity or map
it explicitly back to the chosen local frame; do not apply two transforms.
`composition_example()` in the A/B generator implements a real-hole external
body, a declared surface point, additional parameter text and a normal Scene
root anchor, and emits `external-entity-composition.pptx` plus source/plan.
An independent saved-XML check confirms complete ink clearance, the anchored
surface port and absence of duplicated body paths.

## Identity, cost and transactional emission

The adapter returns one root group. Inside it are the original label subgroup,
one path per drawn obstacle and an editable shaft per placed edge. By default
each edge also has a head. A route with the JSON boolean `"directed":false`
has just the full-length shaft, with no arrow-tip obstacle exemption; its
directions are endpoint tangents only. Stable
leaf identities are rooted at the Scene IR object ID, including
`<root>/edge:<edge-id>/shaft` and, for arrows, `/head`; each carries source/target identity,
role and selected candidate. Only the compiler-assigned outer root owns the
root `scene_id`. Labels retain their original per-run font evidence.

Declared native costs include both groups and all descendants. Each custom
path M/L/C/Z is counted. Emit verifies actual output counts after grouping.
The frozen prepared object retains finite source JSON, parameter definitions,
transform/style and limits. Before the first Canvas call it replays the entire
label layout, every attempted strategy, selection and native check, then uses
strict type-aware recursive comparison (including real polygon snapshots).
Bool values cannot impersonate numeric evidence. Inconsistent sources/selection and
mutated labels, contours, costs or arrow fields refuse. The existing arrow
emitter also replays its selected source spec. Replays are separate bounded
verification operations, not additional candidate choices.

Path/text/inner-group/head/outer-group exceptions after actual Canvas mutation
remove task-created elements and restore prior order and element identity.
The existing label adapter now remains behind this outer transaction when
used by the new kind. It is not otherwise given new default behaviors.

## Cases and independent evidence

```sh
<geometry-python> -B \
  examples/build_curve_scene_benchmark.py --out-dir /absolute/new/curve-scene
```

The seven full Scene IR cases comprise catalytic-interface conversion, a
fluid path beside a real-hole body, and a scientific network, each in two
size variants, plus a combined auto-label/curve composition anchored to its
title. Both catalytic cases and the combined case demonstrate first-candidate
smooth-clearance refusal followed by success after the declared larger routing
margin. Tests also retain an all-failed real case and report/reject behavior.
Changing body parameters regenerates routing without a supplied polyline.

The independent oracle parses saved DrawingML path grids, EMU transforms and
all enclosing groups, reads actual line widths, reconstructs nonzero filled
contours/holes, and evaluates each actual cubic at 1201 independent Bernstein
positions. It checks complete stroke and triangle ink against actual native
obstacles, independently measured fixed-label protection frames, other full
arrows and the canvas. It verifies source tip/start locations, endpoint tangent
angles, measured C1 derivative residual and exact saved shape/command costs.
Automatic labels are checked for legal footprint and native text containment;
no second font-selection or label optimizer is invented. The measured native
coordinate/clearance results are case evidence, not a universal topology,
Hausdorff or PowerPoint-pixel certificate.

Each original and Python-saved copy passes strict native audit, ZIP CRC, XML
and relationships parsing and Python readback. Python saving is not a
PowerPoint display check. `powerpoint-calibration.json` identifies exact root,
shaft/head and label targets for the main session's serial render, movement,
recolor and save/reopen acceptance. This worker does not operate PowerPoint.

The first version remains single-source/single-target C1 geometry per edge.
No C2/G2, fishhook, branching/merging, variable-width gradient ribbon, reaction
semantics, automatic port extraction or live PowerPoint reflow is implemented.
More expressive width bands can later consume bounded samples of the selected
shaft through `path_algorithms.variable_width_outline(points, widths,
max_points=..., miter_limit=...)`; it returns an M/L/Z band and has its own
crossing/join limits. `contour_geometry.ribbon_path(centerline, width,
samples_per_span=...)` provides a smooth approximate offset-band interface.
Neither preserves the current exact cubic centerline or certifies its full
offset footprint automatically. Composition would need a separate complete
footprint, join, head and shared-budget contract.
