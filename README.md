# scientific-ppt-illustration

[Origin and manuscript figure assembly](scientific-ppt-illustration/references/origin-figures.md)
adds an optional Windows workflow for main and supporting figures. Inspect native
projects, build XY and matrix graphs, align measured plotting frames, embed the
actual Origin graphs with EMF previews, compare revisions and recover numeric
data from supported generated panels. Explicit user choices take priority over
journal and personal profiles. No journal dimensions are built into the layout
solver. See the [synthetic example](scientific-ppt-illustration/examples/origin_figures_demo.py)
and [optional dependencies](scientific-ppt-illustration/requirements-origin.txt).
Native activation and interactive edit persistence are separate checks.

For a two-column XY table with unit-bearing headers, run
`python scripts/origin_figures.py build data.csv output` from the skill directory.
The default canvas fits the graph. Add `--purpose presentation` for a widescreen
16:9 meeting slide with a larger plot. An explicit canvas takes precedence.

The [literature-figure methods](scientific-ppt-illustration/references/literature-figure-methods.md)
distinguish observed figure techniques, explicit scientific inputs, existing composition
tools and remaining gaps across six known reference papers. An original
[same-source UV composition study](scientific-ppt-illustration/examples/build_literature_composition_study.py)
reuses one authored region in a surface view and a separately scaled parameter chart;
it does not infer scientific structure or add a general unfolding engine.

R13 adds [explicit non-P1 periodic solids](scientific-ppt-illustration/references/periodic-solids.md),
[continuous spatial variable-radius sweeps](scientific-ppt-illustration/references/spatial-sweep-surfaces.md)
and an [opt-in Scene IR adapter](scientific-ppt-illustration/references/scene-spatial-sweep.md).
Both equipped runtimes completed the same 1127-test collection: 1119 normal passes
and eight intentional absence cases separately passed under controlled isolation.
The [R13 qualification record](scientific-ppt-illustration/assets/validation/round13-integration.json)
binds the tested code, actual PowerPoint editing and three published native examples.
The same-question R13 transfer scored 94/100 for an assembly and 40/100 with no
PPTX emitted for ZnO: an unsupported original CIF displacement field was refused.
This retained failure limits the importer qualification; local tests are not GitHub Actions.

Round eleven adds [continuous planar curved sweeps](scientific-ppt-illustration/references/curved-sweep.md),
[real hollow inner walls and floors](scientific-ppt-illustration/references/hollow-revolution.md), and
[same-source planar receiver shadows](scientific-ppt-illustration/references/planar-shadows.md).
It also adds [explicit XYZ/3D MOL structure input and finite-width ball-stick visibility](scientific-ppt-illustration/references/ball-stick-scene.md),
with preserved scientific coordinates, units, bonds and source hashes.
The [R11 gallery](scientific-ppt-illustration/assets/gallery/round11/manifest.json) pairs editable
files with actual PowerPoint previews, parameters and costs, including visible seam, faceting
and discrete-penumbra limitations. An [independently selected external-reference reconstruction](scientific-ppt-illustration/references/heldout-scientific-reconstruction.md)
used the frozen R10 runtime and passed its predeclared single-case rubric; this does not imply
statistical generalization or calibrated physical rendering.

Round nine connects [common-region material/texture layers](scientific-ppt-illustration/references/visual-region.md),
[label/route/C1-arrow planning](scientific-ppt-illustration/references/curve-arrow-scene.md) and
[shared native color fields](scientific-ppt-illustration/references/shared-color-fields.md).
The [public gallery](scientific-ppt-illustration/references/figure-gallery.md) adds 29 native decks,
29 actual PowerPoint previews and source parameters, including strict A/B pairs and two full
[cross-module scientific figures](scientific-ppt-illustration/references/integrated-scientific-figures.md).
Sixty-one pages were exported/saved/independently reopened in PowerPoint 16.115.2; eighteen
representative root/leaf edit probes also passed. These are bounded conceptual figures.
Subsequent R10/R11 work and the remaining geometry, rendering and calibration limits
are tracked in [visual development](scientific-ppt-illustration/references/visual-development.md).

`scientific-ppt-illustration/` is a Codex skill for building editable scientific illustrations as native Microsoft PowerPoint objects. It includes a bounded executable JSON scene compiler and explicit generator adapters, reusable DrawingML geometry, planar Boolean/offset tools, spatial sweeps, semantic arrays, source-preserving scalar plots and signed Cube isosurfaces, shared multi-mesh face ordering, qualified native connectors, native 3D formatting, assembly anchors, and original examples.

The original examples use package-authored geometry and do not load or embed third-party reference decks. The R11 held-out gallery separately includes an attributed CC BY 4.0 adaptation of a published scientific figure, with its source, modification notice and frozen evaluation evidence. No third-party reference PPTX, deck export, font or source artwork is bundled.

## Contents

- `scientific-ppt-illustration/SKILL.md`: skill entry point.
- `scientific-ppt-illustration/scripts/`: native geometry, 3D, assembly, audit, and PowerPoint export helpers.
- `scientific-ppt-illustration/assets/capabilities.json` and `assets/techniques.json`: searchable requirement/evidence inventory and a smaller reusable technique library; counts are not claims that every requested capability is complete.
- `scientific-ppt-illustration/examples/`: source builders, parameters, original PPTX examples, and local previews.
- `scientific-ppt-illustration/references/`: method notes and quality gates.
- [Scientific figure gallery](scientific-ppt-illustration/references/figure-gallery.md): paired editable PPTX, actual PowerPoint previews, generation parameters and representative editing evidence.
- `examples/`: packaged original examples and PowerPoint round-trip evidence.

## Local use

Install the `scientific-ppt-illustration/` subdirectory as the skill. Related illustration tasks may select it automatically; `$scientific-ppt-illustration` also invokes it explicitly. Ordinary scientific questions, manuscript writing, and general presentation layout are outside its trigger scope.

The skill uses progressive disclosure: its name and short description support discovery, `SKILL.md` contains shared constraints and task routing, and only the references needed for the current operation are read. Running examples, detailed parameters, validation history, tests, and helper implementations are not loaded as routine instructions. Runtime commands are in `scientific-ppt-illustration/references/runtime.md`; the optional example index is in `scientific-ppt-illustration/references/examples.md`.

The initial Scene IR compiles parameterized JSON with nested translation/uniform scale, inherited styles, native paths/text/groups and bounded native 3D options. Root objects can bind declared bounds anchors to other objects (including nested targets), resolve a dependency graph, and emit native attached 2D connectors. The [region adapter](scientific-ppt-illustration/references/scene-regions.md) adds polygon Boolean operations, true apertures, offsets and stroke outlines through the same protocol, including shared path budgets and quantized topology checks. Parameterized flow and region examples verify downstream changes; three other compositions use the same compiler without device-specific Python generators. See [the scene protocol](scientific-ppt-illustration/references/scene-compiler.md).

SVG [path-data compilation](scientific-ppt-illustration/references/svg-paths.md) supports every standard path command, relative/smooth variants and elliptical arcs. The [document importer](scientific-ppt-illustration/references/svg-documents.md) adds a strict XML geometry subset: viewBox, nested groups, basic shapes, transform lists, inherited paint and explicit native strokes. [Local component references](scientific-ppt-illustration/references/svg-local-references.md) expand bounded defs/use instances into independently editable native groups, with source and instance identity. The [local clipPath adapter](scientific-ppt-illustration/references/svg-clipping.md) converts supported solid fills and [finite solid strokes](scientific-ppt-illustration/references/svg-stroke-clipping.md) into editable clipped contours with holes and islands. Listed concepts passed PowerPoint render, visual inspection, representative disposable-copy leaf movement/recolor and save/reopen; clipped gradients, arbitrary crossing contours, CSS, symbol viewports and live clipping remain unsupported. Run `scripts/compile_svg.py --svg source.svg --output new.pptx`; unsupported semantics fail explicitly.

The [mesh scene adapter](scientific-ppt-illustration/references/scene-mesh.md) compiles explicit indexed planar faces through the same Scene IR with a shared camera, styles, anchors and output budgets. Optional [mesh processing](scientific-ppt-illustration/references/mesh-processing.md) adds topology diagnostics, explicit cleanup, feature-constrained endpoint simplification and convex coplanar merging with source mappings. A separate [opaque visibility pipeline](scientific-ppt-illustration/references/mesh-visibility.md) cuts overlapping orthographic opaque convex faces by local depth and emits visible boundaries/hidden-line intervals. Six listed conceptual cases passed PowerPoint display and representative disposable-copy scene/leaf movement/recolor with save/reopen. Existing centroid sorting remains unchanged; perspective, transparency, coplanar ownership ambiguity, finite-width stroke occlusion and all-object proof remain outside the qualified scope.

[Curve geometry](scientific-ppt-illustration/references/path-geometry.md) provides analytic extrema estimates and adaptive Bézier flattening with per-edge error bounds and source parameter ranges. The [path region pipeline](scientific-ppt-illustration/references/path-regions.md) adds nonzero/evenodd fills, stroke outlines, polygonal clipping and native quantization checks. These work on sampled geometry with explicit budgets; they do not certify ideal-curve topology.

[Label layout and routing](scientific-ppt-illustration/references/label-layout-routing.md) adds hash-recorded FreeType/RAQM estimates, contour- and hole-aware label candidates, and bounded port/clearance visibility-graph paths. Six conceptual layouts and four PowerPoint font probes rendered and saved/reopened on macOS; selected native label and network-route moves also persisted. Font estimates are not PowerPoint glyph metrics, placements are static snapshots, and one relaxed network variant deliberately reports an unplaced label.

[Scene diff](scientific-ppt-illustration/references/scene-diff.md) compares supported scene dependencies, including the explicit processed-mesh protocol, and detects native manual changes. [Guarded updates](scientific-ppt-illustration/references/scene-update.md) can apply finite root-level 2D position, existing RGB and plain-text changes to a new copy while preserving other manual edits. [Accepted scene baselines](scientific-ppt-illustration/references/scene-baseline.md) and [save/version inspection](scientific-ppt-illustration/references/scene-versions.md) add explicit review tokens, local-override tracking, finite source writeback, retained history and runtime/dependency migration reports. Two PowerPoint variants completed three accepted revisions each, preserving a user-moved cell, manual annotation and source print preferences while applying a later title update. Any remaining local or package-context override blocks full regeneration. Arbitrary formula/dependency inversion, broad merge and group/path/mesh reconstruction remain unsupported.

Historical third-round source logs record 583 tests in each environment: geometry passed 582 with 1 optional-dependency skip; Office passed 497 with 86 skips for optional geometry or fixture conditions. Geometry, baseline, and label-layout PowerPoint evidence is recorded in [the round-three geometry record](scientific-ppt-illustration/assets/validation/round3-geometry-macos-20261203.json), [the accepted-baseline record](scientific-ppt-illustration/assets/validation/round3-baseline-macos-20261203.json), and [the text-layout record](scientific-ppt-illustration/assets/validation/round3-label-layout-macos-20261203.json). Current implementation and validation counts come from `scripts/query_capabilities.py --validate`; requirements marked partial retain the limits in their records.

Round eight adds [finite-width concept grain boundaries](scientific-ppt-illustration/references/grain-texture.md), [explicit lattices and Miller sections](scientific-ppt-illustration/references/crystal-geometry.md), and [six analytic surface coordinate charts](scientific-ppt-illustration/references/surface-coordinates.md). The [gallery](scientific-ppt-illustration/references/figure-gallery.md) contains 13 native decks / 15 pages paired with actual PowerPoint previews and parameters. These bounded APIs preserve explicit scientific inputs; they do not infer a real microstructure, crystal phase, biological structure or occlusion visibility.

[SVG paint](scientific-ppt-illustration/references/svg-gradients.md) adds bounded colors and native gradient parameter mapping. Gradient import requires explicit approximation mode: actual PowerPoint color interpolation differs from SVG sRGB, so strict import refuses gradients. The native output remains editable, with unsupported geometry/paint semantics rejected.

Read `scientific-ppt-illustration/SKILL.md` first. Choose an already verified Python environment with `python-pptx` and `lxml`; planar Boolean operations additionally require the optional Shapely environment listed in `requirements-geometry.txt`. Do not install into a shared environment merely to run an example. PowerPoint rendering and editing checks require desktop Microsoft PowerPoint on a supported platform for that workflow. The included audit is structural and does not replace PowerPoint visual inspection.

## License and third-party notices

The original code, documentation, and example source authored for this package are released under the MIT License in [`LICENSE`](LICENSE). The license does not grant rights to any third-party reference files, brands, logos, fonts, or other material that may have been inspected during development. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for dependency notices and the scope of the method references.

The skill directory also contains these license and notice files so they travel with a standalone copy. Python and AppleScript source files carry `SPDX-License-Identifier: MIT` headers. Microsoft PowerPoint and external tools are obtained separately; they are not included in this repository.

## Release verification

[`PUBLIC_RELEASE_REVIEW.md`](PUBLIC_RELEASE_REVIEW.md) records the cleanup scope and verification results. Paths in the retained JSON evidence that formerly named a local input or generator now identify files relative to this package root. Page names in rendering manifests remain relative to their preview directory. Generation-time source hashes are historical evidence; `SHA256SUMS` identifies the actual files in this public release.
