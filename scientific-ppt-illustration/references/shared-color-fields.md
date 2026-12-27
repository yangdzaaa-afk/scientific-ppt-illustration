# Shared native affine color fields

Main acceptance now covers forty actual PowerPoint pages: five families, two
sizes, two backgrounds and legacy/shared A/B. The twenty publication outputs
were rerendered after the font-size correction; original-size sources match
their rendered counterparts in every non-core ZIP member. Save/independent
reopen and two root/two actual gradient-stop edit probes passed. See
[round9-shared-color-macos.json](../assets/validation/round9-shared-color-macos.json)
and [the public source/preview gallery](figure-gallery.md). Worker pending
statements below refer to pre-integration delivery, not current acceptance.

The final twenty-pair actual-raster comparison measures an 88.4–93.9% reduction
in general boundary-neighborhood P95 residual. Isolated profiles are separately
reported; publication and electrode pairs have no admitted isolated window and
therefore record null. Measurement admission checks actual first-subpath paint
coverage, unchanged non-target native geometry/text/style/global frames and
collinear overlap boundaries including T junctions. These are finite sampled
checks, not calibration of PowerPoint interpolation or a universal seam bound.

This explicit opt-in mode improves the independently restarted gradient bands
of the orthographic opaque linear frustum compiler. It preserves the existing
analytic tube, silhouette, end disk, surface normal and illustration shader.
It adds no images, stroke padding, gamma correction or shader/PBR claim.
`color_mode='legacy'` remains the default. Existing default plan records and
native slide XML are checked against untouched source at base
`b6666aa152de8c8970f221e97b54f4c7cfef3f2d`.

```python
from oblique_tube_surface import prepare_oblique_tube, emit_oblique_tube, SharedTubeOptions
plan = prepare_oblique_tube(tube, camera, style=style,
    color_mode='shared', shared_options=SharedTubeOptions())
group = emit_oblique_tube(canvas, 'Channel body', plan)
```

The root/leaf paths, stops and text remain native editable objects. Manual
editing does not recompute geometry or the color field. This mode is not
registered with SceneCompiler and does not alter SVG, UV, material recipes,
radial fills or existing primitives.

## Observed opacity texture, as native grouped paint

For a separately reviewed, isolated source appearance of a **single known color**, `native_color_field.quantized_alpha_tiles(samples, origin, step, levels)` maps a finite scalar opacity grid (fractions 0–1, explicit increasing levels starting at 0) to native rectangular regions. It merges equal horizontal runs and identical runs on adjacent rows; interiors never overlap. Each nonzero bin yields `commands` for a Scene IR `path` and an `opacity` percentage: set its fill to `[RGB, opacity]`, no stroke, and group the bins under a source-linked object. No image, physical pore statistics, hidden surface or extrapolation is generated. The caller must choose and record any spatial sampling/averaging and retain the original; the returned numerical quantization bound is not a screen-rendering error bound. Inspect the actual rendered field on its intended background and keep a simpler candidate if the detailed vector texture renders worse. Budget overflow refuses rather than dropping cells.

## Actual field and frame contract

`native_color_field.py` represents a finite uppercase RGB `ColorRamp` and a
page scalar `u = a*x+b*y+c`. Three page vertices with declared source values
can define the affine scalar with `affine_from_vertices`. Degenerate or
ill-conditioned triples reject. `fit_ramp` tests quarter/mid/three-quarter
samples and first refines stops, with finite sample/knot caps. The source
surface quantizes each evaluated source color once; adjacent output regions
reuse equal source stations/colors. No random or Python-hash choice is used.

`native_frame(commands)` uses the **control hull**, including cubic controls,
that Canvas actually uses for the shape viewport. It predicts both the .001 px
integer path grid and rounded EMU origin/extent. It does not replace this frame
with a true-curve bounding box. `FillFrame` validates those relationships.

`compile_field` rotates the scalar covector into `a:lin@ang`, quantized to
1/60000 degree, with `scaled=0`. It preserves the source field at the frame
center and records the maximum corner parameter change from angle rounding.
The native min/max parameter range comes from the actual EMU viewport's four
corners. Shared source knots are remapped to integer 0..100000 stop positions;
outside the ramp the endpoint color is constant. Different colors collapsing
at one native station reject. The result records angle error, affine parameter
error, stop parameter rounding error, and any extra endpoint RGB rounding.
RGB source/station colors are 8-bit encoded channels. Endpoint quantization can
contribute up to half a channel, so different cropped viewports are compared
with that explicit quantization allowance rather than promised exact colors.

The numerical evaluator interpolates encoded RGB channels. It is an **encoded
comparison model**, not PowerPoint's actual pixel/color-management algorithm.
The existing black/white PowerPoint interpolation counterexamples remain
valid; this work does not infer a general gamma/smoothstep correction.

## One shared field across curved paths

For an equal-radius cylinder, a page direction perpendicular to the projected
axis produces a transverse scalar `u=sin(theta-mid)`, constant along each
generator. The shader is sampled as `C(mid+asin(u))`. When its stops fit the
cap, the whole lateral curved contour has one gradient. A narrower lobe can
exhaust that cap; the same transverse scalar is then retained across a bounded
angular partition, rather than silently increasing stops or changing the light.

For a nonconstant linear frustum, two distinct angular generators are generally
not parallel. One affine scalar cannot make both complete generators two
different constants. Each angular interval is therefore split along a diagonal
into two curved triangular paths. The three source-angle vertex values define
each patch's affine scalar. Adjacent patches use identical source values at the
two ends of a shared straight edge, so their affine restrictions agree along
the **entire** edge before encoding, not just at the vertices. The diagonal
inside each interval has the same property. End arcs remain native cubic arcs.

The same source color ramp over the interval is encoded for both patches.
After angle/stop/viewport rounding, the actual encoded boundary difference is
measured. This construction establishes C0 source-scalar agreement on shared
straight edges; it does not establish derivative continuity, a universal native
pixel seam bound or ideal shading everywhere inside the curved patch.

Geometry arcs and color patches are separate. `max_arc_degrees` still bounds
the arc segments inside a path, but no longer mandates one shape per segment.
The initial independent-frame mode retains the underlay and near cap's native
outer path properties and introduces no overlap band. Its small endpoint
differences remain visible under antialiasing; this is the rejected visual
baseline that led to the explicitly bounded shared-grid-cover mode below.

## Bounded adaptive preparation and costs

`SharedTubeOptions` only lowers the following caps/targets:

| Setting | Default / hard maximum |
| --- | ---: |
| Color patches | 48 |
| Stops per patch | 33 |
| Total stops including underlay/cap | 512 |
| Preparation sample work units | 500,000 |
| Maximum encoded-model channel error | 12 / 255 |
| Encoded-model RMS channel error | 3 / 255 |
| Shared-edge encoded-model channel difference | 2 / 255 |
| Adaptive ramp sample target | 1 / 255 |

Existing `ObliqueTubeBudget` also applies: at most 56 shapes **including the
root group in shared mode**, 1200 path commands, and at most `max_strips` color
patches. Legacy mode retains its old count/record contract. Each reduced cap is
checked against the actual shared output; a one-field cylinder can therefore
pass a four-shape budget even though the legacy 23-strip representation cannot.
The source arc tolerance may be 1 degree without forcing 180 colored shapes.

Ramp refinement occurs before spatial refinement. If a finite stop/knot cap is
exhausted, that candidate interval is split under the same patch/sample caps.
Otherwise candidates are split by their largest encoded-model error. Sampling
uses a fixed 25x25 source grid per candidate and reserves a 15% margin against
the final max/RMS targets. Shared straight edges get 65 samples during prepare.
RMS is angular-interval weighted over a uniform source `(t,theta)` grid; it is
not an image-area or perceptual error. All actual commands, shapes, stops,
sample work and final used knots are retained. Work units count the explicitly
charged fit/sample/edge evaluations, not seconds or process memory.

Failure to meet a target or budget rejects before Canvas. No target relaxation,
automatic recoloring, raster fallback, hidden cap increase or unbounded loop
is used. Preparation retains the original supported view/profile restrictions.
It does not guarantee that every supported legacy source meets the new tighter
color targets at the chosen caps.

`emit_oblique_tube` recognizes the exact new frozen plan class, bounds supplied
collections and costs, and repeats complete deterministic preparation. Typed
recursive equality covers paths, fills, source knots, source camera/style,
budgets, measurements and field/frame evidence. A numeric bool cannot impersonate
an integer through ordinary dataclass equality. Path/group failure after mutation
removes task-created nodes and retains existing user XML/identity.

## Independent native A/B evidence

```text
<office-python> -B -m unittest discover -s tests -p '*color_field.py' -v
<geometry-python> -B -m unittest discover -s tests -p '*color_field.py' -v
<office-python> -B examples/build_shared_color_benchmark.py --out-dir work/shared-color-new
```

The generator reuses the existing three complete scientific figures and adds
two focused diagnostic plates: a rotated cylinder and a shared frustum boundary.
It makes legacy/shared partners at original and .45 publication scale on white
and blue-gray backgrounds. Publication scale is a uniform native parent-group
transform, which the oracle independently reverses. The generator also scales
every explicit `a:rPr`, `a:defRPr` and `a:endParaRPr` `sz` by the same factor,
rounded once to 1/100 pt: PowerPoint did not scale those point sizes when only
the group extent changed. Original-size files are unaffected. A separate
serialized-XML layout oracle compares the original/publication partners,
checking every explicit size, retained text/other formatting, exact local
shape/group boxes and the outer group's extent ratio; presentation size is
checked independently. The initial failing publication images and files are
retained, and fixed publication output still requires actual root viewing.
There are no extra same-kind
scientific templates. `--minimal` generates just the first complete A/B pair.

`shared_color_cases.xml_oracle` starts with source tube/camera/style and final
OOXML. It independently expands normals, shader arithmetic and projection;
reads actual angle/stops/alpha, path grid, EMU transform and group transforms;
and evaluates 65x65 samples per emitted angular interval in the final benchmark.
It does not read `NativeFieldFill`, producer color measurements or production
shade/interpolation helpers. It checks max/RMS model error, 129-point shared-edge
differences, native paired endpoint gaps, exact output costs and worst locations.
Underlay/cap path properties are byte-compared between A/B. Full native audit,
ZIP/XML/relationships and Python saved-readback are separate checks.

PowerPoint rendering, pixel boundary profiles, native edits and save/reopen are
**not run by the worker**. Root should render A/B in the same PowerPoint version
and export chain. Compare predicted boundary strips in raw PNGs, excluding caps,
annotations and true silhouette edges. Fit the surrounding natural color trend
before measuring additional edge jumps; report median/P95/max and worst crops.
The proposed visual gate is >=60% reduction in P95 band jumps with no new visible
diagonal crease or increased dark gaps at original and publication sizes. Record
actual pixel results separately from these uncalibrated RGB model measurements.

## Official representation sources

- [LinearGradientFill](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lineargradientfill?view=openxml-3.0.1): clockwise angle, constant-color direction and scaled/unscaled fill behavior.
- [GradientFill](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.gradientfill?view=openxml-3.0.1): stop list, linear/path styles, tile rectangle and rotation behavior.
- [TileRectangle](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.tilerectangle?view=openxml-3.0.1): inset/outset percentage rectangle and repeated tiling; not used as a projective surface shader.

These define editable XML representation. They do not calibrate current
PowerPoint color interpolation, antialiasing, pixel continuity or print output.

## Native geometry seam follow-up

The initial `a538d14` model improvement did not pass the first actual
PowerPoint visual check. The image still showed thin dashed dark seams and
diagonal boundaries. A whole-side common viewport experiment made shared
integer endpoints agree, but still showed seams and broad dark wedges. Those
PPTX and root-rendered images are retained; a common frame is not treated as an
antialiasing solution or the final recommended mode.

The explicit new option is:

```python
options = SharedTubeOptions(geometry_mode='shared-grid-cover', cover_width_px=.8)
plan = prepare_oblique_tube(tube, camera, style=style,
    color_mode='shared', shared_options=options)
```

`geometry_mode='independent'` remains the shared-mode default. `common-frame`
retains the diagnostic experiment. `shared-grid` enables coherent geometry
without cover ink, and `shared-grid-cover` adds the bounded opaque interior
cover. The legacy default is unchanged.

The final protocol retains **local** shape/fill viewports while placing every
source point on a single page-anchored 10-EMU grid (`1/1016` logical px).
Shape origins are integer grid translates; each native path unit maps to
exactly 10 EMU in both axes. Shared vertices therefore decode to exactly the
same rational page coordinates despite different local bounding boxes. Fill
angles/stations are recompiled against each real local frame. The opt-in
emitter writes this path/xfrm protocol locally; Canvas and other compilers are
unchanged. `FillFrame.encoding='shared-emu-grid'` validates the frame contract.

Endpoint equality alone was insufficient. An independently decoded native
polygon regression exposed a real small self-crossing in an extreme side
patch: the previously fixed diagonal could cross the projected end cubic again
near its endpoint. The new mode selects between the two possible diagonals.
It evaluates all extrema of each cubic's scalar half-plane polynomial, in
source coordinates and after the final grid rounding. A diagonal is accepted
only when both end arcs stay on their respective sides. If neither works, the
source is explicitly rejected. Different diagonal choices retain the shared
affine-angle restriction along the chosen entire line. The underlay exterior
is traced from the final quantized base boundaries after internal edge
cancellation, so it reuses exactly the same native controls. No outer line or
cubic is shifted to hide a gap.

Before emission, exact integer directed line/cubic edges cancel internally;
the remaining boundary must be one closed exterior equal to the underlay.
Exact rational cubic signed-area integration requires every base patch to
retain the exterior orientation and their signed areas to sum exactly to it.
The diagonal extrema check and independent simple-polygon/union tests supply
additional finite topology evidence; the edge counter alone is not described
as a proof of topology. The half-plane test uses a numerical acceptance
tolerance and the independent GEOS oracle uses sampled native cubics. Neither
certifies absolute absence of continuous-curve self-intersection after rounding.

`shared-grid-cover` adds one narrow polygon subpath per common internal edge
to the **earlier** incident shape. It overlaps back into that owner's interior
by at most .08 px and into the later opaque shape by at most `cover_width_px`
(default .8 px, accepted range .05–1 px). There are **zero additional shapes or
stops** from coverage itself; actual extra path commands are charged. Cover is
trimmed away from true outer endpoints; at least 80% of the edge length must
remain covered, otherwise preparation rejects. The examples retain about 97%
or more. The remaining endpoint neighborhood still has exact base geometry,
but no claim of complete pixel coverage is made there.

The cover polygon is clipped by incident straight boundaries and, for the
frustum triangles, conservative inward cubic-control halfplanes. After final
integer rounding, its two halves are certified against the **actual native
base paths**: cubic control hulls are recursively separated from the cover
polygon; the resulting chord homotopy cannot cross it, and a winding test
establishes interior membership. Degenerate contact, containment ambiguity,
excessive trimming, subdivision/sample/cost cap exhaustion or an invalid
diagonal rejects without padding the exterior. The cylinder's broader curved
regions use the same separation/winding certificate. Containment subdivision
is charged to the same preparation sample budget.

Opaque cover beneath a later patch can differ in RGB away from the seam; that
ink is concealed by the later fully opaque base fill. The maximum potential
concealed owner/target color difference is reported separately, including its
possibly much larger value. It is **not** classified as visible model error or
quietly compared with the ≤2 seam target. Actual encoded color agreement at
the original shared boundary is still measured after local fill remapping.
The final model/reference and shared-boundary targets remain 12/3/2. Coverage
is not generalized to transparent shapes, and changing opacity would require
a new compositing protocol.

The final XML oracle splits base versus coverage subpaths. It independently
checks exact global-coordinate boundary cancellation, native endpoint gaps,
each cover's width/length/area/order and dense membership in its incident
decoded polygons. In the geometry interpreter, GEOS on 128-sample decoded
cubics additionally checks base validity, union gaps/overlap, every cover's
outside area and final union exterior expansion. All measured geometry scopes
and tolerances are retained; production containment does not depend on GEOS.

A later independent root review identified an extremely small quantized tail
loop that the 128-sample oracle missed: `Probe / shared-field-08-2 16`, second
cubic versus a straight edge, near cubic parameter `0.9985899835`, point
`(738.608313853, 430.665669100)` page px. Reported penetration is
`2.2227e-7 px` and tail area is `6.69e-10 px²`; additional randomized probes
reported a maximum `1.4e-8 px²`. Those are concrete residual numerical topology
limits. The visible large end wedge regression was corrected, and the stated
decoded coverage/exterior measurements remain evidence for their finite scope;
they do not justify calling every native base curve absolutely simple or
topologically exact. A future bounded task must add analytic native curve/line
intersection refusal or an explicitly qualified shared quantization protocol
for these tiny tails. This publication-font fix does not change that geometry.

Generate the complete new legacy/covered A/B matrix with:

```text
.../python -B examples/build_shared_color_benchmark.py --geometry-mode shared-grid-cover --out-dir work/shared-seam-new
```

Every newly generated A/B figure also places leaders outside their native
text boxes and puts the white FLOW label over a dark native panel. Those
annotation fixes are applied identically to both partners. Older comparison
files remain untouched.

The root has rendered and inspected the minimal covered Channel body probe
in actual PowerPoint. Long dashed lines and edge wedges were visibly reduced;
this is one-page evidence. The final matrix's pixel-normal profiles, publication
scale, colored backgrounds and edit/save-reopen remain root acceptance work.
The worker only viewed root-produced PNGs and did not operate Office. No
universal or cross-renderer seamlessness claim follows from these results.
