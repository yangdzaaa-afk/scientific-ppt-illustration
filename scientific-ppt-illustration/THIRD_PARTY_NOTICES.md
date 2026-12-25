# Third-party notices

This repository contains original code, documentation, and example PowerPoint files created for `scientific-ppt-illustration`. The MIT License in `LICENSE` applies only to those package-authored materials.

## Python dependencies

- `python-pptx` is used under the MIT License. See the project distribution for its license text: <https://github.com/scanny/python-pptx>.
- `lxml` is used under the BSD 3-Clause License. See: <https://github.com/lxml/lxml>.
- `Shapely` is an optional dependency used only by `planar_geometry.py`, under the BSD 3-Clause License. It is listed separately in `scientific-ppt-illustration/requirements-geometry.txt`; the core skill does not require it. See: <https://github.com/shapely/shapely>.

Install or obtain dependencies independently under their own terms. This repository does not bundle their source distributions.

## Method references

The VESTA-compatible elemental style table in
`assets/vesta-elements.json` is a derived RGB/radius table generated from a
local VESTA 3 `elements.ini` installation. The VESTA executable and original
distributed file are not included. VESTA is copyright Koichi Momma and Fujio
Izumi and is distributed under its own VESTA License. VESTA drawings should be
acknowledged with K. Momma and F. Izumi, *VESTA 3 for three-dimensional
visualization of crystal, volumetric and morphology data*, J. Appl. Crystallogr.
44, 1272–1276 (2011). This project uses the table as a visual preset and does
not claim to reproduce VESTA's renderer or physical radius semantics.

`assets/structure-style-elements.json` contains a derived subset of ASE 3.30.0
`ase.data.colors`, `ase.data.covalent_radii`, and `ase.data.vdw_radii` used by
the `jmol`, `cpk`, `licorice`, and `spacefill` presets. ASE is licensed under
LGPL-2.1-or-later. The repository does not bundle the ASE package or its source
distribution. `licorice`, `CPK`, and `VDW` are representation names and display
conventions observed in the installed VMD documentation and scripts, not copied
VMD binaries or VMD source code. The `chem3d` and `soft_light` presets are
project-authored parameter combinations.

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

The bundled powder reference catalog `scientific-ppt-illustration/assets/xrd/phases.json` contains derived unit cells, fractional sites and calculated d–I–hkl lines from crystal structures published in the Crystallography Open Database (COD), each with its COD number, source URL and CIF SHA-256. COD data are distributed under CC0-1.0 (<https://creativecommons.org/publicdomain/zero/1.0/>); cite COD and the original structure publications when using these references. Lines are calculated with pymatgen's `XRDCalculator` and are simulations of published structures, not ICDD PDF cards. The original CIF files are not redistributed in this repository.

Built-in journal guideline rules in `scientific-ppt-illustration/assets/journals/catalog.json` are factual summaries with links to publisher author-guideline pages and do not reproduce publisher templates or full guide texts.