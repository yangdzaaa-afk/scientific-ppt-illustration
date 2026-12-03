# SVG solid stroke outlines through native clipping

The SVG importer supports clipped visible solid strokes by turning each stroke into a local filled outline, transforming that area by the complete object/use/viewBox affine map, and intersecting it with the existing page-space clips. The output consists of real editable native compound paths. No SVG image, raster fill, average-width substitute or live SVG clipping relationship is used. The underlying `path_regions`, `scene_compiler` and native primitive modules are unchanged.

```python
from svg_import import import_svg
from svg_clip import ClipOptions
from scene_compiler import SceneCompiler

scene = import_svg(xml, clip_options=ClipOptions(
    tolerance=.1, stroke_round_tolerance=.1, min_feature=.001,
    max_round_vertices=50000, max_transformed_vertices=50000,
    max_paint_entities=1000))
compiled = SceneCompiler().compile(scene)
compiled.canvas.save(new_output)
```

```bash
"$GEOMETRY_PYTHON" -B scripts/compile_svg.py --svg source.svg --output new.pptx \
  --clip-tolerance .1 --stroke-round-tolerance .1 \
  --clip-max-round-vertices 50000 --clip-max-transformed-vertices 50000 \
  --clip-max-paint-entities 1000
```

The existing entry points and optional lazy geometry dependency remain. Pure fill imports keep their previous node shape and deterministic IDs; unclipped strokes keep their existing native-stroke schema and similarity-transform restriction. This new area conversion runs only for a subject under a local or ancestor clip. An unused clip definition does not enable outlining for unrelated subjects.

## Accepted paint and geometry

The inherited subset is unchanged: solid stroke/currentColor, RGBA alpha multiplied by stroke-opacity, finite nonnegative width (zero paints no stroke), butt/round/square caps, miter/round/bevel joins and finite miter-limit ≥1. Initial values remain width 1, butt cap, miter join and miter-limit 4. Presentation properties inherit; supported local inline declarations override local attributes. A visible outline requires positive width and nonzero resolved alpha. Invalid unsupported paint/style values reject even if hidden or invisible.

Open M/L/C/Q centerlines are accepted for stroke-only subjects, including multiple subpaths. Closed centerlines receive joins without endpoint caps. Move-only or wholly zero-length runs reject; this importer does not implement SVG zero-length round/square point caps. Repeated zero edges within an otherwise valid run follow the existing stroke kernel and are counted. A painted fill still requires explicit closure and the existing simple-ring rules: successful stroke expansion does not make an open, crossing or ambiguous fill valid. The clipPath's own children still contribute geometric silhouettes independently of their paint or stroke.

Dash arrays/offsets, markers, vector-effect, paint-order, context paint, CSS stylesheets/transforms and unknown fields reject. There is no default substitution for these semantics. Gradient strokes reject. Clipped gradient fills still reject, including in explicit native-approximation mode. Unclipped gradients remain strict-rejected by default; their explicit native approximation remains uncalibrated, with no SVG displayed-color equivalence or error bound.

The defaults and fill-before-stroke order follow [SVG 1.1 painting](https://www.w3.org/TR/SVG11/painting.html), while the finite subset and zero-length refusal are importer restrictions. SVG's [coordinate transformation model](https://www.w3.org/TR/SVG2/coords.html) and the accepted [use.x/y effect frame](https://www.w3.org/TR/SVG2/struct.html#UseElement) remain in effect. Clipping [does not change inherent geometric bounds](https://www.w3.org/TR/css-masking-1/#ClipPathElement).

## Local frame and error evidence

For `A=[[a,c],[b,d]]`, the adapter uses `L=nextafter(hypot(a,b,c,d),+∞)` as a conservative Frobenius upper bound on the spectral norm. Page-space centerline tolerance `εc` and round sagitta tolerance `εr` become local values rounded downward from `εc/L` and `εr/L`. It calls `stroke_path` in that local user frame with the original declared width/cap/join/miter-limit, then `transform_region` with the entire affine matrix. This handles reflection, shear and nonuniform scale without replacing the shape with a constant-width page-space stroke.

The finite condition indicator `L²/|det(A)|` must not exceed 1e8. Singular/ill-conditioned matrices, unrepresentable local tolerances, round segment-budget failures, invalid area geometry or native collapse reject. Native coordinates also retain the existing bounded numerical range. This condition threshold is a conservative refusal policy, not a proof that every accepted ideal SVG geometry is numerically exact.

Each stroke entity records the matrix, original local width, norm/condition indicators, requested local/final tolerances, measured centerline approximation bound multiplied by `L`, disk sagitta multiplied by `L` and (where provided by the kernel) the pre-Boolean round disk-sweep set-distance bound multiplied by `L`. The provenance keeps local stroke parameters and transformation/Boolean/native records.

These scopes remain separate:

- Existing SVG arcs first become cubics with at most 45 degrees per segment. That conversion error is not included in the adaptive cubic/round tolerance.
- Round joins with round caps (or closed paths with round joins) inherit the kernel's pre-Boolean disk-sweep set-distance bound. This does not certify source topology, Boolean output or displayed pixels.
- Butt/square caps and miter/bevel joins are defined by the existing sampled-polyline primitive construction; no universal ideal-curve offset bound is claimed. Miter ratios exceeding the finite limit become bevels, counted in provenance.
- GEOS arithmetic and contour topology, and actual DrawingML grid/EMU rounding, are later stages. `prepare_native` validates sampled/native topology, clearance and displacement; those measurements do not become a universal source-curve proof.

Some valid smooth curves produce near-coincident vertices in the current primitive-union region and fail native quantization or minimum-clearance checks. For example, `M20 20C20 100 100 100 100 20` at width 8, round cap/join and default .05/.05 page tolerances can reject with a native-collapse error. This is retained as a regression. The importer does not silently simplify, snap, repair or increase tolerances. A caller may explicitly choose different tolerances and revalidate the intended geometry; a smaller tolerance is not guaranteed to avoid grid collisions. Subgrid widths/holes and line/point-only clip results also reject.

## Paint entities and source identity

A clipped source with a visible stroke becomes a semantic group under its original generated `svg_N` ID. Its paint leaves are deterministically `svg_N_fill` then `svg_N_stroke`, when those roles survive. Each is a native filled path with `stroke=None` and line width zero. Different colors/alphas are not unioned; their overlap is painted in SVG's default order, preserving compositing. Both leaves carry the original source ID/tag and use instance_path, plus `semantic_source_scene_id`, `paint_role` and `source_paint_id`. The original group records the ordered role mapping and whether each role emitted.

An absent fill is omitted independently, as is an empty clipped fill or stroke. Transparent fills retain the existing strict policy: their geometry is validated and they remain alpha-zero paths if nonempty. To accept an open stroke-only centerline, use `fill="none"`; alpha zero does not bypass fill closure/topology checks. Omission records identify the exact role and reason. A surviving counterpart retains the semantic source group and source mapping. Pure fill-only old fixtures retain their leaf IDs/schema; invisible or zero-width strokes keep the previous fill behavior. Completely empty final scenes still reject. Original unclipped geometry, including all group descendants, determines objectBoundingBox; stroke expansion and already-clipped/native bounds do not replace it. The current finite policy still refuses degenerate zero-width/height object bboxes for bbox-unit clips.

Generated paint leaves add one level of grouping and extra nodes, all checked by the existing SceneCompiler node/depth/command limits before Canvas creation. IDs and provenance are deterministic for fixed source/options. Native paths carry editable outline geometry, not a live stroke-width control or a re-executable clipping history; moving one leaf does not recompute its source stroke/clip.

## Aggregate budgets and transactional publication

`ClipOptions` retains source/expanded/flatten/Boolean/work/output limits and adds `stroke_round_tolerance=.05`, `max_round_vertices=100000`, `max_transformed_vertices=100000`, and `max_paint_entities=2000`. Integer/boolean/nonfinite invalid values reject. Round and transformed caps may rise only to 200000; paint entities cap at 2000. The existing per-operation region limits (10000 vertices, 128 subpaths, 64 provenance records, 256 round quadrants) continue to apply.

The document ledger counts every evaluated stroke's input commands, sampled points and subdivisions; exact primitive vertices from the kernel; exact disk vertices derived from sampled points/zero-edge/subpath/disk-segment records; transformed area vertices; fill/stroke paint attempts including empty intersections; Boolean input/output work; and emitted native commands. Work additionally charges local/output/transformed area vertices. For round styles, each call's **total** primitive work is conservatively capped by remaining round-vertex allowance before allocation; this can refuse a call before its exact disk total alone reaches the limit. No shared instance cache bypasses costs. Metadata describes this conservative gate separately from the exact measured counters.

All parsing, expansion, fill validation, stroke expansion, transforms, intersections, budgets and native preparation finish before Canvas/output publication. The existing CLI publishes staged PPTX+sidecar exclusively, verifies identity/content and attempts to roll back only links that still pass its ownership check. A replacement already present when that check runs is preserved. There is a narrow residual time-of-check-to-unlink race: a replacement between the ownership check and `unlink()` may still be removed; this syscall window is not eliminated. The pair is not one crash-atomic filesystem operation. Tests cover invalid-import/no-output behavior and staged-link replacement before rollback, not replacement inside that syscall window. See [the review addendum](svg-stroke-r4-handoff-addendum.md).

The read-before/read-after publication snapshot compares device, inode, mode, link count, size, mtime_ns and ctime_ns, excluding atime because hashing itself may update access time. SHA checks, exclusive links, post-publication identity/content checks and rollback ownership rules remain. A regression sets an old atime, verifies a successful unchanged-content read, and separately rejects identity/metadata/content changes.

## Integrated scientific benchmark

```bash
"$GEOMETRY_PYTHON" -B examples/build_svg_stroke_benchmark.py --out-dir <new-directory>
"$GEOMETRY_PYTHON" -m unittest discover -s tests -p 'test_svg_stroke_clipping.py' -q
```

One original SVG defines reusable tubing, trace and fiber components, each instantiated twice through the regular importer:

| Concept | Variant A | Variant B |
| --- | --- | --- |
| Clipped microchannel tubing | Curved round outline with visible cap and local rectangular window | Same source, nonuniform area transform and original-geometry bbox window |
| Conductive trace over perforated film | Separate fill .38 / stroke .82 alpha; mitered outline and real fill/stroke holes | Reflected nonuniform variant with visible bevel corners |
| Fibers through material windows | Smooth round-cap stroke clipped into two native islands | Square-cap/sheared variant, separately clipped islands |

The generator declares .4 page px centerline and .4 page px round tolerances. Its independent oracle evaluates smooth cubic offsets using analytic derivatives and 4096 sampled local normals, independently constructs round cap arcs, transforms those outlines into world space, and uses analytic closed-rectangle miter/bevel geometry. It does not call the importer, stroke_path, flatten_path or their matrix helpers to produce the reference. Actual native DrawingML path coordinates are decoded through the integer grid and EMU-rounded frame, then compared for area, symmetric difference, Hausdorff distance and holes/islands. The saved PPTX is reopened and compared again. An .85 page px test threshold applies only to these authored cases, including independent sampling/native rounding; it is not a universal SVG/Boolean error bound.

The manifest reports eight paint-entity comparisons, six variants, source/role/native names, costs, local/final error metadata, generation time, hashes, native-only audit and selected move/recolor targets. Geometry and dimensions illustrate concepts rather than measured tubing, conductivity or fiber data. Actual PowerPoint rendering/edit/save/reopen has not been run by this worker; main must perform and record those checks separately. No XML or numerical result should be described as actual PowerPoint acceptance.

Next gaps are native-safe simplification with an explicit topology/error contract for near-coincident region vertices; a rigorous ideal-offset contract for additional curve/cap/join combinations; correctly defined zero-length point caps; and a gradient paint frame independent of final clipped bounds. None is silently enabled by this slice.
