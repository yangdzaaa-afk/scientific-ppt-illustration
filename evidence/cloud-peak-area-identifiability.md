# Peak-fit handoff: do not publish independent areas without independent sampled responses

**Frozen baseline:** `da701aa203c9e758ebbd31902154183d7b9f869b`. The synthetic file (SHA-256 `94252a9c69f45c0c6a3ed5eeb209e215adf5dd678e1f479e9131b9b0e2af70a6`) contains a Gaussian envelope of integrated model area 80 on 101 descending binding-energy samples, with a positive-declared uncertainty column. It is not a measured XPS spectrum or an assignment of a chemical state. Two user-specified Gaussian components have identical fixed centres and widths, and independent bounded areas. Their columns are exactly the same unit-area response: on these points the model depends on `A+B`, never on `A−B`.

Changing only the two starting area guesses produced two actual successful old CLI handoffs:

| Initial A / B | Reported A / B | Numerical Jacobian rank | RMS residual |
|---|---|---:|---:|
| 8 / 24 | 34.285714 / 45.714286 | 2 / 2 | 2.82 × 10⁻¹⁵ |
| 48 / 6 | 57.260274 / 22.739726 | 2 / 2 | 2.52 × 10⁻¹⁵ |

The residual and total envelope agreed, but the claimed rank and deduced component curves were not defensible: the correct area-response rank is **1 / 2**. Finite differences of the total prediction introduced a spurious second direction. Each old job also reported a reduced chi-square without warning.

**Resolution:** preserve the selected model, sampled points, background, bounds, starting values, loss and solver. Evaluate unit-area profiles on the same points; propagate the derivatives of the explicitly specified affine area ties (including chains and satellite peaks), and subtract the dimension of the jointly fitted background subspace at a shared numerical rank tolerance. Known positive per-row standard deviations do not supply a missing independent response. Column scaling is numerical conditioning, not a user-decided peak-separation or instrument threshold. With fixed shapes this check precedes optimization; with allowed shape changes it is performed at the fitted shapes so equal starting shapes are not themselves evidence of degeneracy. A missing independent area direction refuses the quantitative component handoff; it does not silently merge peaks, select a new window, invent a proportion, or publish an arbitrary split as a chemical finding. A bound alone is not independent spectral evidence. Fixed and explicitly tied areas are not counted as independent measurements.

**Real action controls.** Three negative runs produced no partial analysis or figure request: the two guesses above, and three differently named/modelled components (Gaussian, Lorentzian, and their declared mixture) with only two independent responses. Five positive runs covered same centre with distinguishable widths; a user-imposed ratio; a fixed area; two otherwise coincident peaks distinguished by a multi-step tied satellite with additive offsets; and equal starting centres allowed to converge to distinct fitted shapes. All saved observed, baseline, fitted, component-with-baseline, and residual columns were checked against an independent closed-form curve on every source row, using the real portable Origin XY binder. Exact fits do not prove experimental resolving power, global optimizer uniqueness, or chemical identities. The successful report separately labels area rank, column conditioning, and the scope of the solver's local rank diagnostic.

```sh
cd scientific-ppt-illustration
python scripts/scientific_ppt.py --request '按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin' \
  --source path/to/jobs.json --execute --output new-analysis-directory --brief
python -m pytest -q tests/test_peak_area_identifiability.py tests/test_origin_advanced.py \
  tests/test_origin_research.py tests/test_origin_special.py tests/test_analysis_jobs_handoff.py \
  tests/test_analysis_text_projection.py tests/test_quantitative_signals.py
```

90 related tests passed, including Voigt, split Gaussian, robust loss, joint background, weak-but-nonzero separation, and refusal of a partial multi-job package. Verification covers numerical output and portable CSV/Origin binding requests only. No native Origin, OPJU/PPTX editing, paper, or external host was used.

Independent integration on `b1a1645`: all eight frozen real CLI inputs reran; standalone checker confirmed both old arbitrary split solutions, three no-output rank-deficient refusals, and 101-row observed/fit/peak/residual bindings for five valid controls with source and derived hashes.
