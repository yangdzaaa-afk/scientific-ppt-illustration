<p align="center">
  <a href="README.md"><b>中文</b></a> · <b>English</b> |
  <a href="#quick-start">Start</a> · <a href="#capabilities">Features</a> · <a href="docs/index.en.md">Docs</a>
</p>

<h1 align="center"><img src="docs/brand/banner.svg" width="100%" alt="Scientific PPT Illustration"></h1>

**Build editable figures from measurements, simulations and schematics.** Scientific PPT Illustration is a Python CLI and Codex Skill. Adjust curves and axes in Origin, rearrange apparatus and mechanisms in PowerPoint, and keep micrographs separate from their scale bars.

## Gallery

Select a preview for the full-size image or download the **OPJU** or **PPTX** below it. [Data sources and reproduction](docs/gallery/index.en.md)

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/raincloud.png"><img src="docs/gallery/raincloud.png" width="100%" alt="Raincloud plot with 50 measurements for each of three iris species"></a><br>
      <strong>Origin · Iris petal length</strong><br>
      <a href="docs/gallery/raincloud.opju?raw=true">OPJU</a> · <a href="docs/gallery/raincloud.json">JSON</a>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/mechanism.png"><img src="docs/gallery/mechanism.png" width="100%" alt="The same pair of sites enlarged to compare surface transfer and desorption"></a><br>
      <strong>Catalysis · Two proposed pathways</strong><br>
      <a href="docs/gallery/mechanism.pptx?raw=true">PPTX</a> · <a href="scientific-ppt-illustration/assets/site-mechanism-example.json">JSON</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/apparatus.png"><img src="docs/gallery/apparatus.png" width="100%" alt="Two pumps feed a serpentine channel connected to a stirred vessel"></a><br>
      <strong>Apparatus · Dual-feed reactor</strong><br>
      <a href="docs/gallery/apparatus.pptx?raw=true">PPTX</a> · <a href="scientific-ppt-illustration/assets/visual-scenes-example.json">JSON</a>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/materials.png"><img src="docs/gallery/materials.png" width="100%" alt="Layered honeycomb networks and a cutaway particle with three shells"></a><br>
      <strong>Materials · Layers and shells</strong><br>
      <a href="docs/gallery/materials.pptx?raw=true">PPTX</a> · <a href="docs/gallery/materials.json">JSON</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/nacl.png"><img src="docs/gallery/nacl.png" width="100%" alt="A NaCl unit cell and a 2 × 2 × 2 supercell expanded from the same CIF"></a><br>
      <strong>Crystal · NaCl supercell</strong><br>
      <a href="docs/gallery/nacl.pptx?raw=true">PPTX</a> · <a href="scientific-ppt-illustration/examples/data/r12-cod1000041-original.cif">CIF</a> · <a href="docs/gallery/nacl.py">Python</a>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/density.png"><img src="docs/gallery/density.png" width="100%" alt="Oblique density slice and planar average from a lithium CHGCAR"></a><br>
      <strong>DFT · Li electron density</strong><br>
      <a href="docs/gallery/density.pptx?raw=true">PPTX</a> · <a href="docs/gallery/density.opju?raw=true">OPJU</a> · <a href="docs/gallery/density.vtp?raw=true">VTP</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/microscopy.png"><img src="docs/gallery/microscopy.png" width="100%" alt="Lily stem channel overlay and magnified region with 200 and 50 µm scale bars"></a><br>
      <strong>Microscopy · Confocal imaging</strong><br>
      <a href="docs/gallery/microscopy.pptx?raw=true">PPTX</a> · <a href="docs/gallery/microscopy.json">JSON</a>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/umap.png"><img src="docs/gallery/umap.png" width="100%" alt="UMAP of 178 wines using 13 chemical measurements, colored by cultivar"></a><br>
      <strong>Machine learning · Wine UMAP</strong><br>
      <a href="docs/gallery/umap.opju?raw=true">OPJU</a> · <a href="docs/gallery/umap.json">JSON</a>
    </td>
  </tr>
</table>

[More PowerPoint examples](scientific-ppt-illustration/references/figure-gallery.md) · [Source examples](scientific-ppt-illustration/examples/)

## Quick start

### Make an editable apparatus figure

Python 3.13 is recommended. The first example uses `python-pptx`, `lxml` and their dependencies. You can generate the file without launching Office or Origin.

```sh
git clone --depth 1 https://github.com/yangdzaaa-afk/scientific-ppt-illustration.git
cd scientific-ppt-illustration/scientific-ppt-illustration
python -m pip install -r requirements.txt
python scripts/origin_figures.py scenes assets/visual-scenes-example.json ../work/device
```

Open `../work/device/scenes.pptx`. Select a pump on slide 1 or a flow plate on slide 2. To change the geometry, edit a copy of the [scene](scientific-ppt-illustration/assets/visual-scenes-example.json) and choose a new output folder.

### Rebuild the raincloud plot

On Windows with OriginPro installed and registered, run these commands from the same directory.

```sh
python -m pip install -r requirements-origin-research.txt
python scripts/origin_figures.py analyze ../docs/gallery/raincloud.json ../work/iris
python scripts/origin_figures.py build ../work/iris/request.json ../work/iris.opju
```

`../work/iris.opju` retains the observations for all three species in separate columns. For your own two-column XY table, put the variable names and units in the header and run `python scripts/origin_figures.py build data.csv ../work/xy.opju`. Fitting, integration and dimensionality reduction are opt-in.

### Use in Codex

Install the inner `scientific-ppt-illustration` directory containing [SKILL.md](scientific-ppt-illustration/SKILL.md) under `~/.codex/skills/` and restart Codex. No MCP registration is required. Try this request.

> $scientific-ppt-illustration Plot the two attached Raman spectra for the manuscript. Keep the original samples in acquisition order. Save the Origin project and embed the same graph in a 16:9 slide for our group meeting.

## Capabilities

| Area | Available features and limits |
| --- | --- |
| [Origin graphs](scientific-ppt-illustration/references/general-scientific-visualization.md) | Native templates for box, violin, raincloud and ternary plots. Dual axes, intervals, insets and clustered heatmaps with row and column dendrograms. Some combinations use multiple layers or derived coordinates. |
| [Electrochemistry and kinetics](scientific-ppt-illustration/references/origin-research.md) | Cdl, RRDE, Arrhenius plots, DRT and GITT diffusion estimates. Specify the relevant units, model and analysis window. |
| [Spectroscopy](scientific-ppt-illustration/references/operando.md) | Raman and FTIR bands, XANES edge shifts and NMR internal standards. EXAFS and Rietveld plots use supplied fits. |
| [DFT and crystals](scientific-ppt-illustration/references/visual-fields.md) | Charge density, ELF, work function, bands, DOS and NEB paths from completed calculations. Expand cells and supercells from [explicit structures](scientific-ppt-illustration/references/periodic-solids.md). |
| [Materials and mechanisms](scientific-ppt-illustration/references/visual-scenes.md) | Core–shell particles, layered interfaces, site details, adsorption and transfer paths. Arrow styles reflect the evidence you specify. |
| [Apparatus](scientific-ppt-illustration/references/apparatus-detail.md) | Electrolyzers, microfluidics, furnaces, pumps, valves, piping and exploded assemblies. Dimensions are schematic. Check connections after moving parts. |
| [Microscopy](scientific-ppt-illustration/references/visual-micro.md) | Preserve original pixels with editable crops and scale bars. FFT, EDS/EELS overlays, AFM and particle segmentation. Physical lengths require calibration. |
| [Machine learning](scientific-ppt-illustration/references/sisso.md) | UMAP, PCA, ROC, Pareto fronts and prediction diagnostics. Supply SHAP contributions and SISSO results for explanatory plots. |
| [Multiphysics](scientific-ppt-illustration/references/visual-fields.md) | VTK sections, isosurfaces, vectors, streamlines and time series. Slides contain rendered views. Continue editing the mesh separately in VTP format. |
| [Editing and delivery](scientific-ppt-illustration/references/origin-figures.md) | [SVG to native shapes](scientific-ppt-illustration/references/svg-documents.md), panel layout, [Origin revisions](scientific-ppt-illustration/references/origin-changes.md), [scene updates](scientific-ppt-illustration/references/scene-update.md) and [font embedding](scientific-ppt-illustration/references/device-fonts.md) for supported properties and licensed fonts. |

### Experimental features

[ChemDraw OLE](scientific-ppt-illustration/references/chemdraw-ole.md) embeds 2D structures in PowerPoint. You can [check structures and bond lengths](scientific-ppt-illustration/references/chem-scheme.md) across figures. Opening the editor and saving changes back to the embedded object depend on the installed applications and their registration.

### Currently unsupported

The project does not run DFT or multiphysics solvers, train predictive models, infer phases or mechanisms from photographs, or reconstruct arbitrary native projects losslessly from images.

## From measurements to manuscript

1. Use `build` for tabular data, `analyze` for an explicit analysis and `fields` for completed simulations. Keep derived files separate from the originals.
2. Use [`learn_from`](scientific-ppt-illustration/references/origin-research.md) with a PDF or PPTX, or `extract-style` with an OPJU. The workflow distinguishes source typography from the final print size. Explicit settings take priority.
3. Share a graph across the main text, supplement and meeting slides. [`build`](scientific-ppt-illustration/references/origin-figures.md) embeds Origin objects in PowerPoint. Save changes to a copy and retain the [original author and creation date](scientific-ppt-illustration/references/office-provenance.md). Update the external project and embedded copy separately.

## Platforms and dependencies

| Task | Environment |
| --- | --- |
| Write PPTX, process images and numeric data | Python can run these steps independently. Add [microscopy](scientific-ppt-illustration/requirements-micro.txt), [screening](scientific-ppt-illustration/requirements-screening.txt), [3D fields](scientific-ppt-illustration/requirements-fields.txt) or [PDF](scientific-ppt-illustration/requirements-pdf-style.txt) dependencies as needed |
| Build OPJU and mixed figures | OriginPro for Windows with [Origin dependencies](scientific-ppt-illustration/requirements-origin.txt). OLE assembly also needs desktop PowerPoint and briefly uses the clipboard |
| macOS and Linux | Selected PowerPoint workflows have been checked on macOS. Compatible Python modules can run on Linux. Windows COM automation is unavailable on both |

[Documentation](docs/index.en.md) · [Installation](docs/index.en.md#installation) · [Capability records](scientific-ppt-illustration/references/capabilities.md) · [Development and validation](docs/history.md) · [Report an issue](https://github.com/yangdzaaa-afk/scientific-ppt-illustration/issues)

Original code and documentation are [MIT licensed](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) and [example data licenses](docs/gallery/index.en.md). Obtain OriginPro, PowerPoint and ChemDraw separately.
