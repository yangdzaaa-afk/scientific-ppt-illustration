# Crystal annotation coordination

`crystal_annotations.py` composes the existing explicit `PreparedCrystal` with
FreeType text frames, finite compass candidates, native polyline leaders and
fixed parameter frames. It changes no lattice, basis fraction, supercell,
camera, Miller section or defect position. Every legacy scientific text leaf
becomes a request with the same role/key; rich `TextRun` overrides require an
existing explicit source identity. No `default_registry` or old module changes.

```python
from font_metrics import resolve_font
from crystal_annotations import (FixedText, AnnotationOptions,
    prepare_annotations, emit_annotated_crystal)

plan = prepare_annotations(crystal_plan, resolve_font('Arial'),
    fixed=(FixedText('parameters', 'Explicit metric\nUnit: model length',
                     (900,150,1175,450), size=10),),
    options=AnnotationOptions(canvas=(1200,675)))
# Inspect plan.unplaced; incomplete plans are refused at emission.
emit_annotated_crystal(canvas, 'Crystal annotations', plan)
```

## Source, projection and obstacle contract

Input is an exact canonical `PreparedCrystal` from `crystal_geometry`, with
its explicit orthographic Camera and source lattice/basis/replication choices.
The adapter replays that plan before use. Geometry, glyph sizes and world
coordinates are immutable. All layout distances are final page logical px;
font sizes are typographic pt. The legacy `CrystalStyle.edge_width_pt` name
does not change Canvas encoding: the old emitter passes its value directly to
`Canvas.paint`, whose width is logical px (`round(width*10160)` EMU). This
adapter follows the actual encoding, and the independent oracle reads it back.
It applies no unverified 1.25 conversion to line widths.

The finite page is 100–4000 px in each direction. Scientific geometry must fit
the declared page; it is not clipped to make an annotation look feasible. Fixed frames must lie inside
it, fit the complete measured text, clear scientific ink and each other.
Each site glyph/ring/marker protects its full native bounding rectangle plus
half the actual stroke; paths protect the complete decoded native line with
an outward round-buffer allowance. Geometry quantization is reconstructed
before planning. Every axis label, section/slice label, site text and marker
text participates. Caller-supplied `FixedText` covers parameter panels, title,
axes descriptions or other protected text; its entire panel/frame is protected.
The page legend must be passed here if it participates in clearance.

Miller fill regions are recorded as `occludable_fill`: they describe the
scientific section and can lie under diagram text; their boundary remains a
text obstacle. This is the existing X-ray display, not physical atom occlusion.
For leaders, immutable grid/section lines are lower-priority geometry:
crossings are permitted, penalized and individually reported. Treating every
projected closed grid loop as an impenetrable leader wall would trap internal
sites. Text frames still clear **all** grid/section line ink. Other text,
glyphs and leaders remain protected by the complete leader width and endpoints.

Every leader starts at the original scientific anchor. Only ink identities
that actually contain that anchor can be locally exempt inside an explicit
attachment disk (default 14 px). The disk does not exempt unrelated glyphs,
text or another leader. It provides an editable diagram attachment, not a
claim about a chemical bond. No global source obstacle is ignored.

## Bounded planning and costs

`font_metrics.measure_text` measures each complete run/line, preserving its
declared font identity, size, superscript/subscript baseline and explicit
newlines. Its full box (including layout margin/padding) is the actual native
textbox extent, with wrapping/auto-fit disabled. Frames are conservative
around the identified local font's ink; FreeType is not PowerPoint glyph
calibration, substitution or layout proof.

The public `label_layout.layout_labels` supplies finite compass candidates.
The coordinator checks previously placed frames and entire leader ink, tests
straight / one- and two-bend candidates, and scores length, turns, direction
preference and X-ray line crossings. The public `route_paths.route_requests`
validates each selected already-clear leg; it does not invent a hidden detour
or override the coordinator's complete-ink collision test. The selected legs
are native M/L paths. Four stable request orders are tried, choosing the fewest
unplaced requests then least score. Shared candidate/route/check budgets are
deducted across attempts before further work. This finite greedy search is not
a global layout optimum, and an infeasible input remains a named unplaced
report. No scientific text is silently hidden or truncated.

Default limits: 64 labels, 256 obstacle records, 16384 total candidate tests,
512 route-leg calls, 180 route nodes per leg, 300000 total visibility edges,
100000 search states per call, 2000000 charged geometric checks, 5000 native
shapes and 12000 path commands. Only positive exact integers up to these caps
are accepted. Up to16 fixed blocks, 32 text runs/512 characters per request,
eight directions and eight gap choices are finite input caps. Native rectangle,
ellipse and text presets have zero custom-path commands; root groups, preserved
geometry, panel rectangles, labels and leaders all count as editable objects.
Each leader includes its full M/L command cost. No gradients are introduced.

`emit_annotated_crystal` bounds supplied evidence/costs and replays the complete
annotation plan before any Canvas mutation. It emits the canonical crystal,
removes only its newly created legacy text leaves, and groups unchanged
scientific geometry with the new labels and leaders. Existing user objects
and windows are untouched. Any path/text/group failure removes task-added
objects and restores prior identity, XML and order. Changing a frozen dataclass
with `replace` does not bypass this replay or budget guard. Manual PowerPoint
moves do not rerun the layout; the native oracle can detect changed conditions.

`export_curve_geometry` uses the public `scene_curve_arrows.external_curve_geometry`
adapter to export complete external obstacle/protected-frame regions for an
explicit caller composition. It registers no compiler type and redraws no
source body. The current public external adapter permits at most128 obstacle
rows, so larger exports explicitly refuse at that boundary; the direct
annotation API supports its stated256. It exports no guessed chemical routes.

## Six A/B pairs and independent native verification

```sh
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B \
  examples/build_crystal_annotation_benchmark.py --out-dir <new-directory> --preview
```

Cubic, hexagonal and monoclinic metrics each have two orthographic poses.
The monoclinic second case uses a smaller publication page and multiline
scientific subscripts. All coordinates and Si/O element labels are explicit
concept inputs; no phase, space group, occupancy or bonds are inferred.
At least the section-incidence and slice-membership figures display the actual
scientific relationship `h·f=offset` alongside the same source replicas.

Each A/B pair has the same source geometry, Camera, background, page and fixed
parameters. A preserves legacy label positions/offsets from the crystal emitter;
an explicit rich-text override is applied to both A and B at the old/new positions
respectively, with the same measured text. B
coordinates all scientific labels. Every geometry leaf's final coordinates,
width and scientific metadata must be identical between A and B. Sidecars
record shape/command/stop counts, text/leader edit cost, source hashes, runtime,
unplaced status, permitted X-ray crossings and every validation result.

The independent final-OOXML oracle decodes enclosing group transforms,
textbox rectangles, custom-path integer grids and actual line widths. It
does not call the production layout, routing, font-measurement or obstacle
functions. It checks label/geometry, label/label, full leader/text and
leader/leader intersections, source IDs, site projections, cell-edge identity
and projected endpoints, section vertices and widths. Text movement, widened
lines and damaged source identities are persisted negative probes. The oracle
is geometric and does not pretend to know the PowerPoint glyph raster.

All12 native PPTX undergo audit (zero errors/warnings/media), ZIP CRC, all XML
parse and Python readback. Optional PNGs are diagnostic Pillow rendering of
native XML, not actual PowerPoint previews. Worker PowerPoint render / native
edit / save-reopen remains **not run**. Main should inspect all B pages and
the corresponding A pages, then move a root, a text leaf, a leader and a site
in independent copies, verify attribution, save/reopen and inspect publication
text sizes. Re-run layout from source when the camera or scientific data changes.

## Prior render findings and sources

The three actual PowerPoint gallery PNGs in `assets/gallery/round8/crystal`
showed cell edges through site text (cubic), clustered axis/site/defect labels
(hexagonal, especially right panel), and small lower-axis/site separation
(monoclinic). This task uses that evidence for text coordination; it does not
change the verified scientific geometry kernel.

- [Pillow ImageFont](https://pillow.readthedocs.io/en/stable/reference/ImageFont.html):
  `getbbox` is an ink bounding rectangle; `getlength` is advance, which need not
  contain italic/accent overhang. Use the full measured frame, not a character
  count. Queried with Firecrawl; this reference does not establish Office glyphs.
- Existing [label / route contract](label-layout-routing.md) supplies bounded
  compass scoring and visibility-graph routing rather than a new routing engine.

Remaining limits: finite candidates can leave labels unplaced, dense X-ray
leaders can still cross cell/section ink, and publication/PowerPoint typography
requires actual native rendering. Future work may add a separately validated
external-label rail/leader forest; it must keep the same scientific coordinates
and explicit unplaced behavior rather than hiding crowded labels.

## Main-session acceptance and font corrections (2026-12-04)

All twelve final-source A/B files were exported, saved and independently reopened
in PowerPoint 16.115.2. Their actual RGB previews are identical to the earlier
inspected figures: all six B pages and the three public A references were read
at full size. Three root moves, two scientific-text edits and one leader
move/line-color edit persisted on independent reopen. A same-family Arial
Regular/Bold Italic probe also rendered and retained scientific subscripts.
See [R10 evidence](../assets/validation/round10-crystal-macos.json).

Fixed text is never an attachment-disk exemption. FontFace is reparsed from its
actual file/index and verified against family/style; representable Regular,
Bold, Italic and Bold Italic styles are emitted as explicit native b/i flags.
Other styles refuse rather than silently measuring one face and emitting
another. Independent saved XML checks covered 116 nonempty runs across four
faces, with scientific geometry unchanged. Empty default runs are excluded
from glyph-style assertions. FreeType remains a planning estimate; the native
probe is a listed-case display check, not quantitative glyph calibration.
