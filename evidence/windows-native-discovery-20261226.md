# Windows installation and native editing checks, 2026-12-26

These are bounded acceptance observations for the three installed directories at
`c31f1d2179ceac8a132e83bea842f339029c7256` (implementation `6596776101247fb536517d39602cbe5e98de9798`).
The baseline was `84bf158180e4700e91d25a221ae570d0e0de769b`. Earlier cloud test totals are excluded.
The publication workflow checks generated documentation only. A targeted Windows selection passed 31 cases covering host guards, XANES and joint Word review. The package test passed separately.

## Packaging and discovery

The package builder selected 1,555 files, including both sibling entry points.
A temporary ZIP was checked and discarded. Negative tests exercised an older main-only install,
changed files, untracked extras and an occupied archive path.
Use `python tools/skill_bundle.py --check ~/.codex/skills` from this release.

Three new Windows Desktop sessions (26.1218.6710.0, gpt-6.1-sol high) received ordinary requests
in independent research directories. Prompts gave no skill name or command. The host recorded
shell commands and elapsed turn time. Returned bytes below are visible UTF-8 command output,
including truncated results. They do not measure disk I/O or tokens.

| Task | Commands | Turn seconds | Visible output bytes | Truncated outputs |
| --- | ---: | ---: | ---: | ---: |
| Word and SI | 23 | 278.694 | 222102 | 6 |
| Origin XANES | 33 | 279.669 | 244327 | 4 |
| Word/SI and XANES to PowerPoint | 56 | 842.660 | 419600 | 9 |

- Word read the Word shortcut and the primary SKILL.md. A long compound request stopped for missing stage bindings. A narrower joint request ran manuscript_format with journal review. The lint SHA matched the delivered main file, original fields survived formatting, and SI was byte-identical. Four same-number wrong object types and four missing targets were confirmed. No Word host or field refresh was requested. Revert the final inherited styling using the preserved original.
- Origin read the spectrum shortcut and primary skill. The first analysis wording misrouted to source inspection. The successful steps were xanes_report and scientific_data_plot. A private Origin session reopened the native group, changed the palette, verified legend updates after column renaming and restored the delivered state.
- The combined task used the Word shortcut and manuscript_lint. The attempt to combine a read-only audit output with deck creation was refused. The session calculated crossings separately and built a native PowerPoint report outside the unified executor. Its five crossings matched the installed xanes_report audit exactly. It retained both rising crossings and the falling crossing of Ox. scan 1. Only treat 0.5 as half-height when the absorption edge step is normalized to 0–1.
- Successful delivery required retries. Word and Origin command counts increased versus prior trials. There is no demonstrated end-to-end token reduction.

## Scope of the performance result

With 401 alternating observations for each of three spectra, the Windows process returned 82,670 bytes for the full report and 2,836 with a new audit file and brief output. All 1,200 crossings and the source fingerprint matched. Process read counters were 5,568,799 bytes in 344 operations versus 5,571,031 in 346. Elapsed times after importing the entry point were 157.44 and 142.18 ms in one pair of runs. The measurable improvement is output size. The public three-spectrum report used 5,589,126 read bytes and 140.47 ms. Additional tests rejected XPS binding energies, detector counts in trailing units and duplicate or ambiguous sample assignments.

## Private PowerPoint lifecycle

Closing the presentation alone left type information and IDispatch alive. Releasing the hidden host wrapper before its last dispatch reference, after PID, handle, document and protected-view checks, eliminated 0x80010108 in two private PowerPoint 16.0 style-render tests. Both passed with Python fault diagnostics enabled. Earlier controls with explicit Quit, delayed release, raw invocation or an MTA still logged the disconnect.

Keep all Slide, Shape, Table, Chart and Presentation references inside a function that returns plain values before leaving the session. A retained Table and closed Presentation left nine interfaces versus three at entry. The process timed out after 30 seconds, even in a separate explicit-Quit control. No process was killed. Releasing the child objects before leaving the session fixed the report verification. This is still a caller lifetime requirement.

The final report passed save, close and reopen checks for title text, two table cells and series color. It has two native tables, an XY chart, an embedded workbook and no slide pictures. All 270 observations per series were compared. Excel editing and external refresh were not tested. The complete process snapshot changed because a separate private timeout-control process exited. Visible windows and existing Word and Origin windows were unchanged.

## Public holdouts

These local trials used reviewed original SVG structure plus Inkscape and native PowerPoint. The strict SVG and PNG-only routes rejected the inputs. No automatic scientific reconstruction is claimed. Foreground IoU is measured at the source preview dimensions with minimum RGB channel below 240. It does not establish scientific correctness.

- [Pem.fuelcell2.svg by Moshmm82](https://commons.wikimedia.org/wiki/File:Pem.fuelcell2.svg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). A single EMF failed to ungroup. Splitting by source layers and converting all possible groups produced black transparency artifacts (IoU 0.8682). Keeping 11 vector picture layers and 85 native shapes in five groups raised IoU to 0.9941. A catalyst group moved 4 pt and retained the edit after reopening. This is hybrid. Lettering remains outlines or vector artwork. The local layered adaptation uses the same license.
- [PEM fuelcell.svg by Jafet](https://commons.wikimedia.org/wiki/File:PEM_fuelcell.svg), public domain. The first import made 810 shapes with no editable text. Rebuilding the 51 original text spans as editable text and grouping the apparatus produced 118 shapes, 12 groups and no pictures. Title and 3 pt group edits survived reopening. Foreground IoU increased from 0.5523 to 0.6727. Font metrics, gradients and fine edges still differ. Visual fidelity remains under review.

No manuscript, data, binary deck, private path or window snapshot is included here.
