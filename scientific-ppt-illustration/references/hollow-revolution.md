# Hollow solids of revolution with real inner walls

`hollow_revolution.py` constructs one closed material-boundary mesh from
shared piecewise-linear outer/inner profiles. It projects the actual outer
wall, inward-facing cavity wall, annular end rims, cavity floor and outside
bottom through one orthographic Camera and one world light. Its editable
output is native M/L/Z paths and semantic groups. A dark ellipse is never used
as the cavity geometry. The six benchmark pages include a deliberately false
painted-hole control so that distinction can be inspected with a behind-object.

```python
from hollow_revolution import HollowProfile, prepare_hollow, emit_hollow
from spatial_geometry import Camera

profile = HollowProfile(((0, 1.2, .85), (2.2, .75, .4)),
                        source_id='concept:sleeve')
camera = Camera(azimuth=27, elevation=36, origin=(385,450), scale=90)
plan = prepare_hollow(profile, camera)
group = emit_hollow(canvas, 'Sleeve', plan)
```

## Source, thickness and cavity contract

`HollowProfile(stations, floor_index=0, center=(0,0,0), source_id=..., unit=...)`
has 2–6 finite common stations `(y, outer_radius, inner_radius)`. World Y is
the revolution axis and world Y points up. At each station:

`p(theta) = (cx + r*cos(theta), cy + y, cz + r*sin(theta))`.

Between stations each radius is linearly interpolated in y. Heights increase
by at least `1e-4` model units. Outer radii are at least `1e-4`. `floor_index=0`
means a genuine open conduit at both ends: both inner end radii are positive
and each end has a material annulus. `floor_index>0` makes a bottomed cavity.
Inner radii are exactly zero below that station and positive at/above it;
the floor is a real disk at `stations[floor_index].y`. The solid lower material
terminates in an outside bottom disk at `stations[0].y`. The top is always
open. There is no implicit zero-thickness bottom or inferred liquid level.

`outer-inner >=1e-4` at all cavity knots ensures positive **radial** separation
through each PL interval. This is not generally thickness measured along the
sloping surface normal. Bottom axial thickness is
`stations[floor_index].y-stations[0].y`. Profile dimensions and center share
the caller's declared `unit`; examples use conceptual model units and do not
claim measured device dimensions, capacities or material properties.

The source is a single-valued radial graph. Nonmonotone/concave radius profiles
are representable by this closed mesh and the existing depth engine. This
does not guarantee every profile/view fits native precision: unresolved narrow
visible features, near-coincident depth or a failed topology check reject.
No overhang/multivalued profile, cubic profile, arbitrary CSG, transparent
intersection/refraction, perspective or multi-body visibility is inferred.
No cutaway is silently substituted for the complete open body.

## Shared mesh, normals and main-session reuse

`build_hollow_mesh(profile, segments, budget=...)` is public and does not need
Shapely. It returns frozen `HollowMesh(source, mesh, face_roles, face_normals,
segments)`. `mesh` is the existing `spatial_geometry.Mesh`, with shared ring
indices, closed consistently directed edges, and no duplicated triangles
along a frustum quad diagonal. Frustum wall quads and each rim sector are
planar; the cavity floor and outside bottom are single convex polygons.
There is no `revolve_profile()` wrapper or omission of the inner surface.

Roles are `outer`, `inner`, `top_rim`, `bottom_rim`, `floor`, `bottom`.
Face normals point **out of the material**. Outer radial normals point away
from the axis, inner normals into the cavity; top rim/floor normals are +Y,
bottom rim/outside bottom normals −Y. Taper contributes the appropriate axial
normal component; a radial-only vector is not used as a tapered wall normal.

The mesh is world-space source geometry, translated by `profile.center`, with
no implicit rotation or page transformation. Camera origin/scale only affect
projection. Main may reuse `plan.geometry.mesh` or
`build_hollow_mesh(plan.source, plan.geometry.segments).mesh` directly for
same-Camera/Light receiver shadows. The full boundary, including hidden inner
wall/floor/bottom, remains present. `face_roles` and model units are retained
in the benchmark world-mesh JSON for independent consumers.

`plan.anchors` contains `(world_xyz, page_xy)` pairs for lower/upper axis,
cavity floor axis, cavity axis, and inner/outer upper rim points. The cavity
axis lies within the declared void interval; a floor-axis anchor is not an
automatic visible marker. `plan.outline_polygons` is the union of **actual
native output polygons**, with holes/islands preserved, suitable as a true
page obstacle. Its native arithmetic and microscopic partition seams remain
separate from the analytic source mesh. A moved native group does not update
world anchors, routes, meshes or shadows; reprepare from the changed source.

## Bounded preparation and existing visibility kernels

The number of angular sectors is rounded up to a multiple of four. It meets
the final-page bound `camera.scale * max_radius * (1-cos(pi/segments)) <=
sagitta_px`. Default sagitta target is `.45 px`, allowed `.02–1 px`.
This bounds circumferential faceting of the surface positions under
orthographic projection. It is not a bound on changing visibility near a
silhouette, shader/color, or PowerPoint raster pixels. The declared axial PL
source is exact before angular faceting.

Public `prepare_opaque_scene()` preflights every visible face separately.
A reproducible ordinary tapered sleeve generated nearly coincident clipped
vertices that fail that individual Canvas grid before same-role merging.
Rather than change the readonly core, this module uses a narrow bridge to
its **same** `_project`, collision validator, `_AABBIndex`, bounded `_Counter`
and `_occluders` kernels, then their usual polygon subtraction. Visibility is
not reimplemented. The coupling is explicit and the exact readonly
`mesh_visibility.py` hash is frozen in the benchmark manifest. The bridge
uses final-page coordinates, depth tolerance `1e-6` model units, overlap-area
threshold `1e-7 px²`, and overlay grid `1e-9 px`. They are double-precision
numeric predicates, not exact/interval arithmetic or global error bounds.

Visible source regions merge by role and identical 8-bit RGB. Coplanar rims
and floors can become one compound region instead of one native shape per
sector; uniform lighting can merge continuous wall regions as well. Separate
positive-area connected polygons stay separate shapes, including components
that only meet at a source vertex. No sliver deletion, `buffer(0)`, geometry
repair, forced snapping or dark cavity cover is used.

`merge_simplify_px` (default `.002`, maximum `.005`) is an explicit
topology-preserving simplification allowance for merged floating point
boundaries. The before/after boundary Hausdorff distance and island/hole counts
are checked. Native output then uses existing `prepare_native`: integer local
path coordinates, rounded EMU frame, winding, feature clearance, topology and
cost checks. Quantization displacement is separately limited to `.002 px` by
default. `min_feature_px=.01` is a conservative vertex/segment clearance
threshold, not a physical wall-thickness measurement. If holes or islands
collapse at final precision, preparation refuses; no automatic different
camera, coarser profile, larger error or fallback baseline is emitted.

Evidence records raw/native visible area, symmetric difference area and
pairwise native overlap area. Independent per-shape quantization can produce
microscopic partition seams. Actual PowerPoint acceptance is needed before
claiming a seamless publication appearance. A retained failure regression is
the five-station cavity at azimuth −38°, elevation −31°, scale24: final native
topology refuses. The same source at explicitly selected elevation37° is an
admitted test. There is no hidden view fallback.

Default hard ceilings (callers may only lower them) are 96 angular sectors,
1024 input faces, 1500 source vertices, 160 output shapes including the root,
12000 path commands, 12000 output vertices, 500000 face-pair tests,
1000000 collision tests and 500000 visibility work vertices. Input
mesh costs are checked before construction. The reused visibility index also
keeps its existing structural budgets. Requested tolerance that exceeds these
ceilings refuses rather than changing the target. These are bounded work and
output accounting limits, not process memory/time isolation.

## Opaque material, emission and Scene adapter

`HollowMaterial` declares RGB for outer/inner/rim/floor/bottom, world light and
ambient. All faces use the existing finite Lambert illustration convention.
There is no physical glass, transmittance, refraction, automatic contact shadow
or measured roughness. Colors and source-derived world normals are separate
from camera. Native fills remain opaque solid RGB with no gradients or images.

`emit_hollow(canvas, name, plan)` replays deterministic preparation before any
mutation. It rejects altered geometry, provenance, roles, costs or anchors.
Emission snapshots the original slide's exact nodes, attributes, raw XML text,
tails and child topology. Both exception rollback and unexpected old-content
changes preserve those same nodes, nested leaf handles and paint order; normal
success appends only the new root. This is a local slide-XML contract, not a
file/rels/application transaction. Each native leaf stores source ID/digest,
global original face indices and role. A role/color connected region costs
one separately editable native shape; grouping by role would break the source
depth partition so all leaves remain under one component root.

```python
from scene_compiler import default_registry, SceneCompiler, PreparedGeometry
from scene_hollow_revolution import register_hollow_revolution
registry = default_registry()
register_hollow_revolution(registry, PreparedGeometry)
compiler = SceneCompiler(registry=registry)
```

The explicit type is `hollow_revolution`. Geometry fields are `profile`,
`camera`, optional `material/options/budget`; their nested schemas reject
unknown fields, nonfinite/bool numerics, invalid profiles and excessive budgets.
Model coordinates, center, thickness and world light are unchanged by nested
Scene layout. `context.point()` transforms camera origin once and
`context.scale` multiplies camera scale once; error/feature targets remain in
final logical page px (`10160 EMU/px`, `.8 pt/px`). Repreparing a changed
height or camera rebuilds projected geometry and anchors. JSON has no arbitrary
imports, callbacks, files, native-3D settings or hidden transparency options.

## Six-page native benchmark and independent evidence

```bash
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B \
  examples/build_hollow_revolution_benchmark.py --out-dir /absolute/new/output
```

The directory must not exist. Three authored concept families have two variants:
open conduits, nonconstant-radius sleeves/vessels and bottomed cavities. Each
single-page native PPTX contains an oblique main body, same-source near-axial view
with magenta/gold objects behind it, and a false-hole painted disk control with
the same outer/inner radii. White/color backgrounds alternate; the sixth page
is half-scale with all geometry, lettering and probes prepared for that final
page size. A through body's center has no material coverage; a bottomed body's
real floor covers it. The dark-disk control is explicitly a 2D false cavity and
continues to block its behind-object.

The source -> saved-OOXML oracle independently expands profile sectors, camera
trigonometry and barycentric triangle depths, then compares nearest source
roles with actual saved integer M/L/Z coverage. It reads all ancestor group
transforms, native frame origins/extents and metadata from the ZIP. A `.012 px`
boundary exclusion is declared, and both source and actual boundaries are
tested. This is finite interior visibility evidence, not an interval proof.
Focused tests separately use independent Möller–Trumbore line/triangle hits,
closed directed-edge incidence, Euler topology, signed polyhedral volume,
inner/outer normal signs, analytic radial thickness and sagittae. They include
axial ±Y through/floor/bottom checks, source and OOXML tamper negatives,
budgets, strict Scene transforms and nested-node rollback/handle preservation.

Manifest entries freeze source/dependency hashes, source parameters, world
mesh/face roles, role/edit costs, commands, actual native page costs and elapsed
generation/oracle times. Office can validate source records/build meshes;
prepare explicitly refuses without optional Shapely. No environment install
or upgrade is needed. Worker PowerPoint render/visual/edit/save-reopen stages
are all **not run**. Main should inspect both apertures/real inner wall, move or
recolor `Hollow / inner:*`, `top_rim:*` and `floor:*`, compare the behind-object
and false-hole control, and save/independently reopen. These fixed 2D native
paths are not a CAD model which PowerPoint can rotate arbitrarily in 3D.

Main-session qualification subsequently completed all six pages in PowerPoint
16.115.2: render, direct image review, save and independent reopen. A whole
`Hollow` group move and an inner-wall leaf move/recolor also passed on disposable
copies. See [final evidence](../assets/validation/round11-hollow.json) and the
[actual gallery previews](figure-gallery.md). True openings and floors display
as intended; circumferential facets and thin bright partition seams remain
visible. The historical worker `not run` fields are not the final release state.

## Sources

Read via Firecrawl on 2026-12-04:

- [Blender Screw Modifier manual](https://docs.blender.org/manual/en/latest/modeling/modifiers/generate/screw.html):
  explicit profile/axis alignment and lathed mesh construction. This work uses
  no Blender runtime and retains its own declared axis/inner normal contract.
- [Microsoft CustomGeometry](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.customgeometry?view=openxml-3.0.1):
  native DrawingML custom shapes consist of line/curve creation paths. Their
  serialized structure does not prove PowerPoint rendered appearance.
- Existing [mesh visibility](mesh-visibility.md), [mesh scenes](mesh-scenes.md)
  and [sweep geometry](sweep-geometry.md) define the reused bounded opaque
  engine. Existing open sweep caps do not create an inner wall; this module
  constructs the entire material boundary explicitly instead.
