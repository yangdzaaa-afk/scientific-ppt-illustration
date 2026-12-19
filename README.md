<p align="center">
  <b>中文</b> · <a href="README.en.md"><b>English</b></a> |
  <a href="#快速开始">快速开始</a> · <a href="#功能范围">功能</a> · <a href="docs/README.md">文档</a>
</p>

<h1 align="center"><img src="docs/brand/banner.svg" width="100%" alt="Scientific PPT Illustration"></h1>

**把实验数据、计算结果和示意图排成可编辑的论文图稿。** Scientific PPT Illustration 提供 Python 命令行和 Codex Skill。曲线和坐标轴可在 Origin 中修改，装置和机理图可在 PowerPoint 中拆分调整，显微照片与标尺分开保留。

## 作品

点击图片查看高清预览，点击下方的 **OPJU** 或 **PPTX** 下载源文件。[查看数据来源与复现方法](docs/gallery/README.md)

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/raincloud.png"><img src="docs/gallery/raincloud.png" width="100%" alt="三个物种各 50 个样本的雨云图，每组单侧分布旁列出观测点"></a><br>
      <strong>Origin · 鸢尾花花瓣长度</strong><br>
      <a href="docs/gallery/raincloud.opju?raw=true">OPJU</a> · <a href="docs/gallery/raincloud.json">JSON</a>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/mechanism.png"><img src="docs/gallery/mechanism.png" width="100%" alt="从同一对位点放大，比较表面迁移与脱附两种假设"></a><br>
      <strong>催化机理 · 双位点假设</strong><br>
      <a href="docs/gallery/mechanism.pptx?raw=true">PPTX</a> · <a href="scientific-ppt-illustration/assets/site-mechanism-example.json">JSON</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/apparatus.png"><img src="docs/gallery/apparatus.png" width="100%" alt="两台泵分别接入蛇形流道，合流后进入搅拌釜"></a><br>
      <strong>实验装置 · 双路进料与搅拌釜</strong><br>
      <a href="docs/gallery/apparatus.pptx?raw=true">PPTX</a> · <a href="scientific-ppt-illustration/assets/visual-scenes-example.json">JSON</a>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/materials.png"><img src="docs/gallery/materials.png" width="100%" alt="蓝绿两层蜂窝网络与露出橙色核心的多层颗粒示意"></a><br>
      <strong>材料 · 层状界面与核壳颗粒</strong><br>
      <a href="docs/gallery/materials.pptx?raw=true">PPTX</a> · <a href="docs/gallery/materials.json">JSON</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/nacl.png"><img src="docs/gallery/nacl.png" width="100%" alt="从同一 CIF 展开氯化钠晶胞与 2 × 2 × 2 超胞"></a><br>
      <strong>晶体 · NaCl 晶胞与超胞</strong><br>
      <a href="docs/gallery/nacl.pptx?raw=true">PPTX</a> · <a href="scientific-ppt-illustration/examples/data/r12-cod1000041-original.cif">CIF</a> · <a href="docs/gallery/nacl.py">Python</a>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/density.png"><img src="docs/gallery/density.png" width="100%" alt="锂晶胞的电子密度斜切片和沿晶面法向的平均密度曲线"></a><br>
      <strong>DFT · 锂的电子密度</strong><br>
      <a href="docs/gallery/density.pptx?raw=true">PPTX</a> · <a href="docs/gallery/density.opju?raw=true">OPJU</a> · <a href="docs/gallery/density.vtp?raw=true">VTP</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/microscopy.png"><img src="docs/gallery/microscopy.png" width="100%" alt="铃兰茎两个荧光通道的叠图与选区放大，分别标出 200 和 50 微米标尺"></a><br>
      <strong>显微 · 铃兰茎共聚焦成像</strong><br>
      <a href="docs/gallery/microscopy.pptx?raw=true">PPTX</a> · <a href="docs/gallery/microscopy.json">JSON</a>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/gallery/umap.png"><img src="docs/gallery/umap.png" width="100%" alt="用 13 项化学测量值对 178 个样本降维，按三个葡萄品种着色"></a><br>
      <strong>机器学习 · 葡萄酒样本降维</strong><br>
      <a href="docs/gallery/umap.opju?raw=true">OPJU</a> · <a href="docs/gallery/umap.json">JSON</a>
    </td>
  </tr>
</table>

[更多 PowerPoint 作品](scientific-ppt-illustration/references/figure-gallery.md) · [示例源码](scientific-ppt-illustration/examples/)

## 快速开始

### 先生成一份可编辑的装置图

建议使用 Python 3.13。基础示例只需 `python-pptx`、`lxml` 及其依赖，生成文件无需启动 Office 或 Origin。

```sh
git clone --depth 1 https://github.com/yangdzaaa-afk/scientific-ppt-illustration.git
cd scientific-ppt-illustration/scientific-ppt-illustration
python -m pip install -r requirements.txt
python scripts/origin_figures.py scenes assets/visual-scenes-example.json ../work/device
```

打开 `../work/device/scenes.pptx`，在第一页选中泵，或在第二页选中流场板。要改变结构，可修改[场景配置](scientific-ppt-illustration/assets/visual-scenes-example.json)的副本，再指定一个新目录生成。

### 复现首页雨云图

在已安装并注册 OriginPro 的 Windows 上，继续在同一目录运行以下命令。

```sh
python -m pip install -r requirements-origin-research.txt
python scripts/origin_figures.py analyze ../docs/gallery/raincloud.json ../work/iris
python scripts/origin_figures.py build ../work/iris/request.json ../work/iris.opju
```

`../work/iris.opju` 保留三个物种的原始观测列。换成自己的两列 XY 表时，首行写变量名和单位，直接运行 `python scripts/origin_figures.py build data.csv ../work/xy.opju`。拟合、积分和降维等分析按需启用。

### 在 Codex 中使用

把包含 [SKILL.md](scientific-ppt-illustration/SKILL.md) 的内层 `scientific-ppt-illustration` 目录安装到 `~/.codex/skills/`，重启 Codex。无需注册 MCP。可以这样提出请求。

> $scientific-ppt-illustration 用附件中的两条 Raman 谱制作正文图，保留原始采样点和顺序。交付 Origin 工程，再把同一图页嵌入一张 16∶9 的组会幻灯片。

## 功能范围

| 方向 | 已实现的功能与适用范围 |
| --- | --- |
| [Origin 数据图](scientific-ppt-illustration/references/general-scientific-visualization.md) | 箱线、小提琴、雨云和三元图使用专用模板。支持双轴、区间、局部放大，以及带行列树状图的聚类热图。部分组合图使用多图层或派生坐标。 |
| [电化学与动力学](scientific-ppt-illustration/references/origin-research.md) | Cdl、RRDE、Arrhenius、DRT 和 GITT 扩散估算。定量分析需给出相应的单位、模型和分析区间。 |
| [表征与原位光谱](scientific-ppt-illustration/references/operando.md) | Raman 和 FTIR 峰区、XANES 边移、NMR 内标积分。EXAFS 与 Rietveld 可展示已有拟合结果。 |
| [DFT 与晶体](scientific-ppt-illustration/references/visual-fields.md) | 从计算结果绘制电荷密度、ELF、功函数、能带、DOS 和 NEB 路径。从明确的[晶体结构](scientific-ppt-illustration/references/periodic-solids.md)生成晶胞与超胞。 |
| [材料与机理](scientific-ppt-illustration/references/visual-scenes.md) | 核壳颗粒、异质层、位点放大、吸附与迁移路径。箭头按输入区分假设与证据。 |
| [实验装置](scientific-ppt-illustration/references/apparatus-detail.md) | 电解池、微流控、炉体、泵阀、管路与装配分解图。尺寸为示意，移动组件后需复核连线。 |
| [显微图像](scientific-ppt-illustration/references/visual-micro.md) | 保留原图像素，单独编辑裁剪和标尺。支持 FFT、EDS/EELS 叠图、AFM 和颗粒分割。物理长度依赖标定。 |
| [机器学习](scientific-ppt-illustration/references/sisso.md) | UMAP、PCA、ROC、Pareto 前沿及预测诊断。SHAP 贡献图和 SISSO 描述符图读取已有结果。 |
| [多物理场](scientific-ppt-illustration/references/visual-fields.md) | VTK 切面、等值面、矢量、流线与时间序列。PPT 保留渲染图，网格用 VTP 继续处理。 |
| [图稿编辑与交付](scientific-ppt-illustration/references/origin-figures.md) | [SVG 转原生形状](scientific-ppt-illustration/references/svg-documents.md)、组合图排版、[工程局部修订](scientific-ppt-illustration/references/origin-changes.md)、[场景更新](scientific-ppt-illustration/references/scene-update.md)与[字体嵌入](scientific-ppt-illustration/references/device-fonts.md)。仅处理文档列出的对象、属性及许可允许的字体。 |

### 实验性功能

[ChemDraw OLE](scientific-ppt-illustration/references/chemdraw-ole.md) 可将二维结构嵌入 PowerPoint。[结构与比例检查](scientific-ppt-illustration/references/chem-scheme.md)可以跨图进行。在目标机器上激活编辑器、修改并保存回写的能力取决于本机软件及注册状态。

### 暂不支持

运行 DFT 或多物理场求解器、代训模型、从照片推断晶相或反应机理，以及把任意图像无损还原为原生工程。

## 从实验到投稿

1. 数据表直接 `build`。需要定量分析时用 `analyze`，已完成的计算用 `fields`。派生数据与原始输入分开存放。
2. 用 [`learn_from`](scientific-ppt-illustration/references/origin-research.md) 参考 PDF 或 PPTX，或用 `extract-style` 读取 OPJU。区分源字号与最终印刷字号，显式设定优先。
3. 正文、SI 和组会可复用同一图页。用 [`build`](scientific-ppt-illustration/references/origin-figures.md) 生成含 Origin 对象的 PPTX。修改已有图稿时另存副本，保留[原作者与创建日期](scientific-ppt-illustration/references/office-provenance.md)。独立 OPJU 与嵌入版本需分别更新。

## 环境与平台

| 任务 | 环境 |
| --- | --- |
| 生成 PPTX、处理图像和数值 | 可直接使用 Python。按需安装[显微](scientific-ppt-illustration/requirements-micro.txt)、[模型](scientific-ppt-illustration/requirements-screening.txt)、[三维场](scientific-ppt-illustration/requirements-fields.txt)或 [PDF](scientific-ppt-illustration/requirements-pdf-style.txt) 依赖 |
| 原生 OPJU 与混合组图 | Windows 桌面版 OriginPro 与 [Origin 依赖](scientific-ppt-illustration/requirements-origin.txt)。OLE 组图另需桌面版 PowerPoint，会短暂使用剪贴板 |
| macOS 与 Linux | macOS 有部分 PowerPoint 实机记录。Linux 可运行兼容的 Python 模块。两者均不提供 Windows COM 自动化 |

[文档导航](docs/README.md) · [安装与依赖](docs/README.md#安装) · [功能登记](scientific-ppt-illustration/references/capabilities.md) · [开发与验证记录](docs/history.md) · [反馈问题](https://github.com/yangdzaaa-afk/scientific-ppt-illustration/issues)

原创代码与文档采用 [MIT 许可证](LICENSE)。[第三方声明](THIRD_PARTY_NOTICES.md)和[示例数据许可](docs/gallery/README.md)分别适用。OriginPro、PowerPoint 和 ChemDraw 需自行获取。
