<p align="center"><img src="docs/brand/banner.svg" alt="Scientific PPT Illustration" width="100%"></p>

**Scientific Visualization & Publication Toolkit**

面向科研数据可视化、化学结构绘制、论文图稿制作与科研文档编辑的 AI 工具链。用给定的数据与构型制作论文级图稿，并持续维护可编辑的 PowerPoint、正文与 Supporting Information。

[English](README.en.md) · [使用指南](docs/README.md) · [完整能力](docs/capabilities.md) · [分类作品](docs/gallery/README.md) · [论文工作流](docs/publication.md)

**试一句。** 附上源文件，同时说明要改和要保留的部分：「把导向件两边的这条带都换成暖棕色；前后遮挡不变，同色定位片别动。」若没有选中科研工作流，在请求前加 `$scientific-ppt-illustration`。

<!-- counts:start -->

**130** 能力登记 · **94** 技法索引 · **474** Python 脚本模块

<!-- counts:end -->

<!-- showcase:start -->

## 代表作品

点开 PPTX 检查对象，而不只看缩略图。每个案例都提供输入、可试的请求，以及这次结果的边界。

<table width="100%">
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/workbench/rutile/preview.webp"><img src="docs/gallery/workbench/rutile/preview.webp" width="100%" alt="只标记一处氧位点"></a><br>
<strong>只标记一处氧位点</strong><br>单张 PNG 经人工核对重建：85 个原生对象，蓝色只标记这一处，不改变元素身份。<br><a href="docs/gallery/workbench/rutile/README.md">案例</a> · <a href="docs/gallery/workbench/rutile/one-site.pptx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/workbench/cable/preview.webp"><img src="docs/gallery/workbench/cable/preview.webp" width="100%" alt="放大海缆切口"></a><br>
<strong>放大海缆切口</strong><br>PPT 的 185 条路径和 8 个文字框保留了细纤维。原 SVG 需先规整，不是原件一键直导。<br><a href="docs/gallery/workbench/cable/README.md">案例</a> · <a href="docs/gallery/workbench/cable/cable.pptx">下载</a>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/gallery/workbench/ribbon/preview.webp"><img src="docs/gallery/workbench/ribbon/preview.webp" width="100%" alt="跨遮挡换一种材质"></a><br>
<strong>跨遮挡换一种材质</strong><br>左边从导向件背后穿过，右边从前面穿过。一起改六个部件，同色定位片不动。<br><a href="docs/gallery/workbench/ribbon/README.md">案例</a> · <a href="docs/gallery/workbench/ribbon/warm.pptx">下载</a>
</td>
<td width="50%" valign="top">
<a href="docs/gallery/workbench/grouped-data/preview.webp"><img src="docs/gallery/workbench/grouped-data/preview.webp" width="100%" alt="从八行数据核对误差棒"></a><br>
<strong>从八行数据核对误差棒</strong><br>合成 CSV 生成正负柱、样本标准差和统计表。打开内嵌工作簿即可核查绘图值。<br><a href="docs/gallery/workbench/grouped-data/README.md">案例</a> · <a href="docs/gallery/workbench/grouped-data/voltages.pptx">下载</a>
</td>
</tr>
</table>

[完整作品库](docs/gallery/README.md)

<!-- showcase:end -->

<details>
<summary>展开全部科研工作流</summary>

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

</details>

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

可选的自然语言入口：把 [Word 正文与 SI](word-manuscript-si-crossrefs/SKILL.md) 和 [Origin 谱图](originpro-spectra-grouped-curves/SKILL.md) 所在的两个目录与 `scientific-ppt-illustration` 并排放到技能目录，保留原目录名。两个入口共用主包，无需修改全局配置。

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
