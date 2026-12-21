<p align="center">
  <a href="README.en.md"><b>English</b></a> · <b>中文</b> ·
  <a href="docs/README.md">文档</a> · <a href="docs/gallery/README.md">作品</a>
</p>

<p align="center"><img src="docs/brand/mark.svg" width="92" alt="Scientific PPT Illustration logo"></p>

<h1 align="center">Scientific PPT Illustration</h1>

<p align="center"><strong>把真实科研数据、计算结果和可编辑示意图组织成论文级 Figure。</strong><br>
Origin 原生数据图 · PowerPoint 原生对象 · ChemDraw 分子结构 · 显微图像与三维场</p>

<p align="center"><img src="docs/brand/banner.svg" width="100%" alt="Scientific PPT Illustration banner"></p>

<p align="center">
  <a href="README.en.md">Read in English</a> ·
  <a href="docs/gallery/README.md">查看完整作品与来源</a> ·
  <a href="scientific-ppt-illustration/SKILL.md">使用 Skill</a>
</p>

## 项目定位

Scientific PPT Illustration 是一个面向化学、材料、能源、计算和工程研究的科研绘图工具。它从用户提供的数据、计算结果、图像和结构输入出发，生成可继续编辑的 Origin 工程、PowerPoint 原生组图和必要的高质量渲染图。

核心工作流保持清晰：

- 数据图保留 Origin 图页、工作表和坐标轴。
- 装置、材料和机理图采用带语义分组的 PowerPoint 形状、路径、连接符和文字。
- 分子结构保留 ChemDraw OLE 或独立的 CDX 资源，支持局部替换。
- 显微照片保留原始像素，测量、标尺、轮廓和放大区域独立组织。
- DFT、谱学和多物理场结果只读取已经完成的结果，不接管外部计算。
- 三维分子和晶体可使用统一结构风格注册表，包含 `vesta`、`jmol`、`cpk`、`chem3d`、`licorice`、`spacefill`、`soft_light` 和显式顶点的 `coordination_polyhedra`。单分子球棍图可启用结构化学校验，在创建 PPT 对象前检查显式键表、价态、形式电荷、连通性和 RDKit 回读。安装可选 `requirements-3d.txt` 后，还可用 PyVista/VTK 输出真实球面、有限圆柱键、深度遮挡和高光材质的透明 PNG，或生成带可编辑外围标注的 Hybrid PPTX。

## 代表性作品

以下预览均由当前仓库代码生成，宽度为 2400 px。每个条目提供可编辑文件，数据来源和复现配置见[作品页](docs/gallery/README.md)。

<table>
<tr>
<td width="50%" valign="top"><a href="docs/gallery/output/electro/figure.png"><img src="docs/gallery/output/electro/figure.png" alt="公开 Pt 旋转圆盘氧还原六面板组图"></a><br><strong>电化学数据与形式反应路径</strong><br><a href="docs/gallery/output/electro/figure.pptx">PPTX</a> · <a href="docs/gallery/electro-study/README.md">来源与复现</a></td>
<td width="50%" valign="top"><a href="docs/gallery/output/xas/figure.png"><img src="docs/gallery/output/xas/figure.png" alt="Cu-CHA 原位 XANES、EXAFS 和 WT 组图"></a><br><strong>原位 XAS 与二维小波图</strong><br><a href="docs/gallery/output/xas/figure.pptx">PPTX</a> · <a href="docs/gallery/xas-study/README.md">来源与复现</a></td>
</tr>
<tr>
<td valign="top"><a href="docs/gallery/output/df/figure.png"><img src="docs/gallery/output/df/figure.png" alt="Fe31 空位迁移构型、能量、距离和局域磁矩"></a><br><strong>DFT 构型、路径和局域投影</strong><br><a href="docs/gallery/output/df/figure.pptx">PPTX</a> · <a href="docs/gallery/df-study/README.md">来源与复现</a></td>
<td valign="top"><a href="docs/gallery/output/ml/figure.png"><img src="docs/gallery/output/ml/figure.png" alt="CHGNet 与 M3GNet 共同分箱、误差和筛选诊断"></a><br><strong>机器学习筛选诊断</strong><br><a href="docs/gallery/output/ml/figure.pptx">PPTX</a> · <a href="docs/gallery/ml-study/README.md">来源与复现</a></td>
</tr>
<tr>
<td valign="top"><a href="docs/gallery/output/micro/figure.png"><img src="docs/gallery/output/micro/figure.png" alt="保留原始显微照片的相差、局部轮廓和正交剖面组图"></a><br><strong>显微原图、标尺与定量剖面</strong><br><a href="docs/gallery/output/micro/figure.pptx">PPTX</a> · <a href="docs/gallery/micro-study/README.md">来源与复现</a></td>
<td valign="top"><a href="docs/gallery/output/furfural/page-1.png"><img src="docs/gallery/output/furfural/page-1.png" alt="糠醛 ketyl 自由基与竞争路径的原生分子机理图"></a><br><strong>原生分子结构与机理路径</strong><br><a href="docs/gallery/output/furfural/figure.pptx">PPTX</a> · <a href="docs/gallery/furfural.json">配置</a></td>
</tr>
<tr>
<td valign="top"><a href="docs/gallery/output/flow-cell/figure.png"><img src="docs/gallery/output/flow-cell/figure.png" alt="七层膜电极组件双流道爆炸图"></a><br><strong>MEA 双流道装置</strong><br><a href="docs/gallery/output/flow-cell/figure.pptx">PPTX</a> · <a href="docs/gallery/flow-cell.json">配置</a></td>
<td valign="top"><a href="docs/gallery/output/interface/figure.png"><img src="docs/gallery/output/interface/figure.png" alt="同源蜂窝晶格界面与缺陷局部放大"></a><br><strong>材料界面与缺陷放大</strong><br><a href="docs/gallery/output/interface/figure.pptx">PPTX</a> · <a href="docs/gallery/interface.json">配置</a></td>
</tr>
</table>

## 从电子流到合成路线

点击图稿下载可编辑 PPTX。分子保存在独立的 ChemDraw 对象中，箭头、条件与产率可在 PowerPoint 里修改。

| 甲氧负离子与中性甲醇 | 七步咖啡因合成 |
| :---: | :---: |
| [![圈负号和孤对起笔的电子流](docs/gallery/output/organic-electrons/page-1.png)](docs/gallery/output/organic-electrons/figure.pptx) | [![以茶碱为中间体的折行路线](docs/gallery/output/organic-route/page-1.png)](docs/gallery/output/organic-route/figure.pptx) |
| **天然产物与立体化学** | **光氧化还原与镍催化双循环** |
| [![紫杉醇、长春碱等多环结构](docs/gallery/output/organic-pressure/page-1.png)](docs/gallery/output/organic-pressure/figure.pptx) | [![双循环及单电子转移](docs/gallery/output/organic-electrons/page-8.png)](docs/gallery/output/organic-electrons/figure.pptx) |

**34 个产物，一张 183 × 244 mm 底物拓展图。** 同系列按公共骨架对齐，键长统一为 10.6 pt。蓝色突出骨架外的取代基，收率和 ee 分列。

[高清预览](docs/gallery/output/organic-plate/page-1.png) · [PPTX](docs/gallery/output/organic-plate/figure.pptx) · [原始数据与 SI](docs/gallery/organic-pressure-study/README.md) · [糖、肽与金属几何](docs/gallery/output/organic-bio/figure.pptx) · [全部案例与复现](docs/gallery/chemistry.md)

**化学机理**　HAT、SET、PCET、配体交换及四类金属基元事件会核对元素、电荷、键级、位点与产物的对应关系。SN1/SN2、E1/E2、芳香取代、自由基级联和周环反应可用声明式显式箭头绘制，由研究者提供实际机理。图中用鱼钩表示单电子，用蓝色虚线单独标出质子移动。

[夺氢与取代](docs/gallery/output/organic-events/page-1.png) · [SET 与 PCET](docs/gallery/output/organic-events/page-2.png) · [顺铂与 TEMPO](docs/gallery/output/organic-events/page-3.png) · [光镍催化](docs/gallery/output/organic-events/page-4.png) · [输入](scientific-ppt-illustration/examples/organic-events.json) · [可编辑 PPTX](docs/gallery/output/organic-events/figure.pptx)

**真实天然产物长路线**　公开 Chemistry by Design 数据生成的 45 步连续 Rapamycin 路线片段，包含 46 个 ChemDraw 结构节点。条件、产率和步骤编号保持为 PowerPoint 原生可编辑文字，`CH2Cl2`、`BF3·OEt2`、`H2O` 等化学式使用原生上下标。

[五页路线预览](docs/gallery/output/organic-rapamycin/page-1.png) · [可编辑 PPTX](docs/gallery/output/organic-rapamycin/figure.pptx) · [配置](scientific-ppt-illustration/examples/organic-rapamycin.json) · [来源与复现](docs/gallery/chemistry.md#真实天然产物长路线--public-natural-product-route)

```sh
python -m pip install -r scientific-ppt-illustration/requirements-chemdraw.txt
python scientific-ppt-illustration/scripts/origin_figures.py organic scientific-ppt-illustration/examples/electrons.json work/electrons.pptx
```

机理图按供体形式电荷选择圈负号或参与反应的孤对。平移分子并保存后，用 [`relink`](scientific-ppt-illustration/references/organic-electrons.md) 更新关联箭头。 [绘图配置](scientific-ppt-illustration/references/organic-synthesis.md) · [Windows 实测范围](scientific-ppt-illustration/assets/validation/organic-depth.json)

## 能力范围

| 状态 | 已有能力 |
| --- | --- |
| **已实现** | XY、误差棒、双轴、统计分布、三元图、聚类热图、原位谱学、Origin 工程组图、局部编辑、显微定量、ChemDraw 结构与 OLE 生成、参数化装置和材料场景、VESTA/Jmol/CPK/Chem3D/Licorice/Spacefill/Soft-light 结构风格、三维结构化学校验、VTK/PyVista 结果读取、PCA/UMAP/SHAP/筛选诊断 |
| **实验性** | PyVista/VTK 高质量球棍、Licorice 和 Spacefill PNG、Hybrid PPTX、共同分箱的多变量计数热图、单一自由基的 CDX 预览、糠醛 ketyl 分支、形式 ORR 路径、Windows PowerPoint 隔离预览和回存副本 |
| **暂未支持** | 自动接管 VASP、COMSOL、LAMMPS 或集群计算，ChemDraw GUI 回写的跨平台通用保证，任意未知格式的通用三维编辑，未经实机验证的平台组合 |

能力登记与边界见 [`assets/capabilities.json`](scientific-ppt-illustration/assets/capabilities.json) 和[技术索引](scientific-ppt-illustration/assets/techniques.json)。

## 快速开始

### 生成原生 PowerPoint 场景

```sh
git clone --depth 1 https://github.com/yangdzaaa-afk/scientific-ppt-illustration.git
cd scientific-ppt-illustration/scientific-ppt-illustration
python -m pip install -r requirements.txt
python scripts/origin_figures.py scenes assets/visual-scenes-example.json ../work/device
```

打开 `../work/device/scenes.pptx` 后可单独编辑形状、路径、文字和语义组。每次生成请使用新输出目录。

球棍场景也可以直接通过 JSON Scene 使用已登记的结构风格。只需要提供
`StructureData.record()` 和显式键表，`style` 选择 `vesta`、`jmol`、`cpk`、
`chem3d`、`licorice`、`spacefill` 或 `soft_light`，`chemistry` 可设为
`organic`、`coordination` 或 `periodic`。省略 `displays` 时由预设生成显示参数，
不会推断化学键或补氢。

```json
{
  "schema_version": 1,
  "page": {"width": 900, "height": 600},
  "objects": [{
    "id": "molecule",
    "type": "ball_stick",
    "geometry": {
      "structure": "<explicit StructureData.record()>",
      "camera": {"origin": [450, 300], "scale": 100},
      "style": "vesta",
      "chemistry": "organic"
    }
  }]
}
```

详见[结构风格注册表](scientific-ppt-illustration/references/structure-presets.md)。

### 输出高质量三维结构

PyVista/VTK 渲染是可选后端，不影响未安装时的原生 PPT 工作流。它使用同一份经过校验的 `StructureData`，不会推断键、补氢或改变科学坐标。

```sh
python -m pip install -r requirements-3d.txt
python scripts/render_structure.py ../work/benzaldehyde-structure.json \
  --out ../work/benzaldehyde-vesta.png --style vesta --model ball-stick
python scripts/render_structure.py ../work/benzaldehyde-structure.json \
  --out ../work/benzaldehyde-chem3d.png --style chem3d --model ball-stick \
  --pptx ../work/benzaldehyde-hybrid.pptx --label 'Benzaldehyde · C7H6O'
```

`rendered` 输出是高质量白底 PNG，`hybrid` 输出把三维结构作为一个图片对象嵌入 PPT，同时保留标签和外围对象的原生编辑能力。需要透明底时显式加入 `--transparent`。需要逐个修改原子和化学键时使用 `native` 后端。完整边界见[三维渲染说明](scientific-ppt-illustration/references/rendered-3d.md)。

周期晶体、配位多面体、Typed adsorption 连接以及结构与 Cube 场的混合样本见[三维作品库](scientific-ppt-illustration/docs/gallery/3d-structures/README.md)。其中 VTK 主体是图片对象，Native 苯甲醛 PPTX 保留原子和化学键的独立编辑能力。

### 生成 Origin 工程或论文组图

Windows 需要安装并注册 OriginPro。PowerPoint 原生嵌入需要桌面版 PowerPoint。

```sh
python -m pip install -r requirements-origin-research.txt
python scripts/origin_figures.py analyze ../docs/gallery/raincloud.json ../work/raincloud
python scripts/origin_figures.py build ../work/raincloud/request.json ../work/raincloud-figure
```

### 复现公开作品

```sh
python docs/gallery/rebuild.py ../work/public-gallery --only electro xas micro ml --preview
```

Fe31 DFT 案例需要按[作品页](docs/gallery/df-study/README.md)选择含 PyVista 和 VTK 的环境。所有输入均来自公开数据或仓库内的明确示意配置。

## 平台与依赖

| 平台 | 支持范围 |
| --- | --- |
| Windows | Python CLI、PowerPoint 原生场景、OriginPro 工程和嵌入组图已在本轮公开案例中实机验证 |
| macOS | Python CLI、PowerPoint 预览流程和部分原生场景已有记录，OriginPro 原生工程未在本轮验证 |
| Linux | Python CLI、非 Office 的数据准备和静态结果处理可运行，Office/OLE 需兼容宿主并单独验证 |

依赖按任务安装，见[文档中的依赖表](docs/README.md#按任务选择依赖)。CLI 和 Skill 使用同一套脚本，无需注册 MCP。

## 典型科研工作流

1. 保留原始数据、单位、采样顺序和来源。
2. 选择目标画幅，按论文、SI 或组会用途继承字号与线宽。
3. 生成 Origin 图页、PPT 原生示意图或 ChemDraw 结构。
4. 用 `build` 组排面板，用 `preview` 做隔离的高清导出。
5. 只对指定对象执行 `patch` 或 `molecule` 局部修改。
6. 下载 OPJU、PPTX、CDX 或公开源数据，继续在原生软件中编辑。

## 文档导航

- [用户文档](docs/README.md) · [作品、来源与复现](docs/gallery/README.md)
- [科研数据工作流](scientific-ppt-illustration/references/research-pipeline.md) · [原生组图](scientific-ppt-illustration/references/origin-figures.md)
- [局部修改](scientific-ppt-illustration/references/local-editing.md) · [平台与字体](scientific-ppt-illustration/references/device-fonts.md)
- [开发与验证记录](docs/history.md) · [能力登记](scientific-ppt-illustration/assets/capabilities.json)

## 许可

源代码以 MIT 许可发布。公开作品页的第三方数据和软件许可按各自来源文件说明，示意图标注为 schematic 或 not to scale。

- [Rapamycin 45-step public synthesis route](docs/gallery/chemistry.md#真实天然产物长路线--public-natural-product-route)
