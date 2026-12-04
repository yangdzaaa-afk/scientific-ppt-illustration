# One region for plane material and native texture

Main integration acceptance is complete for the six strict A/B pairs in
[round9-visual-region-macos.json](../assets/validation/round9-visual-region-macos.json).
All twelve pages were actually exported, visually inspected, saved and independently
reopened in PowerPoint16.115.2. Two roots and two independent edge/grain leaves
were moved/recolored in disposable copies. Earlier `not run` statements below
describe worker-only checks at delivery time. Public native files, real PNGs,
source inputs and costs are in the [gallery](figure-gallery.md).

`scene_visual.register_visual_scene(registry, PreparedGeometry)` explicitly adds
`visual_region` to a caller-owned SceneCompiler registry. Nothing is added to
`default_registry`; all existing source/geometry/material modules are unchanged.
Import and registration are lazy. Preparation and emission replay require the
existing optional Shapely/GEOS environment; Office without it refuses clearly.

```python
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_visual import register_visual_scene
registry = register_visual_scene(default_registry(), PreparedGeometry)
result = SceneCompiler(registry).compile(scene)
```

```json
{
  "id": "collector",
  "type": "visual_region",
  "geometry": {
    "region": {
      "op": "polygon",
      "outer": [[0,0],["w",0],["w",140],[0,140]],
      "holes": [[[60,40],[110,40],[110,90],[60,90]]]
    },
    "material": {"recipe":"metal", "roughness":0.28},
    "textures": [{
      "id":"brush", "kind":"brushed", "color":"DDE7EC", "seed":2207,
      "angle_degrees":8, "spacing":"pitch", "width":1.2, "jitter":0.3
    }]
  },
  "transform":{"translate":[220,180],"scale":1.4},
  "style":{"fill":"819CA9","stroke":null}
}
```

The region is the only geometry declaration: no repeated frame/clip/texture
domain. Existing `scene_regions._expression` validates the entire bounded tree;
`_evaluate` computes its local polygon. These private dependencies are explicit
and tested against the real ordinary region adapter, not a copied parser. The
evaluated expression digest and one cumulative transform record are retained.
Inherited nested scale/translation maps local geometry once to final page units.
The final domain's bbox derives a zero-roll `GeometryFrame('plane')`.

`style.fill` is the sole base RGB and opacity source. It must be a solid RGB or
`[RGB,alpha]`; a gradient or `null` cannot act as a material base color. Opacity
multiplies each material layer as in the old material API, not group transmission.
`material.recipe` accepts the existing `metal`, `matte-polymer`, `ceramic` recipes.
Optional numeric controls are specular_strength, highlight_width, edge_darkening,
roughness and a three-value light_direction. All use the host numeric evaluator.
`contact_strength` and `texture_strength` may be omitted or explicitly zero;
nonzero values refuse. There is no second base_rgb/opacity/frame field.

## What can be clipped without changing the paint field

Plane base/diffuse/specular/rim use the same complete rectangular silhouette.
The adapter replaces that silhouette with the native domain compound path.
Because the rectangle is derived from that domain's own bbox, the actual Canvas
off/ext and path viewport must match before/after clipping. Preparation compares
the exact integer encoding; emission checks the actual OOXML again. A mismatch
refuses. Angle, stop positions, RGB and alpha remain unmodified.

This is restricted to those solid/linear fills on that derived plane. It is not
arbitrary gradient clipping, a native paint-frame editor or a fitted remap.
Contact shadows/cues, old small elliptical texture marks, radial fills,
sphere/cylinder material and any independently supplied paint frame are outside
the contract. No geometry or gradient is silently resized to pass a check.
Original native material plans are kept intact and verified with prepare_material;
they are never altered and passed to the old emit_material.

The new finite emitter draws each material role as a separate editable compound
path. Grain/fibre fields and plane highlights remain illustration controls, not
grain-size measurements, physical microstructure or PowerPoint PBR. Keeping an
encoded native field does not establish calibrated display or SVG/sRGB identity.

## Texture passes, style and identity

`textures` is a list of zero to two requests with unique bounded local `id`.
`kind` is brushed/fibers/grain. color/seed/spacing/width are required;
angle_degrees defaults to zero. Brushed accepts jitter. Fibers accepts jitter,
fiber_length (default 12), fiber_gap (default 3). Grain accepts no fiber/jitter
fields. Unknown fields refuse. Seed is a strict integer literal, never rounded
from a numeric expression; each existing spec's seed limits remain unchanged.

Lengths, including defaults, scale exactly once with the cumulative scene scale;
angles, colors, seed and light direction do not. All passes receive the same
final PathRegion and existing kernels clip the actual finite width. Grain remains
the bounded jittered-lattice Voronoi concept from grain-texture.md. Textures have
their explicit opaque RGB; material alpha does not alter texture opacity.
Thin native-collapsed slivers still refuse without repair or increased tolerance.

Legacy order is material roles → request-order texture groups → optional last outline.
`style.stroke` and its already-scaled line_width provide that outline; null means
none. It traces shell/hole boundaries and can extend half its width to each side;
it is not surface-ink clipping. The layout bbox excludes stroke extent, matching
the ordinary scene contract. Explicit cap/join/miter fields remain unsupported
for this custom type under the existing compiler rules.

The compiler owns the unique root scene_id. Material leaves use material/base,
material/diffuse, material/specular, material/rim, without shifting numeric IDs
when a role disappears. Texture groups use texture/<pass-id>, and leaves retain
kernel strand source indices or canonical mother-site pairs. Each leaf records
owner, local_id, role and source_digest; no duplicate root scene_id is written.
The standard compiler objects map lists only real Scene IR nodes. Generated
leaves are editable parts, not invented global Scene IR objects/anchor targets.

Existing nine-point root bbox anchors and anchor re-prepare work normally.
Ordinary root text/path objects can reference the visual root. No custom internal
anchors/native connector protocol or live reflow is added. A whole root move in
PowerPoint moves its material and texture together, but does not recalculate
ordinary external labels, source region, clipping or any parameters.

## Exact cost and bounded work

For K material leaves, texture plans T, domain commands C, optional inner edge
E (0/1, with edge commands EC) and optional outline O (0/1), costs are:

```text
shapes   = 1 + K + sum(T.shape_count) + E + O
commands = (K + O) * C + sum(T.path_commands) + EC
```

The one root group is counted once; each texture plan includes its own group.
No un-emitted old material group is charged. Native gradient stops and output
vertices are counted separately. All are rechecked against actual output XML.
The compiler aggregates declared shapes/commands across all scene objects.

VisualBudget has hard defaults/caps: 4096 region vertices, 2 texture passes,
4 material layers, 1024 total shapes, 20000 path commands, 9 gradient stops,
100000 output vertices, 1000000 clipping input-work vertices, 320 grain sites,
25440 grain pairs, 4019520 grain bisector comparisons, and 20000 reserved finish
input-work vertices. Caps may only decrease.
The adapter also tightens shapes/commands to context maxima, which are global
caps, not a mutable remaining-scene allowance.

For each pass, existing kernel budgets are tightened to the object's remaining
aggregate quota before preparation. Grain thus reserves sites/pairs/comparisons
before allocation; brushing/fibres preflight candidate counts and clipping input
vertices. Recorded work is aggregate reserved input vertices and comparison
counts, not measured CPU time, native memory or a GEOS complexity/error proof.
Region expression work retains existing depth/node/input/result limits and is a
separate stage; max_clip_work_vertices describes texture clipping only. Two passes
do not get two independent copies of the visual work budget. Per-kernel hard
defaults still apply even if the combined object has remaining quota.

`emit_visual_region` deterministically re-prepares the entire finite plan before
the first Canvas call. Existing texture emitters replay their own plans again;
this overhead is bounded and deliberate. Changed commands, fill fields, bounds,
cost/evidence or source requests refuse before mutation. Task-created nodes are
removed on path/pass/group failure while prior node identity/order/XML survive.

## Verification and delivery

```sh
<geometry-python> -B -m unittest discover -s tests -p test_visual_region.py -v
<office-python> -B -m unittest discover -s tests -p test_visual_region.py -v
<geometry-python> -B examples/build_visual_region_benchmark.py --out-dir work/visual-region-new
```

The benchmark has six variants (open metal + brushed, separated polymer islands
+ fibres, notched ceramic + grain) and one complete three-object SceneCompiler
assembly, all using the same IR. Independent GEOS box/Boolean formulas rebuild
the case domains without scene_regions; actual DrawingML compound contours/EMU
are decoded to inspect holes/islands, area and texture width. Old independent
texture/Voronoi oracles check each pass. Actual fills/frames are compared with
fresh unclipped plane source shapes, and exact object/command/stop costs are read
from the final XML. Page labels and arrows are ordinary IR nodes; root labels
use existing bbox dependencies. Parameter changes never require a second frame
or clip edit.

Each native PPTX is audited, ZIP/XML checked and read back by python-pptx. Sources,
scene records, evidence and hashes are retained. Workers do not operate Office.
powerpoint-targets.json names complete root/material/texture leaves for main's
serial render, root move, leaf RGB edit, new save and independent reopen. These
remain `not run` until actual PowerPoint review. Case-level quantization evidence
does not certify arbitrary ideal curves, Boolean topology or display pixels.

## Coordinated finish and publication readability

An optional geometry.finish adds visible interior edge treatment and a defined
layer order. Existing IR without finish retains its prior layer order and shape
geometry. Example, in the same geometry as the region/material/textures:

```json
"finish": {
  "coordinated": true,
  "edge_width": 1.5,
  "edge_strength": 0.42,
  "publication_scale": 1,
  "min_texture_width": 0.45,
  "min_texture_pitch": 4,
  "max_texture_coverage": 0.14
}
```

The coordinated order is base → diffuse → texture pass(es) → specular → rim →
inner-edge → optional outline. Only enabled material roles appear. Texture no
longer paints opaquely over the specular/rim cues. The frozen edit_roles records
this actual tree order, which is enforced when newly created nodes are grouped.

The interior edge is R minus a bounded mitred inward offset of that same R.
Outer boundaries, hole walls and concave boundaries therefore share one source;
the edge never substitutes a background-colored patch for a hole. Its color is
28% of base RGB and alpha is material opacity × edge_strength. This is a finite
visual separation cue, not thickness, bevel geometry, a lighting solution or
PBR. Edge width scales once with scene scale, is limited to 0..8 final px, and
the mitre limit is fixed at 2. If the inset consumes the whole region or native
quantization rejects the band, preparation refuses; geometry is not repaired.
Six source-vertex units per source vertex are reserved before the offset and
difference, with a separate max_finish_work_vertices cap. The offset output has
a four-times-source vertex cap; final band vertices/commands/shapes are charged
to the same total native object quotas. These are work reservations, not a GEOS
runtime or physical bevel certificate.

publication_scale is the intended output-size/page-size ratio in [0.05,4]. It is
only a readability declaration, not a second geometric transform. If the page
has already been reduced to publication size, use 1. Width × publication_scale
and spacing × publication_scale must meet the declared minima. Unreadable/dense
requests are rejected before emission, not silently widened, thinned or reseeded.
The caller can then choose an explicit sparser/larger source parameter.

texture_report provides each pass's final publication width/pitch, exact clipped
ink union coverage, editable piece count, pieces per 10000 publication square
px, shapes including pass group and path commands. total_texture_coverage is the
union across all passes divided by source area, counting overlaps only once;
it must not exceed max_texture_coverage. Coverage/density are drawing/edit-cost
diagnostics, not grain statistics. Existing kernel caps bound the reporting
geometry; reporting unions do not claim a global memory/time guarantee.

## Strict A/B deliverable

```sh
<geometry-python> -B examples/build_visual_region_ab.py --out-dir work/visual-region-ab-new
```

Six pairs cover all three material classes at full size on white and half-size
on a colored background. Both arms are independently compiled from the same
source scene: A uses the prior simple solid + existing native texture emitters;
B uses the new coordinated plane/finish emitter. Neither arm changes the region,
seed, pitch, width, light, camera/page basis, background, label or output size.
The complete frozen preparations are equal; serialized texture group transforms
and every texture leaf's actual spPr are exact-equal. Source JSON, pair evidence
and costs are exported. Half-size pairs use an actually half-sized page and
geometry with publication_scale=1, so they do not apply reduction twice.

The sparse A/B marks avoid presenting a dense old brushed field as an automatic
quality improvement. Per arm, the report lists shapes/commands/stops, texture
piece count, material/finish layer count and edit roles. Independent native ring
decoding checks true hole walls and nested islands around those holes. The A/B
deck files are native; no diagnostic raster is passed off as PowerPoint evidence.
PowerPoint A/B appearance, moving/recoloring and save-reopen remain for main's
serial review, and explicitly remain not run here.

## API for whole-figure composition

The main figure builder can use the same registration/IR to compile visual roots,
then consume the prepared payload without entering its emitter:

```python
prepared_nodes = compiler.prepare(scene)[3]
plan = next(n.geometry.payload for n in prepared_nodes if n.identity == "collector")
region = plan.region                 # exact final source PathRegion, with provenance
bounds = plan.bounds                 # actual native viewport box in final page px
contour = plan.obstacle_region       # decoded native material shell/hole/island snapshot
anchors = dict(plan.anchors)         # existing nine bbox anchors in final page px
from route_paths import NamedObstacle
obstacle = NamedObstacle("collector", contour)
```

This gives automatic labels, curve-arrow planners and spatial modules one shared
region/bounds/obstacle input; users do not retype their geometry. An obstacle
excludes ordinary outline stroke extent and any external annotations. Explicit
ports/arrow tips remain the caller's scientific/layout decision. Other surface
site charts can be projected into the same final page coordinates; no arbitrary
surface warp or hidden cross-module coordinate inference is introduced.

## Subsequent visual work from actual PowerPoint findings

The reported overly flat materials and sphere highlights require actual paired
PowerPoint review at target publication size. This increment improves plane
edge separation, highlight-over-texture ordering and mark readability only.
Do not reinterpret it as a sphere fix. Follow-up work should compare sphere
highlight footprint/contrast, broad matte versus narrow metal responses, and
whether native interpolation creates unwanted flat regions, each on white and
colored backgrounds with the same source/light/size and explicit native costs.
Any sphere/curved-material change needs its own geometric/paint-frame contract
and A/B review; no unrelated shared material kernel was rewritten in this batch.
