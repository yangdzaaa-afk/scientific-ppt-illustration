[简体中文](../README.md) · [English](../README.en.md) · [文档](README.md) · [Documentation](index.en.md)

# Development and validation archive

These notes preserve the technical background and test reports previously on
the [project homepage at dcfce83](https://github.com/yangdzaaa-afk/scientific-ppt-illustration/blob/dcfce83c67685244dd72c7a439f4f8b319fc3799/README.md).
Counts and limitations apply to the recorded revisions and environments.
For the current scope see the [capability register](../scientific-ppt-illustration/references/capabilities.md).

## Recent changes · 近期更新

- [Homepage and documentation](../README.en.md) · Bilingual overview, categorized gallery and generated capability inventory. 新版双语首页、分类作品及自动生成的能力总览。
- [VESTA batch and panel revisions](../scientific-ppt-illustration/references/vesta-si.md) · Export from supplied structures or supported VESTA projects, reuse unchanged views and replace a panel in linked documents. 支持批量出图与跨稿件单构型更新。
- [Publication layout](../scientific-ppt-illustration/references/origin-figures.md) · Balanced mixed-aspect rows and reuse of existing embedded Origin panels. 支持宽窄图混排和已有 Origin 面板复用。
- [Quick review preview](../scientific-ppt-illustration/references/quality-gates.md) · Ready-to-view images before private PowerPoint cleanup completes. 改稿预览图可在后台退出前查看。

## Recent work

- [Publication sizing, native graphs and scientific datasets](../scientific-ppt-illustration/references/maturity-acceptance.md)
- [Windows checks for embedded Origin and ChemDraw objects](../scientific-ppt-illustration/references/windows-ole-checks.md)
- [Visual development notes](../scientific-ppt-illustration/references/visual-development.md)
- [Source files and methods for the homepage figures](gallery/index.en.md)
- [Validation records by revision](../scientific-ppt-illustration/assets/validation/)

## Homepage gallery

The [gallery guide](gallery/index.en.md) gives the inputs, licenses and reproduction
commands. The following checks covered the eight downloadable examples on one
Windows workstation with Python 3.13, PowerPoint 16 and OriginPro.

- The six decks contained seven slides. On disposable copies, one text edit per
  slide and six group-member moves persisted after saving and reopening in
  PowerPoint. Re-exporting the first slide of each original deck at 1920 × 1080
  reproduced the published RGB pixels. The apparatus, mechanism, materials and
  NaCl decks use native shapes and groups throughout.
- All three OPJU files reopened in Origin. Their worksheets matched 150 Iris
  measurements, 356 UMAP coordinate values and 96 distance and density values.
  Rebuilding the raincloud and Wine plots, including the documented legend
  placement, reproduced the published RGB pixels.
- Reprocessing the public source files reproduced the confocal overlay pixels,
  the Li density slice mesh and the planar average table. The Origin object
  inside the density slide retained the same 48 coordinate pairs as the table.
  The PowerPoint edit test on that slide changed a label. It did not exercise
  interactive editing inside the Origin host.

These results cover these files and this environment. Font substitution,
rendering and OLE support can vary on another machine.

## Origin and figure assembly

[Origin and manuscript figure assembly](../scientific-ppt-illustration/references/origin-figures.md)
adds an optional Windows workflow for main and supporting figures. Inspect native
projects, build XY and matrix graphs, align measured plotting frames, embed the
actual Origin graphs with EMF previews, compare revisions and recover numeric
data from supported generated panels. Explicit user choices take priority over
journal and personal profiles. No journal dimensions are built into the layout
solver. See the [synthetic example](../scientific-ppt-illustration/examples/origin_figures_demo.py)
and [optional dependencies](../scientific-ppt-illustration/requirements-origin.txt).
Native activation and interactive edit persistence are separate checks.

## Methods learned from published figures

The [literature-figure methods](../scientific-ppt-illustration/references/literature-figure-methods.md)
distinguish observed figure techniques, explicit scientific inputs, existing composition
tools and remaining gaps across six known reference papers. An original
[same-source UV composition study](../scientific-ppt-illustration/examples/build_literature_composition_study.py)
reuses one authored region in a surface view and a separately scaled parameter chart.
The example requires explicit scientific structures and does not implement general unfolding.

## Round 13 · Periodic solids and sweeps

R13 adds [explicit non-P1 periodic solids](../scientific-ppt-illustration/references/periodic-solids.md),
[continuous spatial variable-radius sweeps](../scientific-ppt-illustration/references/spatial-sweep-surfaces.md)
and an [opt-in Scene IR adapter](../scientific-ppt-illustration/references/scene-spatial-sweep.md).
Both environments ran the same 1,127 tests. Each had 1,119 ordinary passes
and eight intentional absence cases separately passed under controlled isolation.
The [R13 qualification record](../scientific-ppt-illustration/assets/validation/round13-integration.json)
binds the tested code, actual PowerPoint editing and three published native examples.
The same-question R13 transfer scored 94/100 for an assembly and 40/100 for ZnO. The ZnO source contained an unsupported displacement field, so the importer produced no PPTX.
This retained failure limits the importer qualification. Local tests ran outside GitHub Actions.

## Round 11 · Hollow solids and molecular structures

Round eleven adds [continuous planar curved sweeps](../scientific-ppt-illustration/references/curved-sweep.md),
[real hollow inner walls and floors](../scientific-ppt-illustration/references/hollow-revolution.md), and
[same-source planar receiver shadows](../scientific-ppt-illustration/references/planar-shadows.md).
It also adds [explicit XYZ/3D MOL structure input and finite-width ball-stick visibility](../scientific-ppt-illustration/references/ball-stick-scene.md),
with preserved scientific coordinates, units, bonds and source hashes.
The [R11 gallery](../scientific-ppt-illustration/assets/gallery/round11/manifest.json) pairs editable
files with actual PowerPoint previews, parameters and costs, including visible seam, faceting
and discrete-penumbra limitations. An [independently selected external-reference reconstruction](../scientific-ppt-illustration/references/heldout-scientific-reconstruction.md)
used the frozen R10 runtime and passed its predeclared single-case rubric. This does not imply
statistical generalization or calibrated physical rendering.

## Round 9 · Native color and integrated figures

Round nine connects [common-region material/texture layers](../scientific-ppt-illustration/references/visual-region.md),
[label/route/C1-arrow planning](../scientific-ppt-illustration/references/curve-arrow-scene.md) and
[shared native color fields](../scientific-ppt-illustration/references/shared-color-fields.md).
The [public gallery](../scientific-ppt-illustration/references/figure-gallery.md) adds 29 native decks,
29 actual PowerPoint previews and source parameters, including strict A/B pairs and two full
[cross-module scientific figures](../scientific-ppt-illustration/references/integrated-scientific-figures.md).
Sixty-one pages were exported/saved/independently reopened in PowerPoint 16.115.2. Eighteen
representative root/leaf edit probes also passed. These are bounded conceptual figures.
Subsequent R10/R11 work and the remaining geometry, rendering and calibration limits
are tracked in [visual development](../scientific-ppt-illustration/references/visual-development.md).

## Round 8 · Grain boundaries and crystallography

Round eight adds [finite-width concept grain boundaries](../scientific-ppt-illustration/references/grain-texture.md), [explicit lattices and Miller sections](../scientific-ppt-illustration/references/crystal-geometry.md), and [six analytic surface coordinate charts](../scientific-ppt-illustration/references/surface-coordinates.md). The [gallery](../scientific-ppt-illustration/references/figure-gallery.md) contains 13 native decks / 15 pages paired with actual PowerPoint previews and parameters. These bounded APIs preserve explicit scientific inputs. They do not infer a real microstructure, crystal phase, biological structure or occlusion visibility.

## Round 3 · Historical test runs

Historical third-round source logs record 583 tests in each environment. Geometry passed 582 with 1 optional-dependency skip; Office passed 497 with 86 skips for optional geometry or fixture conditions. Geometry, baseline, and label-layout PowerPoint evidence is recorded in [the round-three geometry record](../scientific-ppt-illustration/assets/validation/round3-geometry-macos-20261203.json), [the accepted-baseline record](../scientific-ppt-illustration/assets/validation/round3-baseline-macos-20261203.json), and [the text-layout record](../scientific-ppt-illustration/assets/validation/round3-label-layout-macos-20261203.json). Current implementation and validation counts come from `scripts/query_capabilities.py --validate`. Requirements marked partial retain the limits in their records.

## Scene representation

The initial Scene IR compiles parameterized JSON with nested translation/uniform scale, inherited styles, native paths/text/groups and bounded native 3D options. Root objects can bind declared bounds anchors to other objects (including nested targets), resolve a dependency graph, and emit native attached 2D connectors. The [region adapter](../scientific-ppt-illustration/references/scene-regions.md) adds polygon Boolean operations, true apertures, offsets and stroke outlines through the same protocol, including shared path budgets and quantized topology checks. Parameterized flow and region examples verify downstream changes. Three other compositions use the same compiler without device-specific Python generators. See [the scene protocol](../scientific-ppt-illustration/references/scene-compiler.md).

## Vector import

SVG [path-data compilation](../scientific-ppt-illustration/references/svg-paths.md) supports every standard path command, relative/smooth variants and elliptical arcs. The [document importer](../scientific-ppt-illustration/references/svg-documents.md) adds a strict XML geometry subset covering viewBox, nested groups, basic shapes, transform lists, inherited paint and explicit native strokes. [Local component references](../scientific-ppt-illustration/references/svg-local-references.md) expand bounded defs/use instances into independently editable native groups, with source and instance identity. The [local clipPath adapter](../scientific-ppt-illustration/references/svg-clipping.md) converts supported solid fills and [finite solid strokes](../scientific-ppt-illustration/references/svg-stroke-clipping.md) into editable clipped contours with holes and islands. Listed concepts passed PowerPoint render, visual inspection, representative disposable-copy leaf movement/recolor and save/reopen. Clipped gradients, arbitrary crossing contours, CSS, symbol viewports and live clipping remain unsupported. Run `scripts/compile_svg.py --svg source.svg --output new.pptx`. Unsupported semantics fail explicitly.

[SVG paint](../scientific-ppt-illustration/references/svg-gradients.md) adds bounded colors and native gradient parameter mapping. Gradient import requires explicit approximation mode. Actual PowerPoint color interpolation differs from SVG sRGB, so strict import refuses gradients. The native output remains editable, with unsupported geometry/paint semantics rejected.

## Mesh visibility and path geometry

The [mesh scene adapter](../scientific-ppt-illustration/references/scene-mesh.md) compiles explicit indexed planar faces through the same Scene IR with a shared camera, styles, anchors and output budgets. Optional [mesh processing](../scientific-ppt-illustration/references/mesh-processing.md) adds topology diagnostics, explicit cleanup, feature-constrained endpoint simplification and convex coplanar merging with source mappings. A separate [opaque visibility pipeline](../scientific-ppt-illustration/references/mesh-visibility.md) cuts overlapping orthographic opaque convex faces by local depth and emits visible boundaries/hidden-line intervals. Six listed conceptual cases passed PowerPoint display and representative disposable-copy scene/leaf movement/recolor with save/reopen. Existing centroid sorting remains unchanged. Perspective, transparency, coplanar ownership ambiguity, finite-width stroke occlusion and all-object proof remain outside the qualified scope.

[Curve geometry](../scientific-ppt-illustration/references/path-geometry.md) provides analytic extrema estimates and adaptive Bézier flattening with per-edge error bounds and source parameter ranges. The [path region pipeline](../scientific-ppt-illustration/references/path-regions.md) adds nonzero/evenodd fills, stroke outlines, polygonal clipping and native quantization checks. These work on sampled geometry with explicit budgets. They do not certify ideal-curve topology.

## Text placement and routing

[Label layout and routing](../scientific-ppt-illustration/references/label-layout-routing.md) adds hash-recorded FreeType/RAQM estimates, contour- and hole-aware label candidates, and bounded port/clearance visibility-graph paths. Six conceptual layouts and four PowerPoint font probes rendered and saved/reopened on macOS. Selected native label and network-route moves also persisted. Font estimates are not PowerPoint glyph metrics, placements are static snapshots, and one relaxed network variant deliberately reports an unplaced label.

## Revisions and manual edits

[Scene diff](../scientific-ppt-illustration/references/scene-diff.md) compares supported scene dependencies, including the explicit processed-mesh protocol, and detects native manual changes. [Guarded updates](../scientific-ppt-illustration/references/scene-update.md) can apply finite root-level 2D position, existing RGB and plain-text changes to a new copy while preserving other manual edits. [Accepted scene baselines](../scientific-ppt-illustration/references/scene-baseline.md) and [save/version inspection](../scientific-ppt-illustration/references/scene-versions.md) add explicit review tokens, local-override tracking, finite source writeback, retained history and runtime/dependency migration reports. Two PowerPoint variants completed three accepted revisions each, preserving a user-moved cell, manual annotation and source print preferences while applying a later title update. Any remaining local or package-context override blocks full regeneration. Arbitrary formula/dependency inversion, broad merge and group/path/mesh reconstruction remain unsupported.

## Release records

[`PUBLIC_RELEASE_REVIEW.md`](../PUBLIC_RELEASE_REVIEW.md) records the cleanup scope and verification results. Paths in the retained JSON evidence that formerly named a local input or generator now identify files relative to this package root. Page names in rendering manifests remain relative to their preview directory. Generation-time source hashes are historical evidence. `SHA256SUMS` identifies the actual files in this public release.
