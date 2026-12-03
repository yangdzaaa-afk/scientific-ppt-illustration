# Oblique orthographic tube surfaces

`scripts/oblique_tube_surface.py` adds an opt-in vector compiler for a straight
circular frustum whose radius changes linearly along its axis. It derives the
front-side tangent generators from the orthographic camera and emits editable
Bezier paths, end-face ellipses, semantic groups, and bounded native DrawingML
linear gradients. It does not register itself with `SceneCompiler` or change
the existing side-on `smooth_surface` behavior.

## Geometry contract

The source solid is

`x(t) = center.x + length * (t - 1/2)` and
`r(t) = radius_start + t * (radius_end - radius_start)`, for `0 <= t <= 1`,

with positive endpoint radii. An affine radius profile defines a convex
frustum. Arbitrary radius curves, bent or swept axes, bores, clipping, and
intersecting solids are outside this interface.

For the camera direction `d=(dx,dy,dz)` and slope `s=dr/dx`, a side point at
`theta` has outward normal proportional to `(-s, cos(theta), sin(theta))`.
The two projected side silhouette generators solve

`-s*dx + dy*cos(theta) + dz*sin(theta) = 0`.

The facing angular interval is the connected interval around
`atan2(dz,dy)` with half-width `acos(s*dx / hypot(dy,dz))`. The implementation
rejects an absent/unstable solution, an axial or collapsed projected axis, and
edge-on end faces. This is a closed-form view-dependent silhouette for this
frustum, not general hidden-surface removal.

The near end is selected by the sign of `dx`. Its circular disk is projected
through the affine camera map and represented by `ceil(360 / max_arc_degrees)`
native cubic arcs, so `ObliqueTubeTolerance.max_arc_degrees` applies to the cap
as well as side and underlay arcs. Every emitted arc contributes its actual
Bezier command to the same path-command budget. The visible side interval is divided into narrow angular strips; the
longitudinal generators remain exact straight lines, while the two cross-end
arcs use cubic circle approximations. Each strip uses three bounded native
gradient stops from the declared `SurfaceStyle` shader. The output remains
editable as a group of named paths, but resizing or editing those paths does
not recompute the analytic plan.

## API and limits

Use `prepare_oblique_tube(tube, camera, style=..., tolerance=..., budget=...)`
to produce a frozen plan, then `emit_oblique_tube(canvas, name, plan)` to create
native output. `draw_oblique_tube` is the convenience form. Preparation has no
Canvas side effects. Emission replays and compares the full plan before
touching the Canvas and removes only newly created elements if path or group
creation fails.

The default caps are 48 side strips, 1,200 path commands, and 56 shapes; these
are only reducible. The cubic arc span is capped at 8 degrees by default.
Linear gradients carry three immutable stops per path. Unsupported perspective,
transparent composition, arbitrary sweeps, self-intersecting/non-convex
profiles, general self-occlusion, light transport, and PowerPoint-specific
color-managed pixel matching are not claimed.

## Validation

The focused suite uses an independently expanded camera projection and a dense
front-visible ring mesh (with a sampled near-end disk). It compares support
functions of the projected mesh and pre-quantized prepared cubic-plan
boundaries over 720 directions. Native control displacement is recorded
separately; the support comparison does not include DrawingML quantization.
Both are measured finite evidence, not a global Hausdorff bound. The benchmark
uses 1,440 support directions, native audit, ZIP CRC and XML /
relationship parsing, and `python-pptx` readback for all three labelled
concept plates. PowerPoint rendering, visual calibration, native editing, and
save/reopen were not performed in the worker.

From `scientific-ppt-illustration`:

```sh
GEOMETRY=/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python
OFFICE=/Users/yangz/Python/venvs/office/bin/python
"$GEOMETRY" -B -m unittest discover -s tests -p 'test_oblique_tube_surface.py' -v
"$OFFICE" -B -m unittest discover -s tests -p 'test_oblique_tube_surface.py' -v
"$GEOMETRY" -B examples/build_oblique_tube_benchmark.py --out-dir work/oblique-tube-benchmark-r7
```

The resulting `benchmark-manifest.json` records each PPTX hash, native object
and command counts, dense pre-quantized plan support error, separate native
control displacement, audit and readback results.
