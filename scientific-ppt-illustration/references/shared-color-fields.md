# Shared native affine color fields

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
The underlay and near cap retain the same native outer path properties as the
legacy A/B partner. No overlap band or outline displacement is introduced to
hide seams. Independent patch viewports still have small endpoint differences
after native quantization, and antialiasing can still expose them.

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
/Users/yangz/Python/venvs/office/bin/python -B -m unittest discover -s tests -p '*color_field.py' -v
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B -m unittest discover -s tests -p '*color_field.py' -v
/Users/yangz/Python/venvs/office/bin/python -B examples/build_shared_color_benchmark.py --out-dir work/shared-color-new
```

The generator reuses the existing three complete scientific figures and adds
two focused diagnostic plates: a rotated cylinder and a shared frustum boundary.
It makes legacy/shared partners at original and .45 publication scale on white
and blue-gray backgrounds. Publication scale is a uniform native parent-group
transform, which the oracle independently reverses. There are no extra same-kind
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
