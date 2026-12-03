# scientific-ppt-illustration

`scientific-ppt-illustration/` is a Codex skill for building editable scientific illustrations as native Microsoft PowerPoint objects. It includes a bounded executable JSON scene compiler and explicit generator adapters, reusable DrawingML geometry, planar Boolean/offset tools, spatial sweeps, semantic arrays, source-preserving scalar plots and signed Cube isosurfaces, shared multi-mesh face ordering, qualified native connectors, native 3D formatting, assembly anchors, and original examples.

The examples are generated from original geometry and do not load or embed third-party reference decks. The package contains no reference-deck exports, thumbnails, source artwork, or reference PPTX files. Reference observations used during development were reduced to general construction principles and are not included as redistributable artwork.

## Contents

- `scientific-ppt-illustration/SKILL.md`: skill entry point.
- `scientific-ppt-illustration/scripts/`: native geometry, 3D, assembly, audit, and PowerPoint export helpers.
- `scientific-ppt-illustration/assets/capabilities.json` and `assets/techniques.json`: searchable requirement/evidence inventory and a smaller reusable technique library; counts are not claims that every requested capability is complete.
- `scientific-ppt-illustration/examples/`: source builders, parameters, original PPTX examples, and local previews.
- `scientific-ppt-illustration/references/`: method notes and quality gates.
- `examples/`: packaged original examples and PowerPoint round-trip evidence.

## Local use

Install the `scientific-ppt-illustration/` subdirectory as the skill. Related illustration tasks may select it automatically; `$scientific-ppt-illustration` also invokes it explicitly. Ordinary scientific questions, manuscript writing, and general presentation layout are outside its trigger scope.

The skill uses progressive disclosure: its name and short description support discovery, `SKILL.md` contains shared constraints and task routing, and only the references needed for the current operation are read. Running examples, detailed parameters, validation history, tests, and helper implementations are not loaded as routine instructions. Runtime commands are in `scientific-ppt-illustration/references/runtime.md`; the optional example index is in `scientific-ppt-illustration/references/examples.md`.

The initial Scene IR compiles parameterized JSON with nested translation/uniform scale, inherited styles, native paths/text/groups and bounded native 3D options. Root objects can bind declared bounds anchors to other objects (including nested targets), resolve a dependency graph, and emit native attached 2D connectors. The [region adapter](scientific-ppt-illustration/references/scene-regions.md) adds polygon Boolean operations, true apertures, offsets and stroke outlines through the same protocol, including shared path budgets and quantized topology checks. Parameterized flow and region examples verify downstream changes; three other compositions use the same compiler without device-specific Python generators. See [the scene protocol](scientific-ppt-illustration/references/scene-compiler.md). General constraints, incremental compilation, all-module dispatch, precise intersecting-surface visibility, complete SVG document import, reverse editing sync and automatic layout remain development work; [the next steps](scientific-ppt-illustration/references/development.md) identify these boundaries.

SVG [path-data compilation](scientific-ppt-illustration/references/svg-paths.md) supports every standard path command, relative/smooth variants and elliptical arcs. The [document importer](scientific-ppt-illustration/references/svg-documents.md) adds a strict XML geometry subset: viewBox, nested groups, basic shapes, transform lists, inherited paint and explicit native strokes. [Local component references](scientific-ppt-illustration/references/svg-local-references.md) expand bounded defs/use instances into independently editable native groups, with source and instance identity. Run `scripts/compile_svg.py --svg source.svg --output new.pptx`. Unsupported semantics fail explicitly; symbol viewports, CSS stylesheets, gradients, clipping, text and group opacity remain open.

The [mesh scene adapter](scientific-ppt-illustration/references/scene-mesh.md) compiles explicit indexed planar faces through the same Scene IR with a shared camera, styles, anchors and output budgets. Optional [mesh processing](scientific-ppt-illustration/references/mesh-processing.md) adds topology diagnostics, explicit cleanup, feature-constrained endpoint simplification and convex coplanar merging with source mappings. Visibility remains opaque centroid ordering.

[Curve geometry](scientific-ppt-illustration/references/path-geometry.md) provides analytic extrema estimates and adaptive Bézier flattening with per-edge error bounds and source parameter ranges. The [path region pipeline](scientific-ppt-illustration/references/path-regions.md) adds nonzero/evenodd fills, stroke outlines, polygonal clipping and native quantization checks. These work on sampled geometry with explicit budgets; they do not certify ideal-curve topology.

[Scene diff](scientific-ppt-illustration/references/scene-diff.md) compares supported scene dependencies, including the explicit processed-mesh protocol, and detects native manual changes. [Guarded updates](scientific-ppt-illustration/references/scene-update.md) can apply finite root-level 2D position, existing RGB and plain-text changes to a new copy while preserving other manual edits. Three-way conflicts block the batch; input/runtime hashes, member preservation proofs, journals and exact-byte revert make the operation reviewable. Arbitrary local regeneration and source parameter recovery remain development work.

[SVG paint](scientific-ppt-illustration/references/svg-gradients.md) adds bounded colors and native gradient parameter mapping. Gradient import requires explicit approximation mode: actual PowerPoint color interpolation differs from SVG sRGB, so strict import refuses gradients. The native output remains editable, with unsupported geometry/paint semantics rejected.

Read `scientific-ppt-illustration/SKILL.md` first. Choose an already verified Python environment with `python-pptx` and `lxml`; planar Boolean operations additionally require the optional Shapely environment listed in `requirements-geometry.txt`. Do not install into a shared environment merely to run an example. PowerPoint rendering and editing checks require Microsoft PowerPoint on macOS. The included audit is structural and does not replace PowerPoint visual inspection.

## License and third-party notices

The original code, documentation, and example source authored for this package are released under the MIT License in [`LICENSE`](LICENSE). The license does not grant rights to any third-party reference files, brands, logos, fonts, or other material that may have been inspected during development. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for dependency notices and the scope of the method references.

The skill directory also contains these license and notice files so they travel with a standalone copy. Python and AppleScript source files carry `SPDX-License-Identifier: MIT` headers. Microsoft PowerPoint and external tools are obtained separately; they are not included in this repository.

## Release verification

[`PUBLIC_RELEASE_REVIEW.md`](PUBLIC_RELEASE_REVIEW.md) records the cleanup scope and verification results. Paths in the retained JSON evidence that formerly named a local input or generator now identify files relative to this package root. Page names in rendering manifests remain relative to their preview directory. Generation-time source hashes are historical evidence; `SHA256SUMS` identifies the actual files in this public release.
