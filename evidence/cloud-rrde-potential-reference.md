# RRDE: preserve the potential coordinate, not just the two current channels

Base: `231bd073ce3fcd0aae4800a09a84016c7f0f930a`. The deployed current-sign/unit contract already covered the disk, ring and collection efficiency. It did not bind the **horizontal** coordinate: the same input headed `Potential (mV vs Ag/AgCl)` was published as both `Potential (V vs Ag/AgCl)` and `Potential (V vs RHE)`, with unchanged X values of 180, 127.5, 90, 127.5, 220 in both the electron-transfer and peroxide panels. The first label is 1000× out of scale; the second also changes the electrode reference without calibration. Both old Chinese unified CLI runs reported success. Original CSV SHA-256: `5736b47d5a796c0f07d542e79d44ff5fcab37763f7859bc007e5279057820920`.

**Corrected behavior.** Bind native coordinate units and the literal electrode identity/qualification to the selected original column or the investigator's explicit per-job declaration. The same-reference example now writes **0.18, 0.1275, 0.09, 0.1275, 0.22** V to both real Origin XY preparation paths. Different Ag/AgCl fill conditions, SHE vs NHE, Ag/AgCl vs RHE, conflicting declarations, non-voltage quantities or unsupported calibration requests cannot silently change labels or points. CSV aliases do not establish source units. When an XLSX header row and column positions were explicitly designated, use those actual headers for potential *and* existing disk/ring checks. Bare column IDs may intentionally have already been prepared for the requested axes: retain that legacy pass-through, recording that the source unit/reference was **not independently evidenced**. No default electrode offset, pH or temperature correction; no changes to the ORR model, data ordering, original files, or user-authored axis titles.

**Verification.** Synthetic scan with one repeated voltage and a reversed sweep direction, mixed mA/µA channels, zero ring current and collection 0.25. For every actual exported row and both requested XY series, an independent rational oracle compared electrode-coordinate scaling and `n=4|Id|/(|Id|+|Ir|/N)`, `H₂O₂%=200(|Ir|/N)/(|Id|+|Ir|/N)`. Four of seven final CLI controls (same reference; qualified XLSX; explicitly declared unlabeled source; legacy declared axis) produced valid bundles; three conflicts produced no directory. Data-bound worksheet/curve requests and saved checksums were checked, not just the printed numbers. Existing non-potential/undecorated coordinates were not silently converted. Electrode matching is bounded; complex/unknown declarations may need clarification. Matching labels do not certify the electrode in a real instrument.

```sh
cd scientific-ppt-illustration
python scripts/scientific_ppt.py --request '按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin' \
  --source path/to/same.json --execute --output new-derived-folder --brief
python -m pytest -q tests/test_rrde_potential_identity.py tests/test_rrde_unit_evidence.py tests/test_eis_source_units.py \
  tests/test_quantitative_signals.py tests/test_analysis_jobs_handoff.py tests/test_analysis_text_projection.py \
  tests/test_origin_operando.py tests/test_origin_extended.py
```

**Result:** 200 passed. The independent evidence package includes original and revised CLI receipts, raw CSV/XLSX, portable plot requests and tables, hashes, and a standalone archive verifier. No Origin/Office desktop, OPJU, PPTX, laboratory data or host rendering was used.

Independent integration on `83b117a`: all seven real Chinese CLI requests replayed; standalone rational checker independently verified both panel X/Y coordinates, duplicate and reverse-sweep input order, source and derived digests for the four accepted controls, and three rejections without output.
