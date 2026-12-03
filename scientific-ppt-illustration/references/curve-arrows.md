# Smooth native arrows over routed paths

`curve_arrows.py` accepts a placed `RouteResult` from `route_paths.py`, explicit `ArrowPort` directions at both ends, and the caller's actual `PolygonRegion`/`PathRegion` obstacles. It fits bounded cubic-Bezier shaft pieces and emits a separately editable filled triangle. It never modifies the visibility router or guesses reaction, flow, or network meaning.

```python
from curve_arrows import ArrowPort, CurveArrowSpec, emit_curve_arrow, prepare_curve_arrow

spec = CurveArrowSpec(
    route=placed_route,
    source_port=ArrowPort((20, 30), (1, 0)),
    target_port=ArrowPort((180, 70), (1, 0), obstacle_id="outlet"),
    obstacles=(source_obstacle, outlet_obstacle, intervening_wall),
    width=1.5,
    head_length=8,
    head_width=7,
    clearance=3,
    smoothing=2.5,
)
prepared = prepare_curve_arrow(spec)
emit_curve_arrow(canvas, prepared, name="flow-to-outlet")
```

The route's source/target IDs and length must agree with its points; a route with crossings, duplicate points, unplaced status, or a failed terminal contract is refused. An explicit direction is checked against the first/terminal route segments within the configured maximum tolerance (30 degrees). A target obstacle exemption must match the `RouteResult.terminal_exempt_obstacle`; its declared tip must lie within that named region. The smoothed shaft must still clear every obstacle, including the target. Only the filled arrowhead may enter its declared target. If a long terminal segment remains inside the target after head trimming, the whole route is refused because the rendered shaft would collide.

The shaft consists of cubic segments with equal endpoint derivative vectors at every join, including the join changed by arrowhead arc-length trimming. This is parametric C1 continuity. C2 is not claimed. The head length is trimmed by bounded numerical arc-length evaluation. After trimming, the actual terminal cubic derivative is checked against the declared target direction and tolerance; the shaft/head join and arrow axis are checked separately. Excessive terminal turn, a short projected head, or insufficient route length fails clearly.

Clearance checks use the original region outlines, not their bounding boxes. The fitted centerline is adaptively flattened against a conservative Bezier control-hull-to-chord error; its capsule is checked with half the stroke width plus curve and native quantization allowances deducted from the measured gap. The triangular arrowhead polygon is checked separately. Caller-supplied existing routes are checked with their full widths and a required gap. Non-simple shafts, collisions, unresolved crossings, and exhausted geometry/sample/command/shape budgets are refusals. There is no fallback to the source polyline or a straight arrow.

`emit_curve_arrow()` creates two editable native paths named `<name> / shaft` and `<name> / arrowhead`. The plan retains its source `CurveArrowSpec`; before the first Canvas call, emission deterministically prepares it again and compares the complete result, including shaft geometry, arrowhead, clearances, errors, costs and samples. Replacing any prepared field, even on a frozen dataclass, is refused before output. Emission then snapshots the slide tree and removes newly emitted paths if either Canvas call fails.

## Included concept benchmark

`examples/curve_arrow_cases.py` spells out three authored endpoint concepts: a reaction interface arc over a catalyst bed, a device flowline around a housing, and a routed network connection around a component. In each case both endpoint directions, IDs, route points, target node, and obstacles are explicit. `examples/build_curve_arrow_benchmark.py --out-dir <new-directory>` writes three one-slide PPTX files and `benchmark-manifest.json`. The generator decodes the actual DrawingML cubic/path coordinates through EMU transforms, samples each cubic independently with the Bernstein polynomial, reconstructs stroke and arrowhead footprints, and verifies C1 joins, target direction, obstacle clearance, and strict native audit results.

The final benchmark was rendered, visually inspected, saved and reopened in PowerPoint 16.115.2. The network-route case was moved below its heading and port labels; all three final previews show the route panels with visible text. A standalone triangle head was moved/recolored in a disposable copy and independently reopened. Tracked previews are available for the [reaction arc](../assets/validation/previews/round7/reaction-arc-powerpoint.png), [device flowline](../assets/validation/previews/round7/device-flowline-powerpoint.png), and [network connection](../assets/validation/previews/round7/network-connection-powerpoint.png). Hashes and edit details are in [the acceptance record](../assets/validation/round7-curve-arrows-macos-20261204.json). Editable source decks remain in the task `work/` directory; the PNGs are actual PowerPoint exports, not replacements for the native PPTX.

## Deliberate limits

- The fitter handles one route with one source and one target. Branches, merges, multi-head arrows, shared trunks, and semantic inference are outside this module.
- Obstacle geometry is limited to valid `PolygonRegion` (or objects explicitly convertible through `as_polygon_region()`) and needs optional Shapely. It does not accept bounding-box-only obstacles.
- Visibility routing remains the caller's responsibility. Pass the exact obstacles and any competing routes again to the fitter. The fitter checks the smooth geometry afresh and may reject a valid polyline whose fitted ink no longer meets clearance.
- Curvature and endpoint directions are deterministic geometric controls, not physical reaction/transport models. Arrow direction is supplied by the caller.
- No automatic layout update occurs after moving/editing native shapes. A changed route or obstacle requires a fresh plan.
- No C2 continuity, true round cap at the start in DrawingML semantics, cross-platform pixel equivalence, or PowerPoint display certificate is claimed.

The authored outputs remain in the task `work/` directories. The main session completed the PowerPoint checks described above; the [acceptance record](../assets/validation/round7-curve-arrows-macos-20261204.json) and its packaged previews are authoritative for that limited case set. Further arrow forms still require their own acceptance.
