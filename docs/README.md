<p align="center"><a href="../README.md">首页</a> · <b>中文</b> · <a href="index.en.md"><b>English</b></a> · <a href="gallery/README.md">作品</a></p>

# Scientific PPT Illustration 文档

[完整能力](capabilities.md) · [论文工作流](publication.md) · [编辑与兼容性](editability.md) · [技术架构](architecture.md) · [开发规划](roadmap.md) · [更新记录](history.md)

要试用工具，可先[生成双路进料装置图](../README.md#快速开始)。要在现有图上修改，可直接从[作品页](gallery/README.md)下载 PPTX、OPJU 或网格文件。

## 安装

推荐 Python 3.13。选择兼容的 Python 环境，在终端依次执行下列命令。仓库和内层 Skill 文件夹同名，以下命令在内层目录运行。

```sh
git clone --depth 1 https://github.com/yangdzaaa-afk/scientific-ppt-illustration.git
cd scientific-ppt-illustration/scientific-ppt-illustration
python -m pip install -r requirements.txt
python scripts/origin_figures.py --help
python scripts/origin_figures.py scenes assets/visual-scenes-example.json ../work/device
```

生成的 `../work/device/scenes.pptx` 有两页。再次运行时请换用新输出目录。JSON 中的相对输入路径从配置文件所在目录解析。

### 用一句话生成候选稿

在内层目录运行下列命令，可得到一页带中文电极标注的可编辑概念图。

```sh
python scripts/scientific_ppt.py --brief --execute --request "画一张 H 型电解池示意图，放在一页可编辑的 PPT 里。" --output cell.pptx
```

省略 `--execute` 和 `--output` 可先查所需输入。更多示例见[统一执行指南](../scientific-ppt-illustration/references/workflow-execution.md)，实测范围见[Windows 验收记录](../evidence/unified-execution-20261224.md)。

### 在 Codex 中使用

将包含 [SKILL.md](../scientific-ppt-illustration/SKILL.md)、`scripts`、`assets` 和 `references` 的整个内层目录复制到 `~/.codex/skills/scientific-ppt-illustration/`，重启 Codex。已安装过时先保留本地修改。也可独立使用 CLI。两种方式都无需注册 MCP。

如需让只显示技能名的客户端更容易找到 Word 和 Origin，请在仓库根目录运行 `python tools/skill_bundle.py --zip skills.zip`。把压缩包里的三个目录并排安装到技能目录，勿把入口嵌入主包。升级前先核对本地修改，安装后从仓库运行 `python tools/skill_bundle.py --check ~/.codex/skills`（Windows PowerShell 用 `--check "$HOME/.codex/skills"`）。旧版单目录可直接使用主入口，但缺少两个按任务命名的发现入口。校验只读，不覆盖任何文件。这是完整的版本清单包，含随包图库、测试和核验材料；能力目录会读取其中部分实例与证据，不要单独删除这些目录。检查只核对清单内的文件，不证明客户端已自动选中技能。

### 按任务选择依赖

基础包仅包含 `python-pptx` 和 `lxml` 及其依赖。需要其他功能时，按表中的文件安装，例如 `python -m pip install -r requirements-micro.txt`。每份清单会引入所需的基础包。

| 任务与依赖 | 运行条件 |
| --- | --- |
| 原生示意图与装置<br>[基础](../scientific-ppt-illustration/requirements.txt) · [几何](../scientific-ppt-illustration/requirements-geometry.txt) | 多边形布尔运算等用 Shapely。泡沫组件另需 SciPy |
| 周期晶体与 CIF<br>[科学结构](../scientific-ppt-illustration/requirements-scientific.txt) | 按清单安装配套的 pymatgen 和 pymatgen-core |
| Origin 工程与组图<br>[Origin](../scientific-ppt-illustration/requirements-origin.txt) · [专业分析](../scientific-ppt-illustration/requirements-origin-research.txt) | 生成 OPJU 需 Windows 桌面版 OriginPro。将图页作为 OLE 嵌入另需桌面版 PowerPoint |
| 显微与颗粒定量<br>[显微](../scientific-ppt-illustration/requirements-micro.txt) | 物理长度需标定。分割使用 scikit-image |
| 降维、模型诊断<br>[筛选](../scientific-ppt-illustration/requirements-screening.txt) | UMAP 按需加载。只生成分析结果时可省去 `--build` |
| DFT 与多物理场<br>[三维场](../scientific-ppt-illustration/requirements-fields.txt) | 用 PyVista 和 VTK 处理结果。渲染需要可用的图形后端 |
| 参考论文排版<br>[PDF 样式](../scientific-ppt-illustration/requirements-pdf-style.txt) | 已转曲或仅有图片的文字无法恢复字体信息 |
| 化学结构<br>[ChemDraw](../scientific-ppt-illustration/requirements-chemdraw.txt) | RDKit 构建需支持 CDX。编辑 OLE 需兼容的 ChemDraw 宿主 |

PowerPoint 原生形状可由 Python 直接生成。Origin 和 Office 的 Windows COM 自动化依赖安装、许可和本机注册。macOS 上已有部分 PowerPoint 实机记录。Linux 可运行兼容的 Python 流程。网页版、其他办公软件和不同设备的字体及 OLE 显示需按实际环境判断。

## 按工作选择入口

| 要完成的工作 | 入口与示例 |
| --- | --- |
| 画曲线、误差棒和多变量图 | [列与系列](../scientific-ppt-illustration/references/origin-curves.md) · [统计与多变量](../scientific-ppt-illustration/references/general-scientific-visualization.md) · [双轴与组合图](../scientific-ppt-illustration/references/origin-combo.md) |
| 做定量分析 | [电化学与谱学](../scientific-ppt-illustration/references/origin-research.md) · [原位光谱](../scientific-ppt-illustration/references/operando.md) · [DRT、分峰与 SHAP](../scientific-ppt-illustration/references/origin-advanced.md) · [SISSO](../scientific-ppt-illustration/references/sisso.md) |
| 绘制有机合成路线与底物拓展 | [风格、构象与编辑](../scientific-ppt-illustration/references/organic-synthesis.md) · [三篇论文选段](gallery/organic-pressure-study/README.md) · [电子转移](gallery/organic-mechanism-study/README.md) |
| 画材料、机理和装置 | [场景参数](../scientific-ppt-illustration/references/visual-scenes.md) · [位点与吸附](../scientific-ppt-illustration/references/adsorption-scene.md) · [装置细节](../scientific-ppt-illustration/references/apparatus-detail.md) · [构图与材质](../scientific-ppt-illustration/references/scientific-design.md) |
| 画结构和计算结果 | [晶体](../scientific-ppt-illustration/references/periodic-solids.md) · [分子](../scientific-ppt-illustration/references/chem-scheme.md) · [体数据与场](../scientific-ppt-illustration/references/visual-fields.md) |
| 处理显微图和标尺 | [原图、局部放大、FFT 和 Mapping](../scientific-ppt-illustration/references/visual-micro.md) · [共聚焦实例](gallery/README.md#显微图像) |
| 形成正文、SI 与组会图 | [工作流](../scientific-ppt-illustration/references/research-pipeline.md) · [样式与字号](../scientific-ppt-illustration/references/paper-scope.md) · [组排与嵌入](../scientific-ppt-illustration/references/origin-figures.md) · [跨设备字体](../scientific-ppt-illustration/references/device-fonts.md) |
| 修改已有工程 | [Origin 局部修订](../scientific-ppt-illustration/references/origin-changes.md) · [场景更新](../scientific-ppt-illustration/references/scene-update.md) · [原作者与来源](../scientific-ppt-illustration/references/office-provenance.md) |

## 开发与验证

[能力登记](../scientific-ppt-illustration/references/capabilities.md)区分实现、部分支持、工作流程、实验项和规划项。[技法索引](../scientific-ppt-illustration/references/techniques.md)和[场景协议](../scientific-ppt-illustration/references/scene-compiler.md)适合查找可复用的接口。部分历史示例的 shell 命令允许用 `GEOMETRY_PYTHON` 或 `OFFICE_PYTHON` 选择解释器，默认使用 `python`。

- [运行环境](../scientific-ppt-illustration/references/runtime.md) · [Windows 原生对象](../scientific-ppt-illustration/references/windows-ole-checks.md) · [ChemDraw 编辑边界](../scientific-ppt-illustration/references/chemdraw-ole.md)
- [开发与验证记录](history.md) · [发布说明](../PUBLIC_RELEASE_REVIEW.md) · [文件校验值](../SHA256SUMS) · [第三方声明](../THIRD_PARTY_NOTICES.md) · [Benchmarks](benchmarks/README.md)
- [标识](brand/mark.svg) · [横幅](brand/banner.svg) · [分享图](brand/social-preview.png) · [分享图源文件](brand/social-preview.svg)
