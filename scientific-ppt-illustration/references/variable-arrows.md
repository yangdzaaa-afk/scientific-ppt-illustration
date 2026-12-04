# Continuous-width native scientific arrows

Final R12 main qualification supersedes the worker-only pending status below:
both six-page complementary background matrices and the one-page mechanism
were rendered, inspected, saved and independently reopened in PowerPoint
16.115.2; a complete band's gradient stop and position were edited natively.
See [primary evidence](../assets/validation/round12-variable.json),
[complementary evidence](../assets/validation/round12-variable-alternate.json)
and [public gallery](figure-gallery.md). This covers the listed regular C1
single-head bands; the page-affine color and static-edit limits remain.

`variable_arrows.py` turns an explicit C1 cubic shaft into **one editable native
closed band and arrowhead**. The width is a cubic Bernstein function of
normalized shaft arc length. The RGB ramp is a separate **page affine field**.
Color therefore does not follow distance around a curved arrow: this is not an
along-curve heat map, and neither width nor color implies flux, kinetics,
electron count, or a reaction mechanism unless the caller supplies that meaning.

The R9 actual reaction PNG was inspected before implementation. Its existing
short corner fillets retained long diagonal lines and a flat top. Increasing
stroke width would enlarge those corners. This implementation constructs the
whole visible area instead of decorating a routed line with short thick strokes.
The final polygon approximates continuous offsets and has no internal patch
boundaries. Its head shoulders and tip belong to the same filled path.

## Explicit low-level source

```python
from curve_arrows import CubicSegment
from variable_arrows import (
    VariableArrowSpec, WidthProfile, prepare_variable_arrow, emit_variable_arrow,
)

spec = VariableArrowSpec(
    route_id="conversion", source_id="feed", target_id="product",
    shaft=(CubicSegment((30.,170.), (135.,35.), (295.,35.), (400.,170.)),),
    source_direction=(105.,-135.), target_direction=(105.,135.),
    width=WidthProfile((3.,6.,18.,11.)),
    head_length=23., head_width=29.,
    clearance=3., tolerance=.22, arc_tolerance=.01,
)
plan = prepare_variable_arrow(spec)
shape = emit_variable_arrow(canvas, plan, name="Conversion / band")
```

All coordinates and error/clearance distances are final page logical px. The
shaft ends at the center of the arrowhead base, rather than its tip. By default,
the tip is `base + unit(target_direction)*head_length`. An explicit tip must
agree with the target direction and remain between half and one-and-a-half of
the declared head length. Both endpoint cubic tangents must agree with the
caller directions within the explicit angle tolerance, at most 30 degrees.
The head width must exceed terminal shaft width by at least 20 percent.
The tail uses a straight butt closure; the head has explicit straight shoulders.
There is one forward, filled head. Double heads, fishhooks, barbs, automatic
mechanism interpretation and target-obstacle exemptions are outside this API.

`WidthProfile` requires exactly four finite immutable controls in `[.3,80]` px.
The Bernstein convex hull keeps width positive and bounded. It is evaluated at
estimated cumulative shaft length divided by total shaft length, never at
Bezier `t` or at the index of a sample. Arc length is bounded numerically by
summed chord lengths below and control-polygon lengths above. The remaining
normalized-length uncertainty contributes to the offset error allowance.

The shaft is an immutable tuple of at most 64 exact `CubicSegment` values.
Every cubic must pass a restrictive derivative-cone test: all derivative
controls project positively onto its endpoint chord. This supplies a positive
speed lower bound and rejects many otherwise valid curves instead of silently
repairing them. The Bernstein controls of the derivative cross second
derivative supply a curvature numerator bound. The maximum declared half-width
times that curvature bound must be below `.75` after bounded subdivision.
This is a sufficient local flank-regularity margin, not a global no-crossing
certificate. Every final sampled band/head polygon is also checked for simple,
positive-area topology; `prepare_native` separately checks its actual path-grid
and EMU mapping, winding, minimum feature clearance and distinct vertices.

Adjacent cubics require coincident endpoints within `1e-9` px, relative
complete derivative-vector agreement within `1e-10`, and unit tangent agreement
within `1e-10`. The common cubic derivative factor 3 cancels in these checks.
An absolute `1e-8` handle difference previously admitted a low-derivative
3.58-degree tangent jump; that concrete counterexample is now rejected. Equal
small derivative vectors still pass, and a same-direction speed mismatch also
refuses. The native output contains polygon edges rather than cubic offset
curves, so source C1 is not described as native polygon C1 or C2.

## One whole footprint and one color field

For each admitted subcurve, preparation bounds source control-hull distance to
the chord, rotation of its normal using the curvature/length bound, and width
variation using the Bernstein derivative bound and arc-fraction uncertainty.
Those contributions produce `offset_chord_error_bound_px`. Floating point
arithmetic is not outward-rounded interval arithmetic. The finite polygon
topology check does not certify the topology of all ideal unsampled offsets,
and the allowance is not a general Boolean or rendered-pixel error bound.

The whole serialized band and head are checked equally against every exact
`NamedObstacle`/`PolygonRegion`, including real holes and multipart regions.
Preparation subtracts offset and native vertex-displacement allowances from
the measured gap before accepting the requested clearance. Centerline-only
clearance is insufficient: focused tests include a clear centerline with a
colliding flank, a separate head collision, and a valid passage through a true
hole. No visible piece may enter a target obstacle in this version.

The default paint axis runs from the shaft start to its tip. An optional
`paint_axis=(start,end)` selects another nonzero final-page direction. The
existing `native_color_field.compile_field` maps that one affine scalar through
the actual complete shape's fill viewport and emits native RGB linear stops
with `scaled="0"`. There is no local gradient per small shaft fragment, and
the head does not restart the gradient. At most 17 source knots and the existing
33 native stops are accepted. The finite encoded RGB comparison model does not
calibrate PowerPoint interpolation, color management, antialiasing or print
output. `rendered_color_error_bound` remains null.

## Opt-in Scene composition

```python
from font_metrics import resolve_font
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_variable_arrows import register_variable_arrow_scene

registry = register_variable_arrow_scene(
    default_registry(), PreparedGeometry,
    font_faces={"sans": resolve_font("Arial")},
)
compiled = SceneCompiler(registry=registry).compile(scene)
```

`variable_arrow_scene` reuses the existing trusted label preparation hook and
curve-scene parser. Nothing is registered by default. Import and registration
do not load optional Shapely; geometry preparation requires the installed
geometry interpreter and refuses explicitly when it is absent. JSON cannot
select font paths, Python callbacks or module imports. The old font identity,
font SHA, parameter-expression, label, source/target identity and contour limits
remain in force. Fixed parameter text belongs in `labels`, so its measured
protection frame participates in the same routing problem.

Use the existing `curve_arrow_scene` canvas/obstacle/forbidden/label schema.
Each route requires `width_controls` in place of legacy `width` and retains
explicit source/target directions and bounded `strategies`. Additional fields
are `color_knots`, `band_tolerance`, `arc_tolerance`, `fit_spans` (1–8, default
3) and `handle_fraction` (.15–.45, default .4). All distances are local logical
px and scale uniformly through `PreparationContext`. Final widths and tolerances
must still lie in the low-level domain; too-small publication inputs refuse.
`examples/variable_arrow_cases.py::mechanism_scene()` provides a complete input.

The existing visibility router proposes a path around actual contours, labels,
forbidden frames and previous routes. Its short-corner C1 fitter is allowed to
refuse its own candidate; a successfully admitted graph path can still be used
as a proposal for the new whole-span fitter. `cubic_route` selects at most eight
arc-spaced knots and uses equal shared Hermite handles for C1. It does not
preserve the polyline's clearance. The entire new band/head must pass fresh
regularity, topology, native precision and clearance checks before it is a
feasible candidate. There is no polyline fallback.

The scene checks existing full-width label leaders again. Earlier variable
arrows contribute their complete native area plus offset/native allowance.
The proposal graph uses a separately checked conservative low-vertex envelope
to prevent hundreds of band samples from flooding its visibility graph. That
envelope must cover the full prior area; exact prior ink remains an additional
final obstacle. Graph conservatism can refuse a possible route, never authorize
cutting through the previous band or its head.

Every listed strategy is evaluated within its explicit caps. Among feasible
complete bands, the default deterministic score is:

```text
shaft_length / (100 local px)
+ 2 * measured total tangent turn
+ 4 * max(0, shaft_length / endpoint_chord - 1)
+ 3 * sum(max(0, 1 - whole_band_gap / (20 local px))²)
```

The last term uses label/forbidden/previous-arrow regions. Strategy index
breaks ties. `first_feasible` still evaluates permitted candidates, then selects
the first feasible index. These are finite measured preference terms; the
score is not a physical model, analytic bending-energy certificate or global
route optimum. Visibility or band work/depth budget exhaustion prevents
publishing a partially searched winner. Ordinary infeasible strategies retain
their explicit rejection reason, and failed strategies consume reservations.

## Bounded work and existing-slide protection

Low-level caps are lowerable: 64 source segments, 512 output centerline samples,
1100 native path commands, 50,000 declared work units, subdivision depth 18,
256 obstacles and 20,000 aggregate obstacle vertices. Work units count admitted
subdivision tests and obstacle checks; they are not all arithmetic/GEOS calls,
wall-clock or RSS measurements. The caller may lower each `VariableArrowBudget`
field. Scene caps are 16 arrows, 32 candidate attempts, 1,600,000 reserved band
work units, 16,384 reserved band samples and 35,200 reserved band commands.
Compiler and existing label/curve/router/leader caps apply independently.

Each attempt reserves a disjoint low-level budget and the unchanged old
router/fitter/quality caps, including failed attempts. Old curve/quality work
that is not needed by the new final score remains conservatively reserved;
it is not reported as measured new work. Leader calls separately reserve the
existing fixed kernel limits through the pre-layout hook. Exact output shape,
path-command and gradient-stop counts are checked against saved DrawingML.

Both emitters completely reprepare and strictly compare the typed frozen
payload before Canvas is called. A frozen dataclass alone is not trusted.
The slide transaction retains original element identities, attributes, raw XML
text/tails, descendants and paint order. Failed emission restores the same
nodes in place; apparently successful calls that mutate old nodes or replace
them with equal XML also refuse and restore. Nested user group/leaf handles
remain live. Scope is that slide XML, not relationships, files or arbitrary
external effects. Native edits do not automatically reroute or recompute width.

## Bounded acceptance evidence

The main session rendered, saved and independently reopened the first one-page
probe in actual PowerPoint. It approved the limited candidate: B's continuous
width, single gradient and head shoulders were readable and smooth in that
probe. The worker only read its resulting PNG at
`work/round12-acceptance/variable-probe-powerpoint/variable-arrow-probe/slide-1.png`.
The six final pages, complementary backgrounds and complete mechanism still
require the main session's serial PowerPoint review and native edit tests.
Probe approval is not a universal display or cross-platform certificate.

```text
<geometry-python> -B examples/build_variable_arrow_benchmark.py --probe --out-dir <new-probe>
<geometry-python> -B examples/build_variable_arrow_benchmark.py --out-dir <new-final>
<geometry-python> -B examples/build_variable_arrow_benchmark.py --alternate --out-dir <new-alternate>
```

The six pages are three authored concepts with two geometry/width variants:
protected-interface conversion, device transport and tapered network transfer.
Every page contains A/B at original and `.55` publication scale. The
complementary deck covers original/color and publication/white backgrounds.
A/B have identical centerline, explicit ports, head, ramp, obstacle, labels and
canvas; A uses the source starting width everywhere, B uses the declared width
profile. This is a comparison of width treatments, not a claim of equivalent
flux. Label font sizes and all layout coordinates scale with publication size.

The complete separate mechanism uses one Scene source with a true aperture,
five text/parameter frames and two independently authored relations. The saved
OOXML oracle decodes nested group transforms, whole native outlines, actual
nonempty native text frames, color stops/angle/viewport and exact costs. Dense
source evaluation uses independent power-basis derivatives, length and width
formulas rather than production fitting/offset/color helpers. It measures
boundary distance, curvature and model RGB error, and checks complete arrows
against each other. Numerical measurements do not replace actual PowerPoint
appearance. Native audit, ZIP CRC, XML/relationship parsing and python-pptx
reopen are recorded separately in the local handoff.

The final primary/alternate matrices contain 48 native arrows. Their maximum
measured boundary distance is about `.05026` page px; maximum encoded RGB-model
difference is about `.00175/255`. The mechanism's two bands measure about
`.02491` and `.02012` px and their actual native separation is about `86.79` px.
These are case measurements at the declared tolerances, not global error
certificates. The final handoff and source-bound manifests are authoritative
for exact files, hashes, commands, rejection evidence and pending targets.
