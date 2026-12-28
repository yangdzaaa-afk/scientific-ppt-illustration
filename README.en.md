<p align="center"><img src="docs/brand/banner.svg" alt="Scientific PPT Illustration" width="100%"></p>

# Scientific PPT Illustration

**Scientific Visualization & Publication Toolkit**

An AI-ready toolchain for turning supplied research data and structures into publication figures, editable PowerPoint artwork and research documents. Reuse the same inputs when a panel, caption or supporting figure changes.

[简体中文](README.md) · [Documentation](docs/index.en.md) · [Full capabilities](docs/capabilities.md) · [Gallery](docs/gallery/index.en.md) · [Publication workflow](docs/publication.md)

**Try it.** Attach a source file, then tell the agent what must change and what must stay: “Recolor this ribbon on both sides of the guides; keep their stacking order and leave the registration chip alone.” Use `$scientific-ppt-illustration` if automatic discovery misses the task.

<!-- counts:start -->

**130** capability records · **94** indexed techniques · **474** Python script modules

<!-- counts:end -->

<!-- showcase:start -->

## Selected work

Open a PPTX to inspect the objects, not just the thumbnail. Each case includes its inputs, a request to try and the limits of the result.

<table width="100%">
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/workbench/rutile/preview.webp"><img src="docs/gallery/workbench/rutile/preview.webp" width="100%" alt="Mark one oxygen site"></a><br>
<strong>Mark one oxygen site</strong><br>A reviewed reconstruction from one PNG: 85 native shapes. Blue marks one site, not a different element.<br><a href="docs/gallery/workbench/rutile/README.md">Case</a> · <a href="docs/gallery/workbench/rutile/one-site.pptx">Download</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/workbench/cable/preview.webp"><img src="docs/gallery/workbench/cable/preview.webp" width="100%" alt="Inspect the cable cutaway"></a><br>
<strong>Inspect the cable cutaway</strong><br>Zoom into 185 paths and 8 text boxes. The source SVG needed preparation before native import.<br><a href="docs/gallery/workbench/cable/README.md">Case</a> · <a href="docs/gallery/workbench/cable/cable.pptx">Download</a>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/workbench/ribbon/preview.webp"><img src="docs/gallery/workbench/ribbon/preview.webp" width="100%" alt="Recolor one material across two depths"></a><br>
<strong>Recolor one material across two depths</strong><br>Six parts change together behind one guide and in front of the other. The matching registration chip stays blue.<br><a href="docs/gallery/workbench/ribbon/README.md">Case</a> · <a href="docs/gallery/workbench/ribbon/warm.pptx">Download</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/workbench/grouped-data/preview.webp"><img src="docs/gallery/workbench/grouped-data/preview.webp" width="100%" alt="Check error bars against eight readings"></a><br>
<strong>Check error bars against eight readings</strong><br>A synthetic CSV yields signed means, sample SD and a table. Open the embedded workbook to inspect the plotted values.<br><a href="docs/gallery/workbench/grouped-data/README.md">Case</a> · <a href="docs/gallery/workbench/grouped-data/voltages.pptx">Download</a>
</td>
</tr>
</table>

[Full gallery](docs/gallery/index.en.md)

<!-- showcase:end -->

<details>
<summary>Browse all research workflows</summary>

<!-- overview:start -->

## Core capabilities

- **Origin plots** · Native OPJU, multi-series plots, error bars, shared and dual axes, legends and Origin OLE. [Guide](scientific-ppt-illustration/references/origin-curves.md)
- **Electrochemistry & spectroscopy** · Electrochemistry, XPS, XAS, operando spectra and configured peak fitting and DRT. [Guide](scientific-ppt-illustration/references/origin-research.md)
- **Organic chemistry & mechanisms** · ChemDraw, natural products, synthesis routes, substrate scope, lone pairs and electron flow. [Guide](scientific-ppt-illustration/references/organic-synthesis.md)
- **Molecules, crystals & VESTA** · Native ball-and-stick, VTK, periodic structures, coordination polyhedra, batch VESTA and site recoloring. [Guide](scientific-ppt-illustration/references/vesta-si.md)
- **DFT & physical fields** · Supplied DFT/NEB results, electronic structure, Cube, slices, isosurfaces and device fields. [Guide](scientific-ppt-illustration/references/visual-fields.md)
- **Microscopy & measurements** · Insets, scale bars, FFT, mapping, particle segmentation and statistics. [Guide](scientific-ppt-illustration/references/visual-micro.md)
- **ML & screening** · PCA, UMAP, SHAP, SISSO, calibration and multi-model diagnostics. [Guide](scientific-ppt-illustration/references/origin-advanced.md)
- **Apparatus & materials** · Reactors, flow paths, lattices, defects and catalytic-site diagrams. [Guide](scientific-ppt-illustration/references/visual-scenes.md)
- **Native geometry & vectors** · 2D/3D geometry, lighting, materials, textures, occlusion, paths, labels, SVG and a subset of EMF. [Guide](scientific-ppt-illustration/references/geometry.md)
- **Figure layout & local edits** · Figures and schemes, mixed-aspect layout, spanning panels, insets, style reuse and targeted edits. [Guide](scientific-ppt-illustration/references/local-editing.md)
- **Reference reconstruction & delivery review** · Rebuild annotated sphere arrays, gradients and arrows, place local renders, detect full-slide pictures and compare regions after a PowerPoint roundtrip. [Guide](scientific-ppt-illustration/references/figure-reconstruction.md)
- **Manuscript visual design** · Semantic palettes, redundant visual encodings, quantitative scales, accessibility previews, cross-figure bindings and journal-size profiles. [Guide](scientific-ppt-illustration/references/semantic-palette.md)
- **Graphical abstracts** · Compose a one-page editable abstract from supplied images or native PPT panels, with scientific labels and arrows. [Guide](scientific-ppt-illustration/references/graphical-abstract.md)
- **Word, Excel & PDF** · Native scripts, OMML, three-rule tables, cross-references and tracked changes; Excel values and host recalculation; PDF extraction, comparison and image recovery. [Guide](scientific-ppt-illustration/references/word-revisions.md)
- **Cross-document revisions** · Targeted updates across manuscripts, SI, figures, Origin, ChemDraw, VESTA and talks, with comparison and selected-slide previews. [Guide](scientific-ppt-illustration/references/paper-series.md)
- **Research talks & motion** · Paper presentations, lab meetings, defenses, template learning and native motion paths. [Guide](scientific-ppt-illustration/references/research-talk.md)

<!-- overview:end -->

</details>

## Publication workflow

```text
Supplied tables, spectra, structures and images
  ↓
Origin plots · ChemDraw structures · VESTA/VTK views · native PowerPoint drawings
  ↓
Figure or Scheme → manuscript, SI and PDF → targeted revisions
```

Native artwork uses editable slide objects. Rendered views keep high-detail structure in an image. Hybrid plates combine rendered views with native labels. Origin and ChemDraw OLE open in their compatible desktop hosts. [Editability and compatibility](docs/editability.md)

For an existing deck, [inventory native objects and embedded Origin objects](scientific-ppt-illustration/references/local-editing.md) without starting Office. For manuscripts, [extract selected front-matter fields or check citations against main/SI captions](scientific-ppt-illustration/references/manuscript-semantics-lint.md). If a figure builds but printing fails, [verify the saved PPTX and retry printing only](scientific-ppt-illustration/references/figure-print.md).

## Quick start

Optional discovery shortcuts for [Word manuscripts and SI](word-manuscript-si-crossrefs/SKILL.md) and [Origin spectra](originpro-spectra-grouped-curves/SKILL.md) share the main package. Install their folders alongside `scientific-ppt-illustration` under the same skills directory, keeping all three folder names.

Run the base Python example from a terminal. It writes an editable `../work/device/scenes.pptx`. Use a fresh output path on reruns.

```sh
git clone --depth 1 https://github.com/yangdzaaa-afk/scientific-ppt-illustration.git
cd scientific-ppt-illustration/scientific-ppt-illustration
python -m pip install -r requirements.txt
python scripts/origin_figures.py scenes assets/visual-scenes-example.json ../work/device
```

Use the CLI directly or install the nested folder as a Codex Skill. Add the host and dependency set required by your task. [Documentation](docs/index.en.md)

## Platforms and formats

Local Python workflows write PPTX and process supported DOCX, XLSX and PDF features. Windows supports the Origin/Office/VESTA automation paths listed in the guide. macOS has selected desktop PowerPoint workflows. Linux supports compatible Python-only paths and optional rendering backends. [Editability and compatibility](docs/editability.md)

## Documentation

[Documentation](docs/index.en.md) · [Full capabilities](docs/capabilities.md) · [Gallery](docs/gallery/index.en.md) · [Publication workflow](docs/publication.md) · [Editability and compatibility](docs/editability.md)

[Architecture](docs/architecture.md) · [Benchmarks](docs/benchmarks/README.md) · [Roadmap](docs/roadmap.md) · [Changelog](docs/history.md) · [MIT](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
