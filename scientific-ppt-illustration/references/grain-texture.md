# Concept Voronoi grain-boundary texture

`scripts/grain_texture.py` is an explicit, optional API. It does not modify
`procedural_texture`, Canvas, PathRegion, the default registry or Scene IR.
Import is lazy; preparation requires the existing optional Shapely/GEOS geometry
environment. Office without Shapely returns an explicit refusal. No dependency
installation is needed.

```python
from grain_texture import GrainSpec, GrainBudget, prepare_grain, emit_grain
plan = prepare_grain(explicit_region,
    GrainSpec(color="405863", seed=2207, spacing=105, width=1.8,
              angle_degrees=7), budget=GrainBudget())
group = emit_grain(canvas, "Alloy / Grain boundaries", plan)
```

`explicit_region` is a nonempty `PolygonRegion` or `PathRegion`, with concave
shells, holes and disjoint islands. A PolygonRegion is frozen to a PathRegion
snapshot with a polygon source digest. Existing PathRegion records are retained
in both the plan and each clipped boundary, together with the boundary's unique
mother-site pair and Boolean record. All units are final logical page pixels.
The seed and color types are strict; angle rotates the candidate lattice;
spacing sets its nominal pitch. Seed accepts signed/unsigned 64-bit integers;
layout uses fixed integer SplitMix steps and has no Python hash or library RNG
dependence. The finite lattice uses one jittered mother point per lattice cell,
with a .4-pitch total jitter range. It is not Poisson sampling.

This is concept appearance only. Grain size distributions, crystallographic
orientation, nucleation, grain growth, metallurgical phase or physical material
properties are neither inferred nor simulated. Changing angle is a layout art
control, not a crystal orientation claim. Mother points can lie outside the
material, in holes or between islands; one continuous world-space partition is
clipped to the supplied domain. No independent per-island statistics are implied.

## Construction and budgets

Preparation rotates a translated bounding box, preflights lattice dimensions
without allocating the lattice, and reserves `n`, `n(n-1)/2` mother-site pairs
and `n(n-1)(n-2)/2` nearest-site half-plane comparisons. It then intersects each
unique pair's perpendicular bisector with the finite construction box and every
other mother point's nearest-site half-plane. There is no triangulation or
Delaunay allocation. Pair order, candidate point order and edge order are stable.
Empty/point-only adjacencies emit no boundary. Positive edges shorter than
`spacing * 1e-9` are rejected as ambiguous; no tiny-edge repair is attempted.

Before any geometry backend import, construction or GEOS operation, the finite
edge cap and the aggregate clipping input reservation
`edge_count * (source_vertices + 4)` are checked. This reservation counts input
vertices, not internal GEOS complexity, wall time, native memory or a universal
Boolean complexity bound. Every finite edge is counted, including misses.
Full output vertices, shapes and commands are capped during preparation.

| Budget | Default and hard maximum |
| --- | ---: |
| Mother sites | 160 |
| Pair candidates | 12,720 |
| Reserved half-plane comparisons | 2,009,760 |
| Finite edges | 512 |
| Source vertices | 4,096 |
| Aggregate clipping input vertices | 500,000 |
| Native output vertices | 50,000 |
| Shapes, including one semantic group | 513 |
| Native path commands | 15,000 |

Every budget field may only be lowered. Lower limits can reject before any
useful output exists; there is no fallback, thinning or budget inflation.
`emit_grain` deterministically re-prepares the plan with these same finite caps,
compares every field, then touches Canvas. This adds a bounded second preparation
and prevents a forged frozen dataclass from bypassing geometry or cost checks.
Task-created shape/group nodes are removed on failure; prior user nodes and their
identities/order remain intact.

## Native geometry and limitations

Each boundary is a finite-width, flat-ended rectangle intersected with the full
polygon domain. Actual ink, including width, is clipped around concavities, holes
and islands. One native compound path per nonempty mother-site pair preserves
independent recoloring/movement. All shapes have opaque solid RGB fill and no
stroke; no image, gradient, SVG image object or raster texture is emitted.
At triple junctions the rectangular ink deliberately overlaps. Same opaque fill
prevents alpha accumulation. `boundary_area_sum` is a sum including junction
overlap, not the union's area; independent benchmark evidence reports the overlap.
No outer material outline is added by the texture API.

Invalid/self-crossing/touching/overlapping source rings or islands, repeated ring
vertices, nonpositive/native-collapsed pieces, near-degenerate Voronoi edges and
clipping topology rejected by PathRegion fail explicitly. No make-valid, snap,
automatic repair, stroke-width approximation or tolerance inflation is used.
Native path-grid/EMU quantization can move a boundary slightly outside the ideal
polygon; independent area/distance checks measure this separately. PathRegion's
inherited curve-sampling records are retained, but the texture claims no new
ideal-curve topology or general geometric/display error certificate. Arbitrary
mother-point lists, colored grain cells, anisotropic metrics, actual grain
statistics and live reflow after manual path edits are outside this contract.

## Verification and PowerPoint review

Run from `scientific-ppt-illustration`:

```sh
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B -m unittest discover -s tests -p test_grain_texture.py -v
/Users/yangz/Python/venvs/office/bin/python -B -m unittest discover -s tests -p test_grain_texture.py -v
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_grain_texture_benchmark.py --out-dir work/grain-r8-new
```

The six examples cover alloy apertures, a concave ceramic channel, and active
material islands with a pore, each with two seeds/pitches/angles. The independent
oracle calls GEOS's Voronoi implementation rather than production pair clipping,
checks centerline length/Hausdorff distance and nearest-site distances, buffers
the independent edges, clips to the domain, and decodes actual DrawingML integer
paths and EMU placement for area/width/absence checks. Case-level quantization
allowances do not certify PowerPoint display. Readback repeats the oracle; strict
native audit, ZIP CRC and XML parsing cover every PPTX.

The main session rendered, inspected, saved and independently reopened all six
concepts in PowerPoint 16.115.2. Alloy, ceramic and active-island representatives
also passed root moves and independent boundary move/RGB edits in disposable
copies. The open holes/notches/island gaps and finite-width junctions remain
visible. See the [acceptance record](../assets/validation/round8-grain-texture-macos.json)
and [paired native PPTX / PowerPoint gallery](figure-gallery.md). Worker benchmark
manifests preserve their original `not run` state; the main record adds actual
Office evidence without rewriting historical results. Edits remain static.
