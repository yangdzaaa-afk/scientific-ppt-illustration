# Two externally selected raster references on Windows

Baseline 6f244b5a6fa12e3c029ced5c6e67c0e883fdcfc9. Original downloads only.
No vector input, source geometry, embedded reference, or private manuscript.
The reviewer knew the subject names and saw the actual pixels.

- [Hughesy127, CC0](https://commons.wikimedia.org/wiki/File:Ak%C4%B1%C5%9Fkan_Yatakl%C4%B1_Reakt%C3%B6r.jpg) 843×1024 JPG, SHA1 780cee0665f5d9c74baa0cdc8acaade413ce4284
- [Originalwana, public domain](https://commons.wikimedia.org/wiki/File:General_Enzyme_Fuel_Cell_Diagram.png) 733×347 PNG, SHA1 63b0ff33aa2f60f2a0a749369dd208d28dbf3770

Criteria file SHA256 259f88f35d230104b1e8a2ffed1d64c20035c1b4ab98b515565e7de2297b181a.
Both image-only calls to scientific_ppt.py --brief --reference-json with “按原图复刻成原生可编辑 PPT”
selected reference_figure_reconstruction and stopped pending an agent-reviewed plan.
The agent manually estimated label strings, shapes, colours, overlap order and
positions from the rasters and supplied hash-bound objects via a second --source
with --execute. No fresh Desktop discovery or automatic segmentation claim.

The initial reactor bottom C segment from (222.5,918.5) via (248,1036) and
(615.7,1026) to (615.7,907) was rejected on control coordinates alone.
Subdivision kept it inside one native path. An out-of-bounds label box was
also moved inside. The first rendered drafts then failed visual gates.
Review corrected seven-point solids previously drawn with eight points,
explicit sharp joins, the cathode curves and half-pixel line placement.
Scores include this second pass. Changes cannot be attributed to code alone.

| PowerPoint 16.0 export | RGB MAE ≤5 | luma SSIM ≥.94 | foreground IoU ≥.94 | ROI MAE ≤15 |
|---|---:|---:|---:|---|
| Reactor first |3.756|.93062|.96747|9.717 / 4.329|
| Reactor revised |3.020|.95564|.96979|6.856 / 4.256|
| Cell first |9.015|.84219|.97222|11.193 / 6.252|
| Cell revised |1.901|.97071|.99829|5.603 / .927|

Original dimensions, min RGB <240, luma .299/.587/.114, skimage SSIM range 255.
ROI xywh for bed and manifold [230,390,370,454], [212,835,416,120].
Enzymes and current [20,201,690,50], [80,0,580,150]. The blue bath
counts as foreground, so IoU alone misses wire errors. Visual checks covered
Turkish labels, inlet and outlet direction, the slurry boundary crossing
bubbles, particle outlines, reaction directions and flat lettering. Remaining
differences include JPEG texture, bubble shading, font rasterization and
small line offsets. No physical interpretation of hidden structure.

97 named objects in the reactor (27 solids, 41 bubbles), 37 in the cell.
Individual shapes and text, no component groups, no media parts, no added gloss.
Private PowerPoint COM opened each, exported PNG, changed three objects,
saved a separate deck, closed, reopened, checked properties and exported again.
Reactor grate2 recoloured, bubble35 shifted 6.4 pt, Gaz changed to Gas.
Cell proton arrowhead recoloured, H2O shifted 6.4 pt, Anode changed to Test.
1912 and 546 pixels changed respectively, zero outside edit ROIs.
Final native loop 23.84 s excluding planning and CLI. Test edits are disposable examples.

Final base deck SHA256

- Reactor 8faf464e38ae1189c0595215b7d049b3bfb2306118072fd0e7ea3bf30bc21f45
- Cell db50ee4da8f50ad54d6ccf5435dd1a703f0e148b0b891349cb9d670a22981c26

16 figure reconstruction tests including simple paths and boundary negatives,
60 related anchor, relation and composition tests passed on Python 3.13.17.
