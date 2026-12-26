# Read-only workbook → manuscript/SI: a hidden mathematical operand is not a visible one

Base `b7730e86af17fa2ea18dc8d8deadf89076b74022`. Synthetic cubic scale control, no paper or native desktop host. Both drafts state the exact linear retention 0.25; the workbook contains initial/final lengths 4 and 1 and volumes 64 and 1. Independent rational arithmetic gives (1/4)³=1/64, whereas (1/8)²=1/64. The selected equation is expected to show the cube root of 1/64. Positive manuscript SHA-256 `c93f521714313d2a794fa840bcca375ef346e5a8a6475e7ffd391c4943db2b2f`; hidden-degree source `066a0a963ae0565cd7c223741625f1d2e112a24fb34666b2b13833ee67c23e41`.

```sh
python scripts/scientific_ppt.py --request '把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值' --source inputs/hidden.json --execute
```

The old reader compared the stored operator tree but dropped `m:radPr/m:degHide`; it reported both Word text/table values **and the equation** as found, without any review, despite a reader facing an unindexed square root. The same failure occurred on a nonempty hidden lower bound in an explicitly bounded sum. In contrast, LibreOffice headless export of the two unmodified DOCXs produced different MathML `mroot` / `msqrt` operators; the two sum controls yielded `munderover` / `mover`. These are independent auxiliary imports, not native Word rendering.

The fix keeps the numeric matches and original expression signature, separately recording nonempty hidden operands and the responsible operator/property. Ambiguous/malformed settings report unverified instead of inferring a degree or bound; it does not substitute numbers for missing limits. The scope is these three existing math argument visibility settings, **not** a full Word rendering or algebraic equivalence engine. An absent switch is off; present without a value is on ([Microsoft/ISO semantics](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.math.hidedegree?view=openxml-3.0.1)). Normal empty omitted limits and ordinary run styling are unaffected.

Four baseline CLI reports and nine patched CLI reports; nine repeated in fresh subprocesses with independently read DOCX/XLSX/MathML and exact source hashes. Three displayed controls matched, four true hidden-operand contradictions were distinguished from two uncertain malformed cases. All scalar observations matched independently. 83 relevant tests passed: `test_word_math_argument_visibility`, `test_scientific_review`, `test_word_scientific_objects`, `test_workbook_percentage_review`. Existing REF bookmark, collaborator insertion, sheets and all originals remained unchanged.

Independent integration on `482f785`: replayed nine original combined-audit CLI inputs through the independent OOXML/workbook/MathML oracle; three visible positive controls, four hidden-operand contradictions and two unverified malformed settings, all numeric observations remain matched and all source digests unchanged.
