# Blind apparatus windows: retain the *displayed* liquid colour and occlusion

Base bd91323. Two independent synthetic 480×340 reference images: matte electrode observation chamber with a rounded aperture, and a sight glass in a subtly shaded pipe assembly. No repository renderer was used to author the references; candidate authors saw PNG and request, not original SVG, parameters or predesignated verification probes. The four candidate PPTs were frozen before looking at the author's independent edit/refusal controls. This is task/context separation, not an OS security boundary.

Old unified raster handoff did not point to `optical_vessel`. Supplying its existing default optical recipe to the matte-page test was correctly stopped at the global gradient check. On the second, globally mixed page, the default could instead emit the decorative window despite local flatness. Its raw liquid-colour edit is **not** an edit of the final transparent composite.

| Cloud LibreOffice PDF, rendered at 480×340 after reopening the actual PPT | Electrode chamber | Pipe sight |
|---|---:|---:|
| Native leaves / groups / media | 60 / 15 / 0 | 59 / 17 / 0 |
| Native continuous gradients, aperture / entire page | 0 / 0 | 0 / 4 |
| Original RGB MAE on foreground union / inside selected aperture | 2.371 / 0.792 | 6.393 / 2.970 |
| Requested vs observed unobstructed liquid RGB after saved edit | B8A6C6 → B7A5C7 | A1BFC9 → A0BFC9 |
| Incorrect result if the requested display HEX is stored directly as raw liquid RGB | CBC2D3 | BBD0D2 |
| Changed pixels after the correct edit / outside author's liquid-change mask + 4px AA | 16,320 / 0 | 6,334 / 0 |
| Delta at independently specified submerged probe vs source-author edit oracle (max channel error) | 1 | 1 |
| Separate front-latch recolor: changed pixels / outside independent latch mask + 4px AA | 1,189 / 0 | 883 / 0 |

Filled probes remain native behind the clipped liquid layer. In each primary edit all ZIP members except the slide XML are identical, and restoring *one RGB attribute* makes that entire XML canonical-identical: original alpha, order, curve, probes, trim and clasp did not change. Dry probe, visible dry cover, clasp and housing witness pixels were unchanged after the liquid edit. The separate clasp edit did not recolor the liquid. Unobstructed visible target discrepancy is 1 channel unit, not a pixel-perfect or Windows Office commitment.

Input components still had to be reviewed: each case used the photographed-looking but synthetic visible housing hardware, actual aperture/waterline outline and multiple exposed probe pigments. The shared 75-line sample-construction helper and 44-line independent hardware-authoring helper cover two specimens; these are not an automatic reconstruction, token measurement or a speed claim. Calculating an effective displayed alpha from multiple visible before/submerged paint pairs does not identify the real glass or fluid parameters. The blind candidates bake inseparable uniform cover tone into the observed base/probe display; a separately known pane can be retained as its own unmodified layer. Fine hardware outlines, subtle rim marks, gradients and curve antialiasing still differ; the pipe's non-optical shell in particular was less faithful. Liquid recolor and moving a clipped liquid window do not imply a reconstructed solid or new viewpoint.
