# Excel percentage basis in the read-only main/SI scientific audit

**Frozen repro.** Base `eb0b3d0daa4ed38cef83cae11bc1e0099ee947a6`. Workbook SHA-256 `dc3f595aa01a4107286acf5339595457131dd1434e84079d46da1df79c1cff11`: the source counts are 21 and 50, the stored C2 numeric value is 0.42, C2 uses built-in Excel number format 10 (`0.00%`), and its unit header is `Selectivity (%)`. The exact fraction is 21/50, or **42%**, not 0.42%. [Microsoft's percentage-format specification](https://support.microsoft.com/en-us/excel/format-numbers-as-percentages-in-excel) distinguishes stored decimal values from their displayed percentage scale.

Both original unified Chinese audits ran successfully as read-only actions, but **the quantity verdict was reversed**: both correct Word observations (42.00% in main prose and the SI table) were marked different; both incorrect observations (0.42%) were marked found. This is not a Word styling or REF-pointer issue. Other unrelated review findings are not suppressed.

**Fix.** At the selected Excel scalar reference only, bind the stored numeric value, the static numeric format and the declared physical unit. For an active, supported percentage number format, apply 100 exactly once when the reference unit is percent, or keep the stored fraction when that unit is `fraction`. Keep the unrounded source, format code, selected numeric section and interpreted reference value in the result. Ordinary numbers declared in percentage points and literal escaped/quoted percent signs do not scale by 100. No magnitude heuristic or invented rounding tolerance. Where the number format conflicts with the declared dimension, or inherited/conditional/scaled formatting is unresolved, the reference needs review instead of silently certifying a value. Simple signed/zero format sections and colour-only rules are distinguished from numeric formatting changes. This is not a complete Excel format/differential-style renderer. It reads only stored numbers or existing formula caches; it does not evaluate, refresh, or attest to the freshness of any formula.

**Data check.** The same frozen C2 and the same two documents now produce `found` for 42% and `different` for 0.42% at both locations. The ten actual CLI controls also cover ordinary percentage-point numbers, fraction declarations, literal %, cached and uncached formulas, precision beyond visible decimal places, a relevant conditional number-format rule, and a percentage style conflicting with mV. Five quantity records agreed and five required review. The full audit action succeeding means the report exists, not that the paper passed. Where applicable the independent checker decodes worksheet `v` and `f`, the cell's style index/number-format ID, and Word paragraphs/table cells. Input hashes before/after and report SHA identities match. Main documents contain a separate native REF, OMML and another author's revision; no document, cache or package member was changed. No research outcome was inferred.

```sh
cd scientific-ppt-illustration
python scripts/scientific_ppt.py --request '把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值' \
  --source path/to/manifest.json --execute
python -m pytest -q tests/test_workbook_percentage_review.py tests/test_scientific_review.py tests/test_research_roadmap.py \
  tests/test_entry_gaps_round2.py::test_manuscript_review_runs_a_cross_file_manifest \
  tests/test_entry_gaps_round2.py::test_manuscript_review_accepts_a_previous_report \
  tests/test_paper_series.py::test_existing_origin_data_revision_pins_sources_and_lists_word_claims
```

50 relevant tests passed. The independent evidence archive contains the original and revised CLI receipts, retained synthetic DOCX/XLSX and specifications, and a standard-library-only saved-file checker. No Word, Excel or Origin desktop validation is claimed.

Independent integration on `4b203ec`: ten exact joined manuscript-review CLI controls replayed; the standalone OOXML/style and scalar checker confirmed both original reversed decisions, five agreements and five review cases, all source hashes and saved formula/Word object preservation.
