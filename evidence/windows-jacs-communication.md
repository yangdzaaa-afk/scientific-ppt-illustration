# Windows JACS Communication check, 2026-12-26

Base 03e814c3398d3f52c58a23f98ea4339d05eba8c1. Synthetic Word/PPT fixture only.
[ACS JACS Author Guidelines](https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat)
displayed an update date of 2026-12-18. Checked submission notices, Communication,
abstract, figures and tables. No requirement for Article-specific no-template typography
was inferred for Communications. The local catalog snapshot metadata is distinct from this live check.

## Reproduction

The unified CLI received the main DOCX followed by the SI, with --execute --brief
and --audit-json. No output document was requested for the check.

> 按 JACS Communication 投稿要求只读核查正文和 SI 的标题、摘要、图注、表格、原生 Word REF 域和书签，不修改原稿。

Original report had one same-number wrong-kind REF and one correct REF, but missed
Novel in the title and a 132 + 132 word abstract. Final reports on both source and
candidate flag the prohibited word and the 264-word abstract separately. The latter
is advisory. The visible subtotal of 292 cannot certify compliance with 2200 words.
A separate test found that an author-name heuristic overrode an explicit Title style
for “Novel Electrodes and FIRST Results”. An explicit author marker still wins.
The SI received its own SI scope. No REF refresh, rewriting or correction was authorized.

> 按 JACS Communication 投稿要求排版正文，核查正文和 SI 的标题、摘要、图注、表格、原生 Word REF 域和书签

This returned needs_input for missing authorized typography. The synthetic test then
explicitly provided a separate local style JSON for the manuscript_format CLI step
(12 pt body, 1.5 line spacing, 11 pt abstract), followed by the same joint read-only
check against the new DOCX. These are fixture preferences. Five reversible formatting
revisions affected two body paragraphs. No edits to abstract text or title.

## Native checks and limitations

Private Word opened both main files and the SI read-only, exported PDFs and closed
them. Main and candidate each have two 612 × 792 pt pages, a 234 × 175.5 pt image
with 15 pt left crop, one table, one equation, two bookmarks and four main-story fields.
Compared canonical XML for fields, bookmarks, drawing, crop, native superscript and
subscript, equation and section settings, all document text, footer with PAGE and
image bytes. All matched. PDF page 1 changed in the body, page 2 was pixel-identical
at 72 dpi. Inspected all five pages. The caption under the image and short title above
the table were present. Figure S1 resolved to the SI caption but the SI artwork reads
Figure 1. Visual review caught this conflict. Text lookup alone cannot verify artwork.

The unified word_figure_sync preview with private PowerPoint selected only slide 2
named Figure 1, using the candidate DOCX and an explicitly pinned PPTX. Full images
and four pairs of regions were produced. The existing figure already shows (111),
(200), (220) and a linked inset. The selected PPT adds an Updated Figure 1 marker.
No image was replaced. This was staged CLI execution, not an implicit selection test.

| File | SHA-256 |
|---|---|
| main.docx | 9e2b01c4115517dd9802a81b080106e54ec0953cc45b1dc1f6870ae285c601b0 |
| SI.docx | da5bdf44f651c080f964639081ae122f4c401528b48ee56081ab3b5160e022de |
| figures.pptx | b3079580fb0cfab86ff5b177b00664487e71db5948bd9ace62614df82e6c234f |
| candidate.docx | 75a196c9c178dedc92a6f2b5df3ae608434e5945e86b1e3f81d3c6350a2f52ba |
| review.json | fe299ad61782a23560b51c3bedc882d0da986531404dcad4d1187e2587294dcb |

Rechecked input hashes and both final report bindings. Local evidence only, no real manuscript.
