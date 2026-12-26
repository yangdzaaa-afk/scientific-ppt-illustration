# Mixed image proportions and Desktop discovery, Windows

## Controlled reproduction and fix

On d0edf930165eb0c9645f7580e9919e0d405f7df4 a synthetic 16:9 presentation and three-page Word document produced a review receipt in 17.261 s with private PowerPoint. A no-write check through the Word image writer rejected Scheme 1 (2000×1500 to 2000×1125) and Figure 2 (2000×1250 to 2000×1125). Figure 1 was 2000×1125 in both. No approval was requested from a person.

On the code committed as b681136c67e21ddc6de1eedd2ff082939d04d019 the same unified request was blocked in 0.365 s before dispatch. Both mismatches (33.33% and 11.11%) were identified together, with compatible Figure 1 named separately. No receipt, preview folder or candidate was produced. The expected and actual exports and the final writer now share the same relative tolerance. Exact integer comparison allows both 0.5% endpoints. Tests rejected 0.55% on either side, including misleading DPI metadata.

A separate request for Figure 1 alone produced the review via PowerPoint in 17.173 s. Original and revised labels were checked on the full images and matched local regions. A substituted preview failed without a candidate. Approved receipt a0199885217a864661315883d6114898684b029fa7a01e0c273770af2dd760d0 produced candidate 61106d4d9c2df55cb341d7847dfdc188edd0b162e1c6ab19f7339ffcc4f4319c in 0.355 s. Only word/media/image2.png and docProps/core.xml changed. Source hashes held.

Read-only copies opened in native Word had three pages, twelve paragraphs, one matching REF code and result, identical PDF text and image rectangles. Frame sizes were 360×270, 360×202.5 and 360×225 points. All retained 15 point left crops. The checks matched on repeat. Word shutdown emitted RPC 0x800706be at Quit despite a successful process exit. Explicit discard did not fix this. Release without Quit timed out and was not adopted. Only the identified empty test instance was subsequently asked to quit and its process exited with code zero. This is an unresolved shutdown diagnostic, not a clean host-lifecycle pass.

61 focused tests passed across test_figure_sync, test_word_figure_image_entry, test_peer_sync_entry, test_office_pictures and test_powerpoint_visual_review. No threshold reduction, existing deck writeback or use of real manuscripts.

## Natural request in fresh Desktop sessions

Both sessions used gpt-6.1-sol high, equivalent isolated folders, an ordinary Chinese prompt asking to review two figures, inspect the old labels and circle and provide a fingerprint. No skill name or command was provided. Shown bytes below count UTF-8 command output, capped at 20000 characters per command. Neither token usage nor total disk I/O is inferred.

On d0edf93 the Word wrapper and main skill were read. The agent shortened the absolute directory prefix to Lab. The first request was rejected. Omitting that prefix on retry retained the folder, inspection and fingerprint clauses and succeeded in 17.460 s including source reads. Full turn 134.838 s, 7 commands, 20 image views, 82029 shown bytes, 2 truncated. The two commands dumping the figure and host implementations returned 21991 bytes combined. The CLI now accepts the exact shared parent basename, still rejecting a mismatched directory. Installed b681136 replayed that previously rejected form in one CLI call including private PowerPoint in 29.601 s, matching all 20 image hashes. A CLI replay does not establish implicit selection.

On installed b681136 the new Desktop session read generic documents and presentations skills twice each. It did not invoke scientific_ppt.py. It produced a separate review package, correctly reported the existing indices and circle, and retained all source hashes. Its independent manifest is not a unified-entry approval receipt. Full turn 272.576 s, 13 commands, 10 image views, 84759 shown bytes, 2 truncated. No claim of dependable automatic selection or lower aggregate token use. The comparison to the earlier 86461 shown bytes is limited by truncation and different skill choice.
