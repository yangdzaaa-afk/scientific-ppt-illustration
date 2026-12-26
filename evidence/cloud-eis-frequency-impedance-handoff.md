# Scientific units from impedance data to the portable Origin handoff

**Baseline** `05fa8b99c6a6449831d7b54dd9f7bc13278e29f4`. The synthetic CSV (SHA-256 `7b7cdf7e2e223bdbff4ece8279bc13b677c0d77a958f5c667c9ed51d31c18ae3`) has 49 descending frequencies explicitly labelled **kHz**, real and signed-convention imaginary response in Ω, and source-to-job column aliases. The Chinese unified analysis-only command succeeded on the old code; at a complex RMSE below 10⁻¹⁴ Ω it still reported **0.22 F** instead of **0.00022 F** and sent kHz-valued X coordinates to an axis marked Hz. Good fit quality did not verify physical units. Independently the old DRT put a relaxation-density maximum at **16.2612 s** for the same data; that time-axis scale was also 1000× wrong.

**Shared fix, two consumers.** For the declared `eis_fit` RC/CPE and `drt` algorithms only, resolve the three source columns independently, convert frequency to Hz and real/imaginary channels to Ω before fitting or deriving plot columns. Preserve the declared imaginary-sign convention, original row order and immutable input. Use bound original CSV headers (not projected aliases), explicitly selected XLSX headers or per-job unit declarations. Conflicts, unsupported dimensions, angular frequency, area-normalized impedance, and inconsistent output units are not guessed. Positional XLSX without source-unit evidence requires an explicit declaration. Unannotated legacy *named* inputs retain their documented SI convention, explicitly distinguished from measured unit evidence in the report. No frequency- or impedance-magnitude heuristic, inferred cell area, background subtraction or new circuit model.

**What was actually checked.**

- The analytical RC control uses `u=2π f Rct C`, `Re=Rs + Rct/(1+u²)`, `−Im=Rct u/(1+u²)`, with Rs=6 Ω, Rct=72 Ω and C=220 µF. The original labelled kHz input and a separate physical-equivalent Hz export now return the same parameters. DRT returns **0.0162612 s** for both files; compare to the analytic single-RC time **0.01584 s**, allowing finite relaxation-grid resolution. No claim of inversion uniqueness.
- A separate CPE source supplied as an XLSX positional selection with an explicit header row uses MHz, MΩ, µΩ and signed Im, and recovers Rs=6 Ω, Rct=72 Ω, Q=0.00032 S·s^α, α=0.81. Tests cover case-sensitive m/M, magnitude conversion, duplicate/inconsistent declarations, a missing positional unit declaration and refusals that publish no partial table.
- Read every delivered observed/fit XY selection, two residual channels, and corresponding frequency coordinates using actual editable-column bindings. A deliberately perturbed datum creates **nonzero** residuals: the fitted curve must use its own real-coordinate column, not the observed curve's X. All handoff input/output hashes verified. Only the existing numerical model and portable Origin **figure request and CSV workbooks-to-be** were exercised; no OPJU/PPTX or Origin process was created, and no native Origin GUI / workbook / OLE claim is made.

**Reproduce:** from `scientific-ppt-illustration/`,
```sh
python scripts/scientific_ppt.py --request '按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin' \
  --source path/to/jobs.json --execute --output new-derived-directory --brief
python -m pytest -q tests/test_eis_source_units.py tests/test_origin_advanced.py tests/test_origin_special.py \
  tests/test_quantitative_signals.py tests/test_analysis_jobs_handoff.py tests/test_analysis_text_projection.py \
  tests/test_rrde_unit_evidence.py
```

119 passed. The separate evidence bundle includes the raw inputs, exact legacy and corrected CLI receipts, scientific report, all numerical plot inputs/handoffs, source and output hashes, and a standalone checker using closed-form impedances rather than importing the Skill fitting code.

Independent integration on `8fb9687`: reproduced all seven frozen CLI inputs, checked 49 rows each for five successful datasets using analytic RC/CPE and independently verified plotted values, preserved input digests, and both unit conflicts refused without output.
