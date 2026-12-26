# Flat ruled-plane reference: authoring effort and actual cloud render

Base a42d050. Two newly authored 432×320 raster controls, independent of the earlier apparatus: nine nonuniformly spaced oblique slats, and another skew plane with seven lower and five differently colored crossing bands. No outside assets, scientific data or source geometry in the measurement CLI. One reviewer was given only the PNGs and program checkout (separate instructions, not an OS isolation claim). Both a pinned four-corner and an isolated-outline declaration were tested through the actual unified PNG + reviewed plan build. The isolated variant reuses the existing visible-polygon contour fitter; the source-only unified request still asks for a reviewed plan instead of silently writing a deck.

| Evidence | Slats | Two-ink grid |
|---|---:|---:|
| Existing visible-polygons candidates / nonpaper coverage (not objects or fidelity) | 3 / 28.9% | 0 / 0% |
| Independent ordinary native plan, visibly clipped, compact JSON bytes | 3,237 | 11,141 |
| Reviewed four-corner declaration, compact bytes | 230 | 246 |
| Single-island declaration (source hash, ID, ground/ink roles; no corners), compact bytes | 183 | 199 |
| Automatically expanded source-bound plan, compact bytes, isolated variant | 3,833 | 11,798 |
| Editable leaves / groups / media | 10 / 2 / 0 | 13 / 3 / 0 |
| Mean per-channel RGB error on non-white union, 0–255, actual PPTX → LibreOffice PDF → 432×320 | 0.694 | 0.989 |
| Saved test recolor: changed rendered pixels outside its visible paths + 4 px AA margin | 0 / 1,735 | 0 / 1,822 |

Independent baseline used three case-side helpers (47 lines to fit/assign edge and paint; 60 to measure bands and emit ordinary paths; 30 to partition strictly visible surfaces). For these isolated samples the shared helper can replace all geometry calculations from the same assigned pigments. An agent must still inspect the source, approve what the colors represent, check the measured corners and the named overlay, review all other content, and compare the actual render. This is reduced **author input**, not a smaller generated plan, metered token saving, benchmark of real-time human speed, or an automatic whole 3-D scene reconstruction.

Each crossing was checked against visible pigment. The lower band stays one editable leaf, with six disjoint visible pieces; changing its fill changes no crossings or other XML. In the paired negative controls, an empty flat panel, unknown occluder, erased lower segment, inconsistent overpaint and indistinguishable cross colors did not produce geometry. A patch with unrelated content outside could yield its local group only, not a whole-page plan. The separate native-file and Office UI/end-to-end fidelity boundaries remain; no Windows/PowerPoint acceptance claim.
