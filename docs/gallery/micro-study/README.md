# 数字全息显微图的正交剖面

[原图](cell.png)为 [scikit-image 0.26.0 的 cell](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.cell)，依据 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) 提供。文件直接取自该版本发行包，SHA-256 为 `8d23a7fb81f7cc877cd09f330357fc7f595651306e84e17252f6e0a1b3f61515`。样本来源见 Paul Müller 等，[Optics Express 26, 10729–10743 (2018)](https://doi.org/10.1364/OE.26.010729)。许可说明与 0.107 µm/像素的标定均取自数据集文档。

## 复现

在仓库根目录运行。前处理依赖 `scientific-ppt-illustration/requirements-micro.txt`。后两条命令分别生成独立工程及混合图稿，在安装 OriginPro、PowerPoint 和 `requirements-origin.txt` 所列依赖的 Windows 主机上执行。使用新的输出路径。

```sh
python scientific-ppt-illustration/scripts/origin_figures.py micro docs/gallery/micro-study/study.json work/cell-prepared
python scientific-ppt-illustration/scripts/origin_figures.py build work/cell-prepared/request.json work/cell-profiles.opju
python scientific-ppt-illustration/scripts/origin_figures.py build work/cell-prepared/compose.json work/cell-figure
```

[测量配置](study.json)指定 550 × 660 像素原图中左上角 (316, 242)、宽 220、高 264 像素的区域。全图与放大视图共享原始 PNG，标尺分别为 20 µm 和 5 µm。原生彩线标明采样位置，圆点标明起点。两条线分别从左向右、从上向下，各含 187 个原始灰度值，在原图像素 (428, 374) 处相交。剖面从 −9.951 到 +9.951 µm，间距为 0.107 µm。该 PNG 是 8 位定量相位图的显示版本。纵轴采用文件中的灰度值，不换算为相位、折射率或厚度。

在指定区域内用 Otsu 法得到阈值 110。金色轮廓选取灰度大于 110 且与交点四连通的 12,070 个像素，投影面积约 138 µm²，等效圆直径约 13.3 µm。该边界依赖所选区域与阈值。将配置中的 threshold 分别改为 100 或 120 可复查敏感性，直径约为 13.4 或 13.1 µm。它们是同一图像的不同分割结果，不能用于估计样本间变异。
