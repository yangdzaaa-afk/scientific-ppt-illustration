# Journal candidate packaging: main and SI are not interchangeable attachments

Base: `bcf40acf9bf63cfc709e9ff458b04cf242e82390`. Synthetic control: main manuscript contains Sample A = **17.25**, compound table, independent bookmark/REF, OMML formula and reviewer insertion. SI contains Blank B = **0.125** and its own corresponding protected structures. Original manuscript SHA-256 `2aa2a63f45d8defc1a7bd2d29ea441593084893fcfa64d79ee173c982db6b324`; SI `85bfadcf3f00e5556bf560d27b8d3fa55654e87ef994ef33e759c04d64dedb1f`. The independently supplied local style changes body text to 15 pt / 1.5 spacing; this is not a journal requirement.

Baseline real user entry:

```sh
python scripts/scientific_ppt.py --request '用本地样式 style.json 排版正文，按 JACS Communication 投稿要求核查正文和 SI 的标题、摘要、原生 Word REF 域和书签，不修改 SI。' \
  --source inputs/SI.docx --source inputs/main.docx --source inputs/style.json --output review --execute
```

The old workflow reported success: `main.docx` contained Blank B plus formatting revisions; the supposed unchanged `SI.docx` was byte-identical to the *main manuscript*. This is a wrong-submission-package problem even though the originals on disk were never overwritten. Correct input order already worked.

The documented positional convention stays in place when the names give no evidence otherwise. Short exact known role names may veto a conflicting pair but do not authorize automatic swapping. To select new attachment order or specific neutral names at the local-style entry, include `正文=main.docx，SI=SI.docx；` before the same request. Both names must match exactly; partial declarations, incompatible roles and duplicates are not accepted as evidence. A final role guard is also enforced at the journal candidate writer; the candidate receipt pins the two source basenames and hashes independently. This does not read manuscript prose to identify roles, infer scientific identity from a filename fragment or change other read-only tools' positional interfaces.

Two legacy CLI runs and nine patched CLI runs, plus an independent fresh rerun of the nine. Four accepted candidates used the correct source/role pair; five unsafe or underbound cases were stopped without candidate directories. The standard-library verifier resolves actual identifiers/text, numeric tables, OMML, native REF/bookmarks and each collaborator insertion from both source packages rather than trusting “succeeded”. The SI copy was exact in all accepted candidates; apart from authorized main story/styles bytes all old package parts were unchanged. All supplied source and style hashes remained stable. No real Word rendering, submission clearance or changes to experimental content are claimed.

Independent integration on `2583770`: replayed all nine real CLI source permutations/role requests; independent candidate checker confirmed four authorized main-only outputs, original SI byte equality, all protected original parts, and five no-output refusals.
