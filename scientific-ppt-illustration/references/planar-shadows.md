# Native directional shadows on a planar receiver

`scripts/planar_shadows.py` projects the same explicit world meshes used by a
caller onto an actual polygonal receiver. A receiver can contain real holes and
disjoint islands. An occluder is an opaque **union of valid convex planar faces**;
an explicit sheet is allowed. The module does not infer a watertight solid,
certify a mesh as free of self-intersections, solve general CSG, or replace scene
visibility. The output is editable native compound paths, without images,
DrawingML shadow effects or a fixed ellipse under an object.

Importing the module and registering the Scene adapter do not import Shapely.
Geometry operations require the verified optional geometry interpreter. The
Office interpreter keeps its existing dependencies and reports a lazy Shapely
refusal. No installation or runtime environment changes are needed.

## World geometry and projection contract

```python
from spatial_geometry import Camera, Mesh
from planar_geometry import PolygonRegion
from planar_shadows import (
    ReceiverPlane, ShadowOccluder, ShadowLight, ShadowStyle,
    prepare_planar_shadows, emit_planar_shadows,
)

receiver = ReceiverPlane(origin=(0, 0, 0), u=(1, 0, 0), v=(0, 0, -1))
domain = PolygonRegion(((-4, -3), (4, -3), (4, 3), (-4, 3)))
mesh = Mesh(((-1, 1, -1), (1, 1, -1), (1, 1, 1), (-1, 1, 1)),
            ((0, 1, 2, 3),))
camera = Camera(azimuth=45, elevation=25, origin=(600, 400), scale=45)
plan = prepare_planar_shadows(
    receiver, domain, (ShadowOccluder('plate', mesh, 'schematic plate'),), camera,
    light=ShadowLight(((-.3, .8, .6),)),
    style=ShadowStyle(rgb='223344', opacity=.35),
)
# Draw the same receiver first, then:
shadow_group = emit_planar_shadows(canvas, 'Projected shadow', plan)
# Draw the same opaque meshes AFTER the shadow group.
```

`ReceiverPlane.origin/u/v` use finite world coordinates. `u` and `v` are unit,
orthogonal vectors, checked to `1e-10`; the receiving side is
`normal = cross(u, v)`. The default is world `Y=0`, normal `+Y`. The domain's
coordinates are distances in those `u/v` axes, with the same units as `Mesh`.
It is snapshotted as immutable polygon tuples during prepare, including every
hole/island. No implicit convex hull replaces the receiver domain.

Every source vertex must lie on the plane or its positive side. Negative signed
height is rejected; there is no epsilon that moves a penetrating object up.
Each source face is independently checked for planarity, simplicity and strict
convexity. Collinear face corners, nonplanar faces, degenerate faces and concave
faces require explicit triangulation or corrected input. Duplicate/coincident
opaque faces and overlapping blockers contribute to the same area union.
This shadow definition depends on the supplied opaque faces, not inferred
solid topology. Source identity and provenance strings remain in the plan.

Light directions point **toward the light**. For a source point `p`, plane origin
`o`, normal `n`, and direction `L`, the ray-plane intersection is
`q = p - L * dot(n, p-o) / dot(n, L)`. Every direction must satisfy
`dot(n,L) > min_light_cosine` (default `1e-5`). Camera projection must be
orthographic; the receiving side must face the camera with
`dot(n, camera.view_direction) >= min_view_cosine` (default `1e-5`).
Perspective, below-plane view, near grazing light/view, invalid receiver basis
or source crossing are explicit errors. Source-face light incidence exactly
zero contributes zero projected area and is counted. A nonzero incidence below
`1e-12`, or projected area at/below `1e-12` model units squared, is rejected
rather than silently converted into a vanished area.

## Hard and finite-sample soft shadows

One light direction gives a hard shadow. `ShadowLight` also accepts up to nine
equal-weight, finite direction samples. For each direction, the module first
unions **all faces of all blockers**, then intersects that area with the real
receiver. A second blocker behind the first therefore does not darken the same
direction twice.

The accumulated areas are partitioned by exact-area Boolean operations into
coverage counts `k`. A point blocked by `k` of `N` directions receives
`alpha = opacity * k / N`. Output areas are not stacked copies of individual
sample shadows: source-over would produce the wrong value for intermediate
coverage. Native alpha is explicitly rounded once to an integer in `[1,100000]`.
`max_alpha_quantization_error` records the difference separately. Alpha rounding
is unrelated to uncalibrated gradient interpolation: this module emits only
solid RGB fills with alpha and no gradients.

These finite directions are a declared visibility quadrature, not calibrated
area-emitter integration, BRDF transport or a continuous penumbra. Gap-dependent
widening follows from ray geometry. The tests compare a contact sheet at `Y=0`
with the same sheet at finite gaps. Contact uses the full `k=N` area; a gap spreads
the direction samples into weaker coverage strips. Repeated direction samples
are valid equal-weight samples. They do not add softening information.

GEOS can return lines/points along coincident partition boundaries. They carry
zero **area** coverage and are explicitly counted as `boundary_only_results`.
Every polygonal component is retained and validated, including polygons in a
mixed collection. Positive-area components are never discarded, repaired,
snapped, buffered, simplified or retried under a looser tolerance.

## Native boundaries and measured error limits

All coverage/island paths share the receiver's DrawingML viewport and EMU frame.
This prevents the independent viewport scale changes that would otherwise move
the same partition edge differently. Each island is preflighted through
`path_regions.prepare_native`; the actual common-frame mapping is then checked
for distinct integer vertices, winding, holes, area validity and minimum
clearance. A point-touching island has a distinct native path within one root
group, with the same coverage alpha. It is not treated as proof of zero native
overlap.

Clipping adds vertices on receiver edges. Rounding an intersection vertex can
move it slightly off the rounded edge between the original endpoints. The plan
therefore reports measured native pair-overlap area, receiver-leakage area, and
maximum vertex displacement. Accepted output must satisfy all of these explicit
page-space caps:

| Measurement | Maximum |
| --- | ---: |
| Native vertex displacement | `.002` logical px |
| Sum of pairwise native overlap area | `.02` logical px² |
| Sum of native area outside the quantized receiver | `.1` logical px² |

The measured areas must also lie within a recorded segment-sweep area envelope
computed from vertex displacement and polygon perimeters. It is a numerical
diagnostic for these valid polygon outputs, not an interval-certified GEOS bound,
whole-domain visibility certificate or PowerPoint pixel guarantee. Native
coverage can differ within this small boundary area; corresponding alpha can
compound there. Inspect transparent boundaries and the receiver aperture in
PowerPoint. `min_feature` defaults to `.001` px (positive, at most `1`) and is a
clearance threshold, not a universal minimum wall-thickness proof.

The six benchmark cases measure zero pairwise native overlap. Receiver-edge
leakage is nonzero for the perforated receivers and remains explicitly reported.
The independent ray oracle omits only a disclosed `.004` px boundary band;
its successful interior samples do not erase these boundary errors.

Some otherwise legitimate inputs create sub-grid slivers or nearly coincident
GEOS vertices and are rejected. A retained example uses supported particles
with five directions `(-.85,2,-.8),(-1.05,2,-.8),(-.65,2,-.8),(-.85,2,-1),
(-.85,2,-.6)`; converting its Boolean partition to screen space produces an
invalid self-intersecting polygon at double precision. No automatic repair or
sample change is performed. Three different declared directions in the released
benchmark are a separate accepted configuration, not a silent fallback.

## Costs, replay and prior-content protection

`ShadowBudget` accepts only positive integer limits and can only reduce defaults:

| Cost | Default cap |
| --- | ---: |
| Occluders / source vertices / source faces | `64 / 8192 / 1024` |
| Light samples / projected face vertices | `9 / 65536` |
| Boolean operations | `12000` |
| Cumulative charged intermediate vertices | `500000` |
| Vertices in one region | `12000` |
| Output shapes including root / path commands | `128 / 12000` |

Source vertices, source faces, sample count and projected vertex count are checked
before copying/revalidating meshes. Preparation reserves a finite worst case for
face unions, clipping and coverage partitions. Once output island count is
known, it reserves pairwise native overlap/leakage diagnostics before those
operations. Every GEOS Boolean is charged and every returned region is checked.
The cumulative vertex count includes union inputs/results, receiver/face
validation and projected pieces. This is a declared structural workload metric,
not CPU cycles, GEOS allocator bytes, RSS or a wall-clock guarantee.

`PreparedPlanarShadows` and child layers are frozen snapshots with a canonical
source hash, native geometry, frame, alpha, cost and diagnostic evidence.
`emit_planar_shadows` prepares again under the same bounded inputs and requires
complete equality before its first Canvas call. It does not trust frozen type or
old evidence alone. Corrupt geometry, alpha, cost, budget, bounds or source hash
cannot obtain emission by replacing a dataclass field.

Emission appends exactly one semantic group. It snapshots each existing slide XML
node's attributes, raw text/tail, original node identity and child order. Failure
or a successful Canvas call that mutates prior content restores the original
nodes in place, including nested group/text handles, comments and processing
instructions. This protects the current slide XML only; it is not a package,
relationships, file-system, Office or external-process transaction.

## Explicit Scene IR adapter

```python
from scene_compiler import default_registry, PreparedGeometry, SceneCompiler
from scene_planar_shadows import register_planar_shadow_scene
registry = default_registry()
register_planar_shadow_scene(registry, PreparedGeometry)
compiler = SceneCompiler(registry=registry)
```

The geometry record contains `receiver:{origin,u,v}`,
`domain:[{outer,holes?}, ...]`, `occluders:[{id,source,vertices,faces}, ...]`,
`camera:{projection?,azimuth?,elevation?,origin?,scale?,near?,focal_distance?}`,
`light:{directions:[...]}`, and optional `style:{rgb,opacity}` and positive
`min_feature/min_light_cosine/min_view_cosine`. Unknown keys are rejected.
Numeric geometry/camera/light/style values use the existing bounded parameter
evaluator. Mesh face indices remain integer literals.

World geometry and light stay in world/model units. Scene uniform scale and
translation affect `camera.scale` and `camera.origin`; this is the same camera
transformation the caller must apply to receiver and blocker renderers. Model
depths/heights are not multiplied a second time. The adapter's bounds are the
prepared shadow bounds, so existing anchor layout can reprepare at a new page
origin. Shape and command costs include the root and all islands and are also
checked by the existing compiler. Default registry and old compiler code remain
unchanged.

The adapter emits only shadows. The caller must explicitly order receiver,
shadow, opaque blockers. A later opaque mesh can cover the shadow, but this
module does not evaluate other receiving planes, translucent objects, arbitrary
global scene occlusion or a mesh's own self-shadow. Manual movement of paths in
PowerPoint does not update the projection, coverage or source geometry.

## Reproducible verification and actual PowerPoint checks

```bash
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B \
  -m unittest discover -s tests -p test_planar_shadows.py -v
/Users/yangz/Python/venvs/office/bin/python -B \
  -m unittest discover -s tests -p test_planar_shadows.py -v
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B \
  examples/build_planar_shadow_benchmark.py --out-dir <new-directory>
```

Six A/B pages cover supported particles, a suspended conduit/terminal, and
multi-part sensors over a receiver aperture and separate island, each in two
parameter/background variants. A and B use the same world mesh, camera, light,
color, receiver and scale, with only horizontal comparison placement and shadow
presence different. Editable labels and relationship arrows remain text/paths.
Serialized mesh custom geometry and RGB are compared byte-for-byte.

The independent oracle expands camera equations and casts world rays through
face fans with Möller–Trumbore tests. It reads actual saved DrawingML integer
viewports, EMU and all ancestor group transforms, checks polygon membership and
coverage alpha, and reports the omitted boundary band. It does not call the
production projection/coverage functions. All six files undergo native audit,
ZIP CRC/XML parse, and Python readback; focused tests also save/reopen and compare
decoded output. These are structure/geometry checks. Worker PowerPoint render,
native edit and save/reopen are **not run**.

The main session subsequently rendered, inspected, saved and independently
reopened all six pages in PowerPoint 16.115.2. Root movement and one coverage
leaf move/recolor passed in separate copies. [Final evidence](../assets/validation/round11-shadows.json)
and [actual previews](figure-gallery.md) preserve the visible stepped penumbra
of the three-direction examples. This qualification covers the listed planar
geometry and static native editing; it does not establish continuous soft shadows.

Parent acceptance targets are the `Projected shadow` root and named
`Projected shadow / coverage k of 3 / island j` leaves. Inspect the aperture,
island cutoff, contact/gap changes and transparent level boundaries. Move the
root and recolor one leaf in a new copy, save and independently reopen. Single
leaf edits are editability probes and do not recompute a shadow.

Sources read with Firecrawl for this implementation:

- [Khronos planar projected shadow discussion](https://community.khronos.org/t/planar-projected-shadow-matrix/49448):
  directional ray-plane projection derivation; community explanation, not an
  assertion of mesh visibility or solid certification.
- [Shapely 2.1.2 set operations](https://shapely.readthedocs.io/en/2.1.2/set_operations.html):
  union, intersection and difference semantics used for coverage areas.
- [GEOS FAQ: spatial model and robustness](https://libgeos.org/usage/faq/):
  Cartesian planar model and IEEE-754 coordinate limitations; computed
  intersections need not lie exactly on the theoretical input line.

The next gaps are a shared topologically consistent native subdivision at
receiver-boundary split points, bounded robust treatment of near-coincident
coverage slivers, continuous area-emitter integration, and global multi-receiver
visibility. None is implied by this finite planar shadow implementation.
