# Reviewed native groups and critical text on Windows

Baseline 244dc2702b291aa85a09683caad1d523efe83940. Same two public rasters,
attribution, limits and dimensions as [the raster trial](windows-public-raster-reconstruction.md).
The ellipse control comes from [the synthetic trial](windows-reference-thin-strokes.md).
No new blind recognition or Desktop detection experiment.

Request “按原图复刻成原生可编辑 PPT，按确认的组件分组并核对关键标签” with each source
and reviewed plan first hit localized_style_edit and rejected the extra input.
With the raster redraw fix all three used scientific_ppt.py --brief --execute
and reference_figure_reconstruction. Explicit membership passed through edit_native.
No automatic grouping, no inferred hidden geometry. Children remain individually editable.

PowerPoint 16.0 private COM loop, Python 3.13.17, 23.896 seconds including negative.
Re-exported the prior ungrouped PPTX and each grouped slide in the same session.
All 136 leaf shapes in the three pairs had identical exclusive canonical XML and
stacking order. No media, no source file hash change, zero differing initial pixels.
Reopened each SaveAs deck after a 6.4 pt downward group move. Verified child positions,
group size, actual native colour and text, including 11/7/1 reviewed labels with
explicitly changed text accounted for. The edits are test changes only.

| Group | Members | Edit | Changed pixels | Outside ROI | ROI left,top,right,bottom |
|---|---:|---|---:|---:|---|
| Proton transfer |3|recolour tip, H+ → Ion|465|0|338,245,420,285|
| Distributor |7|recolour grate2|5254|0|224,848,613,883|
| Buffer pool |2|recolour ellipse, Buffer → Bath|33773|0|266,111,534,340|

The separate cell counterexample omitted electrode0 while retaining the frame.
It was built without mandatory checks to produce a structurally valid negative
with its own matching report. Observed blank left electrode and intact cathode.
RGB MAE 1.9111 and SSIM .969196 still met the image thresholds. Independent
assess --required-labels exited 1 for electrode0. A reviewed ID and exact text
check detects absence or mismatch, but cannot prove visibility, spatial placement
or current direction. The control is not an OCR test.

Grouped base SHA256, table order

- 6cd5b9987964354ce95c591f906bd5b7f189bffd57657ab586c31a4132576696
- 0988b3cd08133b91048b3b8bfef957135a9116e02e44ffede08ae15a7586b097
- 577cda0b5a75a12424cbb2a1d04a1af51af5db68d1cb86537caef272650f2f09

29 figure reconstruction and 122 raster route, named label and anchor tests passed.
Legacy refresh rejects grouped plans. Use native edits or rebuild the explicit plan.
