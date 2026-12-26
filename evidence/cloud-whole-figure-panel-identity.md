# Word artwork handoff: a member caption cannot identify a complete figure

Base: `aa099afecb5394de0a8974e3913fc2e02831dd84`. Synthetic originals only; no desktop or patient/researcher data. The read-only plan and the explicit candidate writer were exercised separately.

**Original error.** A genuine DOCX contains two separate inline PNGs: A beside a native SEQ caption with saved text “Figure 2(a). Independent sample A.”; B beside “Fig. 2b. Independent sample B.”. The first number is a bookmarked SEQ and the document also contains a valid REF to that bookmark, an OMML equation and a separate researcher's insert. Original DOCX SHA-256 `98ffc46f4c5ea84c3de8edfe7fc9a04b8e1af50ad6fae26eb34e9a7f686a6782`. The legacy caption recognizer counted “(a)” as a label boundary, thus accepting this incomplete artwork as the complete figure.

```sh
python scripts/scientific_ppt.py --request '把 Word 图 2 换成这张新图，保留图注和交叉引用' \
  --source inputs/panels.docx --source inputs/assembled-two-panels.png \
  --output new-candidate.docx --execute
```

The baseline reported `succeeded` and replaced A's media bytes (`86a58e7c…`) with the 2-panel, two-axes PNG (`1ed1141c…`); the independent B drawing still contained `54f7dee4…`. Thus the wrong scientific figure occurrence changed despite the surviving reference/bookmark. The same command with a complete caption “Figure 2. (a) Signals and (b) uncertainties.” is a positive control. The corrected plan for the incomplete caption is invalid, execution returns `needs_input`, no candidate; the complete caption still produces a candidate. No new source is accepted by guessing from bitmap content, filename or slide number.

**Independent portable checks.** An OOXML/ZIP/stdlib verifier followed each drawing's actual image relationship, checked both independent source rasters, the target PNG bytes and every non-target package part, and verified the whole story (including existing equation, field codes/caches and revision) canonically identical, modulo only an authorized embed pointer. Unique media in these samples was replaced in place in the candidate; a separate regression uses one shared raster and verifies isolation. Four legacy CLI executions and thirteen patched CLI calls (four accepted writes, seven no-write results and two plans); all thirteen replayed in a fresh destination. Cases cover split/native-complex field labels, sole subpanel without a competing panel, chapter-local 2.1, Chinese caption, stale REF, read-only language and true multi-panel artwork. Related tests: 131 passed (`test_whole_figure_panel_identity`, `test_word_figure_image_entry`, `test_linked_figure_identity`, `test_figure_sync`, `test_peer_sync_entry`, `test_paper_series`).

**Boundary.** This narrows a whole-number *selection*, not the scientific merit of the bitmap. Ambiguous unpunctuated legends such as “Figure 2 (a)…” provide insufficient independent evidence that the adjacent artwork is the whole figure. Clear whole-label punctuation, a standalone number at end, and ordinary plain/numeric SEQ handling remain. No automated panel assembly, relabeling, Word field refresh, desktop rendering or journal acceptance is claimed. The source and replacement remain unchanged, and no host was started.

Independent integration on `f491f44`: all thirteen frozen requests independently replayed through the public CLI; four candidate writes and seven no-output refusals plus two plans verified from actual source/destination OOXML, target raster digest, existing original relationship and protected non-target parts.
