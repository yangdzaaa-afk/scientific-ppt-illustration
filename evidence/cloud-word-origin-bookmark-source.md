# Verify the editable Word copy, not just its caption and PowerPoint source

Baseline `d53f0bb64974704db95de7bb93bf47677db9b8e6`. Frozen input: two repository gallery decks (`docs/gallery/output/{xas,electro}/figure.pptx`), their genuine saved CFB Origin projects, EMFs and standalone OPJUs, in synthetic DOCX main/SI wrappers. Each manuscript contains two editable objects, a native SEQ caption for each, and REF; both documents deliberately reuse bookmark names. This is not native Word/Origin validation.

Registered both figures and manuscripts through `paper_series.py register`, then ran the existing read-only unified command:

```sh
python scripts/scientific_ppt.py --execute --brief --request '合并系列绑定、Word 版本和 PPT 版本的论文级审计' --source case/audit.json
```

The old joint binding check independently found the correct PPT panel and Word Figure number, yet all 16 cases returned `no_findings`. The following had actual, not simulated, mismatched saved relationships/CFB streams:

| Selected Word scope | Saved editable project | Visible EMF | New result |
|---|---|---|---|
| Main XANES bookmark; only OLE rId redirected | edge `da3b5ec52239…`, not XANES `c1db51a93fc3…` | original XANES `fa381c9e4967…`, with “Reduced”, 8950–9050 labels | Only this main object: contents different, preview equal |
| Same scope; only preview rId redirected | original XANES | edge `dc1e25fd6b67…`, labels 8978–8988 | Only this main object: contents equal, EMF different |
| SI gas/background projects exchanged | both genuine compound project copies exchanged | unchanged gas “Current (mA)” and background “Current (µA)” pictures | Both affected SI bindings require review; neither main binding does |

The verifier independently follows each PPT and Word internal relationship, reads CFB via olefile and actual EMF text records; it calls no skill comparators. Repackaging, renumbered rIds/relocated identical payload and unrelated embedded parts do not by themselves change this evidence. A different, header-recognized PNG/JPEG/WMF may have the same saved project but is **not** compared visually with the EMF. Corrupt, missing, external, ambiguous/managed slots or wrong OLE/preview shape identity are unverified, not evidence that numeric data changed.

**Author scope:** check only an explicitly joint Origin panel/Word numbered bookmark. A caption-only bookmark does not select its nearest artwork. Use an optional, independent `origin_bookmark` on the same document to select the actual editable copy, or enclose the single object and its numbered field in one bookmark. If a previously observed copy disappears, retain the review signal instead of downgrading to a caption-only pass. Old snapshots with no Word copy observation supply no such historical proof. This checks corresponding saved project and EMF bytes, not standalone OPJU-to-clipboard equivalence, plots' numerical truth, VML crop/transforms, arbitrary Word stories, conditional display, or live Origin activation. No document rewrite, external lookup, field refresh or revision acceptance; the separate, standalone Word-before/after comparison is not replaced by the joint binding check.

Replay bundle: `run.py CHECKOUT EMPTY --verify` for 16 real combined audits, `oracle.py EMPTY --verify` for saved OOXML/CFB proof, `controls.py CHECKOUT EMPTY2` for 12 additional actual cases (two explicitly separated bookmarks, main/SI counterpart, prior disappearance/old-caption-only, complex field, damaged SEQ, deleted/wrong/missing scopes, no whole-document guessing), `display.py` for saved EMF labels. All source hashes rechecked. A single main-story read resolves each requested scope and reuses the bounded OPC evidence reader; no new runtime dependency or installed desktop application.
