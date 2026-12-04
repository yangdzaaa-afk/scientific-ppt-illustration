# Continuous native hollow cylinder surfaces

Final main-source qualification: all seven listed PowerPoint pages were rendered,
inspected, saved and independently reopened. Root movement and individual inner
wall/floor edits passed on isolated copies. See [R12 application evidence](../assets/validation/round12-hollow.json)
and the [native gallery](figure-gallery.md). The role fields improve visible wall
facets and partition seams; the original polygonal source silhouette remains.
Historical worker-stage `not run` records below do not supersede this finite
application qualification.

`hollow_surface.py` is an opt-in visual adapter for the verified opaque hollow
source. It merges actual visible regions by semantic role and replaces flat
angular-sector RGB with one shared continuous color field per cylindrical wall.
It preserves the same closed world mesh, real inner wall, annular mouth, floor,
bottom, radial thickness, cavity anchors and local depth visibility. No extra
angular faces, thick outlines, expanded paint, or dark ellipse hole is added.

## Supported source and coordinates

The input is the existing `HollowProfile`. World Y is the revolution axis:

`p(y,theta,r) = center + (r*cos(theta), y, r*sin(theta))`.

This adapter requires identical outer radii at every station, and identical
positive inner radii from `floor_index` to the top. A through conduit has
`floor_index=0`. A bottomed cylindrical vessel has zero inner radii below the
floor, a positive cavity radius at/above it, and a real positive floor height.
The bottom and floor are actual opaque source faces. Multiple axial stations
with the same radius remain accepted. Dimensions are model units; radial wall
separation is not a general normal-thickness measure for arbitrary surfaces.

Only orthographic cameras with `5 <= abs(elevation) <= 80` degrees are supported.
Azimuth, page translation, scale, center translation, positive and negative
elevation are explicit inputs. The camera projects into final page logical px
at 90px/in. Tapered, concave, arbitrarily rotated axes, perspective, physical
glass, refraction, transparency and general CSG are rejected/outside this API.
Do not substitute this adapter for arbitrary R11 piecewise linear profiles.

## Shared source, visibility and shader

`prepare_hollow_surface(source, camera, material=HollowMaterial(),
geometry_options=HollowOptions(), options=SurfaceOptions(),
budget=SurfaceBudget(), mesh_budget=HollowBudget())` returns an immutable
`PreparedHollowSurface`. `emit_hollow_surface(canvas, name, prepared)` replays the
source deterministically before creating native shapes.

Preparation calls public `prepare_hollow` for the original source mesh and
anchors, then consumes the read-only `hollow_revolution._raw_visibility` bridge
before per-face RGB grouping/quantization. That bridge is coupled to private
`mesh_visibility` projector/occluder kernels: depth tolerance `1e-6`, area
`1e-7px²`, overlay grid `1e-9px`. This is **not** a direct complete public
`prepare_opaque_scene` invocation. Runtime SHA-256 evidence records the hollow,
visibility, spatial, native-color and Canvas sources. A replay under changed
dependencies rejects an old frozen plan.

One role union is built from all of its actual locally visible source faces.
The output mesh is still the bounded polygonal circle approximation from the
same sagitta/segment rule as A. Its geometric silhouette does not become an
analytic ellipse merely because the shading normals become smooth. A/B use
identical source stations, sectors, camera angles/scale, normalized world light,
role base RGB and ambient. Only page placement differs. B explicitly replaces
the flat face normals with analytic cylinder normals; it does not claim the
per-face RGB should remain equal.

Let `a` be camera azimuth, `R=(cos(a),0,-sin(a))`,
`V=(sin(a),0,cos(a))`, and
`q=(page_x-projected_axis_x)/(camera.scale*radius)`. The outer visible radial
normal is `q*R + sqrt(1-q²)*V`. The inner wall's material-outward normal on its
visible cavity branch is `-q*R + sqrt(1-q²)*V`. Top rim and cavity floor normals
are +Y; bottom rim and bottom are -Y. The region visibility, not that formula,
decides where a role exists. The encoded RGB model is the existing opaque
Lambert proxy:

`baseRGB * (ambient + (1-ambient)*max(0, normal dot world_light))`.

This is a schematic material field, not a physical BRDF, reflectance spectrum,
experimental material or PowerPoint glyph/pixel calibration. Rims/floor/bottom
use solid native fills. Cylindrical walls use native DrawingML linear gradients
in a common page affine q coordinate, with `scaled=0`, angle0 and native stops.
Disconnected components retain the same source role ramp and q field.

## Shared boundaries and errors

Independently rounding two role boundaries can create narrow positive overlaps
even when they share source points. Preparation instead nodes the **complete**
role boundary network once, rounds its shared segments on one page-anchored
10EMU lattice (`1/1016px`), polygonizes the encoded network and assigns cells by
their source area ownership. Aperture cells remain empty. It rejects new
nonlattice crossings, unowned cells, changed role component/hole topology,
ambiguous ownership, below-target minimum clearance, excessive displacement or
positive role overlap. No `make_valid`, buffer repair or sliver deletion is
used. The no-overlap comparison allows only `1e-7px²` numerical roundoff. Native
path vertices and gradient viewports use the same actual encoded frame.

Admission to the scientific domain does not guarantee that every final native
quantization passes. A retained failure uses the collar-1 source translated by
`(.3,.2,-.4)`, azimuth117/elevation-80, scale72/origin(300,400): its rounded
network produces a new nonlattice crossing and explicitly refuses. The
corresponding elevation5/-57 views pass independent ray/color checks. This
adapter does not renode/snap-repair that failure or silently move a source/view.

`SurfaceOptions.quantization_px` defaults to `.002px`. It bounds measured input
vertex displacement and each role boundary Hausdorff distance after this shared
encoding. `min_feature_px=.01` is a minimum-clearance threshold, not proof of
general wall thickness. Source circumference sagitta remains separately
recorded from R11. Double precision bounds are estimates, not strict outward
intervals for absolute safe clipping.

`color_error=2` is the maximum admitted **measured encoded RGB channel error**
on 1025 uniform q stations per wall component after native stop encoding.
Adaptive quarter/mid/three-quarter fitting reserves half that target before
encoding, with a `.5` lower fit floor. The square-root slope near silhouette
endpoints needs this headroom; a negative-elevation thick collar exposed the
initial fit's inadequate endpoint accuracy. Its source/view/light were kept,
the fit was tightened, and the regression is retained. Budgets reject instead
of silently increasing a caller's target. Finite samples do not prove a
continuous error bound. The independent saved-OOXML oracle also probes world
ray/cylinder normals and decoded native stop interpolation; neither check
models Office color management or antialias pixels.

The finite source/geometry caps remain those of `HollowBudget` (at most96
sectors/1024 faces/1500 vertices). `SurfaceBudget` only lowers its hard caps:
24 shapes including the root group,6000 total path commands,128 total gradient
stops,40000 total shader/color samples. Each path also fits the color-field
1200-command frame cap and each gradient has at most33 stops. Actual costs
include groups, path commands, native vertices, source mesh vertices/faces,
gradient stops and shader sample work. Each connected role is one native shape,
so a whole outer or inner wall normally takes one shape edit.

## Reuse and Scene integration

```python
from hollow_surface import prepare_hollow_surface, emit_hollow_surface
from hollow_revolution import HollowProfile
from spatial_geometry import Camera

source = HollowProfile(((0,1.2,.8),(3,1.2,.8)),
                       source_id='concept:open-conduit')
plan = prepare_hollow_surface(source, Camera(elevation=35, scale=70,
                                             origin=(300,400)))
group = emit_hollow_surface(canvas, 'Conduit', plan)
mesh_for_world_shadow = plan.geometry.mesh
native_label_obstacle = plan.outline_polygons
world_and_page_anchors = dict(plan.anchors)
```

`scene_hollow_surface.register_hollow_surface(registry, PreparedGeometry)` adds
only the explicit `hollow_surface` type. The default registry/compiler are not
modified. JSON supports `profile`, `camera`, `material`, `geometry_options`,
`options`, `budget`, `mesh_budget`; unknown keys, Boolean numeric inputs,
fractional budgets and unsupported profiles reject during prepare. A page
context transform affects camera origin/scale exactly once. Model stations,
center, world light, radial/floor thickness and units remain unchanged. Changed
source/camera/page transform requires reprepare, rebuilding anchors/visibility.
Native drag/recolor edits do not automatically recompute layout or shadows.

Before mutation, emit reconstructs the deterministic plan. It snapshots every
old XML element's topology, attributes, text and tail using original element
handles, then detects unexpected old content mutation even on a success path.
On failure it restores old XML, exact order, nested leaves and existing shape
handles. It only appends the new body on success. This is the emit contract,
not a transaction system for arbitrary external files or user windows.

## Actual baseline inspection and native benchmark

The R11 **actual PowerPoint** gallery was inspected before implementation:

| Image | SHA-256 | Observed defect |
| --- | --- | --- |
| `assets/gallery/round11/hollow/conduit-1-slide-1.png` | `2ac85c1631e293b865bb27c07f8dc5d9d1b1c28114feedb7539a2f757d2e8d4f` | Vertical flat color bands on outer/inner walls; thin bright facet partitions; genuine aperture already works. |
| `assets/gallery/round11/integrated/cavity-feed-1-shadow-on-slide-1.png` | `411eba6dc6a8fc0dd360b8e00c487b0fb103d2340e589d93afd5d77c67064719` | Strong outer/inner bands and fine bright/dashed seams; segmented bottom in an otherwise integrated scientific figure. |

The initial candidate is generated first with:

```sh
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python examples/build_hollow_surface_benchmark.py --probe --out-dir <new-probe-directory>
```

The worker sends this one native A/B page for the main chat's serial PowerPoint
judgement before freezing all case figures. Its first output retains a source
manifest and is never overwritten. After that judgement, the full generator:

```sh
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python examples/build_hollow_surface_benchmark.py --out-dir <new-final-directory>
```

produces six core pages (through conduit, thick sleeve, bottomed vessel; two
variants each), with full-size and half-size A/B on every page, white/color
backgrounds and positive/negative elevation. No view/light change conceals
the A defect. An additional complete native figure combines a **new explicit
cylindrical** cavity source with the existing curved feed, source-query marks,
same-mesh contact shadow, grained receiver, unchanged sourced HOH reference,
automatic labels and a collision-checked C1 conceptual direction arrow. It
does not silently turn the original R11 tapered source into a cylinder.

Manifest hashes freeze own sources, read-only dependencies and all outputs.
Parameter files keep original source/camera/material/plans; world-mesh files
expose the exact closed mesh and role attribution. Native geometry is checked
from the saved OOXML using independently expanded source faces, barycentric
depth, actual group/path transforms, role/source indices, aperture topology,
boundaries and costs. Color normals come from independent world-ray/cylinder
quadratic intersections. Angle/color/path/source tampering rejects. Benchmark
verification additionally compares saved provenance to the separately frozen
source-plan hash; a uniform forged hash across all native nodes also rejects.

The independent silhouette uses a convex extrusion identity: the outer source
projection is the hull of its endpoint outer rings; the empty through-ray
aperture is the intersection of its two projected inner end polygons. Convexity
keeps that whole ray inside the constant-radius channel. A bottomed source has
no empty through ray. This avoids a many-face floating source union inventing
an `8e-28px²` false hole whose boundary appears far from the genuine silhouette.
An initial fine-grid overlay workaround also produced a `1e-20px²` pseudo-hole
in another view, so it was replaced by this independent geometric identity.
The oracle records raw-face/analytic hole areas and bounds their area difference;
unchanged source trig triangles still drive all depth/role tests. No native
geometry is repaired and the `.015px` source/native threshold is not relaxed.

The main chat rendered, saved and reopened the first native A/B probe in
PowerPoint and approved continuing this restricted candidate. Its actual PNG
is `work/round12-acceptance/hollow-probe-powerpoint/hollow-surface-probe/slide-1.png`
under the main repository, SHA-256
`0dc397975741092826ee4128188c0fd852a31fd3fcccaac8dbb96cff4dcc9cc6`.
Read-only inspection confirms B's inner/outer walls visibly lose A's vertical
facet color jumps and fine bright partitions. The rim and real inner wall
remain clear. This comparison used the original40 sectors; no face increase.
The later endpoint-fit correction only tightens stops, preserving this source,
camera/light/material. The original probe file and manifest remain preserved.

Worker PPTX generation, XML audit and diagnostic probes are **not** PowerPoint
execution. Every final worker manifest keeps render/visual/native-edit/save-reopen
as `not run`; the main's approved first probe is separate evidence. Main should
compare the final A/B walls and role contacts on both white
and color backgrounds; inspect a real behind-object through a conduit; select
outer/inner/rim/floor as separate native edits; move a body and recolor one role,
save a new copy, reopen, and rerun saved-native checks where geometry is intact.

## Sources

- Microsoft / ECMA-376, [LinearGradientFill.Scaled](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lineargradientfill.scaled?view=openxml-3.0.1): with `scaled=false`, the angle is independent of the fill region dimensions. Retrieved with Firecrawl search and scrape, 2026-12-04.
- Microsoft / ECMA-376, [LinearGradientFill.Angle](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lineargradientfill.angle?view=openxml-3.0.1): clockwise direction of color change, constant-color direction `(-sin(a),cos(a))`. Retrieved by Firecrawl search, 2026-12-04.
- Existing repository [hollow revolution](hollow-revolution.md) and [shared color fields](shared-color-fields.md): bounded source geometry/private kernel provenance and encoded RGB model contracts. These mechanisms remain read-only.
