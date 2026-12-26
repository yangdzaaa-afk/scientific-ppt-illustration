# One named series, all declared panels and its shared key

Baseline `0f3709392f98201f92c622c95293b6eaef0e6971`; Linux cloud only. This checks a scientific edit, not a new layout: a common legend stops being reliable if a plot's paint changes but its key or another panel doesn't.

**Before:** the two previously issued [line and scatter fixtures](cloud-scientific-figure-encoding.md) already had correct native marks, workbooks and shared keys. Changing a single chart in a saved copy did not update the other chart or key. The existing scoped shape editor and Origin project palette do not perform this Office chart operation. Three complete Chinese CLI requests with a native PPTX plus its matching reconstruction report were sent to generic style/reflow routes; all three rejected the extra source and produced no output.

**Source binding:** use a single existing one-slide native chart PPTX and its matched issuance report, in either order, with the user's explicit **all panels AND shared legend** scope. No original reference image, CSV re-entry or rebuild. Validate the received file pair, unique panel identities and table hashes, complete ordered series names (including actual referenced worksheet header cells), series marks and current paints, and the real shared key shapes/labels. Same visible text across unrelated donor charts is not evidence of common identity. Here the source's deliberate shared-legend contract and the explicit edit establish the **declared** group; this does not independently establish sample identity in the laboratory.

The new bundle retains the source reference/table identities and supplies a new `figure_sha256` with a matching `reconstruction.json`. A subsequent scoped edit can use the new pair. It refuses incomplete or stale pairs, a plot/key disagreement, a missing or duplicate name, RGB/dash combinations that collapse two identities, and dash changes on point/column/color-only keys. It will not guess a fix for an intentionally different panel; split the shared legend in a reviewed plan for that purpose. There is no background listener or live desktop synchronization.

## Frozen independent cases

Manifest SHA-256 `940fe377c4043431097f1b01d5adafffb817b356452770bf7cda9fc03c4373a5`. Original charts are synthetic. The two existing source PPTXs (SHA prefixes `78185d3d`, `56dbfbc8`) were passed directly without regenerating them. The third control has **different numeric X interpretations**, distinct data and different kinds: a time/signal XY line panel and a bin/count column panel. They deliberately share **only series colors**.

| Declared edit | Saved result | Source numeric readback |
|---|---|---|
| All panels + key, Rinsed: dash → dash-dot | Both Rinsed strokes and its key now dash-dot; both Untreated strokes still solid at the same dark RGB. | Two charts × 2 series × 8 irregular X/Y pairs. |
| All panels + key, Batch B: #80487C | Both circle fills and outlines plus the matching dot key changed. Batch A unchanged, no new connecting line. | Two charts × 2 series × 8 pairs. |
| All panels + key, Blend A: #684CAA | Only the corresponding line, columns and color-only swatch changed. Axes and chart types are still distinct. A request to set their common line pattern was rejected. | Two different tables × 2 series × 3 rows. |

The replay independently authored the **only authorized XML leaf changes on a copy of the original XML** and compared canonical trees of each modified part with the output. In all three cases exactly the slide and its two chart XML parts changed; every other package member, including both embedded XLSX, was byte-identical. Reopened chart caches and referenced workbook values also matched the original supplied numbers. A saved single-panel dash change fails against the old report; changing only the report's PPTX hash still fails the check of both plots against the key. A separate regression edits the workbook series name while retaining the chart label; that is refused too. Test cases cover line + marker, chained edits, missing/extra sources and copies that would overwrite an existing folder.

All three before/after pairs were rendered with Linux LibreOfficeDev 26.8, exported to PDF and inspected at 120 dpi. Only the intended visual identity changed; labels, units, other series and panel framing remained in place. This is supplementary viewing, not a PowerPoint/Origin host test or certification at every display/print size. Candidate status stays review-pending. The public [usage and limitations](../scientific-ppt-illustration/references/local-editing.md#shared-chart-series) include a replayable Chinese command.

Focused suites: `test_shared_chart_series_edit`, `test_reference_chart_figure`, `test_reference_anchor_move`, `test_edit_native`, `test_native_panel_grid`, `test_task_router`, `test_route_discovery`, `test_workflow_actions`. The separate reproducibility bundle contains both source and candidate pairs, before/after previews, frozen facts, CLI and test logs. No private paper or instrument data.

Result: **243 passed**, including 12 reported subtests (not summed), one external pytest plugin deprecation warning. The three recorded public CLI summaries were 1,376–1,385 bytes and took 0.84–1.42 seconds on this cloud run; not token measurements or a performance guarantee.

Independent integration on `486e5b7`: all three frozen source pairs replayed with exact authorized XML and unchanged workbook checks; stale/mixed-dash negatives rejected; 48 focused tests passed.
