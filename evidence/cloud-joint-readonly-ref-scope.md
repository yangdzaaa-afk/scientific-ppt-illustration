# Native Word reference review can have a smaller scope than the journal/figure review

**Base:** `25c3cebdb4abcaf2e46c70ded2b5d8d8b6015e53` (reproduced first on `a7c177a`). Read-only paired Word inputs; no registrations, private manuscripts, network requests or desktop automation. Reuses the existing role-aware formatter review and native REF auditor, does not add journal rules.

```sh
python scripts/scientific_ppt.py --execute --brief --request '按 JACS Communication 投稿要求只读检查正文和 SI 的图号与题注，另核查 SI 的原生 Word REF 域与书签，不修改原稿。' --source Figure-main.docx --source Figure-si.docx
```

Frozen old: both journal roles were inspected, but both **native** audits ran too. The main-only stale-cache warning was outside this request. Reversing the roles in a Nature Communications Article / two-table request also ran both audits. Conversely, “核查正文的 REF 域，不检查 SI 的书签” after a positive two-manuscript caption check incorrectly blocked *both* checks as a request not to inspect the SI document. A protective “保留 Word REF 域” or a quoted “REF” in a caption also enabled both native audits. A final “然后刷新 Word REF 域” in the direct read-only route returned succeeded without refreshing anything.

New: general caption/cross-manuscript text checks run on both declared documents; the extra saved main-story REF/PAGEREF+bookmark audit runs only on the requested manuscript(s). Role scope is reported in both plan and result. A whole-document exclusion is not reinterpreted as a field-only exclusion. Explicit action to refresh a field now refuses the partial read-only operation; an instruction merely to preserve the field is not a refresh. Legacy single-file checks and the review-candidate formatting path retain their own documented scopes. This is not a claim that no XML field is ever parsed during ordinary caption indexing. It neither refreshes a field nor accepts author revisions, certifies journal acceptance, or proves page layout in Word.

**Independent evidence:** the two source pairs have different native table/figure captions, main `REF LocalFigure` result 9 versus saved SEQ 1/2, and SI `REF AbsentTarget` with a saved S1/S2 but no such local bookmark. Includes simple and split complex fields, a real image/table, Zotero ADDIN, untouched author insertion, OMML and scientific sub/superscripts. Full DOCX hashes stay fixed. Raw XML oracle reads originals outside the skill. Actual traces instrument `inspect_local_refs` on each parsed document (not only result filtering). JACS SI-only brief: 12,062 → 10,865 bytes; preserved-only: 12,062 → 9,694 bytes; both requested: both diagnoses remain, with a 33-byte role receipt. These are stdout bytes, not estimated model tokens.

Replay bundle: `run.py CHECKOUT EMPTY --verify`, `oracle.py EMPTY`, `annex.py CHECKOUT EMPTY2 --verify`, `trace.py CHECKOUT`; 10 principal queries plus 7 conjunction/negative controls, 10 frozen baseline receipts from the final base. No new DOCX/PDF or desktop output is produced or required for this nonvisual check.
