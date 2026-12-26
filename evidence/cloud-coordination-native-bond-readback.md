# Native coordination bond readback before an isomer-specific move

**Defect on `d2bcce8f35a38c2ca63f8b8119a55a9f70a6b280`.** Generate an ideal square-planar pair with ordered ligands Br/Br/Cl/Cl (cis) and Br/Cl/Br/Cl (trans), charge −2. In the left group move only the native line `Site 1` 8 mm right. This leaves the labels, nominal ligand sites, group metadata, object count and path coordinates unchanged, but detaches the upper bond. The old independent verifier still passed, and the real request `把第1页的顺式 Pt 配位组整体向右移动 1 mm，反式保持不变` wrote a moved file. The baseline selector checked counted names, not the actual connectors to those sites. This was a stored-deck identity error, not a rendering-quality complaint.

**Change.** Reuse the source renderer's projection/ligand-footprint clipping when reading each authored group. Decode each native mark's custom path viewport through the actual child shape transform and the unscaled group's translation. Compare the two real endpoints of a planar bond; the three vertices, closed path and solid face of a forward wedge; or one-to-one match the seven distinct transverse strokes of a rear wedge. Keep the existing 0.1 scene-unit endpoint/site tolerance. No shape-order dependence, new chemical inference, camera change or slide redraw. A missing, repeated, extra, redirected, transparent, dashed/arrowed or unsupported native mark is not evidence of the declared schematic. Explicit solid recolours/line weights need not equal the template. The same verifier is used for source-declared generation and for source-bound isomer selection.

**Controls.** Synthetic square-planar Pt pair and the existing octahedral Co fac/mer examples. Independent raw XML oracle (in accompanying evidence) reads actual line endpoints and ligand centres. It checks the native superscript 2−, adjacent vs opposite Br sites and registered bond axis in each Pt group. Both Co groups have two plain bonds, two solid triangular wedges (metal tip 20 units out, ligand-side base 10 units wide) and two distinct seven-line rear wedges (each tapers from 10 to 1.4 units toward the metal). No embedded media/OLE or full-slide picture. Auxiliary LibreOffice renders show the displaced Pt line independently; no desktop PowerPoint check.

| Frozen test | Baseline | After |
|---|---:|---:|
| 16 altered/unsupported stored decks accepted by `verify_coordination` | 15 | 0 |
| Same 16 decks incorrectly moved/written by unified request | 12 | 0 |
| 4 valid stored decks moved by unified request | 4 | 4 |

Negative controls include a detached segment, collapsed path in unchanged bounds, broad end of a wedge flipped toward the metal without changing its bounding box, duplicated same-name hatch in place of a different hatch, invisible paint, native hidden flag, shape rotation, group resize, missing/extra/misnamed primitives and conversion of a line to an arrow/dashed stroke. Starting files remained intact. Reordering independent hatch shapes or changing a solid line's colour does not break the semantic move. The positive XML comparison restores only the target group's new offset (36 000 EMU for 1 mm); the slide is then identical. A separately *explicit* object-ID/line-colour operation still succeeds even on an unverified group and does not certify it as a valid isomer.

**Reproduce from this tree** (Python environment with package dependencies):

```sh
cd scientific-ppt-illustration
python -m pytest -q tests/test_coordination_bond_geometry.py tests/test_coordination_group_move.py \
  tests/test_organic_biomolecules.py tests/test_organic_synthesis.py tests/test_edit_native.py
```

The test constructs a real source deck through the Chinese unified entry, edits stored native OOXML, and runs verification and the actual native-edit workflow. The standalone evidence bundle includes the source specification and decks, CLI outcomes, independent path oracle, replay script, regression log, and auxiliary previews.

**Boundaries.** Only this explicit authored schematic grammar: not classification of arbitrary drawings, optical contrast certification, a conformer model or a statement of chemical stability. Unknown mark styles, rotations, mirrors and nonidentity group scale are not proved by this route. Unrelated explicit style edits remain separate. Existing bridge-layout guard remains: a connected centre cannot simply be moved away from its inter-group bridge.

Independent parent integration verification: applied the exact patch to df3143f; reran the standalone saved-OOXML verifier and all five related test files. 135 tests and 12 subtests passed. The same 16 negative and 4 positive saved-deck outcome checks, exact native isomer paths and target-only 36,000 EMU translation passed. No native desktop PowerPoint session.
