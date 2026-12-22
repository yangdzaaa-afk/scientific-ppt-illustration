<p align="center"><img src="docs/brand/banner.svg" alt="Scientific PPT Illustration" width="100%"></p>

# Scientific PPT Illustration

**Scientific Visualization & Publication Toolkit**

面向科研数据可视化、化学结构绘制、论文图稿制作与科研文档编辑的 AI 工具链。用给定的数据与构型制作论文级图稿，并持续维护可编辑的 PowerPoint、正文与 Supporting Information。

[English](README.en.md) · [使用指南](docs/README.md) · [完整能力](docs/capabilities.md) · [分类作品](docs/gallery/README.md) · [论文工作流](docs/publication.md)

<!-- overview:start -->

**114** 能力登记 · **84** 技法索引 · **228** Python 脚本模块

## 核心能力

- **Origin 科研绘图** · 原生 OPJU、多曲线、误差棒、共轴和双轴、图例及 Origin OLE。 [使用说明](scientific-ppt-illustration/references/origin-curves.md)
- **电化学与光谱** · 电化学、XPS、XAS、原位谱和显式配置的分峰、DRT。 [使用说明](scientific-ppt-illustration/references/origin-research.md)
- **有机化学与机理** · ChemDraw、天然产物、全合成、底物拓展、孤对与电子流。 [使用说明](scientific-ppt-illustration/references/organic-synthesis.md)
- **分子、晶体与 VESTA** · 原生球棍、VTK、周期结构、配位多面体、批量构型及单原子改色。 [使用说明](scientific-ppt-illustration/references/vesta-si.md)
- **DFT 与多物理场** · 已有 DFT/NEB 结果、电子结构、Cube、切片、等值面与装置物理场。 [使用说明](scientific-ppt-illustration/references/visual-fields.md)
- **显微图与定量** · 局部放大、比例尺、FFT、Mapping、颗粒分割与统计。 [使用说明](scientific-ppt-illustration/references/visual-micro.md)
- **机器学习与筛选** · PCA、UMAP、SHAP、SISSO、校准和多模型诊断。 [使用说明](scientific-ppt-illustration/references/origin-advanced.md)
- **实验装置与材料** · 反应器、流路、晶格、缺陷与催化位点示意。 [使用说明](scientific-ppt-illustration/references/visual-scenes.md)
- **原生绘图与矢量** · 二维与三维几何、光照、材质、纹理、遮挡、路径、箭头、标签、SVG 与限定 EMF。 [使用说明](scientific-ppt-illustration/references/geometry.md)
- **论文组图与局部编辑** · Figure 和 Scheme、宽窄混排、跨栏、局部放大、样式复用、语义定位与局部修改。 [使用说明](scientific-ppt-illustration/references/local-editing.md)
- **Word、Excel 与 PDF** · 原生上下标、OMML、三线表、交叉引用与修订；Excel 读取与宿主重算；PDF 提取、比较和图像恢复。 [使用说明](scientific-ppt-illustration/references/word-revisions.md)
- **跨文档多轮改稿** · 图稿、正文、SI、Origin、ChemDraw、VESTA 及汇报按目标绑定与更新，提供版本差异及选页预览。 [使用说明](scientific-ppt-illustration/references/paper-series.md)
- **学术汇报与动画** · 文献汇报、组会、答辩、模板学习、原生对象运动路径。 [使用说明](scientific-ppt-illustration/references/research-talk.md)

<!-- overview:end -->

## 代表作品

以下均为项目实际生成的成果。打开案例可查看输入、配置与工程文件。

### Origin 科研绘图

<a href="docs/gallery/electro-study/README.md"><img src="docs/gallery/output/electro/figure.png" width="400" alt="Origin 科研绘图"></a>

[案例与复现](docs/gallery/electro-study/README.md) · [下载](docs/gallery/output/electro/figure.pptx)

### 有机化学与机理

<a href="docs/gallery/chemistry.md"><img src="docs/gallery/output/organic-rapamycin/page-1.png" width="400" alt="有机化学与机理"></a>

[案例与复现](docs/gallery/chemistry.md) · [下载](docs/gallery/output/organic-rapamycin/figure.pptx)

### 分子、晶体与 VESTA

<a href="docs/gallery/publication-study/README.md"><img src="docs/gallery/publication-study/plate.png" width="400" alt="分子、晶体与 VESTA"></a>

[案例与复现](docs/gallery/publication-study/README.md) · [下载](docs/gallery/publication-study/SI_Figures.pptx)

### Word、Excel 与 PDF

<a href="docs/gallery/publication-study/README.md"><img src="docs/gallery/publication-study/equations.png" width="400" alt="Word、Excel 与 PDF"></a>

[案例与复现](docs/gallery/publication-study/README.md) · [下载](docs/gallery/publication-study/SI-with-equations.docx)

[分类作品](docs/gallery/README.md)

## 论文图稿工作流

```text
用户提供的表格、谱图、构型与图像
  ↓
Origin 曲线 · ChemDraw 结构 · VESTA/VTK 视图 · PowerPoint 原生绘图
  ↓
Figure 或 Scheme → 正文、SI 与 PDF → 局部修订
```

Native 图稿由可编辑的幻灯片对象组成。Rendered 用图像呈现高细节构型。Hybrid 将渲染图与原生标注组合。Origin 与 ChemDraw OLE 在兼容的桌面宿主中编辑。 [编辑与兼容性](docs/editability.md)

## 快速开始

在终端运行基础 Python 示例，生成可编辑的 `../work/device/scenes.pptx`。重复运行时指定新的输出目录。

```sh
git clone --depth 1 https://github.com/yangdzaaa-afk/scientific-ppt-illustration.git
cd scientific-ppt-illustration/scientific-ppt-illustration
python -m pip install -r requirements.txt
python scripts/origin_figures.py scenes assets/visual-scenes-example.json ../work/device
```

可直接使用 CLI，也可将内层目录装为 Codex Skill。按任务选择宿主和可选依赖。 [使用指南](docs/README.md)

## 平台与文件格式

Python 流程可生成 PPTX，并处理受支持的 DOCX、XLSX 和 PDF 功能。Windows 可运行指南中的 Origin、Office 和 VESTA 自动化。macOS 有部分桌面 PowerPoint 流程。Linux 可运行兼容的 Python 和可选渲染后端。 [编辑与兼容性](docs/editability.md)

## 文档导航

[使用指南](docs/README.md) · [完整能力](docs/capabilities.md) · [分类作品](docs/gallery/README.md) · [论文工作流](docs/publication.md) · [编辑与兼容性](docs/editability.md)

[技术架构](docs/architecture.md) · [性能与验证](docs/benchmarks/README.md) · [开发规划](docs/roadmap.md) · [更新记录](docs/history.md) · [MIT](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)
