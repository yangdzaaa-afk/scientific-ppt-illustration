# Bind literal Word revision decisions to the stored scientific script

Baseline `aa0763f9926578ceb0d55c9caaf9e065d0dfed7d`. Independent source: frozen native DOCX SHA-256 `6219ed71c256052f03b51c444e702c0e3577cbba4d523fa1b09a2bbb8f274470`. The insertion contains two w:t runs (“CO”, “2”), with the last run explicitly **superscript**. The deleted text is “carbon oxide”. The Chinese request specifically asks to accept *subscript*: `只接受 Word 中把“carbon oxide”改为“CO₂”的这处文字修订。` On the baseline CLI the request succeeded and produced a DOCX still containing CO² (SHA-256 `13e6e4e0dc524046c9d317c93c30c63e741fd5b903f96ab09780aa206af65efc`). In the corrected build it returns `needs_input`, without an output file. It neither accepts this wrong substitution nor rewrites it to turn it into a correct one.

**Identity.** Both deleted and inserted literals are compared character-by-character as (glyph, ordinary/subscript/superscript). Plain digits are not substitutes for indices. Native Word baseline formatting and single Unicode script encodings can represent the same literal; existing braced script notation is interpreted only in the user's quote, not in document text. The original representation in the file is retained. Adjacent runs can split a scientific label at any character. Compare explicit Word run properties and supported document defaults, paragraph/character styles and based-on chains; incompatible saved style variants, nonzero manual positioning, hidden runs, conditional formats, double encoding, missing styles and ambiguous revision pairs are not proof. The old identity, source, uniqueness, paragraph, original author/time, field/other-revision and no-overwrite checks still apply. Creation of a new quoted edit also verifies the old span's scientific baseline.

**Positive/negative controls.** Actual Chinese CLI runs keep the chemically different forms CO2 / CO₂ / CO² distinct, allow Unicode or native subscripts and a mixed native sulfate subscript/charge superscript, and refuse a wrong charge position. The source hash is checked on every run. For each of six accepted/rejected positive CLI cases, compare the full resulting document XML with a separately built expectation: remove only the two target wrappers and retain exactly the original run nodes on the chosen side. REF field instructions/cache, OMML, another author's tracked insertion, and all other content must remain untouched. Every package member except the document and permitted core metadata is byte-identical. Four negative CLI cases produce no file; 42 focused tests exercise additional style conflicts, protected content, homographs and round-trip creation. These are OOXML checks, not Word desktop rendering or field refresh.

```sh
cd scientific-ppt-illustration
python -m pytest -q tests/test_word_literal_script_identity.py tests/test_scoped_word_author_revision.py \
  tests/test_word_revisions.py tests/test_linked_word_revisions.py
```

**Result:** 78 passed. Scope is ordinary, simple, source-bound body text revisions—not an equation editor, complete Word style engine, arbitrary document search, or a change to the independent REF auditing workflow.

Independent integration on `2fe99b2`: all ten frozen Chinese CLI decisions replayed and the standalone full-document/package XML checker passed against the newly generated six candidates and four rejected controls.
