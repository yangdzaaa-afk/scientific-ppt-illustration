# Explicit native feather on a same-source planar hard shadow

Final main-source qualification: six A/B pages completed actual PowerPoint
rendering, visual inspection, save and independent reopen. Shadow root movement
and an individual coverage-path move/recolor passed on isolated copies. The
[R12 evidence](../assets/validation/round12-shadow.json) and [gallery](figure-gallery.md)
retain the exact cases. This qualifies the explicit 1.2 page-px artistic effect
in those views, without certifying general hole clipping or physical soft shadows.
Worker-stage pending records remain historical.

`shadow_feather.py` wraps the existing `PreparedPlanarShadows` without changing
its path, receiver clipping, world source, direction, RGB, fill alpha, native
frame, shape count or path-command budget. A nonzero option appends one native
DrawingML `a:softEdge` effect to each already-unioned hard-shadow island. The
semantic group and editable compound paths remain native. No media is added.

This is a page-space artistic edge approximation. It does not integrate an area
emitter, compute ambient occlusion, model a world-space penumbra, or certify the
renderer alpha against the source geometry. The Microsoft effect description
states that edges are blurred while the fill is not affected; its `rad` is an
EMU coordinate. That schema description alone does not establish clipping at
receiver holes, visibility of thin pieces or appearance in a particular Office
version. Those observations require actual PowerPoint output.

## API and default contract

```python
from shadow_feather import (
    ShadowFeatherOptions, prepare_shadow_feather, emit_shadow_feather,
)

# baseline is the ordinary fully prepared same-source planar shadow.
# Its receiver -> shadow -> opaque-occluder layer order is unchanged.
exact = prepare_shadow_feather(baseline)  # radius 0: original emitter XML
feather = prepare_shadow_feather(
    baseline, options=ShadowFeatherOptions(radius_page_px=1.2),
)
group = emit_shadow_feather(canvas, 'Projected shadow', feather)
```

The radius default is exactly zero. Existing `planar_shadows` behavior and the
default Scene registry are unchanged. Zero also permits the original finite
direction-coverage partition. Nonzero requires exactly **one** directional
sample; even repeated equal samples are rejected. Softening separate coverage
pieces would soften internal partition edges and is outside this protocol.

`radius_page_px` is finite, not a bool, and lies in `[0,4]`. A positive value
that rounds to zero EMU is rejected. One logical page pixel is `10160` EMU or
`.8` pt, so the selected `1.2 px` value is `.96 pt` and `12192 EMU`. The
conversion is explicit; it does not use a display DPI or a world distance.
Moving a root does not reproject a shadow. Resizing the source in an authoring
application does not recompute the world model or the admission diagnostic.

## Thin-component admission, costs and integrity

The exact **quantized** polygons of every original hard-shadow island are
negatively buffered by the selected page radius, using a fixed bounded GEOS
operation (`quad_segs=1`, mitre join, mitre limit 2). This is a diagnostic only:
the buffer result is never emitted. Every component must retain a nonempty
valid polygonal core, retain its component count, and retain at least 50% of its
native area. `min_core_area_fraction` can increase this threshold up to 1;
it cannot weaken it below .5. The whole preparation fails on a vanished,
split or excessively attenuated component. No small shadow is silently omitted
and no radius, opacity, sample direction or source shape is changed to pass.

The core test is a heuristic admission rule, not a softEdge kernel model or
minimum rendered alpha guarantee. Narrow protrusions and boundary pixels may
still attenuate substantially. Original receiver holes and distinct islands
remain in the same path data, but source topology does not prove effect pixels
stay inside them. This distinction is retained in every report.

All original `ShadowBudget` limits apply to the same geometry. Shape and command
costs remain exactly `baseline.cost.shapes/commands`, including the original
root group. Effect count is exactly the number of original native output
islands for nonzero radius, and zero otherwise. `max_effects` defaults to 127
and can only decrease; this matches the original 128-shape cap including root.
The diagnostic performs one fixed negative-buffer operation per effect, on
input vertices already bounded by the original native path-command cap.
That operation count is structural evidence, not a time or GEOS-memory bound.

`PreparedShadowFeather` contains the complete immutable baseline, immutable
options, each component's native/core area and count, effect count, EMU radius
and a hash binding baseline origin plus options and diagnostics. Emission
replays the original bounded preparation and the wrapper before its first
Canvas call, requiring complete equality. It does not trust stale costs or a
frozen dataclass alone. Original path/RGB/alpha and effect radius/count are
independently checked in the saved-OOXML benchmark oracle.

The effect stage snapshots every existing slide XML element, raw text/tail,
attributes, original identity and child order. A failure or a successful effect
writer that mutates prior content restores those same nodes in place. Nested
group, leaf and text handles remain usable. This scope is the current slide
XML; it does not add a package, relationship, Office or filesystem transaction.

## Explicit Scene adapter

```python
from scene_compiler import PreparedGeometry, default_registry, SceneCompiler
from scene_shadow_feather import register_shadow_feather_scene

registry = register_shadow_feather_scene(default_registry(), PreparedGeometry)
compiler = SceneCompiler(registry=registry)
```

The separate type is `shadow_feather`. Its geometry is the existing strict
`planar_shadows` geometry plus optional
`feather:{radius_page_px, min_core_area_fraction}`. The existing planar parser is
composed through a private registry; callers do not gain or lose other kinds.
Expressions use the existing bounded evaluator. `max_effects` is an explicit
Python registration option, not a JSON increase. A registered stricter core
fraction cannot be lowered by a scene. Unknown effect fields, including blur,
growth, glow and multi-sample softening, are rejected.

World light/mesh/receiver units are unchanged. Scene translation and uniform
scale affect the shared camera through the original adapter. The requested
effect radius is **final page pixels** and is intentionally independent of
Scene scale. A caller preparing a publication-size variant must explicitly
choose its final-page radius. Compiler shape/command costs remain exact; the
wrapper enforces its own effect count. The adapter emits only the shadow group
and does not guess surrounding receiver or occluder order.

## Actual PowerPoint probe and measured pixels

The main session rendered, saved and independently reopened the two raw probes
`suspended-bridge-2` and `perforated-receiver-2`. The worker read those actual
PNG files at:

```
work/round12-acceptance/shadow-feather-probe-powerpoint/<case>/slide-1.png
```

The actual renders are `2880×1080` for an `1800×675` logical page, exactly
1.6 raster pixels per logical pixel. The 580-px panel translation is exactly
928 raster pixels, allowing identical-location hard/soft RGB comparisons
without interpolating images. The selected 1.2-px effect visibly rounds the
edge while retaining the narrow probe-beam shadow. The 2.4-px effect weakens
that piece and fails the unmodified 50% core rule on both perforated cases.
The earlier `6.4 pt` candidate heavily attenuated thin pieces; the earlier
`blur grow=false` candidate visibly bled into holes/outside the receiver and
is not part of the implementation.

`actual-powerpoint-probe-pixels.json` records paths, actual PNG SHA-256,
sampling rules and all results. Reference points must be blank in the hard
render to within 1 RGB level of the actual page background. We report a 2/255
channel-darkening threshold and disclose bands `0–1`, `1–2`, `2–4`, `>=4`
logical pixels from the receiver boundary. The hole contains 6217 such
reference points: measured additional darkening was zero for both radii in
this finite sample. For 1.2 px there were two outside points with darkening
above 2/255, maximum 4/255, both within the `<1 px` antialiasing band; outside
points at least 1 px away measured zero. This supports a limited observation
for these PNGs, not universal polygon-effect clipping.

The smallest perforated-case shadow component had 776 measured interior
locations at least .75 px from its hard boundary, filtered against the
expected hard-fill RGB to within 2 levels. Median actual contrast relative
to the local receiver was retained by a factor `1.000` at 1.2 px and `.753`
at 2.4 px; local minimum factors were `.121` and `0`. The local attenuation
is retained in the report. The core-area admission test does not promise
unchanged thin-shadow brightness or eliminate the need to inspect the edge.

## Reproduction and remaining main-session checks

```sh
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B \
  -m unittest discover -s tests -p test_shadow_feather.py -v
/Users/yangz/Python/venvs/office/bin/python -B \
  -m unittest discover -s tests -p test_shadow_feather.py -v
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B \
  examples/build_shadow_feather_benchmark.py --out-dir <new-directory>
# Raw radius-comparison probes deliberately bypass the core admission test:
# --probes-only; original source and overrides are preserved in their manifest.
# Read actual main-session PNGs and bind the independent pixel report:
# --measure-probe-png-root <actual-probe-powerpoint-directory>
```

Six final complete same-scene A/B figures cover supported particles,
suspended conduit/terminal and perforated/multipart sensor receivers, each
with two gap/background variants. A is the original single-direction hard
shadow and B is the same source plus explicit 1.2-px softEdge. Labels, world
anchors, scientific direction arrows, object geometry, camera scale/light,
background and page dimensions remain the same, except declared horizontal
comparison translation. Saved opaque `spPr` is byte equal after that one
translation; saved shadow path/RGB/fill alpha, native cost and effect XML are
independently checked. The ray oracle checks the **encoded hard footprint**,
not the alpha after PowerPoint effects. ZIP/XML, native audit, Python save
and reopen are separate checks.

The worker never operated PowerPoint. Final six-file rendering, visual
inspection and native edit/save/reopen remain main-session work until
recorded there. Targets on every final file are `B / Shadow` and
`B / Shadow / coverage 1 of 1 / island 1`. Move the root by `(10,-6)` page
pixels and independently recolor a leaf in a new copy, save and reopen.
Inspect the aperture, receiver boundary, separate island cutoff, narrow beam,
contact/gap relation and effect persistence. A leaf edit is an editability
probe and does not update the projected source geometry.

Source: [Microsoft Open XML Drawing SoftEdge](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.softedge).
The semantics and EMU contract were supplied by the main session's prior
official-document retrieval. The next gap is renderer-specific effect
calibration and preservation of very thin pieces at larger visual radii;
this release does not add physical continuous soft shadows.
