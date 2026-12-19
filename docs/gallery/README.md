<p align="center"><a href="../../README.md#作品">作品</a> · <b>中文</b> · <a href="index.en.md"><b>English</b></a> · <a href="../README.md">文档</a></p>

# 作品、来源与复现

八张 1920 × 1080 预览均从对应的 Origin 工程或 PowerPoint 幻灯片导出。表中列出可继续编辑的部分。带数据的图保留公开来源和处理方法，三幅原创示意使用本项目的场景配置。

| 预览与文件 | 可编辑内容 |
| --- | --- |
| [鸢尾花雨云图](raincloud.png)<br>[OPJU](raincloud.opju?raw=true) | 观测列、原生分布图、坐标轴和配色 |
| [双位点机理](mechanism.png)<br>[PPTX](mechanism.pptx?raw=true) | 载体、位点、放大框、路径与文字 |
| [双路进料装置](apparatus.png)<br>[PPTX](apparatus.pptx?raw=true) | 两页原生装置、管线和标签 |
| [层状界面与核壳颗粒](materials.png)<br>[PPTX](materials.pptx?raw=true) | 界面、剖面、图层和标签 |
| [NaCl 晶体](nacl.png)<br>[PPTX](nacl.pptx?raw=true) | 晶胞边、原子投影和图例 |
| [锂电子密度](density.png)<br>[PPTX](density.pptx?raw=true) · [OPJU](density.opju?raw=true) · [VTP](density.vtp?raw=true) | 标题、嵌入的 Origin 曲线和独立切片网格 |
| [共聚焦图像](microscopy.png)<br>[PPTX](microscopy.pptx?raw=true) | 图像裁剪、区域框、标尺和文字 |
| [葡萄酒 UMAP](umap.png)<br>[OPJU](umap.opju?raw=true) | 降维坐标、分组符号、图例和坐标轴 |

先按[安装说明](../README.md#安装)选择所需依赖。**本页命令均从仓库根目录运行**，每个示例使用新的输出目录。表格和配置文件可以直接查看。只需编辑时下载对应工程即可。独立 OPJU 和 PPTX 中的嵌入副本分别保存。

## 鸢尾花雨云图

来源为 R. A. Fisher 的 [Iris](https://doi.org/10.24432/C56C76)，UCI Machine Learning Repository，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。取 scikit-learn 1.9.1 的 `load_iris()` 第三列，按物种将花瓣长度以厘米为单位重排成[三列](petals.csv)，每组 50 个观测。跨列同行没有配对关系。

[配置](raincloud.json)调用 Origin 的 HalfViolin 模板。先安装 `requirements-origin-research.txt`，再在装有 OriginPro 的 Windows 上运行。

```sh
python scientific-ppt-illustration/scripts/origin_figures.py analyze docs/gallery/raincloud.json work/iris --build work/iris.opju
python scientific-ppt-illustration/scripts/origin_figures.py export work/iris.opju work/iris-png --formats png --width-mm 81.28 --dpi 600
```

## 机理、装置与材料

三组配置均为原创概念示意。各目录的输出文件为 `scenes.pptx`。要调整相机、层数或剖切范围，可在配置副本中修改参数后重新生成。

- [双位点](../../scientific-ppt-illustration/assets/site-mechanism-example.json)使用同一组位点构建全景和局部视图。虚线分别表示物种 X 沿表面迁移与脱附的假设，图中没有指定实际化学反应。
- [双路进料](../../scientific-ppt-illustration/assets/visual-scenes-example.json)从两台泵引出管线，经微流道进入搅拌釜。首页展示第一页，第二页为铜管和流动池分解图。示意尺寸不能用于加工。
- [材料](materials.json)并列展示双层蜂窝网络与多层颗粒剖面。球体、颜色和层间距只用于区分结构。

```sh
python scientific-ppt-illustration/scripts/origin_figures.py scenes scientific-ppt-illustration/assets/site-mechanism-example.json work/sites
python scientific-ppt-illustration/scripts/origin_figures.py scenes scientific-ppt-illustration/assets/visual-scenes-example.json work/reactor
python scientific-ppt-illustration/scripts/origin_figures.py scenes docs/gallery/materials.json work/materials
```

## NaCl 晶体

S. C. Abrahams 与 J. L. Bernstein，[Acta Crystallographica 18, 926–932 (1965)](https://doi.org/10.1107/S0365110X65002244)。[COD 1000041](https://www.crystallography.net/cod/1000041.html) 的[原始 CIF](../../scientific-ppt-illustration/examples/data/r12-cod1000041-original.cif) 为公有领域数据（[CC0](https://creativecommons.org/publicdomain/zero/1.0/)）。许可范围限于数据库记录。

安装 `requirements-scientific.txt` 后用 [nacl.py](nacl.py) 展开 CIF 明示的对称操作。常规晶胞含 8 个位点，2 × 2 × 2 超胞含 64 个。图中不推断化学键，球半径仅用于显示。输出为 `work/crystal/nacl.pptx`。

```sh
python docs/gallery/nacl.py work/crystal
```

## 锂电子密度

从 [pymatgen-core 的 CHGCAR.spin.gz](https://raw.githubusercontent.com/materialsproject/pymatgen-core/c5f34ca05754951368102937ff3ca3282d848895/test-files/io/vasp/outputs/CHGCAR.spin.gz)（[MIT 许可](pymatgen-LICENSE.txt)）读取已完成的 Li 计算。保留压缩文件名，下载到新目录 `work/li/`。原文件的 SHA-256 为 `43c3b6db491b08868f8e49b3114396c88090dd47aa7837eac27729865756253e`。

[切片与面平均配置](density.json)读取总电子密度。48 × 48 × 48 网格按晶胞体积换算后积分约为 1.00000000124 e。取第 3 个晶格方向上从零计数的第 24 号平面，保留真实夹角和 2,304 个网格点。横轴按相邻平面的法向距离计。左图为渲染图，VTP 可交给 ParaView。右图为嵌入式 Origin 图页。

用 `requirements-fields.txt` 准备数据，再在具有 OriginPro 和 PowerPoint 的 Windows 环境中按[双面板配置](compose.json)组图，输出 `work/li/figure/figures.pptx`。如分两台计算机操作，可整体复制 `prepared` 目录。

```sh
python -c "import shutil; shutil.copyfile('docs/gallery/density.json', 'work/li/density.json')"
python scientific-ppt-illustration/scripts/origin_figures.py fields work/li/density.json work/li/prepared
python -c "import shutil; shutil.copyfile('docs/gallery/compose.json', 'work/li/prepared/compose.json')"
python scientific-ppt-illustration/scripts/origin_figures.py build work/li/prepared/compose.json work/li/figure
```

## 显微图像

Genevieve Buckley 于 2018 年在 Monash Micro Imaging 采集的铃兰茎共聚焦荧光图像。来自 scikit-image 0.26.0 的 [lily](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.lily)，[CC0](https://creativecommons.org/publicdomain/zero/1.0/)。下载[原始 TIFF](https://gitlab.com/scikit-image/data/-/raw/2cdc5ce89b334d28f06a58c9f0ca21aa6992a5ba/lily-of-the-valley-fluorescence.tif) 到 `work/lily.tif`。原文件的 SHA-256 为 `395c2f0194c25b9824a8cd79266920362a0816bc9e906dd392adce2d8309af03`。

安装 `requirements-micro.txt` 和 `tifffile`。先在 Python 中运行第一段代码，再在终端运行两条命令。TIFF 文件的通道维度在最前，`skimage.data.lily()` 返回的数组则在最后。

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

[通道配置](channels.json)复用 `micro` 的 `eds` 多通道叠图功能，此处输入是荧光通道 1 和 3。显示范围均为 0–4095，分别映射为蓝色和橙色，叠加时截断像素数为 0。[局部放大配置](microscopy.json)使用 1.24 µm/像素，选区为左上角 (174, 460)、宽高 243 像素。输出 `work/lily/deck/microscopy.pptx` 的两幅图共用同一张叠图。首页版本仅向下扩展了页面留白以适配 16∶9。修改照片缩放比例后需同步校准标尺。

## 葡萄酒 UMAP

Stefan Aeberhard 与 M. Forina，[Wine](https://doi.org/10.24432/C5PC7J)，UCI Machine Learning Repository，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[数据表](wine.csv)取自 scikit-learn 1.9.1 的 `load_wine()`，共 178 个样本。13 项化学特征按原顺序命名为 `x00` 至 `x12`。品种标签由 0–2 改为 1–3，只用于着色。

使用 `requirements-screening.txt`。[分析配置](umap.json)对各特征标准化，采用 umap-learn 0.5.12、15 个近邻、最小距离 0.15、随机种子 17。坐标是二维嵌入，不能作为品种预测或性能评价。不同版本可能生成不同坐标。

```sh
python scientific-ppt-illustration/scripts/origin_figures.py analyze docs/gallery/umap.json work/wine
python -c "import shutil; shutil.copyfile('docs/gallery/umap-layout.json', 'work/wine/layout.json')"
python scientific-ppt-illustration/scripts/origin_figures.py build work/wine/layout.json work/wine.opju
```

[制图配置](umap-layout.json)读取 `work/wine/wine.csv` 中的二维坐标并设置三个品种的图例。发布版在 Origin 中将图例移至左上角留白处，图页坐标为 `left=1460`、`top=730`。原始输入始终在 `docs/gallery/wine.csv`。

---

[项目许可证](../../LICENSE)适用于本项目原创代码、文档和图形。再分发数据或衍生图时，请一并保留相应来源、许可和处理说明。另见[第三方声明](../../THIRD_PARTY_NOTICES.md)。
