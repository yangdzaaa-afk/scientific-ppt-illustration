<p align="center"><a href="../../README.md">首页</a> · <b>中文</b> · <a href="index.en.md"><b>English</b></a> · <a href="../README.md">文档</a></p>

# 作品、来源与复现

本页列出本轮由当前仓库实际生成的公开案例。PowerPoint 预览宽 2400 px，高度随画幅变化，PPTX 保留可编辑对象，Origin 面板提供独立 OPJU。公开数据、许可证和科学边界写在各研究目录中。

| 作品 | 预览 | 可编辑文件 |
| --- | --- | --- |
| Pt 旋转圆盘电化学 | [PNG](output/electro/figure.png) | [PPTX](output/electro/figure.pptx) · [Origin panels](output/electro/projects/) |
| Cu-CHA 原位 XAS | [PNG](output/xas/figure.png) | [PPTX](output/xas/figure.pptx) · [Origin panels](output/xas/projects/) |
| Fe31 空位迁移与局域投影 | [PNG](output/df/figure.png) | [PPTX](output/df/figure.pptx) · [VTP/CSV](output/df/data/) |
| Fe 候选材料模型筛选 | [PNG](output/ml/figure.png) | [PPTX](output/ml/figure.pptx) · [Origin panels](output/ml/projects/) |
| 显微原图与定量剖面 | [PNG](output/micro/figure.png) | [PPTX](output/micro/figure.pptx) · [测量数据](output/micro/) |
| MEA 双流道爆炸图 | [PNG](output/flow-cell/figure.png) | [PPTX](output/flow-cell/figure.pptx) |
| 晶格界面与缺陷放大 | [PNG](output/interface/figure.png) | [PPTX](output/interface/figure.pptx) |
| 糠醛 ketyl 分支与竞争路径 | [第一页](output/furfural/page-1.png) · [第二页](output/furfural/page-2.png) | [PPTX](output/furfural/figure.pptx) |
| [负电供体、孤对与催化循环](chemistry.md) | [PNG](output/organic-electrons/page-1.png) | [PPTX](output/organic-electrons/figure.pptx) · [JSON](../../scientific-ppt-illustration/examples/electrons.json) |
| [夺氢、双电子取代、PCET、顺铂水合与光镍催化](chemistry.md) | [SET / PCET](output/organic-events/page-2.png) | [PPTX](output/organic-events/figure.pptx) · [JSON](../../scientific-ppt-illustration/examples/organic-events.json) |
| [Rapamycin 45-step public route segment](chemistry.md) | [PNG](output/organic-rapamycin/page-1.png) | [PPTX](output/organic-rapamycin/figure.pptx) · [JSON](../../scientific-ppt-illustration/examples/organic-rapamycin.json) |
| [34 个产物与选择性](chemistry.md) | [PNG](output/organic-plate/page-1.png) | [PPTX](output/organic-plate/figure.pptx) · [复现](chemistry.md) |
| [咖啡因合成](chemistry.md) | [PNG](output/organic-route/page-1.png) | [PPTX](output/organic-route/figure.pptx) · [JSON](../../scientific-ppt-illustration/examples/literature-route.json) |
| [桥环、大环和多自由基](chemistry.md) | [PNG](output/organic-complex/page-1.png) | [PPTX](output/organic-complex/figure.pptx) · [JSON](../../scientific-ppt-illustration/examples/complex-structures.json) |
| [糖、肽和配位几何](chemistry.md) | [PNG](output/organic-bio/page-1.png) | [PPTX](output/organic-bio/figure.pptx) · [JSON](../../scientific-ppt-illustration/examples/biomolecules.json) |
| [天然产物与三篇论文选段](organic-pressure-study/README.md) | [多环](output/organic-pressure/page-1.png) · [底物](output/organic-pressure/page-3.png) · [路线](output/organic-pressure/page-4.png) · [Arbornamine](output/organic-pressure/page-5.png) | [PPTX](output/organic-pressure/figure.pptx) · [JSON](organic-pressure.json) |
| [反应机理、配位与投影](organic-mechanism-study/README.md) | [电子转移](output/organic-mechanism/page-1.png) · [循环](output/organic-mechanism/page-2.png) · [配位](output/organic-mechanism/page-4.png) · [Newman](output/organic-mechanism/page-6.png) | [PPTX](output/organic-mechanism/figure.pptx) · [JSON](organic-mechanism.json) |
| [吸附构型与电子密度、Pt/Ru 位点、分子运动](adsorption-motion-study/README.md) | 苯/高岭石 · Pt 单原子与 Pt 岛 · CO 位点间移动 | [构建脚本](adsorption-motion-study/build.py) |

## 复现

推荐使用仓库根目录的新输出目录运行：

```sh
python docs/gallery/rebuild.py ../work/public-gallery --only electro xas micro ml --preview
```

DFT 案例需要含 PyVista、VTK 和 ASE 的环境：

```sh
python docs/gallery/rebuild.py ../work/public-gallery --only df --fields-python path/to/python
```

装置、界面和机理场景可直接用仓库内的配置生成：

```sh
python docs/gallery/rebuild.py ../work/public-gallery --only flow-cell interface furfural --preview
```

有机图稿由结构输入重新排版。Windows 桌面 PowerPoint 可另存并导出预览，只生成 PPTX 时去掉 `--roundtrip`。

```sh
python -m pip install -r scientific-ppt-illustration/requirements-chemdraw.txt
python docs/gallery/rebuild.py ../work/public-gallery --only organic-pressure organic-mechanism organic-events --roundtrip
```

## 数据与科学边界

- electro 采用公开 Zenodo 17131804 的 Pt 旋转圆盘数据，按实验运行编号保留曲线。转速和选择性没有从未提供的字段推断。
- xas 采用公开 Zenodo 7096004 的 Cu-CHA 原位 XANES、FT-EXAFS 和已发布 Morlet WT 系数。原始来源未给出单位的量保持原单位表述。
- df 使用公开 pymatgen Fe31 VASP 测试 OUTCAR 的完成构型和局域投影量。五个采样构型的最高点标为 sampled highest energy，未拟合鞍点。
- ml 使用 Matbench Discovery WBM 中含 Fe 的公开候选和发布的 CHGNet/M3GNet 预测。两幅计数图共享 60 × 60 分箱，窗口外样本写入报告。
- micro 保留公开 CC0 显微图的原始像素。轮廓和剖面是按配置执行的图像测量。
- flow-cell、interface 和 furfural 是明确注明比例和机理范围的原生示意配置，不代表实验尺寸、吸附构型或测得选择性。

每个研究目录包含来源链接、许可证、配置和复现说明。输出工程不包含本机用户名、私人论文数据或本机路径。
