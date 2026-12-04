# Native UV area texture on an opaque linear frustum

`scripts/surface_texture.py` maps finite-width **regions**, including holes,
through one existing `ObliqueTube` and orthographic `Camera`. It reuses
`SurfaceMap`, `PolygonRegion`, `prepare_native` and the existing shared-field
tube material compiler. No mature module, recipe, primitive, compiler or default
registry is changed. Preparation returns immutable source, clipped UV polygons,
sampled UV-to-page edge attribution, native quantization evidence, provenance
and exact output costs. Emission replays preparation before writing and rolls
back its new shapes on failure.

Emission also snapshots the existing slide XML nodes' attributes, raw text,
tails and child topology. An exception restores those **same** elements in
place, including removed/reparented nested leaves and their paint order;
retained Python shape/property handles remain attached to the restored slide.
Before returning success it checks that old XML/topology are unchanged and
that the only appended top-level node is its output root. An unexpected old
content change rejects and restores the snapshot. This is the emitter's local
slide-XML contract, not a general transaction over files, package relationships,
other slides or external application state.

`SurfaceTextureError` and `SurfaceTextureBudgetError` derive from `ValueError`.
Reused region/native/material validators retain their own `ValueError`
subclasses for malformed topology, collapsed output or exhausted material
budgets. The missing optional backend raises an explicit `SurfaceTextureError`
with the geometry-runtime requirement. None of these errors emits a fallback.

```python
from oblique_tube_surface import ObliqueTube
from spatial_geometry import Camera
from surface_coordinates import SurfaceMap
from surface_texture import UVMark, prepare_surface_texture, emit_surface_texture

tube = ObliqueTube(7.8, .72, 1.02)
camera = Camera(azimuth=34, elevation=24, origin=(600, 335), scale=68)
mark = UVMark('finish-1', 'concept:electrode',
    ((.04, .18), (.96, .18), (.96, .19), (.04, .19)))
plan = prepare_surface_texture(tube, camera, (mark,))
group = emit_surface_texture(canvas, 'Specimen', plan)
site = SurfaceMap(plan.tube, plan.camera).evaluate(.42, .20)
```

These are authored material-science concepts. UV coordinates, grooves, colored
domains and site markers are schematic declarations, not measured topography,
crystal statistics, adsorption coordinates, receptor structures or optical data.

## Supported source and visibility domain

Only the exact existing `ObliqueTube` is supported: a straight convex circular
cylinder or **linear** radius frustum, with positive end radii. The source axis
is world X and its existing source center remains authoritative:

`F(u,v) = center + (L(u-.5), r(u) cos(2πv), r(u) sin(2πv))`.

`u` is normalized axial length; `v` is circumference turns with the `+Y` seam.
Model lengths use the caller's declared source unit; areas use its square.
`du` and `dv` in `SurfaceMap` are real parameter derivatives, not unit tangents.
The outward normal is `(-slope, cosθ, sinθ)/sqrt(1+slope²)`. The same map gives
world points, normals, projected derivatives and the screen Jacobian. The
piece's `jacobian_abs_range` is the **sampled vertex range**, not a continuous
global bound. No extra pose, perspective, arbitrary mesh unwrap, nonuniform
world transform, bent tube, end-disk UV, transparency or other-object occlusion
is supported. Change the source/camera and prepare again.

The material compiler's camera restrictions apply: the projected axis must be
stable and `abs(view.x) > .04` provides a finite oblique end face. Axial or
edge-on views reject. With `V = Camera.view_direction`, `R=hypot(Vy,Vz)` and
`m=atan2(Vz,Vy)`, the lateral silhouette obeys
`R cos(θ-m) - slope*Vx = 0`. Convexity makes this front side visible independently
of the near cap. Texture uses a **smaller**, declared chart:

`u in [axial_inset, 1-axial_inset]`,
`normal dot V >= min_facing`.

The default `.01` axial inset and `.08` facing guard exclude end rings and the
near-silhouette degenerate strip. The guard's angular endpoints are solved by
`acos((slope*Vx + min_facing*sqrt(1+slope²))/R)`. A nonexistent/stable chart
rejects; no tolerance or facing target is relaxed. These exclusions are visible
texture design choices, not a claim to texture the full silhouette or cap.
Texture may cover any admitted front-facing point, including across the source
periodic seam; mathematical back faces are omitted and reported.

## Finite polygon input and periodic seams

`UVMark(mark_id, source_id, outer, holes=(), color='253C4A', opacity=22)` accepts
finite tuple/list rings. Rings are open (no repeated closing point), have at
least three distinct vertices and are validated as polygon areas without
repair. Bounds are `u in [-.5,1.5]`, `v in [-1,2]`; each mark's unwrapped v span
must be less than one turn. A finite-width stripe is an actual quadrilateral,
so the two edges shrink and curve differently in the projection. Arbitrary
simple finite polygonal pigment patches and true holes use the same API.
Curved source mark boundaries must first be explicitly approximated by the
caller; this module's error target does not cover that upstream approximation.

The producer intersects integer-turn copies `-2..2` against one continuous
front chart. These copies suffice for the bounded source v domain and prevent
an artificial split/double-paint at the canonical `v=0/1` seam. A mark may clip
to multiple islands; holes may remain holes or open at a clipped edge, as the
actual region intersection dictates. There is no union-each-ring workaround.
Empty area is allowed and retained in `clipped_marks`; a point/line-only contact
or mixed lower-dimensional result explicitly rejects through `PolygonRegion`.
Touching/overlapping pigment pieces and insufficient inter-mark clearance reject
after native quantization. No `buffer(0)`, `make_valid`, precision snapping,
silent sliver removal, automatic pitch change or hidden density increase runs.

## Geometric target, native quantization and topology

`SurfaceTextureOptions.tolerance_px` is measured in **final page logical px**
(`10160 EMU/px`, `1 px=.8 pt`). Set the final camera scale/origin before preparing.
Publication examples prepare with a half-scale camera and proportionate fonts
and line widths. Moving/scaling the native PowerPoint group does not rerun UV,
label or route preparation and is not covered by the original page-error target.

For a source UV edge `a+s(b-a)`, let `dθ=2π(bv-av)`,
`dr=(radius_end-radius_start)(bu-au)` and `rmax` be the larger endpoint radius.
An orthographic projection has operator norm `camera.scale`, so

`M = scale * (rmax*dθ² + 2*abs(dr*dθ))`

bounds the projected second derivative norm along that edge. Linear
interpolation has error at most `M/8`; the module halves each failing edge until
that bound meets the page target. This uses a derivative bound, not a midpoint
test, and covers a return/inflection of the projected edge. It has explicit
global point/subdivision and per-edge depth caps. Exhaustion rejects the whole
preparation. The result is an M/L/Z compound path, not a stroked spine of fixed
page width.

The bound is an analytic exact-arithmetic interpolation bound evaluated in
double precision, not interval-certified floating point or a GEOS arithmetic
bound. UV intersection is double precision. The analytic bound alone does not
prove topology of an ideal curved boundary. The sampled page polygon is
validated, then `prepare_native` independently checks its actual Canvas local
`.001 px` integer grid and rounded EMU viewport: winding, distinct vertices,
holes/islands, minimum feature clearance, extent and command costs. Collapsed
or ambiguous output rejects. `min_feature_px` is conservative vertex/segment
clearance, not a complete physical wall-thickness measurement.

UV inset alone does **not** prove that a sampled chord avoids the near end
disk: an admitted interpolation error can exceed a very small axial margin.
The final quantized polygons therefore receive an analytic visible-domain
preflight. A screen ray's squared radial distance minus squared linear radius
is quadratic along the bounded tube axis. Minimizing it checks whether each
native vertex lies inside the true projected convex solid; convexity then
keeps its straight chords inside. Each complete native boundary segment is
also inverted into the near-cap unit ellipse and its minimum squared radius
is checked against 1. A filled-polygon cap-center containment check covers a
disk enclosed without a boundary crossing. Touching or numerically ambiguous
predicates refuse. This is double-precision analytic predicate evaluation with
explicit rejection windows, not a floating point interval certificate. The
loose-tolerance/small-inset failure remains a regression. Callers may explicitly
refine tolerance or enlarge inset and prepare again; there is no automatic
target relaxation or post-emission cover.

The final material uses the round-nine accepted `shared-grid-cover` mode.
Its actual near-cap cubic commands receive the public `native_frame` mapping
to the Canvas grid and EMU viewport, then existing bounded `fill_path`
flattening at `.002 px`. An explicit `.00201 px` conservative checking outset
plus half the actual native cap stroke width protects the emitted cap/outline,
not just the ideal mathematical ellipse. This internal checking contour is
never painted. Its point count is recorded as `native_cap_check_points` and
the existing `RegionBudget` caps its work (10,000 flattening points, 20,000
subdivisions, depth 32); exhaustion refuses. Very short axial insets may need
enlargement even after reducing interpolation error to preserve this outline.

Quantization has a separate `quantization_px` allowance (default `.002 px`).
The maximum source-sample to reconstructed native vertex displacement is
recorded and checked. Its convex interpolation transfers to each polygon edge,
so the analytic sampling target plus this displacement explains the edge error
budget; neither is a PowerPoint pixel bound. Independent dense source formulas
and final OOXML probes measure actual errors without invoking the production
point/projection/bound helper.

## Material coordination and editable roles

The same source/camera/style generates the existing shared-field native tube
material, including its declared illustration highlight. Native solid pigment
regions follow it at the UV mark's explicitly bounded **1..35% opacity**. Thus
they modulate the underlying highlight by alpha instead of replacing the body
with an unrelated fill. End faces are outside the inset texture chart. Pigment
color/opacity are design inputs, not a separate measured BRDF, roughness field,
normal map or physically simulated groove. No transparent-intersection
visibility is inferred from these semiopaque **surface decoration** fills.

`Specimen` contains `Specimen / material` and one native compound path per
clipped mark piece, named `Specimen / texture:<mark_id>:<index>`. A piece carries
mark/source IDs, periodic shift, source digest, path-command count and hole
count. Its single fill/color is directly editable; changing one pigment piece
costs one native shape regardless of its hole count. The body retains all
existing material roles and editing costs. Manual native edits remain static.

## Density and resource accounting

Default budgets are hard ceilings; callers can only lower them:

| Resource | Ceiling |
| --- | ---: |
| Input marks / aggregate ring vertices | 64 / 4096 |
| Holes per mark | 32 |
| Clipped pieces / sampled boundary points | 128 / 12000 |
| Adaptive subdivisions / depth | 16000 / 20 |
| Total native path commands | 13000 |
| Total shapes, including both material and outer groups | 192 |
| Total native material gradient stops | 1024 |

The existing material compiler separately keeps its established caps for color
patches, stops, samples and commands. `costs` records actual input/clipped
vertices, points, subdivisions, holes, pieces and combined native output costs;
caps are not process-memory/time limits. `source_surface_area` integrates the
linear radius over the clipped UV polygon (centroid first moment) and is in
model-unit². `native_screen_area` uses decoded native polygon coordinates.

`native_pigment_coverage` divides disjoint native pigment area by the analytic
projected area of the guarded chart. The denominator integrates the true
projected Jacobian; the numerator is the quantized sampled polygon area.
`max_coverage` defaults to `.4` and may only be reduced. This is page-area
coverage, not a measured pore fraction, visual perceptual metric or textured
material property. It prevents substituting arbitrary density for material
appearance and does not resample or delete marks to fit.

## Native comparisons and verification

```bash
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B \
  examples/build_surface_texture_benchmark.py --out-dir /absolute/new/output
```

The destination must not exist. Every run keeps its source parameters and
produces 24 A/B pairs (48 native PPTX files): three concepts, two poses/radius
variants, white/color backgrounds and original/half-scale publication pages.
The concepts are axial electrode finishing, finite-width membrane bands and
declared functional domains on a ceramic fiber. A maps only center spines and
uses fixed page widths/marker sizes; B maps full UV areas, including a true
perforated pigment domain. All material `spPr` XML is byte-equal within each
pair; geometry, camera, light, background and page size match. A is the
deliberately unqualified area-mapping baseline, not a second scientific result.

Three additional complete conceptual figures reuse the shared material/texture
source, a UV site, the existing explicit curve-scene adapter's automatic labels
and a C1 arrow. Its obstacle is a conservatively inflated simplified true
source contour, not an obstacle bounding box. Labels have the existing local
font-file/FreeType/RAQM evidence; no PowerPoint typography calibration is
claimed. The arrow links authored concepts and does not assert transport or a
chemical reaction. Native source IDs remain separate from the annotation IDs.

The frozen manifest records file/source SHA-256, source parameters, actual
shape/command/stop counts, generation seconds, role editing costs, independent
UV clips/holes/density and source-formula vs actual OOXML edges. Complete-figure
probes reconstruct the analytic body, native text boxes, sampled actual cubic
shaft with width, complete arrowhead and site center. Fixed-seed-free inputs
are deterministic; runtime seconds and package timestamp fields may vary.
Python ZIP/XML parsing, native audit and Python re-open do not validate actual
PowerPoint display. PNGs are labeled **SOURCE DIAGNOSTIC — NOT A POWERPOINT
RENDER**; representative flat gradient stops are used there only for geometry
inspection. All real PowerPoint render/edit/save/reopen stages remain **not run**
in this worker. `powerpoint-targets.json` names root, material, pigment, site,
label and arrow leaves for main-session serial validation.

Focused tests cover independent points/normals/Jacobians and exact source-area
moments, finite-width narrowing, mirrored views, visible seam with hole,
silhouette/end clipping, page-scale tolerance, density quadrature, strict bad
inputs/budgets, native topological collapse, prepared/OOXML tampering, output
rollback and optional-backend refusal. Import and record validation work in the
Office interpreter; preparation explicitly requires the existing Shapely
geometry environment. No environment was installed or upgraded.

## Algorithm sources and further work

Read through Firecrawl on 2026-12-04:

- [PBRT 4e, Texture Coordinate Generation](https://www.pbr-book.org/4ed/Textures_and_Materials/Texture_Coordinate_Generation):
  cylindrical periodic coordinates and derivatives. Its cylinder axis convention
  differs from this project's existing world-X `ObliqueTube` chart; the source
  geometry convention is retained here.
- [Shapely 2.1.2 intersection](https://shapely.readthedocs.io/en/2.1.2/reference/shapely.intersection.html):
  set intersection and explicit precision-grid behavior. This implementation
  uses the existing double-precision region API with no precision-grid repair.
- [Existing surface coordinates](surface-coordinates.md),
  [shared native fields](shared-color-fields.md) and
  [visual development](visual-development.md) define the reused geometry,
  shader and actual-rendering boundaries. Round-nine shared cylinder and
  round-eight tubular-interface PowerPoint PNGs were read before development.

The bounded area API can next supply genuine curved obstacle footprints for
labels and clip masks in the same chart. General SVG clipPath integration,
curved-source polygon edges, silhouette-complete texture, cap charts, posed
nonlinear surfaces, mesh unwrap and textured transparent occlusion remain
separate tasks. No default Scene adapter is introduced in this round.

## Main-session PowerPoint acceptance (2026-12-04)

The worker-only `not run` statements above describe development provenance.
The main session subsequently exported, saved and independently reopened all
48 A/B pages and three combined figures in PowerPoint 16.115.2. Six actual-render
contact sheets cover the full matrix; full-size integrated/publication views and
the annular-domain hole were inspected separately. Three root moves and three
independent pigment move/RGB edits, including the compound hole, persisted on
independent reopen. Final-source regeneration matched all 1,887 non-core ZIP
members of the rendered sources; only `docProps/core.xml` was excluded.

[R10 evidence](../assets/validation/round10-texture-macos.json) and the
[native gallery](figure-gallery.md) bind the source, actual PNGs, finite costs
and editing scope. These are static authored concepts; the point-marker A arm
of functional-fiber deliberately differs from B's finite region. The shared
material body is identical. No physical texture or general unwrap is inferred.
