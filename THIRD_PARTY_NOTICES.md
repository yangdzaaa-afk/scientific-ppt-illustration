# Third-party notices

This repository contains original code, documentation, and example PowerPoint files created for `scientific-ppt-illustration`. The MIT License in `LICENSE` applies only to those package-authored materials.

## Homepage figures

The [gallery credits](docs/gallery/index.en.md) and [Chinese guide](docs/gallery/README.md)
identify the sources and modifications for each public example. Iris and Wine
data are distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The confocal image and COD structure are public domain data under CC0. The
Li density example carries the [pymatgen-core MIT notice](docs/gallery/pymatgen-LICENSE.txt).

## Origin data and axis helpers

Selected routines in `scripts/origin_algorithms.py`, `scripts/origin_layout_page.c` and `scripts/origin_analysis.py` are adapted from Origin-Sci-pipeline-Skills, Copyright (c) 2026 Jakiec. See the [upstream MIT license and source revision](scientific-ppt-illustration/references/origin-algorithms-license.md).

## Python dependencies

- `python-pptx` is used under the MIT License. See the project distribution for its license text: <https://github.com/scanny/python-pptx>.
- `lxml` is used under the BSD 3-Clause License. See: <https://github.com/lxml/lxml>.
- `Shapely` is an optional dependency used only by `planar_geometry.py`, under the BSD 3-Clause License. It is listed separately in `scientific-ppt-illustration/requirements-geometry.txt`; the core skill does not require it. See: <https://github.com/shapely/shapely>.

Install or obtain dependencies independently under their own terms. This repository does not bundle their source distributions.

## Method references

R13 periodic examples retain original Crystallography Open Database entry
1011159 (quartz), Machatschki, F. (1936), *Kristallstruktur von Tiefquarz*,
Fortschritte der Mineralogie 20, 45–47,
<https://qiserver.ugr.es/cod/1011159.cif>. The original CIF header states that
contributors placed the data in the public domain. Source bytes, SHA, citation,
original metric, explicit operations and scope are retained in
`scientific-ppt-illustration/examples/data/r13-cod1011159-source.json` and its
adjacent original CIF. Gallery spheres and rods are package-authored native
depictions; rods are caller-selected intersite vectors, not source-confirmed
chemical bonds. No paper PDF, third-party artwork or font is bundled in R13.

R12 periodic examples retain the Crystallography Open Database entry 1000041
(NaCl), Abrahams and Bernstein (1965), Acta Crystallographica 18, 926–932,
<https://doi.org/10.1107/S0365110X65002244>. Original CIF, COD data-card license,
CC0-1.0 legal text, source hashes and exact operation-expansion mapping are in
`scientific-ppt-illustration/examples/data/r12-cod1000041-source.json` and the
adjacent files. The separate full-cell P1 file is an explicit coordinate
encoding of the original F m -3 m structure, not a claim of changed physical
space group. Optional Pymatgen parsing is obtained separately under its own
license; no library distribution is bundled.

The R12 held-out gallery reconstruction adapts Figure 1c from Möller et al.
(2023), Nature Communications 14, 5680,
<https://doi.org/10.1038/s41467-023-41278-7>. The article/figure is licensed
under CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>. Panel c is
redrawn as editable native PowerPoint geometry and text; it is modified
artwork with source attribution and is not relicensed by this repository's
MIT notice. The original caption/license checks and modification statement
are retained with the gallery's source evidence.

The R11 ball-stick example retains the RCSB Chemical Component Dictionary HOH
ideal-coordinate record from <https://files.rcsb.org/ligands/view/HOH_ideal.sdf>.
The source record and explicit XYZ/bond transcription are identified in
`scientific-ppt-illustration/examples/data/r11-water-source.json`, under the RCSB data policy at
<https://www.rcsb.org/pages/policies> (CC0-1.0). These are database ideal
coordinates, not an experimentally measured water geometry; transcription did
not infer bonds, add hydrogens or optimize coordinates.

The R11 held-out gallery reconstruction `scientific-ppt-illustration/assets/gallery/round11/heldout` adapts
Figure 1B from Mauleon G, Fall CP, Eddington DT (2012), *PLOS ONE* 7(8): e43309,
<https://doi.org/10.1371/journal.pone.0043309.g001>. The figure-specific PLOS
Figshare record <https://plos.figshare.com/articles/figure/_Schematic_of_the_microfluidic_device_/262807>
states CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>. The reconstruction
selects panel B and redraws its shapes, colors and text as editable PowerPoint
objects; it is modified artwork, not an original measured device model. This
attribution and license remain applicable to the adapted figure; the repository
MIT notice does not replace them. The article page separately states CC0; the
gallery preserves the more conservative figure-level attribution and records
the discrepancy in `source-evidence.json`.

During development, user-supplied PowerPoint files were inspected to learn general native PowerPoint construction techniques. This public package intentionally excludes those source files, exports, thumbnails, logos, media, metadata, and object-level catalogs. The documentation describes general methods such as separating geometry from style, using semantic groups, building compound paths, and controlling PowerPoint native 3D properties; it is not a copy or redistribution of the reference artwork.

Any third-party deck, logo, brand name, or other supplied material remains subject to its own terms. No permission to redistribute such material is granted here. In particular, a source deck's in-file attribution or Creative Commons label does not by itself license unrelated logos, media, or the complete deck for this repository.

### Editable workbench examples

The [workbench source ledger](docs/gallery/workbench/SOURCES.md) identifies the public-domain Ben Mills rutile image and Oona Räisänen submarine cable illustration (revisions by Omegatron), the original CC0 ribbon sample, and the synthetic voltage chart. It distinguishes original artwork, preparation scripts and project derivatives from the repository software license.
