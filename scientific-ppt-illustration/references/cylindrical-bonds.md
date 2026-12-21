# Finite circular-cylinder chemical bonds

R12 main integration has now rendered, inspected, saved and independently
reopened all seven final-source pages in actual macOS PowerPoint 16.115.2,
including native root movement, rod and atom gradient-stop edits. See
[final application evidence](../assets/validation/round12-cylinder.json) and
[public native gallery](figure-gallery.md). Later worker-only `not run`
statements describe the earlier isolated handoff. The bounded solid-separation,
native approximation and uncalibrated-gradient limits below remain in force.

`cylinder_bonds.py` implements circular-solid Native chemical bonds. The
default Scene IR `ball_stick` adapter now calls this backend. The legacy direct
`ball_stick_scene.prepare_ball_stick` API retains its planar ribbon plan for
existing callers. Scientific input remains `StructureData`:
source coordinates, units, atom identities, supplied bond orders and source-byte
SHA are retained. The module does not infer a bond, element, valence, phase,
periodic image or experimental meaning. Scene IR `chemistry` validation is
replayed with the frozen cylinder plan and stored in its evidence record.

```python
from cylinder_bonds import (CylinderBondOptions, prepare_cylinder_bonds,
                            emit_cylinder_bonds, annotation_geometry)
from ball_stick_scene import AtomDisplay, BallStickCamera

camera = BallStickCamera(azimuth=28, elevation=18, origin=(600, 300), scale=155)
displays = tuple(AtomDisplay(a.index, .16, '718698') for a in structure.atoms)
plan = prepare_cylinder_bonds(structure, camera, displays,
    options=CylinderBondOptions(radius=.032, light=(-.65, -.55, 1)))
root = emit_cylinder_bonds(canvas, 'Explicit structure', plan)
geometry = annotation_geometry(plan)
```

Use the existing explicit source adapters for XYZ/MOL/record input. Coordinates
are canonical angstrom, while display radii and cylinder radius are illustrative
controls in those world units. They are not measured covalent/ionic/van der Waals
radii. Source coordinates never receive a display-radius adjustment. Each
declared bond of order 1/2/3 produces that many parallel circular cylinders.
Their centre spacing is `2*radius*multiple_spacing`; offsets use the camera's
world-space transverse direction and are recorded separately from scientific
endpoints. For a double bond on an explicit topological ring, the pair shifts toward the projected ring centroid. The shift is bounded by
the smaller endpoint sphere and never changes the spacing. Non-ring double and all triple bonds retain
symmetrical parallel rods. Thus the multiple-bond display direction may change
with the view; the scientific coordinates and supplied topology do not.

## Geometry and local visibility contract

Only orthographic opaque spheres and finite circular cylinders are supported.
`BallStickCamera` is reused verbatim, including `from_spatial_camera` and the
explicit native sphere reflection for `screen_y_sign=-1`. Its right/down/view
basis and world light are shared by all balls and rods. Larger depth is nearer.

For a cylinder axis unit vector `d`, viewer vector `V`, `h=d·V` and
`k=sqrt(1-h²)`, set `m=(V-h*d)/k` and transverse `n` perpendicular to axis/view.
The visible front side is the actual cylinder surface:

```text
X(t,q) = A + t*d + q*n + sqrt(r²-q²)*m,  0<=t<=L, -r<=q<=r
s = k*t - h*sqrt(r²-q²)
z = Az + h*s/k + sqrt(r²-q²)/k
```

The last term varies across the entire circular cross-section. It is not the
old affine ribbon depth with added highlight ink. `ray_cylinder` independently
solves the finite side quadratic and the two bounded disc planes, then returns
the nearest hit and outward normal. `CylinderSolid(start,end,radius)` and
`prepare_finite_cylinder` expose a detached closed-solid probe. Its one visible
end disc is a projected circle, with semiaxes `r` and `abs(h)*r`, and uses the
outward cap normal. A side-on cap has zero projected area and is omitted.

Connected bond end discs lie strictly inside their declared endpoint spheres:
`abs(parallel_offset)+cylinder_radius < sphere_radius` is required at both ends.
They are therefore omitted from the native bond output. No decorative oval is
painted on a sphere joint. Sphere/cylinder overlap is permitted only at those
declared incidences, as part of their display union.

Endpoint hiding is solved for every transverse coordinate, including offset
multiple cylinders. At the start sphere, write `u=sqrt(r²-q²)` and
`T=sqrt(R²-r²-o²-2*o*q)`. If `h*T+k*u>=0`, the near visible side starts at
`s=k*T-h*u`, on the front sphere/cylinder intersection. Otherwise that
intersection lies on the back of the sphere, and the side stays hidden to the
sphere silhouette `s=sqrt(R²-(o+q)²)`. The end is the reversed-axis formula.
This explicitly handles the full width and the back-exit case.

The two endpoint-trim boundaries must remain strictly ordered over the whole
cross-section. A sufficient continuous Lipschitz bound, evaluated on 256
intervals with a .002 px separation margin, certifies this simple-side domain.
The derivative bound is the maximum of the analytic intersection/silhouette
branch bounds; their switch is continuous. A pinched, fully hidden or
insufficiently separated side rejects. The module does not fill the reverse
side of a crossed trim boundary. Near-axis views with `k<.12` also reject.

All display spheres must be nonintersecting and nontangent in world space.
Nonincident sphere/cylinder separation uses the exact distance from a point to
a closed finite cylinder: radial excess and axial excess form orthogonal
components. Each pair of cylinders must pass a conservative capsule-distance
test on exterior axis intervals. For an incident sphere this interval starts
at `sqrt(R²-(abs(offset)+r)²)`, so it contains every possible exterior point.
Intersection confined inside endpoint balls is allowed by this sufficient
test; an ambiguous or overly close exterior pair rejects. This can reject
some geometrically valid close arrangements. It is not general CSG.

For separated surfaces, a front-depth equality at the same projected point
would imply an actual 3D surface intersection. Their order therefore cannot
switch inside a connected projection overlap. The implementation determines
that order from actual closed-cylinder and sphere-front rays in each connected
overlap component, then subtracts the complete nearer projected region from
the farther cylinder. Nonbonded occlusion and crossing multiple bonds use the
full projected ink, including transverse points. It does not sort rods by
centre depth or trim only a centreline. Balls are emitted in the validated
nonintersecting-sphere order, followed by already-visible cylinder regions.
The exported atom contours additionally subtract foreground cylinder ink.

## Native contours and cross-section light

An unoccluded bond is one continuous native closed cubic path. Endpoint curves
are adaptive interpolating cubics in the analytic angle parameter. Each cubic
has span <=pi/8 and five interior residual probes <=`chord_tolerance_px*.2`.
This is finite sampled error evidence, not an interval bound over every point.
For external Boolean clipping, existing `fill_path` polygonizes at one tenth
the declared tolerance; resulting islands/holes are emitted as one compound
native path per surviving cylinder. No transverse mesh/strip shading is added.

Boolean output follows explicit .001 px valid-output snapping and .002 px
topology-preserving simplification before `prepare_native`. Area change must
remain <=`perimeter*.002`; loss of a visible component above 1e-7 px² rejects.
Each cylinder has <=1200 native commands, and native min-feature checks remain
active. These are local numerical guards. They do not certify ideal continuous
topology, a global Hausdorff error, or absence of all subpixel antialiasing gaps.

The side uses one opaque transverse native linear field. Twenty-five shared
normal stations run from one limb to the other. At station `q/r`, the world
normal is `(q/r)*n + sqrt(1-(q/r)²)*m`. The common world light drives a declared
ambient+Lambert term and a finite Blinn-like visual highlight. Roughness is an
appearance control, not a measured BRDF/PPT PBR parameter. Light parallel to
the view/axis remains finite. `native_color_field.compile_field` remaps the
same stations to the actual shape fill frame after clipping. Native stop
positions, angle, RGB and costs are frozen and checked. PowerPoint's pixel
gradient interpolation remains uncalibrated; XML/RGB-model checks do not prove
physical lighting or rendered pixel equivalence. Thin original-size rods may
only show a small number of raster pixels across their cross-section.

## Replay, budgets, source geometry and editing

`CylinderBondPlan` is immutable throughout its source, camera, displays,
options, atom materials, solid definitions, paths, fills, contours, evidence and
costs. `emit_cylinder_bonds` deterministically prepares again and compares the
entire plan before the first Canvas call. Corrupt plans and lowered limits
reject before mutation. `CylinderBondBudget` fields can only be lowered from
the published library ceilings. Limits cover atoms, bonds, strands, logical
pair checks, aggregate boundary subdivisions, native shapes/commands/stops and
charged curve evaluations. The work counter is declared curve-evaluation work,
not an exhaustive CPU-operation count or native GEOS/RSS measurement. Native
shape counts include every sphere group and the scene root.

Emission snapshots the complete existing slide root, raw lxml text/tails,
attributes and original child identities/order. Both failure and silent prior
mutation restore the same nodes in place; old nested group/leaf handles remain
usable. Success may append only the new semantic root. This is an in-memory
slide-XML transaction, not a file/relationship/Office application transaction.

Root metadata retains source SHA, camera, world light, actual costs and plan
SHA. Atom groups retain source identities and unmodified world positions.
Each native cylinder leaf retains source bond identity, strand, declared atom
endpoints, offset vector and actual world solid. `annotation_geometry(plan)`
exports source-aware world/anchor/visible-contour data for caller-owned labels
and routes. No triangulated surface or shadow mesh is inferred. Native leaf
movement/recolor is editable output; it does not automatically recompute local
visibility, normals or reroute labels.

```python
from scene_cylinder_bonds import register_cylinder_bonds
from scene_compiler import default_registry, PreparedGeometry, SceneCompiler
registry = register_cylinder_bonds(default_registry(), PreparedGeometry)
compiler = SceneCompiler(registry=registry)
```

The opt-in `cylinder_bonds` node accepts literal frozen `structure`, camera,
explicit displays and options. Numeric camera/display/options controls use the
existing Scene arithmetic evaluator. Uniform page scale/translation changes
camera origin/scale only, preserving scientific world geometry. Unknown
fields, nonfinite/bool numerics, source identity changes, unsupported material
controls, missing Shapely and all domain intersections reject. It adds no type
to the default registry and does not change `ball_stick` behavior.

## Benchmark and qualification

```text
python -B \
  examples/build_cylinder_bond_benchmark.py --out-dir /absolute/new-dir --probe
# Remove --probe for six same-input B/C figures plus a complete explicit
# structure / source panel / magnified detached-section composition.
```

The first one-page probe was sent to the main session before locking the
six-page matrix. Water reuses the already retrieved `r11-water` RCSB CCD HOH
ideal fixture and its CC0 provenance; it is a database ideal conformer, not
experimental coordinates. Coordination and multiple-bond network coordinates
are explicitly package-authored concepts. No literature or source is invented.
B uses the unmodified old finite-ribbon caller. B/C have the same coordinates,
topology, camera, atom radii/materials, rod base RGB, world light, display
diameter and strand spacing. Changed controls are the real circular geometry,
its surface visibility and normal-derived rod shading. B's flat ribbon fill is
not claimed to be a cylindrical shader. Two views per structure are retained;
the second is a different declared camera, not an independently calibrated
publication-size export.

`cylinder_bond_cases.final_xml_oracle` rebuilds every cylinder directly from
source atoms, explicit topology, display radius and camera, without reading
producer offsets or masks. It independently constructs the camera matrix,
solves world-space ray quadratics/disc hits and sphere-front depths, and reads
actual saved native C/L paths, integer grids, EMU frames and group transforms.
The sample domain is the full source solid projection, so corruptly shrunken
ink cannot shrink its own oracle domain. The default .09 px native-boundary
and depth-margin exclusion band is counted, with a 2 px sample grid. Native
color stops/angles/costs and an independent 257-point world-normal/RGB model
are checked separately. Model target is <=8/255 maximum sampled channel error.
The oracle retains actual maxima rather than reporting them as pixel bounds.
Moved native paths and corrupt source identity must fail the oracle.

The main session rendered the early water probe in actual PowerPoint, saved
and independently reopened it, then supplied the actual `slide-1.png` for
read-only worker review. Its C rods show circular transverse shading and clear
sphere joins, and the detached end disc reads as a finite solid. The darker
color follows the declared world light; it was not changed to pass this check.
This is one early-probe visual/save/reopen observation, not qualification of
every final figure or of native pixel interpolation. The exact PNG and hashes
are preserved in the task handoff. The worker did not operate PowerPoint.

Worker audit, package/XML checks, Python save/reopen and independent finite
oracles are separate from main-session PowerPoint rendering/edit/save-reopen.
Worker PowerPoint status is **not run**. Inspect the water probe's C sphere
joins, transverse rod volume and detached end disc first. Then inspect all six
figures, especially coordination projected crossings and network spectator/
parallel rods. Each record lists exact editable root/leaf names and suggested
10/-6 px move plus E3A964 single-layer recolor in a new copy. Preserve the same
scientific inputs when evaluating a visual failure.

Open boundaries: pinched/fully hidden endpoint trims, genuinely intersecting
display spheres, close exterior cylinders failing the sufficient capsule gate,
arbitrary CSG, perspective, transparency, general cap cutaways, periodic import,
analytic shadow mesh, native gradient pixel calibration and automatic updates
after hand edits. Native projection curves and clipping remain the finite
approximation scopes described above.
