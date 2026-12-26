# PowerPoint reference reconstruction and thin strokes

Windows, Python 3.13.17, PowerPoint 16.0, baseline 366a96230fb0609193a369539133cfb269ca30fb.
Original synthetic SVG fixtures (MIT), Inkscape PNG export at 800 × 500. No manuscript assets.
The same agent authored both the fixtures and explicit geometry, including hidden overlaps.
These scores measure rendering and native edit fidelity with known geometry. They do not
measure blind image understanding, Desktop selection, or recovery of unknown hidden structure.

Frozen manifest SHA256 1900828d24d328722471fc09731c5dd0575254ff21418558df3087846acebfb8.
PNG hashes in table order

- 0a255febefe9907e7612708d0e6ce4d108aa58fd89e404224686d4e0d14973b3
- 4e5703d7c87c0c0c342d7a6412cd2b60b64014e91cce46e14b2996994121d030
- 8087641651a484a68c784e6914ae36596b27a7852b31fc52516b8db5dd30b47a

Request “按这张参考图原样复刻为可编辑的PPT，保留原有材质和遮挡顺序，文字可编辑，不加装饰”.
scientific_ppt.py --brief with PNG and --reference-json requested a reviewed plan.
Adding a second --source with hash-bound objects and --execute selected
reference_figure_reconstruction. The CLI marked the draft for review.
The plan specified paths, ellipses, gradients, alpha, labels and stack order.
Separate private PowerPoint sessions exported slides at reference dimensions.
No media parts. No changes to release gates.

| Sample | Native objects | Gradient fills | RGB MAE ≤5 | Luma SSIM ≥.94 | Foreground IoU ≥.94 | ROI MAE ≤15 |
|---|---:|---:|---:|---:|---:|---|
| Reactor |30|22|0.6331|0.99603|0.99811|bed 4.0992, strap 2.3529, label 3.6801|
| Membrane |15|0|0.2195|0.99739|0.99618|arrow 0.0986, labels 3.8834|
| Untouched ellipse and label |2|0|0.1007|0.99906|0.99332|label 4.6447|

Foreground uses min RGB <240. Luma uses .299/.587/.114. Full and local inspection
confirmed the strap above the translucent window and overlapping pellets, and the
flat arrow above the membrane. After SaveAs, close and reopen, the reactor retained
fastener recolour, pellet4_2 shift by 6.4 pt and Clamp → Band. The membrane retained
filter recolour, solute0 shift by 6.4 pt and Feed → Inlet. Respectively 3205 and 5591
pixels changed, none outside the three edit regions in either case. All five PNG
exports were byte-identical across baseline and patched runs. Patched host loop 16.807 s.

Negative control replaced the membrane solid with a white to #224456 gradient.
31 unresolved antialias pixels in thin lettering disabled the baseline plain guard
and allowed an unwanted gradient. Patched CLI refused gradFill without writing a deck.
The bounded fallback checks common RGB coverage and a connected path to solid ink.
Detached gradients and different hues stay unknown. Connected narrow tones can still
be ambiguous. The ellipse control lacks a solid 3×3 text core and remains unclassified.
Review style explicitly when needed.

test_reference_style.py and test_figure_reconstruction.py passed 20 tests plus the
single opt-in PDF comparison rerun with SPI_TEST_PRIVATE_POWERPOINT=1.
