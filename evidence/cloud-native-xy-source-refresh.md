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
