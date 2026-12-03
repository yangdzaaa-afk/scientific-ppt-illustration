# One region for plane material and native texture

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

Order is material roles → request-order texture groups → optional last outline.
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

For K material leaves, texture plans T, domain commands C and optional outline
O (0/1), the emitted tree costs exactly:

```text
shapes   = 1 + K + sum(T.shape_count) + O
commands = (K + O) * C + sum(T.path_commands)
```

The one root group is counted once; each texture plan includes its own group.
No un-emitted old material group is charged. Native gradient stops and output
vertices are counted separately. All are rechecked against actual output XML.
The compiler aggregates declared shapes/commands across all scene objects.

VisualBudget has hard defaults/caps: 4096 region vertices, 2 texture passes,
4 material layers, 1024 total shapes, 20000 path commands, 9 gradient stops,
100000 output vertices, 1000000 clipping input-work vertices, 320 grain sites,
25440 grain pairs and 4019520 grain bisector comparisons. Caps may only decrease.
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
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B -m unittest discover -s tests -p test_visual_region.py -v
/Users/yangz/Python/venvs/office/bin/python -B -m unittest discover -s tests -p test_visual_region.py -v
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_visual_region_benchmark.py --out-dir work/visual-region-new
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
