<p align="center"><a href="../README.en.md">Home</a> · <a href="README.md"><b>中文</b></a> · <b>English</b> · <a href="gallery/index.en.md">Gallery</a></p>

# Scientific PPT Illustration documentation

[Full capabilities](capabilities.md) · [Publication workflow](publication.md) · [Editability and compatibility](editability.md) · [Architecture](architecture.md) · [Roadmap](roadmap.md) · [Changelog](history.md)

[Build the two-feed reactor](../README.en.md#quick-start) to try the CLI. To edit an existing example, pick a PowerPoint deck, Origin project or mesh from the [gallery](gallery/index.en.md).

## Installation

We recommend Python 3.13. Use a compatible Python environment. The repository and the Skill inside it have the same name. The commands below enter the inner folder.

```sh
git clone --depth 1 https://github.com/yangdzaaa-afk/scientific-ppt-illustration.git
cd scientific-ppt-illustration/scientific-ppt-illustration
python -m pip install -r requirements.txt
python scripts/origin_figures.py --help
python scripts/origin_figures.py scenes assets/visual-scenes-example.json ../work/device
```

Open the two slides in `../work/device/scenes.pptx`. Choose a fresh output directory for each run. Relative input paths in JSON resolve from the directory containing the configuration file.

### Generate a candidate from a short request

Run this Chinese example in the inner folder to create a one-slide H-cell diagram with editable electrode labels.

```sh
python scripts/scientific_ppt.py --brief --execute --request "画一张 H 型电解池示意图，放在一页可编辑的 PPT 里。" --output cell.pptx
```

Omit `--execute` and `--output` to inspect the inputs first. See the [execution guide](../scientific-ppt-illustration/references/workflow-execution.md) and [Windows validation notes](../evidence/unified-execution-20261224.md) in Chinese.

### Using Codex

Copy the entire inner folder containing [SKILL.md](../scientific-ppt-illustration/SKILL.md), `scripts`, `assets` and `references` to `~/.codex/skills/scientific-ppt-illustration/` and restart Codex. Preserve local changes if you already have a copy. You can also use the CLI independently. Neither route requires MCP registration.

For clients displaying only skill names, run `python tools/skill_bundle.py --zip skills.zip` at the repository root. Install all three folders side by side in the skills directory. Review local changes first. Run `python tools/skill_bundle.py --check ~/.codex/skills` from the release tree to verify the installation. A main-only installation still works but lacks the two discovery shortcuts. Verification is read-only. This is the full release file set, including gallery, tests and verification material. Catalog validation requires some of those examples and evidence files; do not remove those directories. This check verifies the listed files, not client-side selection.

### Dependencies by task

The base installation uses `python-pptx`, `lxml` and their dependencies. Install the relevant file when you need another feature, for example `python -m pip install -r requirements-micro.txt`. Each file includes its prerequisites.

| Task and requirements | Notes |
| --- | --- |
| Editable illustrations and apparatus<br>[Base](../scientific-ppt-illustration/requirements.txt) · [Geometry](../scientific-ppt-illustration/requirements-geometry.txt) | Polygon operations use Shapely. Foam components also need SciPy |
| Periodic crystals and CIF<br>[Scientific inputs](../scientific-ppt-illustration/requirements-scientific.txt) | Use the specified pair of pymatgen and pymatgen-core versions |
| Origin projects and panel layout<br>[Origin](../scientific-ppt-illustration/requirements-origin.txt) · [Analysis](../scientific-ppt-illustration/requirements-origin-research.txt) | Building OPJU requires OriginPro on Windows. Embedding OLE objects also requires desktop PowerPoint |
| Microscopy and particle measurements<br>[Microscopy](../scientific-ppt-illustration/requirements-micro.txt) | Calibrate physical lengths. Segmentation uses scikit-image |
| Embeddings and diagnostics<br>[Screening](../scientific-ppt-illustration/requirements-screening.txt) | UMAP loads on demand. Omit `--build` for numerical results alone |
| DFT and multiphysics<br>[Fields](../scientific-ppt-illustration/requirements-fields.txt) | PyVista and VTK process results. Rendering needs a working graphics backend |
| Layout from papers<br>[PDF styles](../scientific-ppt-illustration/requirements-pdf-style.txt) | Outlined or rasterized text loses its font metadata |
| Chemical structures<br>[ChemDraw](../scientific-ppt-illustration/requirements-chemdraw.txt) | Use an RDKit build with CDX support. OLE editing requires a compatible ChemDraw host |

Python can write native PowerPoint shapes directly. Windows COM automation requires installed, licensed and registered desktop applications. Selected PowerPoint workflows have been tested on macOS. Compatible Python steps can run on Linux. Font rendering and OLE behavior vary across devices, web viewers and third-party office suites.

## Find a workflow

The homepage and gallery guides are bilingual. The technical references below include English and Chinese material.

| Task | Guides |
| --- | --- |
| Plot data and uncertainty | [Columns and series](../scientific-ppt-illustration/references/origin-curves.md) · [Statistics and multivariate graphs](../scientific-ppt-illustration/references/general-scientific-visualization.md) · [Dual axes](../scientific-ppt-illustration/references/origin-combo.md) |
| Analyze measurements | [Electrochemistry and spectra](../scientific-ppt-illustration/references/origin-research.md) · [Operando spectra](../scientific-ppt-illustration/references/operando.md) · [DRT, peak fitting and SHAP](../scientific-ppt-illustration/references/origin-advanced.md) · [SISSO](../scientific-ppt-illustration/references/sisso.md) |
| Draw organic schemes and substrate grids | [Styles, projections and edits](../scientific-ppt-illustration/references/organic-synthesis.md) · [Three paper excerpts](gallery/organic-pressure-study/README.md) · [Electron flow](gallery/organic-mechanism-study/README.md) |
| Draw materials and mechanisms | [Component parameters](../scientific-ppt-illustration/references/visual-scenes.md) · [Surface sites](../scientific-ppt-illustration/references/adsorption-scene.md) · [Apparatus](../scientific-ppt-illustration/references/apparatus-detail.md) · [Composition and materials](../scientific-ppt-illustration/references/scientific-design.md) |
| Visualize structures and calculations | [Crystals](../scientific-ppt-illustration/references/periodic-solids.md) · [Molecules](../scientific-ppt-illustration/references/chem-scheme.md) · [Volume and field data](../scientific-ppt-illustration/references/visual-fields.md) |
| Annotate micrographs | [Crops, FFT and mapping](../scientific-ppt-illustration/references/visual-micro.md) · [Confocal example](gallery/index.en.md#microscopy) |
| Prepare a paper, supplement and talk | [Workflow](../scientific-ppt-illustration/references/research-pipeline.md) · [Style and type sizes](../scientific-ppt-illustration/references/paper-scope.md) · [Layout and embedding](../scientific-ppt-illustration/references/origin-figures.md) · [Fonts across devices](../scientific-ppt-illustration/references/device-fonts.md) |
| Revise an existing figure | [Origin revisions](../scientific-ppt-illustration/references/origin-changes.md) · [Scene updates](../scientific-ppt-illustration/references/scene-update.md) · [Author and source metadata](../scientific-ppt-illustration/references/office-provenance.md) |

## Development and verification

The [capability records](../scientific-ppt-illustration/references/capabilities.md) distinguish implemented, partial, workflow, experimental and planned items. Use the [technique index](../scientific-ppt-illustration/references/techniques.md) and [scene specification](../scientific-ppt-illustration/references/scene-compiler.md) to find reusable components. Some older shell examples accept `GEOMETRY_PYTHON` or `OFFICE_PYTHON` to select an interpreter. Both default to `python`.

- [Runtime](../scientific-ppt-illustration/references/runtime.md) · [Windows OLE checks](../scientific-ppt-illustration/references/windows-ole-checks.md) · [ChemDraw editing limits](../scientific-ppt-illustration/references/chemdraw-ole.md)
- [History and validation](history.md) · [Release notes](../PUBLIC_RELEASE_REVIEW.md) · [Checksums](../SHA256SUMS) · [Third-party notices](../THIRD_PARTY_NOTICES.md) · [Benchmarks](benchmarks/README.md)
- [Mark](brand/mark.svg) · [Banner](brand/banner.svg) · [Social preview](brand/social-preview.png) · [Social preview source](brand/social-preview.svg)
