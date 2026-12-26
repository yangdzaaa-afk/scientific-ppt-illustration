# JACS review copies and an explicitly named local style

Portable Linux test on base `186529c6458cf55a00ac7933c5badbcf96bc5e1d`.
Only synthetic DOCX files were used. No user computer, Windows Word or submission site was accessed.

## Same inputs, same actual CLI request

> 用本地样式 style.json 排版正文，按 JACS Communication 投稿要求核查正文和 SI 的标题、摘要、原生 Word REF 域和书签，不修改 SI。

`scientific_ppt.py --execute --brief` with main DOCX, SI DOCX and named style JSON in that order, then an unused output directory. The unmodified entry returned `needs_input` with no files (third source rejected). On the patched tree the same request wrote a candidate, an identical SI, and a joint report in one call. One run took 0.659 s, 1,863 UTF-8 stdout bytes. This is not a Desktop selection trial or a token measurement. The independent read-only JACS check did not create a candidate.

The fixture locally requests 14 pt and 1.5 line spacing; neither is a JACS Communication requirement. The report binds the local style SHA-256 separately from the journal's two review profiles. The local combination accepts standalone role typography only. It does not follow inherited JSON references or accept a figure/layout operation. Missing or substituted local style names, unsupported extra actions, ambiguous article type, and duplicate source roles are refused.

| Saved input | Track Changes setting | Revision elements found |
| --- | --- | --- |
| Main source | explicitly off | 2 collaborator insertions, one in body and one in header |
| Main candidate | explicitly off | both original insertions plus 1 paragraph and 4 run-format changes |
| SI (source and copy) | absent | 0 |

Even the last row is **not** a submission clearance. “No Markup” is a display mode, not proof revisions were accepted or rejected ([Microsoft Support](https://support.microsoft.com/en-us/word/accept-or-reject-tracked-changes-in-word)). The [JACS author checklist](https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat) distinguishes annotated review material from publication material. Exact author counts are OOXML element counts, not Word UI revision counts. The inspection covers recognized revisions and comments in declared WordprocessingML XML parts. It cannot certify visibility, absence of hidden information, or any other submission requirement.

All three input hashes held. Only word/document.xml and word/styles.xml changed in the candidate. Existing insertion, field, bookmark, drawing, native sub/superscript, equation and section elements were preserved; header, settings, image media and other package parts matched. SI matched byte-for-byte. Both disposable files opened in python-docx. Independent LibreOfficeDev 26.8 headless conversion yielded one page each, normalized extracted text identical, and the two page renders were visually inspected. This is not Microsoft Word pagination or revision-display validation.

Reproduce with `pytest -q scientific-ppt-illustration/tests/test_journal_review_candidate.py`. Controls include absent/on/explicitly off/invalid tracking settings, comments without revision elements, prior collaborator changes, frozen inputs, no overwrite, refusal of hidden operations and unsupported local styles, and exact source names and report scope. Linux portable validation only.

## Independent integration check
Applied the frozen patch to bbfd26f (which includes the separately verified periodic-contact fix), regenerated staged release checksums, and replayed the exact frozen synthetic inputs through both unified CLI calls. Tracking off remained off; 2 pre-existing revision elements became 7 (2 collaborator + 5 formatting), with SI and protected nodes unchanged. 98 related candidate, journal scope, peer sync, joint XANES and periodic-contact regressions passed in this integrated tree. No native Word or Origin host was accessed.
