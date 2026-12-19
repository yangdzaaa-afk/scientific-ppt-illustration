<p align="center"><a href="../../README.en.md#gallery">Gallery</a> · <a href="README.md"><b>中文</b></a> · <b>English</b> · <a href="../index.en.md">Docs</a></p>

# Figures, data and reproduction

All eight 1920 × 1080 previews are exports of the linked Origin projects or PowerPoint slides. The table lists what you can edit. The examples use public datasets and three original schematic designs.

| Preview and files | Editable parts |
| --- | --- |
| [Iris raincloud](raincloud.png)<br>[OPJU](raincloud.opju?raw=true) | Observation columns, native distribution plot, axes and colors |
| [Two-site mechanism](mechanism.png)<br>[PPTX](mechanism.pptx?raw=true) | Support, sites, detail boxes, arrows and text |
| [Dual-feed reactor](apparatus.png)<br>[PPTX](apparatus.pptx?raw=true) | Components, pipes and labels on two slides |
| [Interface and particle](materials.png)<br>[PPTX](materials.pptx?raw=true) | Lattice layers, cutaway and labels |
| [NaCl crystal](nacl.png)<br>[PPTX](nacl.pptx?raw=true) | Cell edges, projected atoms and key |
| [Li electron density](density.png)<br>[PPTX](density.pptx?raw=true) · [OPJU](density.opju?raw=true) · [VTP](density.vtp?raw=true) | Panel labels, embedded Origin curve and separate slice mesh |
| [Confocal microscopy](microscopy.png)<br>[PPTX](microscopy.pptx?raw=true) | Crops, region outline, scale bars and text |
| [Wine UMAP](umap.png)<br>[OPJU](umap.opju?raw=true) | Coordinates, group symbols, legend and axes |

Choose the relevant [dependencies](../index.en.md#installation) first. **Run the examples on this page from the repository root** with fresh output directories. You can also download just the native files to edit. The standalone OPJU and the object embedded in PowerPoint are separate copies.

## Iris raincloud

R. A. Fisher, [Iris](https://doi.org/10.24432/C56C76), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We took petal length in centimeters from the third column of scikit-learn 1.9.1 `load_iris()` and [regrouped it by species](petals.csv). Each column has 50 observations. Rows across species are unpaired.

The [configuration](raincloud.json) uses Origin's native HalfViolin template. Install `requirements-origin-research.txt` and run on Windows with OriginPro.

```sh
python scientific-ppt-illustration/scripts/origin_figures.py analyze docs/gallery/raincloud.json work/iris --build work/iris.opju
python scientific-ppt-illustration/scripts/origin_figures.py export work/iris.opju work/iris-png --formats png --width-mm 81.28 --dpi 600
```

## Mechanism, apparatus and materials

These three original illustrations use the same scene format. Each command produces `scenes.pptx` in its output directory. To change the camera, layer count or cutaway, adjust a copy of the configuration and regenerate.

- [Two sites](../../scientific-ppt-illustration/assets/site-mechanism-example.json) share coordinates across the overview and detail panels. Dotted arrows show hypothetical surface transfer and desorption of X. The example assumes no specific chemical reaction.
- [Dual feed](../../scientific-ppt-illustration/assets/visual-scenes-example.json) connects two pumps to a serpentine channel and a stirred vessel. Slide 2 shows copper tubes and an exploded flow cell. Dimensions are schematic.
- [Materials](materials.json) places a bilayer honeycomb network beside a cutaway particle. Colors, sphere sizes and spacing distinguish the components.

```sh
python scientific-ppt-illustration/scripts/origin_figures.py scenes scientific-ppt-illustration/assets/site-mechanism-example.json work/sites
python scientific-ppt-illustration/scripts/origin_figures.py scenes scientific-ppt-illustration/assets/visual-scenes-example.json work/reactor
python scientific-ppt-illustration/scripts/origin_figures.py scenes docs/gallery/materials.json work/materials
```

## NaCl crystal

S. C. Abrahams and J. L. Bernstein, [Acta Crystallographica 18, 926–932 (1965)](https://doi.org/10.1107/S0365110X65002244). The [original CIF](../../scientific-ppt-illustration/examples/data/r12-cod1000041-original.cif) from [COD 1000041](https://www.crystallography.net/cod/1000041.html) is in the public domain ([CC0](https://creativecommons.org/publicdomain/zero/1.0/)). This dedication covers the database record.

Install `requirements-scientific.txt`. The [example script](nacl.py) expands the symmetry operations given in the CIF. The conventional cell has eight sites and the 2 × 2 × 2 supercell has 64. Radii are for display only. No bonds are inferred. Open `work/crystal/nacl.pptx`.

```sh
python docs/gallery/nacl.py work/crystal
```

## Lithium electron density

Download [CHGCAR.spin.gz from pymatgen-core](https://raw.githubusercontent.com/materialsproject/pymatgen-core/c5f34ca05754951368102937ff3ca3282d848895/test-files/io/vasp/outputs/CHGCAR.spin.gz) ([MIT license](pymatgen-LICENSE.txt)) into a new `work/li/` directory. Keep the compressed filename. The SHA-256 of the source file is `43c3b6db491b08868f8e49b3114396c88090dd47aa7837eac27729865756253e`.

The [field configuration](density.json) reads total electron density from a completed calculation. After volume normalization the 48 × 48 × 48 grid integrates to approximately 1.00000000124 e. The slice at zero-based index 24 along the third lattice axis retains the oblique geometry and 2,304 grid points. The curve uses distance normal to the sampling planes. PowerPoint contains the rendered view on the left and an embedded Origin graph on the right. Use ParaView to work with the VTP mesh.

Prepare the fields with `requirements-fields.txt`. Run the final [two-panel layout](compose.json) step on Windows with OriginPro and PowerPoint to produce `work/li/figure/figures.pptx`. If you switch machines between steps, transfer the entire `prepared` folder.

```sh
python -c "import shutil; shutil.copyfile('docs/gallery/density.json', 'work/li/density.json')"
python scientific-ppt-illustration/scripts/origin_figures.py fields work/li/density.json work/li/prepared
python -c "import shutil; shutil.copyfile('docs/gallery/compose.json', 'work/li/prepared/compose.json')"
python scientific-ppt-illustration/scripts/origin_figures.py build work/li/prepared/compose.json work/li/figure
```

## Microscopy

Genevieve Buckley, Monash Micro Imaging, 2018. Confocal fluorescence image of a lily-of-the-valley stem, distributed as [lily](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.lily) in scikit-image 0.26.0 under [CC0](https://creativecommons.org/publicdomain/zero/1.0/). Save the [original TIFF](https://gitlab.com/scikit-image/data/-/raw/2cdc5ce89b334d28f06a58c9f0ca21aa6992a5ba/lily-of-the-valley-fluorescence.tif) to `work/lily.tif`. Its SHA-256 is `395c2f0194c25b9824a8cd79266920362a0816bc9e906dd392adce2d8309af03`.

Install `requirements-micro.txt` and `tifffile`. Run the first block in Python and the next two commands in a terminal. The TIFF is channel-first. The `skimage.data.lily()` convenience loader returns channels last.

```python
from pathlib import Path
from shutil import copyfile

import numpy as np
import tifffile

folder = Path("work/lily")
a = tifffile.imread("work/lily.tif")
assert a.shape == (4, 922, 922) and a.dtype == np.uint16
folder.mkdir()
for i in (0, 2):
    np.save(folder / f"lily{i}.npy", a[i])
for name in ("channels.json", "microscopy.json"):
    copyfile(Path("docs/gallery") / name, folder / name)
```

```sh
python scientific-ppt-illustration/scripts/origin_figures.py micro work/lily/channels.json work/lily/channels
python scientific-ppt-illustration/scripts/origin_figures.py micro work/lily/microscopy.json work/lily/deck
```

The [channel configuration](channels.json) uses the multichannel compositor named `eds` in `micro`. The signals here are fluorescence channels 1 and 3. Each uses a display range of 0–4095 with blue and orange pseudocolors. Additive compositing clipped zero pixels. The [detail view](microscopy.json) uses 1.24 µm per pixel and a 243 × 243 pixel crop starting at (174, 460). Both views in `work/lily/deck/microscopy.pptx` use the same overlay. The gallery copy extends the bottom margin to fit 16∶9. Recalibrate the scale bars if you resize the images independently.

## Wine UMAP

Stefan Aeberhard and M. Forina, [Wine](https://doi.org/10.24432/C5PC7J), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [input table](wine.csv) contains the 178 samples from scikit-learn 1.9.1 `load_wine()`. Columns `x00` through `x12` are the 13 chemical measurements in loader order. Cultivar labels were shifted from 0–2 to 1–3 and used only for color.

Install `requirements-screening.txt`. The [analysis](umap.json) standardizes each feature and uses umap-learn 0.5.12 with 15 neighbors, a minimum distance of 0.15 and seed 17. These coordinates visualize an embedding. They do not measure predictive accuracy. Coordinates can vary between library versions.

```sh
python scientific-ppt-illustration/scripts/origin_figures.py analyze docs/gallery/umap.json work/wine
python -c "import shutil; shutil.copyfile('docs/gallery/umap-layout.json', 'work/wine/layout.json')"
python scientific-ppt-illustration/scripts/origin_figures.py build work/wine/layout.json work/wine.opju
```

The [plot configuration](umap-layout.json) reads the derived coordinates in `work/wine/wine.csv` and names the three cultivars. In the published Origin project we moved the legend to open space at the upper left, using page coordinates `left=1460` and `top=730`. The original feature table remains in `docs/gallery/wine.csv`.

---

The [project license](../../LICENSE) covers original code, documentation and artwork. When redistributing data or derived figures, retain the applicable data credits, licenses and modification notes. See the [third-party notices](../../THIRD_PARTY_NOTICES.md).
