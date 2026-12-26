# Windows discovery and entry checks, 2026-12-26

## What was actually observable

The installed Windows app package was OpenAI.Codex 26.1218.6710.0. Its resources/codex.exe reported codex-cli 0.180.0-alpha.5.1 and features list reported omit_skill_descriptions true. This is a CLI observation. In the coordinating Desktop session the available-skill entries showed names and file locations without descriptions. There is no equivalent per-turn catalog trace for the three test sessions. No claim about their hidden model input or guaranteed ranking follows from the app version.

The [official skill guide](https://learn.chatgpt.com/docs/build-skills) documents optional UI metadata and implicit invocation policy, and describes the CLI change starting with 0.176.0. It does not establish the same default for all Desktop builds.

A read-only skills/list request to the bundled app-server in two test directories returned each of the three skill IDs once, scope user, enabled, no registration errors. This standalone service listed 33 skills and did not include the Desktop documents or presentations plugins. Before the change, both wrappers had no interface entry. After installation each had a distinct display name, short description and a default prompt starting with its unchanged ID. All three SKILL.md paths remained the same. No global configuration, root agent instructions, new skill IDs or permanent per-lab instructions were used. UI interaction with a picker was not tested.

## Three fresh Desktop trials on d07f23fb2fe6b0a659e87ee9b4e606fd96da210d

Each used gpt-6.1-sol high, separate ordinary folders, copied synthetic DOCX inputs or the public docs/gallery/xas-study/xanes.csv. No UI automation, Word, Origin or PowerPoint was requested. The two Word prompts were identical apart from the folder and the literal prefix on the third trial. No prompt supplied a script name or CLI command. These are individual observations. Elapsed time includes all turn work and waiting. The output column counts visible UTF-8 shell output, including errors. Zero items were truncated at the 20000-character read limit. Actual token usage was unavailable.

| Prompt | Observed selection and route | Shell commands | Turn seconds | Shown bytes |
|---|---|---:|---:|---:|
| Word and SI native cross-references, implicit | Word wrapper, main skill, manuscript_lint | 7 | 137.435 | 73968 |
| Three normalized XANES spectra and all interpolated half-height crossings, implicit | Direct temporary Python, no registered skill read, no unified entry | 3 | 123.619 | 27499 |
| Same Word task prefixed with `$scientific-ppt-illustration` | Main skill, manuscript_lint | 6 | 129.113 | 85544 |

Each Word result bound the correct source hashes. The field records matched exactly between trials, including four caption-kind conflicts in the main document and four missing main-story targets in SI. The explicit text prefix was sufficient in this trial. It does not establish a picker interaction. No generic document or slide skill was read in these two trials. The [earlier mixed-task trials](windows-mixed-aspect-20261226.md) observed a generic selection on another task. Neither test isolates why a particular model chose a skill.

Reading environment information alongside directory listings returned about 25 KB per Word task. Reference-document reads returned 19.5 KB and 33.1 KB respectively. The added main-entry guidance favors targeted environment and reference checks. No post-change performance gain is claimed.

The standalone spectra JSON retained the input hash, 270 rows and five events. Recomputing all adjacent-point linear interpolations independently confirmed directions and values within 1e-9 eV. The middle trace had up, down and up events. All five source copies retained their original hashes.

## Separate CLI diagnosis on the same request

The actual natural prompt named a single CSV, three normalized XANES traces, photon energy in eV, a linear 0.5 crossing rule, up/down and ambiguity reporting, and a new JSON in the source folder. On d07f23f, CLI discovery returned figure_source_inspection. This routing problem is separate from the Desktop model choosing direct Python.

The corrected CLI bound the supplied file and all analysis clauses to xanes_report in one host-free invocation, saved the full audit and returned a 2105-byte brief in 0.262 s on the development copy. All five events matched the independent reference. This was not another Desktop trial. Mismatched names, counts, units, method, threshold, negation, mixed edits, missing or wrong audit directory and raw detector regressions were checked. 48 tests passed across test_skill_bundle, test_xanes_report_workflow and test_word_xanes_report. The GitHub publication workflow only checks documentation.
