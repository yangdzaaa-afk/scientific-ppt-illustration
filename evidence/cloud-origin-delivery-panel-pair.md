# Validate the plotted Origin panel *and* its editable object

**Baseline:** `51e0c78260a79f1aa6a4531df80bfea1befac068`. No desktop, private research inputs, Office clipboard or Origin activation.

## Actual workflow

The portable Origin builder imported two distinct editable panels from the repository's genuine `docs/gallery/output/xas/figure.pptx` (SHA-256 `9b771f68b89a69f2de1b938842b810200ceebbbb4d54939b5d0a7eb661951cfe`). The generated `index.json` contained a complete final record for each panel; both correctly had the *same* source file hash. The user subsequently asked `校验 Origin 交付文件夹` via `scientific_ppt.py --execute --source .../index.json` or the neighboring `figures.pptx`.

- The recorded XANES project Contents was `c1db51a93fc3b096c5f4b37cddc6c1fbd3ba34ccb5d0e796386156fd025b912b`; its external EMF was `fa381c9e4967a7cdb383ab6ae464cb57dfe23f7bad307547d15614245c0857aa`. Actual EMF text records include **8950**, **9050**, **Reduced**, **Ox. scan 1**, **Ox. scan 10**.
- The edge-window project Contents was `da3b5ec52239a7595c903ce52f395f4da0537d7fa79070cd6cbddfaeedfe4f47`; its EMF was `dc1e25fd6b67799060166a36c47cf8e5a7f24063971cb998efd9a7c0283bfea2`, with **8978**, **8988**, no Reduced legend. Both final frames measure 3,168,000 × 1,971,122 EMU.
- Switching only the two external EMFs, without touching either editable project, frame or relationship, wrongly returned `report.ok:true`. Swapping the two equal-aspect frame positions or naming the wrong donor panel inside the correct source file also passed. Independently changing only the two UTF-16 'Reduced' occurrences in the OLE presentation cache to 'Oxidize' left both the editable Contents and normal EMF untouched and also passed.

## New read-only gate

1. Match each unique slide/name to its **saved final** Contents, OLE wrapper, EMF, ProgID and exact recorded frame coordinates. A missing complete final snapshot means not verified, not a successful audit. The stage-paste/source Contents check still runs separately; whole stage containers need not equal the final one.
2. Use the existing OOXML alternate-view validator for distinct authored display branches. ZIP compression/order, internal part paths and rIds are *not* scientific identities.
3. When the original deck used for as-is panel reuse is available, compare the actual named donor panel (not just the whole file) against the delivered OLE and EMF. Read/hash and scan each available donor once for all panels that reuse it. Never compare the original deck's frame placement with the newly laid-out figure. A missing donor receives a warning and review flag; the stored final identity can still match, but zero donor matches means no live source-panel recheck. Raw-data builds do not get a fictitious source EMF.
4. A completed inspection is not a pass unless its report is `ok`; a failed check sets `review_required`. All files are read-only. This check does **not** authenticate a jointly replaced index and source, assess the experimental conclusions, claim pixel rendering, verify native group membership, prove arbitrary crop/effect/overlap, or activate/reopen the project in Origin/PowerPoint.

## Reproduction

In the separate byte-frozen replay bundle run `python verify.py --replay /absolute/path/to/scientific-ppt-illustration/scripts/scientific_ppt.py`. Eighteen baseline and eighteen patched unified CLI receipts cover positive original/repacked/renumbered packages and a valid equivalent alternate; swapped or stale primary/alternate EMFs, wrong frame slot/class, changed OLE presentation cache, swapped projects, missing/partial records or source pins, duplicate panel IDs, wrong donor selection, an incorrect final-preview record consistent with the bad deck, and unavailable donor. The independent oracle follows actual slide relationships, opens CFB streams and decodes EMF text/placement; it does not call the implementation's scan or validators.

Focused regression: `python -m pytest -q scientific-ppt-illustration/tests/test_origin_delivery.py scientific-ppt-illustration/tests/test_origin_alternate_view_identity.py scientific-ppt-illustration/tests/test_origin_figures.py scientific-ppt-illustration/tests/test_saved_origin_pair.py scientific-ppt-illustration/tests/test_origin_pair_ownership.py scientific-ppt-illustration/tests/test_entry_gaps_round2.py::test_origin_delivery_validates_a_built_folder` (91 passed).

Independent integration on `f6e7961`: all eighteen patched real unified CLI cases replayed; the independent verifier followed physical placement and actual CFB project/preview-cache and EMF text/relationships, contrasting with eighteen frozen baseline receipts. Wrong donor panel, presentation cache, main/alternate preview or finalized identity no longer passes. Equivalent package repackaging and the honest missing-source warning remain distinct from a false successful provenance check. Independently ran 67 focused tests including the earlier Origin pair/alternate guards; no host activation.

Reapplied the exact patch to `c12fcb6`: all modified source/test blobs were identical to the earlier independent integration and the complete eighteen-case replay plus saved-package oracle passed again.
