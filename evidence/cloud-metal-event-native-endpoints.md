# Closed metal events: explicit pair accounting and local carbonyl anchors

Baseline: `998e9f6cfe4a94363f74feead558af09cc4061d0`. Two separate synthetic controls through the existing Chinese organic-mechanism entry. No inference about whether a real catalyst will react, no change to input structures or product validation, and no new reaction template.

1. **Reductive elimination.** The old product graph correctly removed two single M–ligand bonds and created one ligand–ligand single bond. But both full pair arrows ended on that same new bond. In the compiler's chosen formal inverse of its mononuclear oxidative addition (not an experimentally determined electron trajectory), M–A supplies the A–B pair; M–B returns its pair to M. [IUPAC defines the forward formal two-electron oxidation](https://goldbook.iupac.org/terms/view/O04367); this check specifically concerns the inverse of this drawing convention, not all possible microscopic mechanisms.
2. **CO migratory insertion.** The oxygen neighbour is identified in the assembled hydrogen-expanded reaction graph. Before binding the π-bond source and oxygen destination, its index must be converted to the local atom index of the named carbonyl complex. A chemically unchanged spectator placed before the complex used to break rendering; putting it last did not. Spectator atoms/charges and hydrogen expansion remain in the ordinary balance calculation.

## Reproducible controls

The test creates a two-row formal Pd oxidative addition/reductive elimination pair and a separate carbonyl-insertion row with the same explicitly retained Na⁺ on both sides. The real CLI call is:

```sh
python scripts/scientific_ppt.py --request '按作者给出的反应物、产物和箭头绘制有机反应机理图，保留原生电子箭头和可编辑分子结构' \
  --source <authored-scheme.json> --execute --output <new-scheme.pptx> --brief
```

- **Pd:** both baseline and fixed PPTX files contained the same six embedded ChemDraw structures and previews (uncompressed package member bytes unchanged). The independent checker recovered the original atoms by matching each embedded CDX graph, transformed its coordinates into the saved molecule frame, and decoded the native cubic stroke and triangular pair arrowhead. After undoing the documented endpoint clearance along the curve tangent, the second elimination arrow's endpoint missed Pd by **26.39090 scene units** in the baseline and matched the forming-bond anchor within **0.00026**. Fixed: the corresponding Pd residual is **0.00031**; all four forward/reverse arrow start/end residuals are below **0.00055**. Translating the substrate frame 1 mm and explicitly relinking through the existing Chinese request yields the same bound sites and four end/start checks on the two affected curves; the only changed package member is the selected slide XML.
- **CO insertion:** baseline CLI failed on the leading Na⁺ with an out-of-range atom index. Fixed: all four original CDX graphs and the retained spectator charge reopen; the actual C≡O π-source→O destination residuals are below **0.00049** scene units for either spectator order. A water spectator with expanded H and no spectator are additional index controls. The independent verifier also counts elements/isotopes and formal charge on each side of the embedded drawings.
- **Boundaries:** each event still rejects a same-formula wrong product (free radicals instead of the new bond, or an enol rather than the declared acyl graph). `flow: false` omits only the overlay, not product validation. A separate D-transfer HAT control remained unchanged: the right isotopomer drew three native fishhooks; the wrong isotopomer failed. Edits to existing slides relink their *saved* bindings; old wrong diagrams are not silently reinterpreted. Regenerate them from the verified original event declaration to use the new convention.

```sh
cd scientific-ppt-illustration
python -m pytest -q tests/test_metal_flow_endpoints.py tests/test_organic_events.py \
  tests/test_saved_electron_relink.py tests/test_named_organic_event_request.py
```

141 passed with the cloud RDKit/CDX environment. The separately saved evidence bundle includes the authored JSON controls, exact CLI receipts, native PPTX candidates, CDX/DrawingML checker and measurements. These are PowerPoint-native arrow shapes plus embedded editable ChemDraw drawings with EMF previews, not all-native atom/bond PowerPoint shapes. Neither desktop PowerPoint editing nor activation of a locally installed ChemDraw was tested.

Independent parent integration: applied exact patch to 0f37093, reran the saved archive CDX/DrawingML checker (inverse endpoint error 26.390904→0.00030368; relink consistent; both spectator orders correct) and all four listed test files: 141 passed. No real desktop Office session.
