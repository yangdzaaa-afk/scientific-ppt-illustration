# Explicit lattice and Miller section vectors

`scripts/crystal_geometry.py` compiles **caller-defined** lattice geometry into
editable unit-grid edges, labelled atomic point glyphs, Miller section paths,
slice boundary paths / atom membership rings, and declared defect symbols.
It does not read CIF, select a space group, infer a real phase, wrap sites,
discover chemical bonds, infer occupancies, or decide which defect exists.
The examples supply synthetic Si/O labels and coordinates as author input;
they do not identify an experimentally observed compound.

## Source and coordinate contract

`Lattice(a, b, c, unit, origin=(0,0,0))` requires three direct world-space
vectors and a nonempty caller unit string. Treat the vectors as columns:

```
r = origin + a*f0 + b*f1 + c*f2
V = a . (b x c)
```

The signed volume is preserved. A left-handed cell is accepted with its
original vectors and negative volume; nothing swaps axes to make it look
right-handed. A zero/near-dependent lattice is rejected. Vector lengths must
be between `1e-6` and `1e6`; the normalized determinant magnitude must exceed
`1e-9`. Coordinates, camera values and derived projected coordinates are
finite and bounded. This is a drawing domain, not a unit conversion engine.

`lattice.fractional(world)` uses the inverse lattice. The reciprocal basis is
returned only by the explicit `lattice.reciprocal(two_pi=False/True)` choice:

```
b0 = (b x c)/V; b1 = (c x a)/V; b2 = (a x b)/V   # without 2*pi
g = h*b0 + k*b1 + l*b2
```

Without `2*pi`, `g . (r-origin) = offset`; with `2*pi`, the corresponding
equation is `g . (r-origin) = 2*pi*offset`. The section geometry is identical
under either convention. The flag is retained in the plan and native metadata,
even for a drawing with no section. No implicit scientific choice is made.

`BasisSite(label, element, fractional, color)` requires explicit element text,
site label, fractional coordinates and six-digit RGB. Element text is preserved
as supplied; there is no periodic-table lookup. Basis fractions must lie in
`[0,1)` on every axis. A site at `1` is rejected rather than silently wrapped
to `0`. Distinct sites need unique labels and coordinates; partial/duplicate
occupancy needs a future separate protocol. Glyph radius is a page size and
does not claim an atomic, ionic or covalent radius.

`Supercell(counts, start=(0,0,0))` uses positive integer counts and integer
translations, including negative starts. Replication is half-open:
`start[i] <= translation[i] < start[i]+counts[i]`. Every atom is exactly
`basis.fractional + translation`. Periodic images at the far outer boundary
are not automatically added. Unit-cell grid segments include the closed
outer box and are deduplicated by integer start and axis. The grid does not
declare chemical bonds.

## Sections, slices and defects

`MillerPlane(hkl, offset, label, color='D79B42', opacity=28)` means exactly
`h*f0+k*f1+l*f2=offset`, intersected with the **closed supercell box**. `hkl`
must contain bounded integers and cannot be `(0,0,0)`. Negative entries and
nonprimitive tuples are retained. `(2,2,2), offset=1` is not silently changed
to `(1,1,1), offset=1`. Labels state the equation, and the page contract states
the reciprocal convention. Direct-axis labels `a`, `b`, `c` identify unit
edges from the declared supercell start; vector values remain in source and
group metadata.

The implementation intersects the twelve fractional-box edges, deduplicates
coincident candidates, and sorts the world-space convex polygon around the
declared reciprocal normal. It accepts a section coincident with a box face.
Missing intersections and point/line-only contacts are rejected. Classification
uses `1e-12 * max(1, |offset|, sum(|h_i|*max(|start_i|,|end_i|)))` in the
fractional equation; vertex deduplication uses `1e-10` fractional distance.
These are explicit numerical domain tolerances, not a crystal-measurement
uncertainty. A projected section must have at least `.01 px²` area; predicted
native output must retain distinct vertices, positive convex turns in one
orientation, and at least `.005 px²` area. Native-grid collapse is rejected.

`MillerSlice(hkl, lower, upper, label, color=...)` requires `lower < upper`.
It draws the two finite-area boundary sections with `14%` opacity and rings
the unchanged point glyphs satisfying the exact inclusive source test
`lower <= h.f <= upper`. Both boundaries must intersect the box with area.
This is an explicit two-boundary slice annotation. It does not clip atoms,
compute slab side faces, or remove points outside the slice. Multiple slice
memberships remain in per-atom metadata; an atom receives a single ring in
the first matching slice's color.
The full source label supports up to 96 characters in both slice boundaries.
`SectionPolygon.plane.label` retains that source label; its separate
`boundary_role` is `lower` or `upper`, added only as a display suffix. The
suffix never consumes the source label's character allowance. Standalone
Miller sections use an empty boundary role.

`DefectMarker(fractional, label, kind, color=...)` accepts caller-declared
`vacancy`, `substitution`, `interstitial`, or `note`. Its fractional location
must lie in the closed supercell. It draws a ring/cross and text at that exact
projected location. A vacancy symbol does **not** infer or remove a basis site;
substitution/interstitial names likewise do not alter the basis. All four
symbols are annotations, with kind/label/location retained as metadata.

## Projection and native editing

Pass the existing exact `spatial_geometry.Camera` with
`projection='orthographic'`. Its scale is page pixels per caller world unit;
azimuth/elevation are explicit degrees; world Y points up and page Y down.
The module rejects perspective. It uses that camera for every grid edge,
section point, site and marker. A point glyph is an editable native ellipse,
not a 3-D sphere or an embedded image.

Layer order is an explicit x-ray diagram: translucent sections first, grid
edges next, then depth-sorted point glyphs / labels / membership rings, then
defect annotations. It does not solve hidden lines, atom occlusion, transparent
surface intersections, or translucent CSG. Projected-zero/under-`.002 px` grid
segments are omitted and their integer identities appear in `collapsed_edges`.
No atomic position is moved to avoid a label. `CrystalStyle.label_offset`
controls text offset only; an optional per-`BasisSite.label_offset` overrides
it for that site without touching its fraction. An optional explicit
`CrystalStyle.annotation_origin=(x,y)` places all section and defect labels in
a 24 px pitched list at caller page coordinates. Without that origin they
remain beside their projected geometry. Labels are not automatically routed or reflowed;
the caller remains responsible for page fit and visual clearance.

The emitted root is one semantic native group. Children identify their roles;
atom leaves retain element, basis index, translation, full fraction and slice
membership; section leaves retain hkl, offset, reciprocal flag and world
normal; marker leaves retain caller location/kind. Full vectors, unit and
origin are in root metadata. The frozen plan is suitable as a JSON sidecar.
Manual edits in PowerPoint do not rerun the lattice or intersection algorithm.

## API and bounded execution

```python
from crystal_geometry import *
from spatial_geometry import Camera
from pptx_primitives import Canvas

lattice = Lattice((1,0,0), (-.5,.8660254037844386,0), (0,0,1.45), 'model length')
basis = (BasisSite('s0', 'Si', (0,0,0), '427C9E'),
         BasisSite('s1', 'O', (.35,.4,.45), 'C77A61'))
plan = prepare_crystal(lattice, basis, Supercell((2,1,1)),
    Camera(azimuth=32, elevation=24, origin=(250,350), scale=120),
    reciprocal_two_pi=False,
    planes=(MillerPlane((1,1,0), 1.3, 'section'),))
canvas = Canvas()
group = emit_crystal(canvas, 'Explicit hexagonal metric', plan)
canvas.save('/absolute/new/path/crystal.pptx')
```

`draw_crystal` combines prepare and emit. There is no registry or Scene IR
change. Default maximums are 512 cells, 1024 atoms, 4096 logical unit-grid
edges, 16 combined plane boundaries, 64 markers, 8192 native objects including
the root, and 16384 path commands. Basis input has at most 64 sites. Each
axis count is at most 16. `CrystalBudget` can only reduce the listed finite
caps. Plane/slice/marker limits are aggregated before native output. Shape
costs include all point glyphs, rings, independent labels, symbols and group;
command costs count every emitted native path command. Text and ellipse
presets have no custom path command charge.

`emit_crystal` checks payload type and bounded costs before replaying full
deterministic preparation, then requires complete plan equality. Frozen
dataclasses and their recorded costs are not trusted on their own. Tampered
primitives, coordinates, camera, evidence or reciprocal convention reject
before the first Canvas call. Emission failure removes only new task shapes
and restores prior top-level element order and identity. Native object IDs
are allocated by the existing Canvas implementation; no external resources
are loaded and no installed skill files are written.

## Evidence and PowerPoint qualification

Run both installed interpreters' focused suite:

```text
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B -m unittest discover -s tests -p test_crystal_geometry.py -v
/Users/yangz/Python/venvs/office/bin/python -B -m unittest discover -s tests -p test_crystal_geometry.py -v
```

Tests use independent partial-pivot Gaussian elimination to solve a plane plus
pairs of the six box-face constraints. This oracle does not call the production
edge interpolation or lattice inverse. Randomized sections include mixed / zero
/ negative hkl and right-/left-handed metrics. Further checks cover inverse and
reciprocal identities, arbitrary lattice origin, negative translations,
supercell continuity, bounds, exact costs, strict bool/NaN rejection, native
point/section/grid coordinates, label/element/RGB/alpha, saved Python readback,
plan tampering, and failures injected after path/ellipse/text/group mutation.

Build the three metric pages (two variants each), six standalone probes and
full source/plan/XML evidence in a **new directory**:

```text
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_crystal_geometry_benchmark.py --out-dir work/crystal-geometry-r8-new
```

All pages contain only native editable paths, ellipses and text. Final XML
oracles decode each path's integer grid, EMU viewport and enclosing groups;
they compare source-only expected atom centers, section vertices and every
unit-grid edge. They also verify supplied element labels/colors and plane
alpha. The examples' measured coordinate residuals are recorded, without
promising a universal Hausdorff or display bound. Strict native audit, ZIP CRC,
all XML parsing and Python reopen are recorded separately.

The worker did not operate PowerPoint. The main session subsequently rendered,
visually inspected, saved and independently reopened the three two-variant
metric pages in PowerPoint 16.115.2. Representative cubic, hexagonal and
monoclinic roots and point/section leaves passed native move/RGB probes in
disposable copies. See the [acceptance record](../assets/validation/round8-crystal-geometry-macos.json)
and [native-file / actual-preview gallery](figure-gallery.md). This remains an
X-ray diagram with compact labels, not an atom-occlusion or automatic-layout result.

`powerpoint-calibration.json` lists exact roots and point/text/section/marker
targets, a 12/-6 px root move and a single-leaf RGB probe in a new copy. Main
acceptance should check section incidence, direct-axis labels, site identity,
overlapping x-ray layers, slice rings, glyph/label clearance, native group and
leaf editing, then save/reopen. XML/coordinate evidence does not replace this
visual and editing acceptance.

Future bounded work can add a separate occupancy protocol, true slab clipping,
caller-provided atom-radius fields, or an explicit hidden-line/occlusion
adapter. None is implied by this implementation.
