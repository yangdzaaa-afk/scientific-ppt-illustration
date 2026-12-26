<p align="center"><img src="docs/brand/banner.svg" alt="Scientific PPT Illustration" width="100%"></p>

**Scientific Visualization & Publication Toolkit**

面向科研数据可视化、化学结构绘制、论文图稿制作与科研文档编辑的 AI 工具链。用给定的数据与构型制作论文级图稿，并持续维护可编辑的 PowerPoint、正文与 Supporting Information。

[English](README.en.md) · [使用指南](docs/README.md) · [完整能力](docs/capabilities.md) · [分类作品](docs/gallery/README.md) · [论文工作流](docs/publication.md)

可选的自然语言入口：把 [Word 正文与 SI](word-manuscript-si-crossrefs/SKILL.md) 和 [Origin 谱图](originpro-spectra-grouped-curves/SKILL.md) 所在的两个目录与 `scientific-ppt-illustration` 并排放到技能目录，保留原目录名。两个入口共用主包，无需修改全局配置。

如果普通请求没有选中科研工作流，可在原话前加 `$scientific-ppt-illustration`。例如「`$scientific-ppt-illustration` 核查 main.docx 和 SI.docx 的原生 REF 域和书签，列出错绑和缺失，不刷新域」。见[本机选择与验收边界](docs/skill-selection.md)。

<!-- counts:start -->

**130** 能力登记 · **94** 技法索引 · **350** Python 脚本模块

<!-- counts:end -->

<!-- showcase:start -->

## 代表作品

点击缩略图查看原图，案例页提供来源、复现方法与可下载文件。

### 电化学与光谱

<table width="100%">
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/output/electro/figure.png"><img src="docs/gallery/output/electro/figure.png" width="100%" alt="Pt 旋转圆盘电极"></a><br>
<strong>Pt 旋转圆盘电极</strong><br><a href="docs/gallery/electro-study/README.md">案例</a> · <a href="docs/gallery/output/electro/figure.pptx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/output/xas/figure.png"><img src="docs/gallery/output/xas/figure.png" width="100%" alt="Cu-CHA 原位 XAS"></a><br>
<strong>Cu-CHA 原位 XAS</strong><br><a href="docs/gallery/xas-study/README.md">案例</a> · <a href="docs/gallery/output/xas/figure.pptx">下载</a>
</td>
</tr>
</table>

### 装置与材料示意

<table width="100%">
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/output/flow-cell/figure.png"><img src="docs/gallery/output/flow-cell/figure.png" width="100%" alt="MEA 双流道爆炸图"></a><br>
<strong>MEA 双流道爆炸图</strong><br><a href="docs/gallery/README.md#工程下载索引">案例</a> · <a href="docs/gallery/output/flow-cell/figure.pptx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/output/interface/figure.png"><img src="docs/gallery/output/interface/figure.png" width="100%" alt="晶格界面与缺陷放大"></a><br>
<strong>晶格界面与缺陷放大</strong><br><a href="docs/gallery/README.md#工程下载索引">案例</a> · <a href="docs/gallery/output/interface/figure.pptx">下载</a>
</td>
</tr>
</table>

### 有机合成与反应机理

<table width="100%">
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/output/organic-rapamycin/page-1.png"><img src="docs/gallery/output/organic-rapamycin/page-1.png" width="100%" alt="雷帕霉素合成路线"></a><br>
<strong>雷帕霉素合成路线</strong><br><a href="docs/gallery/chemistry.md">案例</a> · <a href="docs/gallery/output/organic-rapamycin/figure.pptx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/output/organic-mechanism/page-1.png"><img src="docs/gallery/output/organic-mechanism/page-1.png" width="100%" alt="有机反应电子流"></a><br>
<strong>有机反应电子流</strong><br><a href="docs/gallery/organic-mechanism-study/README.md">案例</a> · <a href="docs/gallery/output/organic-mechanism/figure.pptx">下载</a>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/output/organic-events/page-2.png"><img src="docs/gallery/output/organic-events/page-2.png" width="100%" alt="单电子转移与 PCET"></a><br>
<strong>单电子转移与 PCET</strong><br><a href="docs/gallery/chemistry.md">案例</a> · <a href="docs/gallery/output/organic-events/figure.pptx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/output/furfural/page-1.png"><img src="docs/gallery/output/furfural/page-1.png" width="100%" alt="糠醛 ketyl 竞争路径"></a><br>
<strong>糠醛 ketyl 竞争路径</strong><br><a href="docs/gallery/README.md#工程下载索引">案例</a> · <a href="docs/gallery/output/furfural/figure.pptx">下载</a>
</td>
</tr>
</table>

### 计算结果与三维结构

<table width="100%">
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/output/df/figure.png"><img src="docs/gallery/output/df/figure.png" width="100%" alt="Fe 空位迁移与局域投影"></a><br>
<strong>Fe 空位迁移与局域投影</strong><br><a href="docs/gallery/df-study/README.md">案例</a> · <a href="docs/gallery/output/df/figure.pptx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/publication-study/plate.png"><img src="docs/gallery/publication-study/plate.png" width="100%" alt="VESTA 吸附构型组图"></a><br>
<strong>VESTA 吸附构型组图</strong><br><a href="docs/gallery/publication-study/README.md">案例</a> · <a href="docs/gallery/publication-study/SI_Figures.pptx">下载</a>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="scientific-ppt-illustration/docs/gallery/3d-structures/tio2-rutile-cod9004141-vtk.png"><img src="scientific-ppt-illustration/docs/gallery/3d-structures/tio2-rutile-cod9004141-vtk.png" width="100%" alt="金红石 TiO₂ 周期结构"></a><br>
<strong>金红石 TiO₂ 周期结构</strong><br><a href="scientific-ppt-illustration/docs/gallery/3d-structures/README.md">案例</a>
</td>
<td width="50%" valign="top">
<a href="scientific-ppt-illustration/docs/gallery/3d-structures/mixed-structure-scalar-field.png"><img src="scientific-ppt-illustration/docs/gallery/3d-structures/mixed-structure-scalar-field.png" width="100%" alt="原子结构与 Cube 等值面"></a><br>
<strong>原子结构与 Cube 等值面</strong><br><a href="scientific-ppt-illustration/docs/gallery/3d-structures/README.md">案例</a>
</td>
</tr>
</table>

### 显微定量与机器学习

<table width="100%">
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/output/micro/figure.png"><img src="docs/gallery/output/micro/figure.png" width="100%" alt="显微图像与强度剖面"></a><br>
<strong>显微图像与强度剖面</strong><br><a href="docs/gallery/micro-study/README.md">案例</a> · <a href="docs/gallery/output/micro/figure.pptx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/output/ml/figure.png"><img src="docs/gallery/output/ml/figure.png" width="100%" alt="Fe 候选材料模型筛选"></a><br>
<strong>Fe 候选材料模型筛选</strong><br><a href="docs/gallery/ml-study/README.md">案例</a> · <a href="docs/gallery/output/ml/figure.pptx">下载</a>
</td>
</tr>
</table>

### Word 与论文图稿

<table width="100%">
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/publication-study/equations.png"><img src="docs/gallery/publication-study/equations.png" width="100%" alt="Word 原生分式与积分"></a><br>
<strong>Word 原生分式与积分</strong><br><a href="docs/gallery/publication-study/README.md">案例</a> · <a href="docs/gallery/publication-study/SI-with-equations.docx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/raincloud.png"><img src="docs/gallery/raincloud.png" width="100%" alt="Origin 雨云图"></a><br>
<strong>Origin 雨云图</strong><br><a href="docs/history.md#homepage-gallery">案例</a> · <a href="docs/gallery/raincloud.opju">下载</a>
</td>
</tr>
</table>

[完整作品库](docs/gallery/README.md)

<!-- showcase:end -->

<!-- overview:start -->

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
- **参考图重建与交付验收** · 按标注重建原生球阵列、渐变与箭头，支持局部渲染图、整页图片检测和 PowerPoint 重开后分区对照。 [使用说明](scientific-ppt-illustration/references/figure-reconstruction.md)
- **论文级视觉设计** · 语义配色、视觉编码、连续色标、色觉障碍预览、跨 Figure 同源绑定与期刊尺寸配置。 [使用说明](scientific-ppt-illustration/references/semantic-palette.md)
- **Graphical Abstract 与图文摘要** · 用用户提供的图片或已有 PPT 原生面板组装一页可编辑摘要图，支持科学标签与箭头。 [使用说明](scientific-ppt-illustration/references/graphical-abstract.md)
- **Word、Excel 与 PDF** · 原生上下标、OMML、三线表、交叉引用与修订；Excel 读取与宿主重算；PDF 提取、比较和图像恢复。 [使用说明](scientific-ppt-illustration/references/word-revisions.md)
- **跨文档多轮改稿** · 图稿、正文、SI、Origin、ChemDraw、VESTA 及汇报按目标绑定与更新，提供版本差异及选页预览。 [使用说明](scientific-ppt-illustration/references/paper-series.md)
- **学术汇报与动画** · 文献汇报、组会、答辩、模板学习、原生对象运动路径。 [使用说明](scientific-ppt-illustration/references/research-talk.md)

<!-- overview:end -->

## 论文图稿工作流

```text
用户提供的表格、谱图、构型与图像
  ↓
Origin 曲线 · ChemDraw 结构 · VESTA/VTK 视图 · PowerPoint 原生绘图
  ↓
Figure 或 Scheme → 正文、SI 与 PDF → 局部修订
```

Native 图稿由可编辑的幻灯片对象组成。Rendered 用图像呈现高细节构型。Hybrid 将渲染图与原生标注组合。Origin 与 ChemDraw OLE 在兼容的桌面宿主中编辑。 [编辑与兼容性](docs/editability.md)

对已有文件可以先做[只读 PPTX 对象盘点](scientific-ppt-illustration/references/local-editing.md)，区分原生图形和包内 Origin 对象，不启动宿主。对论文可[只提取摘要/关键词或联合核对正文与 SI 的题注引用](scientific-ppt-illustration/references/manuscript-semantics-lint.md)。如果制图已成功、印刷失败，可[核对首件后只续印](scientific-ppt-illustration/references/figure-print.md)，不用重做 PPTX。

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
