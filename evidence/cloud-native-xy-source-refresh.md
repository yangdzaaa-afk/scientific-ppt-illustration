# One measured series revision in an issued native XY figure

**Baseline:** `075717c3854bcaf839deb21cb4207518bad95701`. A saved multi-panel native chart could be restyled but did not have a scoped numerical refresh. With the two matching CSVs, issued PPTX and matching report, the actual baseline CLI took an unrelated route and stopped with `unexpected extra source for scene_workflow`. Rebuilding the figure from a plan is not a substitute for preserving an existing chart and its neighbors.

**Synthetic control.** Two independently supplied panels each have three named native XY series. Two Y columns have identical original values in the target; X has repeated coordinates. Only the target series in panel ID `north` changes, from `[4,9,6,5]` to `[4,13.25,6,0]`. The test intentionally supplies the revised CSV first with an alphabetically earlier filename. The original is selected by its issued digest rather than by argument order.

- After the unified CLI edit, **three** outer OPC payloads differ: the target chart part, its own XLSX, and the slide XML containing its updated source hash. An independent comparison of the old and new XML trees allows only two Y cache leaves, cells C3 and C5 of the sole changed worksheet, and the selected frame's source digest. All other package members and the other panel are unchanged; neither CSV was edited. Reopened chart and workbook agree.
- Registration tests pass the updated deck into the normal paper-series audit: the **same** slide and shape IDs report changed chart + workbook evidence and both registered Word drawings for review. The stale registry cannot write outputs. In a separate positive replay after explicit re-registration, the existing linked writer used a **test-only** LibreOffice preview: only the intended drawing in each real DOCX was refreshed. A subsequent unmodified CLI run reused the confirmed render without changing either DOCX, PPTX or PNG.
- The 2400 × 1200 previews differed only in the right chart: pixel difference bounding box `(1484,324,2193,932)`. This is not native PowerPoint visual acceptance. The chart edit itself never invokes a renderer or changes Word; inspecting a changed scientific conclusion is an author's task.

**Repeat the source, package and read-only linked-audit checks:**

```sh
python -m pytest -q scientific-ppt-illustration/tests/test_chart_source_refresh.py
```

Coverage includes stale sources, a workbook/cache mismatch, the wrong column with identical values, duplicate or shared bindings, a locked frame and a protected worksheet, stale/duplicate reports, protected other columns, fixed-axis clipping, contradictory requests, existing output and successive edits. Only plain issued `source_columns` XY panels and finite numeric measurements are accepted; no imported Origin project, formulas, scientific inference, arbitrary legacy chart, desktop Office or live link is claimed.

## Visual check: unchanged values need not keep the same position

On `256fcf7fe69b2d79a8c1adb824c8f97e4974c2f1`, the CLI said “other series, styles and unrelated parts stay unchanged” and the receipt asked to review only the selected curve. That was true of the other series' **data**, not its rendered position.

Two new one-panel decks used the same two synthetic series: `Control=[7,7,7,7]` and `Signal=[14,12,18,16]` at X=0,1,2,3. The unified CLI issued each deck, then revised only the second Signal observation from 12 to 120. Both decks had the same fixed X range. LibreOfficeDev 26.8.0.0.alpha0 rendered the actual PPTX files to PDF; Poppler 26.05.0 rasterized at 144 dpi (1021 × 613 px).

| Saved Y settings | Printed ticks, before → after | Unchanged Control line at x=510 px, before → after |
|---|---|---|
| 0–150, step 25 | 0…150 by 25 → identical | rows 462–464 → identical |
| No min, max or major unit | 0…20 by 2 → 0…140 by 20 | rows 340–342 → 461–463 (121 px down) |

PDF text and vector coordinates independently corroborated the raster check. In both PPTX files all chart XML except the one Y cache leaf was unchanged, including both axes, styles and the entire Control series. In the embedded workbooks, only C3 changed; in slide XML, only the source digest changed. Both original CSVs and both original decks were preserved.

The revised receipt records the **saved** Y limits (null for automatic; no guessed displayed bounds). The review prompt now asks for the rendered ticks and all curves before re-registering to Word. Replaying both revisions on the identical inputs produced byte-identical output decks and identical pixels to the baseline. This is a reporting change, not a new gate or an axis edit. For each case, a separate read-only registry inspection flagged the same panel and the two registered drawings; the main/SI DOCX files still contained the original preview bytes. There was no Word re-registration, document update, native PowerPoint/Origin session, or universal claim about other renderers' scale choices.
