# Curved fills, strokes and Boolean regions

`scripts/path_regions.py` connects bounded absolute `M/L/C/Q/Z` curves to the existing optional-Shapely `PolygonRegion` and `Canvas.path()` APIs. Importing it does not import Shapely. Geometry calls load Shapely lazily; the geometry workspace is `/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python`. Do not add Shapely to Office's shared environment.

```python
from path_regions import fill_path, stroke_path, region_boolean, prepare_native
from svg_paths import parse_svg_path

page_curve = parse_svg_path('M20 90 C80 0 140 180 220 80')
ink = stroke_path(page_curve, 12, tolerance=.2, round_tolerance=.05,
                  cap='butt', join='round')
cut = region_boolean('difference', plate_region, ink)
native = prepare_native(cut, min_feature=.01, max_path_commands=12000)
```

Apply the required object/viewBox transform to curve controls before calling these APIs. `tolerance` is geometric curve-to-flattened-path distance in the caller's final logical page pixels. It is neither pixel-display accuracy nor PowerPoint quantization accuracy. `PathGeometryError`, depth/subdivision/point budget refusals, Shapely/GEOS operations, and native path quantization are distinct stages. A flattened curve-error estimate is recorded and may be composed with round disk sagitta for the defined round disk sweep, but a Boolean changes topology and never inherits a universal error bound. Existing analytic path bounds are double-precision estimates, not an outward-rounded enclosure or safe clipping proof.

## Filled paths

`fill_path(commands, tolerance=..., fill_rule='nonzero'|'evenodd', budget=...)` supports several explicitly closed, simple rings. It handles disjoint rings, arbitrary nested rings, holes and islands. `nonzero` uses the signed winding accumulation; `evenodd` uses containment depth and therefore does not reduce to union of every ring. Ring boundaries that cross, touch or coincide, self-intersections, repeated zero-length edges, degenerate rings, open subpaths, and move-only contours are rejected. Input is never `close()`d implicitly or repaired. The output `PathRegion` is immutable and records the exact source command digest, subpath closure, sampled point/subdivision cost, fill rule, curve error and its topology limitation.

The contract deliberately proves topology only for the sampled rings. The recorded curve bound compares source curves with their sampled contours before fill-rule evaluation. A nonzero fill can remove an interior contour from the resulting boundary, so this number does not bound source-contour distance to the final filled-region boundary. A curve may have a very small gap, tangency, or self-intersection between its accepted chords even while the geometric distance bound is met. Tolerance alone never proves equivalent fill topology. Use a conservative tolerance relative to the smallest intended wall or gap, then inspect the boundary relation; for ambiguous features, subdivide more or reject the curve source. Boolean output is valid for the sampled polygon inputs, not a proof about unsampled ideal curves.

## Stroke areas

`stroke_path(commands, width, tolerance=..., round_tolerance=..., cap='butt'|'round'|'square', join='miter'|'round'|'bevel', miter_limit=..., budget=...)` builds editable area geometry in the path's current coordinate space. Repeated zero-length edges are removed and counted; a wholly zero-length or degenerate run is rejected. Open paths receive selected caps; closed paths receive joins and no caps. Round joins/caps are explicit disks with a regular-polygon sagitta bound `r * (1 - cos(pi/n))`; `round_tolerance` sets the maximum disk approximation distance and the segment cap bounds resource use. A miter exceeding `miter_limit` falls back to a bevel. A 180-degree turnback receives a disk with round join, while bevel/miter joins avoid an infinite bisector.

For round joins and round or closed caps, the set distance between the ideal curve's round disk sweep and the polygonal result is bounded by `curve_error + round_error` before floating-point/GEOS/DrawingML effects. Other cap/join combinations define an offset on the sampled polyline; no universal ideal-curve stroke bound is claimed for their endpoint or corner construction. This is not achieved by simply wrapping `LineString.buffer`: segment rectangles, selected joins, caps, turnbacks and explicit disk error are independently constructed and budgeted.

Expand first, then transform the resulting area. Nonuniform scaling transforms stroke width anisotropically; it does not create a new constant-width stroke in destination space. If the desired result is constant-width in the destination, transform the centerline first and expand there.

The cap conventions correspond to Shapely's round line ends, `flat` butt ends, and square ends extended by the radius. Miter, round and bevel joins use the same named corner conventions. This API defines the area as the union of its segment rectangles, join primitives and caps; it does not promise equality to GEOS's offset-curve resolution when short segments make joins and end caps overlap. For example, `M0 0 L.1 0 L.1 20` at width 4 with butt/bevel has area 82.2 under this primitive-union definition. [Shapely 2.1.2 buffer API](https://shapely.readthedocs.io/en/2.1.2/reference/shapely.buffer.html).

## Region Boolean and SVG clip contract

`region_boolean('intersection'|'difference'|'union'|'xor', a, b)` accepts new `PathRegion` and existing `PolygonRegion` inputs. It retains holes and disjoint islands. Empty polygon results are allowed, including complete subtraction and disjoint intersection. Any nonempty line/point or mixed-dimensional geometry collection is rejected rather than silently discarded. Invalid input/output, vertex/work/history overages, and nonfinite geometry are errors; no `make_valid`, snapping, or implicit topology repair is performed. `transform_region` applies `[a,b,c,d,e,f]` to area geometry and records that earlier error bounds are in their original coordinate space.

An SVG adapter can implement clip-path conversion without changing this API: resolve the source path's fill rule; apply its complete object/viewBox transform to path controls; call `fill_path` with a final-coordinate logical-pixel tolerance and `RegionBudget`; combine clipped paths with `region_boolean('intersection', ...)`; then call `prepare_native` at the final transform. Preserve the source digest, operation/fill-rule history, error scope, and error class in the importer result. Reject or route unsupported `clipPathUnits`, nested transforms, mixed shape clipping, open-path SVG fill closure, resource cycles, and invalid winding explicitly. This module does not parse SVG, expand `<use>`, compute CSS, evaluate masks, or author a live clip relationship.

`RegionBudget` bounds commands, points, binary curve splits, recursion, subpaths, returned vertices, intermediate work vertices, round quadrants and provenance depth. `prepare_native(region, min_feature=..., max_path_commands=...)` works before any shape is created. It reconstructs each ring on the integer `Canvas.path()` local grid and through the actual EMU-rounded shape extent, then checks distinct vertices, winding, polygon/hole validity, island contact, minimum clearance, path-command budget, area change, and maximum vertex displacement. `minimum_clearance` is a conservative segment/vertex proximity indicator; it is not a universal medial-axis wall-thickness certificate. Tiny, touching, overlapping, collapsed and overbudget native outputs refuse to emit.

`draw_path_region(...)` runs the same preflight and style checks before creating one editable native compound path. `NativeRegionPath.quantized_polygons`, its area comparison, its measured displacement and its provenance remain available for an importer or verification probe. Empty results are representable and emit no object. No result stores an editable PowerPoint Boolean history.

## Integrated verification

```bash
"/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python" -B examples/build_curve_region_benchmark.py --out-dir <new-directory>
"/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python" -B examples/probe_curve_region_benchmark.py <directory>/benchmark-manifest.json
```

The benchmark compares paired parameter variants of a channel cut into a curved path-buffer area, a curved membrane and annular electrode with a real aperture, and multi-island clipping plus curved-slot subtraction. It reports source and native path costs, sampled vertices, hole/island counts, sampled/native areas, Boolean area change, round and curve bounds, and an independently dense-sampled geometry probe. The cases are developer-authored geometric tests, not device layouts or experimental data. XML and the external probe do not replace PowerPoint display verification.
