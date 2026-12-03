# SVG clipPath to editable native contours

`scripts/svg_import.py` now adapts a finite local SVG clipping subset to the existing `path_regions` API. A pure fill becomes one native compound `path` in the Scene IR; a source with a visible solid stroke has separate native fill/stroke paint paths inside a semantic source group. Holes and disconnected islands stay inside each editable paint object. The PPTX contains no SVG picture, raster substitution, or live SVG clipping relationship. Existing groups and deterministic instance IDs remain, with the source document hash, source IDs, use instance paths and clip provenance in the scene sidecar.

This is sampled contour geometry. The user chooses an adaptive curve tolerance in final page logical pixels; its topology and approximation limits are explicit below. PowerPoint rendering and actual editing are separate acceptance steps.

```python
from svg_import import import_svg
from svg_clip import ClipOptions
from scene_compiler import SceneCompiler

scene = import_svg(svg_xml, clip_options=ClipOptions(
    tolerance=.025, min_feature=.002, max_points=50000,
    max_instances=1000, max_output_commands=12000))
compiled = SceneCompiler().compile(scene)
compiled.canvas.save(new_pptx)
```

```bash
"$GEOMETRY_PYTHON" -B scripts/compile_svg.py --svg source.svg --validate-only
"$GEOMETRY_PYTHON" -B scripts/compile_svg.py --svg source.svg --output new.pptx \
  --clip-tolerance .025 --clip-min-feature .002 --clip-max-points 50000 \
  --clip-max-instances 1000 --clip-max-output-commands 12000
```

The optional geometry environment is required only when clipping is actually evaluated. Unclipped solid SVG imports retain the existing dependency and return-value behavior. The API adds the optional keyword `clip_options`; existing calls remain valid. Native gradients still default to `gradient_mode="strict"`, which rejects gradients. Explicit `native-approximation` remains uncalibrated and does **not** permit clipped gradients.

## Supported semantics

| Feature | Accepted subset |
| --- | --- |
| Definitions | `clipPath` with a unique ID, directly inside root-level `defs`; optional local `clip-path` on the clipPath itself |
| Clip children | Supported basic geometry or a `use` directly referencing basic geometry; multiple children form the union of their individual silhouettes |
| References | One local `href` or `xlink:href`; local `clip-path="url(#id)"`; missing, external, duplicate and cyclic references reject, including unused definitions |
| Interior | Inherited `clip-rule="nonzero\|evenodd"` on clip geometry; subject `fill-rule` separately selects subject interior; `fill-rule` does not replace `clip-rule` |
| Frames | `userSpaceOnUse` (default), `objectBoundingBox`, invertible affine transforms on clipPath and children, root viewBox mapping, nested local group/use transforms |
| Nested clipping | Clip child and clipPath-local clipping intersect the child's/clipPath's area; target and ancestor clipping intersect the target rendering |
| Subject paint | Solid fill including RGBA/paint alpha; supported solid stroke outlines with separate paint entities; all clipped gradients reject |
| Subject geometry | Fill: explicitly closed, simple, noncrossing/nontouching rings; strokes may use open centerlines; disjoint islands and nested rings/holes; valid polygonal Boolean output |
| Empty output | Empty intersections omit the leaf, prune empty groups, and retain the omitted leaf's ID/source/instance and reason; wholly empty final SVG scenes reject |

Clip shapes use geometric silhouettes regardless of their fill, stroke or paint alpha. The noninherited `clip-path` property does not flow from a parent to its children as a new local property; the parent's rendering clip still intersects all descendants. `clip-rule` does inherit. Presentation attributes and supported inline declarations follow the existing local-override rules. Explicit `clip-path: inherit`, CSS stylesheets, CSS transforms, text, symbol/viewports, mask/filter, geometry percentages/physical lengths and foreign elements remain unsupported.

For target matrix `T`, bbox mapping `B=[w,0,0,h,x,y]`, clipPath transform `C` and child matrix `S`, the page-space clip controls are `T @ C @ S` for user-space units and `T @ B @ C @ S` for bbox units. `B` uses the original **unclipped geometric bounds**, not the visible fill, stroke outline, an earlier clip result or output-native bbox. Group bboxes include all original expanded descendants in the group's coordinate frame. A use element's supplemental x/y translation applies to the use element itself, including a userSpaceOnUse clip attached to it, as specified by [SVG2 use positioning](https://www.w3.org/TR/SVG2/struct.html#UseElement). A clip on the referenced target additionally uses the target's own transform. To clip in the frame before use.x/y placement, attach the clip to an enclosing group. Zero-width/height bbox mapping rejects.

The [CSS Masking specification, clipPath section](https://www.w3.org/TR/css-masking-1/#ClipPathElement) defines child silhouettes as a logical OR, nested clips as intersections, direct basic-shape use restrictions, and clipping as an operation that does not change inherent geometry bounds. The adapter rejects invalid indirect `use` targets instead of ignoring them. [SVG coordinates](https://www.w3.org/TR/SVG2/coords.html#ObjectBoundingBox) define object-bounding-box coordinates. This reference describes a restricted importer, not complete CSS Masking conformance.

## Geometry, cost and failure boundaries

The adapter transforms parsed M/L/C/Q/Z fill controls into final page coordinates before calling `fill_path`. It then calls `region_boolean` and `prepare_native` and returns the existing `path` Scene adapter. Neither `path_regions`, the scene compiler nor native primitives required modification. Supported visible solid strokes now expand in local coordinates via `stroke_path`, then their area receives the full affine transform before clipping. Fill and stroke remain separately painted, in that order. See [svg-stroke-clipping.md](svg-stroke-clipping.md) for frames, tolerance amplification, stable entity IDs, costs and refusals. Clipped gradients reject because changing the native shape's bounds would relocate its fill frame; preserving or explicitly remapping the original paint frame requires a separate adapter.

`tolerance` bounds parsed cubic/quadratic controls against their sampled pre-Boolean contours. Existing SVG elliptical arcs first become cubics with at most 45 degrees per segment; this earlier arc approximation is **not** covered by that tolerance. The original unclipped imported bounds use analytic extrema of parsed cubic/quadratic paths in IEEE double precision, including the earlier arc conversion. They are not an outward-rounded enclosure. No universal source-arc, Boolean-result, rendered-pixel or source-topology bound is claimed. Reduce tolerance relative to intended gaps and inspect scientific features; a valid sampled polygon does not certify the topology of an unsampled ideal curve.

Before any PPTX write, native preparation simulates the existing Canvas integer path grid and rounded EMU viewport. It checks distinct vertices, winding, island/hole validity and contact, minimum clearance, area change, command cost and vertex displacement. `min_feature` is a sampled/native clearance threshold, not a medial-axis wall-thickness certificate. A native shape smaller than Canvas's .1 px viewport, a collapsed hole, touching/crossing/coincident fill rings, open contours, ambiguous/invalid rings, any nonempty line/point Boolean result and mixed-dimensional results reject. No snapping, repair, implicit closure or discarded line/point fragments is applied.

Existing source/expanded limits remain 1 MB, 2000 elements/nodes, 16 levels and 20000 commands. `ClipOptions` adds document-wide ceilings: 2000 evaluated definition/geometry instances, 100000 sampled points, 100000 curve subdivisions, 2000 Boolean operations, 1000000 work-vertex units and 20000 clipped output commands. Options may lower these and some may rise to the explicit validated cap. The aggregate command budget counts all re-evaluated clip and subject commands. The aggregate work ledger charges three times sampled fill points plus fill output vertices and Boolean input/output vertices; `path_regions` additionally enforces each operation's remaining point/subdivision/work budget, 128 subpaths, 10000 vertices and 64 provenance records. Overages fail deterministically. No caching bypasses expanded instance cost.

Scene metadata records the options, measured aggregate costs, clip definition frames/child sources, omission mappings, arc/bbox policies and error scope. Each output leaf records original bounds, clip chain, fill rule, area before/after quantization, island/hole/vertex counts, measured native displacement/clearance and original region provenance. Output is flattened editable geometry; changing an output contour does not rerun a live clip or preserve a Boolean construction history.

`compile_svg.py` completes import/preparation/compilation first, saves temporary PPTX and sidecar files in the destination directory, then publishes both exclusively. It rejects existing targets and verifies the published files against their staged inode and SHA-256. Rollback attempts to remove only links that pass the transaction identity/content check; replacements already present when that check runs are preserved. A narrow check-to-`unlink()` race remains, so a concurrent replacement inside that syscall window may be removed. The input SVG stays intact. Ordinary failures from optional backend availability, unsupported semantics, budgets and geometry produce no partial CLI delivery. The two publications are separate filesystem operations, not a single crash-atomic pair.

## Scientific integration and verification

```bash
"$GEOMETRY_PYTHON" -B examples/build_svg_clip_benchmark.py --out-dir <new-directory>
"$GEOMETRY_PYTHON" -m unittest discover -s tests -p 'test_svg*.py' -q
```

The original `examples/svg/clip-science.svg` contains six independent component instances:

| Concept | Variant A | Variant B |
| --- | --- | --- |
| Microchannel window | Curved constant-thickness band clipped by two overlapping local windows | Narrower bbox window, nested placement, rotation and nonuniform scale |
| Perforated film | Three layers, a body with two real holes, local-unit clipping and rotation | Same layers, bbox-unit clipping and reflection/nonuniform scale |
| Particle region | Repeated circle components clipped by a window with a hole, including omitted particles | Group-bbox ellipse with local clip transform and a different scale |

`svg_clip_oracle.py` independently samples the authored cubic band/circle/ellipse formulas at 4096 intervals, builds hand-specified rectangles/holes and composes transforms without importer helpers. It decodes actual DrawingML path-grid coordinates through the EMU-rounded native frame, then compares area, symmetric difference, Hausdorff distance and hole/island counts. The per-case threshold is the chosen flatten tolerance plus .01 page px for these cases' arc conversion, dense reference sampling and native rounding; this is a test threshold for the authored examples, not a universal importer error guarantee.

The benchmark emits a native PPTX, scene sidecar and manifest with 26 independent leaf comparisons, native-only audit, source/instance mapping, costs, two omitted particles and six selected native object names. Values are conceptual and do not represent measured concentration, material or particle data. The listed benchmark is recorded in `assets/validation/round3-geometry-macos-20261203.json`: PowerPoint rendering, visual inspection and save/reopen passed. Representative film and particle compound-path leaves were moved/recolored in disposable copies after ungrouping their ancestors; the source packages were unchanged. Mouse control-point editing and live clipping after path movement were not tested.

## Next interfaces

The [stroke adapter](svg-stroke-clipping.md) now composes local `stroke_path`, `transform_region`, page-space intersection and native preparation with separate paint entities. A remaining gap is a rigorous source-curve offset/topology protocol for all joins and native-safe contour simplification with an explicit error contract; current native-collapse failures remain errors.

Clipped gradients need an explicit paint-frame contract that carries the original gradient field and shape frame through clipping, independently of the final path bbox. The native fill adapter must encode a validated replacement frame, or return an explicit approximation mode with quantified limitations. The current strict/default and uncalibrated-gradient policies remain in force. Arbitrary crossing SVG fill contours need a future winding-aware planar arrangement interface; they must not be enabled by silently repairing GEOS polygons.
