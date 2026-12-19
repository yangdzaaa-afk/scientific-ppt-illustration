# 铂旋转圆盘电极的氧还原伏安曲线

[配置](request.json)比较 0.1 mol L⁻¹ HClO₄ 中 Pt 盘电极的氮气和氧气饱和扫描，并列展示两组温度下的氧气饱和曲线。横坐标为数据集标明的相对 RHE 的电位。纵坐标为电极总电流，未经面积归一化。保留仪器文件编号，颜色只区分运行记录。

| 面板 | 数据文件编号 | 显示范围 |
| --- | --- | --- |
| gas | N₂ 0023、O₂ 0027 | 5 °C，两条原始扫描范围，mA |
| background | N₂ 0023 | 5 °C，0.08–1.60 V，µA，便于查看背景电流 |
| oxygen5 | O₂ 0026–0029 | 5 °C，原始扫描范围，mA |
| oxygen25 | O₂ 0058–0061 | 25 °C，原始扫描范围，mA |

## 数据与许可

Jan Dismas Buriánek、Karel Bouzek、Šárka Paušová，2025，[Dataset for “Methodology of Evaluating the Activation Energy of Oxygen Reduction Reaction on Pt-based Electrodes”](https://doi.org/10.5281/zenodo.17131804)，Zenodo，© 2025 Jan Dismas Buriánek，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。相关[期刊论文](https://doi.org/10.1016/j.jelechem.2025.119418)。本目录的 [lsv.csv](lsv.csv)、[background.csv](background.csv) 及由其生成的图保留上述数据归属与许可。本项目的代码许可仅适用于脚本。再分发时保留来源、署名、许可链接与变动说明。

[原始数据说明](https://zenodo.org/records/17131804/files/ReadMeFile_VZ2_015.txt)给出的实验条件为直径 3 mm 的 Pt 旋转盘工作电极、Pt 丝对电极、可逆氢参比电极，低温 LSV 扫速 10 mV s⁻¹。采用作者提供的 TXT 导出值。原作者报告了电阻补偿和后续数据处理，本示例不将导出值认定为未经任何仪器处理的信号。

**转速的归属存在不确定性。** 源说明的方法段落提到 900 rpm，文件清单依次把 0022–0025 和 0026–0029 对应至 400、900、1600、2500 rpm。TXT 只有扫描号、序号、时间、电位、电流和电流量程字段。0026–0029 的第一行时间依次是 427.99、622.40、39.39、233.69 s，0058–0061 依次是 429.02、623.74、39.36、234.21 s。时间排序与编号顺序不同，时间本身无法确定转速。故图例按运行编号标明，不能依据图中电流或颜色反推转速。两种气氛的对照仅展示所选扫描，不据此证明转速匹配。温度与气氛依照文件清单的八条一组规则，0022 起为 5 °C，每组递增 5 °C，每组前四条为 N₂，后四条为 O₂。

## 复现

从仓库根目录运行。在安装 OriginPro、PowerPoint 以及项目 Origin 依赖的 Windows 上用已附 CSV 直接组图。

```sh
python scientific-ppt-illustration/scripts/origin_figures.py build docs/gallery/electro-study/request.json work/orr-figure
```

如需逐点复现，请下载 [VZ2_015_021_VSCHT_D_v2.zip](https://zenodo.org/records/17131804/files/VZ2_015_021_VSCHT_D_v2.zip) 到 work 目录。SHA-256 为 `5199526fa2bb6944175bddaa52cf4674203c6c51f558e0b272f9598713065cb4`。脚本只用标准库，读取压缩包中的指定文件，不解压到磁盘。

```sh
python docs/gallery/electro-study/prepare.py work/VZ2_015_021_VSCHT_D_v2.zip work/orr-preview
python docs/gallery/electro-study/prepare.py work/VZ2_015_021_VSCHT_D_v2.zip work/orr-full --stride 1
python scientific-ppt-illustration/scripts/origin_figures.py build work/orr-full/request.json work/orr-full-figure
```

[筛选脚本](prepare.py)读取 `VZ2_015_021_VSCHT_D_NNNN_v2.txt` 的第 4、5 列，保留各自的电位和采集顺序。电位单位 V 不变，电流从 A 按十进制前缀换为 mA 或 µA。背景视图先按电位选取区间，随后执行与全范围曲线相同的抽样规则。仓库轻量预览从第一行开始每隔 20 个采样点保留一条，并补上末行。该子集可能漏掉尖峰，不用于定量拟合或峰值判定。给 `--stride 1` 可保留上述范围内的全部采样点。未进行背景相减、平滑、插值、拟合或动力学分析。
