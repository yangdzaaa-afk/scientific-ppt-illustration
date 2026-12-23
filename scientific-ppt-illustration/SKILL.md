---
name: scientific-ppt-illustration
description: 根据用户给定的表格、构型和现有图稿绘制与精修论文 Figure、Scheme 和科研 PPT。用于 Origin 科研曲线、语义配色、视觉编码、坐标轴和图例，VESTA 批量渲染 POSCAR、CONTCAR 或 .vesta 吸附构型并分组插入 SI，多面板智能组图，已有 PPT 单个原子、箭头、标签和线宽的精确局部修改，以及联动 Word 正文、Supporting Information、学术汇报的多轮换图和印刷 PDF 导出。也用于 ChemDraw、分子、催化机理、实验装置、显微图与学术动画，按需检查论文格式一致性、符号、图号、图注及交叉引用。
---

# Scientific PPT Illustration

优先把用户提供的数据、坐标与图稿做成可发表的图。日常绘图只检查画面、标注、排版和交付文件能否正常使用，保留原始数据，不主动开展数据审查、实验合理性评判或归档清理。用户给出批量计算构型并要求加入 SI 时，先看 [VESTA 批量组图](references/vesta-si.md)。

先确定用户要交付的对象、来源文件、不可修改范围和验证级别。保护原件，所有编辑在副本中进行。只加载当前任务需要的一个入口文档和一个技术文档，不预读 references、assets 或完整能力数据库。

### 主入口顺序

复杂科研绘图、已有图稿编辑或跨文档任务先运行统一入口：

```powershell
python scripts/scientific_ppt.py --request "用户原话"
```

该入口在一次轻量进程中同时给出能力查询和组合式路由建议，然后按返回的 `load_order` 读取实现细节、建立对象清单和选择已有入口。路由结果是组合建议，不是能力限制。入口完成前不得手写 `python-pptx`、PIL、RDKit 或 PowerPoint XML 替代脚本，也不得先启动 PowerPoint 做全页导出。参考图重绘必须优先使用 `figure_reconstruction.py` 和 `references/reference-reproduction.md`，局部修改优先使用 `edit_native.py` 的 `batch_edit`、`style_batch` 或 `semantic_bind`。批量操作要求显式语义选择器和 `expected` 数量，无法绑定对象身份时报告人工确认，并继续查询完整能力目录。简单的单对象低风险修改仍可直接进入对应入口。

统一入口先保留严格能力命中，再把明确别名和能力目录中已有的语义片段合并排序。这样“子图阅读顺序和面板间距”“流路标签沿折线”“构型按位点放入 Supporting Information”等自然表达可以发现现有 Figure 重排、路径文字和 VESTA 组图入口，不需要为每个句式增加路由关键词。路由器在强触发词未命中时会调用同一能力目录产生有限的建议，仍然允许 Agent 组合其他能力或直接查询完整目录。

“检查文章格式一致性”“全文统一符号、名称、缩写和空格”“正文、SI 和图一起改”都属于本 Skill 的论文核查与联动流程。用户只给投稿目录时，从已存在的正文、SI、图版和 PDF 开始盘点，按任务准备小型核查表。期刊规则、作者用语和明确的修改授权决定哪些发现应进入修订稿。

纯文字和原生格式核查优先读取文件结构。Windows 改稿看图优先用 `origin_figures.py preview --quick` 导出受影响的页，多份 PPTX 用 `preview-batch --quick`。图片就绪后立即查图，下一次启动 PowerPoint 或交付前核对 `cleanup.json`。整套高清稿在最终版本统一导出，具体步骤见[论文图稿验证](references/quality-gates.md)。

## 任务路由

| 任务 | 入口脚本 | 首选文档 |
| --- | --- | --- |
| 所有复杂科研图稿请求的首次路由、强触发词和按需加载计划 | `scripts/task_router.py --query "请求"` | 返回结果中的 `documents` |
| 统一获得能力发现、复合任务建议和加载计划 | `scripts/scientific_ppt.py --request "请求"` | 返回结果中的 `capabilities` 和 `route` |
| Origin 多曲线配色、符号疏排、坐标范围、图例换序与出版字号 | `scripts/origin_figures.py build`，可在请求中用 `semantic_palette` 复用实体色板 | [原生科研曲线](references/origin-curves.md) |
| 按明确科学实体规划语义配色、点型、线型并检查灰度/色觉辨识度 | `scripts/semantic_palette.py request.json palette.json` | [语义配色与视觉编码](references/semantic-palette.md) |
| 批量 VASP/POSCAR 吸附构型、VESTA 工程与单原子改色、SI 计算结构组图 | 从目录或 ZIP 用 `scripts/vesta_plan.py`，已有清单用 `scripts/vesta_si.py`，白底组图用 `--renderer direct`，重复排版用 `--reuse 上轮目录`，保留手改稿并跨文档换图用 `scripts/vesta_revise.py`；Python 结构入口可传入 `semantic_palette` | `references/vesta-si.md` |
| Origin 单图、局部改图、正文/SI 组图 | `scripts/origin_figures.py`，批量独立 OPJU 与导出用 `projects`，宽窄图混排用 `request.flow=balanced` | `references/origin-figures.md` |
| PPTX 局部编辑、单原子改色、语义色板绑定、编组、已有 Figure 重排和导出 | `scripts/edit_native.py`、`scripts/figure_styles.py`、`scripts/figure_panels.py` | `references/local-editing.md`、`references/semantic-palette.md`、`references/quality-gates.md` |
| 建立可复用的 PPT 对象语义索引并查看已绑定样品、元素、分子、位点、曲线或子图 | `scripts/semantic_registry.py`，绑定使用 `edit_native.py semantic_bind` | `references/local-editing.md` |
| 多轮改稿、已有 Origin 曲线定向换数据、面板换序及正文、SI、汇报联动 | `scripts/paper_series.py`；登记或逐轮替换 `semantic_palette` 时记录版本化实体映射 | `references/paper-series.md` |
| 已有多面板 PPT 按印刷宽度导出 PDF、PNG、TIFF，保留原图像素或只重导修改页 | `scripts/origin_figures.py print`，重复导出加 `--reuse 上轮目录` | [整页投稿图](references/figure-print.md) |
| 检查科研论文格式一致性，核对正文、SI、图注和图内的名称、缩写、符号、单位与空格 | 先用 `scripts/manuscript_objects.py inspect` 盘点 DOCX，再用 `scripts/manuscript_review.py` 和 `scripts/office_documents.py text` 核对已识别规则 | `references/scientific-review.md` |
| 按作者确认的规则统一正文、SI 和可编辑图版，必要时替换 Word 图稿并核对投稿 PDF | `scripts/office_documents.py text`、`scripts/figure_revision.py`；已有多轮绑定用 `scripts/paper_series.py` | `references/manuscript-workflow.md` |
| Origin 专业谱学或定量分析 | `scripts/origin_figures.py` | `references/origin-research.md` |
| Word/PPT 术语、图注、备注和 Word 插图更新 | `scripts/office_documents.py text` | `references/office-provenance.md` |
| Word/Excel 字段更新、公式重算和宿主回读 | `scripts/office_documents.py word` / `excel` | `references/office-provenance.md` |
| 跨页样式、层位、主题、路径、连接线与图中图 | `scripts/figure_styles.py`、`scripts/edit_native.py` | `references/local-editing.md` |
| 保留已有科研装置图和机理图的连接关系，局部移动附着组件 | `scripts/edit_native.py patch` 的 `move_connected` | `references/native-connections.md` |
| 低清示意重建、限定 EMF 转换 | `scripts/figure_reconstruction.py`、`scripts/emf_native.py` | `references/figure-reconstruction.md`、`references/emf-native.md` |
| SVG 转原生路径、可编辑文字及科学标注 | `scripts/compile_svg.py` | `references/svg-documents.md` |
| PPTX 分子、原生形状或对象组的运动路径 | `scripts/powerpoint_motion.py` | `references/powerpoint-motion.md` |
| 从已有 PPT 学习母版、主题和角色样式并审阅后应用 | `scripts/template_profile.py` | `references/template-learning.md` |
| 显微图标定、局部放大图比例尺和裁切复核 | `scripts/micrograph_scale.py` | `references/micrograph-scale.md` |
| PPT 与 Word 版本比较、Origin 内容指纹和动画时间线差异 | `scripts/presentation_compare.py`、`scripts/manuscript_objects.py compare` | `references/presentation-compare.md`、`references/manuscript-objects.md` |
| 合并系列绑定、Word 版本和 PPT 版本的论文级审计 | `scripts/document_audit.py` | `references/document-audit.md` |
| 按批注或文字生成 Word 修订、逐条接受或拒绝 | `scripts/manuscript_objects.py` | `references/tracked-edits.md` |
| Origin、ChemDraw、PPT 与正文/SI 联动修订、子图标号核查 | `scripts/figure_revision.py` | `references/manuscript-workflow.md` |
| 原生 Word 题注、交叉引用、OMML、三线表及正文、SI、工作簿量值核查 | `scripts/manuscript_objects.py`、`scripts/manuscript_review.py` | `references/manuscript-objects.md` |
| Word 合并表头、长公式、批注与审稿回复 | `scripts/manuscript_objects.py` | `references/word-revisions.md` |
| 样品名、FE、收率、选择性与 Zotero 域核查 | `scripts/manuscript_review.py` | `references/scientific-review.md` |
| 论文 PDF 质量、Word 对照和原图恢复 | `scripts/paper_pdf_review.py`、`scripts/paper_pdf_restore.py` | `references/pdf-review.md` |
| 文献汇报、组会、开题与答辩 | `scripts/research_talk.py` | `references/research-talk.md` |
| Graphical Abstract、图文摘要和已有面板组合 | `scripts/graphical_abstract.py` | `references/graphical-abstract.md` |
| PDF 图表定位、显示比对及可编辑科研汇报 | `scripts/paper_pdf_regions.py`、`scripts/academic_talk.py` | `references/manuscript-objects.md` |
| 有机结构、机理、全合成路线 | `scripts/organic_synthesis.py`、`scripts/organic_events.py` | `references/organic-synthesis.md`、`references/organic-electrons.md` |
| 原生球棍图 | `scripts/scene_ball_stick.py`、`scripts/cylinder_bonds.py` | `references/ball-stick-scene.md` |
| VTK 分子、晶体、吸附、Cube | `scripts/rendered_structure.py`、`scripts/rendered_structures.py`、`scripts/rendered_fields.py` | `references/rendered-3d.md` |
| 其他几何或材料插图 | `scripts/query_capabilities.py --query "关键词"` | 只读查询结果指向的文档 |
| 科研数据筛选、PCA、UMAP、t-SNE、SHAP、SISSO 与模型诊断图 | `scripts/origin_screening.py`，按用户提供的表格结果绘制，不训练模型 | `assets/capabilities.json` 中的 C121 |
| 实验装置、H 型电解池、流动池、MEA 与反应器示意 | `scripts/apparatus_detail.py`、`scripts/visual_scenes.py` | 先查询 C091 对应入口和限制 |
| 实验装置与材料图的水平、垂直工程尺寸标注 | `scripts/dimension_annotations.py` | `references/dimension-annotations.md` |
| 沿显式折线放置可编辑科研标签 | `scripts/path_text.py` | `references/path-text.md` |
| Word 化学式、科学符号、上下标与 OMML 公式 | `scripts/office_documents.py`、`scripts/word_math.py` | 查询 C016 后按文件类型选择入口 |

## 完整能力地图

首次加载本 Skill 时先了解下面的能力边界。详细参数、输入格式、科学约束和验证证据按当前任务读取，不把能力本身藏在二级文档中。

| 能力域 | 主要任务 | 现有入口 |
| --- | --- | --- |
| 科研数据与 Origin | LSV、CV、Tafel、EIS、DRT、Cdl/ECSA、RRDE、GITT、Mott–Schottky、FE、产率、选择性、XPS/XRD/XAS、Raman/FTIR、DOS/PDOS、COHP、筛选结果 | `origin_figures.py`、`origin_analysis.py`、`origin_research.py`、`origin_screening.py` |
| 语义配色与视觉编码 | 科学实体、样品、元素、时间、温度、浓度、正负贡献、连续/发散色标、点型和线型、灰度及色觉筛选 | `semantic_palette.py`、`origin_palette.py`、`figure_styles.py`、`scientific_scales.py` |
| 化学结构与机理 | SMILES/MOL、ChemDraw、天然产物、糖类、多肽、大环、配位化合物、HAT、PCET、电子/质子转移、全合成路线和底物拓展 | `chemical_layout.py`、`chemdraw_*.py`、`organic_*.py` |
| 分子、晶体与吸附 | 球棍、空间填充、晶胞、Miller 面、吸附构型、配位多面体、VESTA 元素显示和结构验证 | `ball_stick_scene.py`、`rendered_structures.py`、`periodic_structure.py`、`vesta_*.py` |
| DFT 与计算可视化 | Cube、差分电荷密度、ELF、DOS/PDOS、能带、COHP/ICOHP、Bader、NEB、自由能图、等值面与切片 | `cube_data.py`、`rendered_fields.py`、`scalar_fields.py`、`origin_figures.py` |
| 多物理场与三维场景 | 流线、流动轨迹、扩散尾迹、矢量场、等值面、遮挡、材质、光照、阴影、三维相机和 Native/Rendered/Hybrid 输出 | `scene_*.py`、`mesh_*.py`、`material_compiler.py`、`rendered_scientific_3d.py` |
| 实验装置与材料示意 | H 型池、流动池、MEA、反应器、催化剂表面、界面、尺寸标注、工程剖面和爆炸图 | `apparatus_detail.py`、`visual_scenes.py`、`dimension_annotations.py` |
| 显微图像与定量 | TEM、SEM、HAADF-STEM、EDS、EELS、EBSD、AFM、FFT、SAED、比例尺、局部放大、轮廓和颗粒区域 | `visual_micro.py`、`micrograph_scale.py`、`origin_figures.py` |
| Figure、Scheme 与 Graphical Abstract | 不等宽面板、跨栏、嵌套面板、共享图例、证据关系、阅读顺序、期刊物理尺寸和图文摘要 | `figure_panels.py`、`figure_reflow.py`、`graphical_abstract.py`、`figure_print.py` |
| PowerPoint 精准编辑 | 原子、化学键、粒子、箭头、标签、线宽、字体、上下标、图层、材质渐变、局部移动、连接线、编组、SVG/EMF | `edit_native.py`、`figure_styles.py`、`native_connections.py`、`compile_svg.py` |
| 参考图重建与风格学习 | 参考图拆解、投影几何、遮挡、材质、模板、母版、期刊图稿和课题组风格 | `figure_reconstruction.py`、`catalog_native3d.py`、`template_profile.py` |
| Word、Excel、PDF 与论文联动 | 化学式、OMML、题注、交叉引用、三线表、修订、批注、正文/SI/汇报换图、PDF 提取和印刷检查 | `office_documents.py`、`manuscript_objects.py`、`paper_series.py`、`paper_pdf_*.py` |
| VESTA、Origin、ChemDraw 跨文档联动 | 原始工程复用、批量构型、OLE、图像资源、图号、正文和 SI 同源映射 | `vesta_plan.py`、`vesta_si.py`、`origin_revision.py`、`figure_revision.py` |
| 性能、缓存与版本维护 | ZIP 数据流复用、页级索引、对象语义缓存、增量修改、批量任务、来源哈希、版本比较和性能基准 | `office_zip.py`、`edit_native.py`、`paper_series.py`、`docs/benchmarks/workflow_measure.py` |

完整细粒度登记在 `assets/capabilities.json` 和 `assets/techniques.json`。查询时可使用中文、英文、缩写、软件名、化学式和自然语言。路由器只返回组合建议，查询结果和源码入口才是能力依据。没有命中时继续按相关能力域和别名查询，不把一次关键词漏检当成不支持。

能力查询使用确定性脚本，避免把完整 `assets/techniques.json` 放入上下文。

```powershell
python scripts/query_capabilities.py --query "关键词"
python scripts/query_capabilities.py --techniques --query "关键词"
```

对于需要多轮修改的同一份 PPTX，可以先把显式语义绑定导出为可复用索引，
后续查询会校验源文件 SHA-256，源文件发生变化时拒绝复用旧身份：

```powershell
python scripts/semantic_registry.py source.pptx --output work/semantic-index.json
python scripts/semantic_registry.py --index work/semantic-index.json --query-metadata '{"sample":"CuSA"}'
```

索引只收录 `semantic_bind` 明确写入的身份，不从颜色、位置或形状外观猜测
元素和样品。批量修改应在一次 `edit_native.py patch` 中提交多个
`batch_edit`、`semantic_bind` 或已有原生操作，让同一页只解析一次。每个批量
选择器都要给出 `expected` 数量，数量变化时整批拒绝发布，防止改稿过程中把
新增对象误归入旧语义。

首次路由、能力检索、语义索引和批量编辑的本机基准见
`../docs/benchmarks/architecture_measure.py` 与
`../docs/benchmarks/architecture_latest.json`。其中的冷启动、热调用和文件
改写时间不能当作模型推理、Office 实机渲染或模型 Token 账单。

可直接搜索“VESTA 批量构型 SI”“Origin 图例 配色”“PPT 单原子改色”“多面板”“Word SI 联动”。默认最多 8 条。若返回 matched_terms，先确认匹配关键词与用户任务相符。用 `--limit 3` 精简，按 `doc` 和 `example` 定位。查完整限制用 `--id 编号 --full`。

Origin 与混合 Figure 可在请求顶层设置 `publication_style` 为 `nature`、`jacs`、`angew` 或 `compact`，并用 `publication_column` 选择 `single` 或 `double`。预设提供物理宽度、字体、轴线和面板间距起点，显式 `request`、`journal`、`profile` 和测量结果会覆盖预设。预设是可审查的起始配置，需要结合目标期刊或用户提供的论文核对。

## 通用约束

- 保留输入数值、单位、缺口、顺序、结构连接、形式电荷、立体化学和来源指纹。没有明确授权时不拟合、平滑、归一化、补键、补路径或改变数据含义。
- 用户只要 OPJU 时只修改和验证 OPJU。用户明确要求 PPT 时才进入 OLE 替换流程。交付声明必须逐项对应实际验证。
- Origin 使用 `scripts/origin_session.py`。PowerPoint 自动化复用 `scripts/office_session.py` 的私有实例入口，Word 和 Excel 遵循同一归属规则，只关闭本任务创建的实例和文档，禁止按进程名强制结束应用。
- 已有 PPT、Word 或 OPJU 先建立来源清单。图号、页码、Origin 图页名和对象名不能互相猜测。跨文件修改使用同一术语表、图页映射和内容指纹。
- 化学式、电荷、上下标和图注使用目标软件的原生文本属性。控制码、Markdown 或 Unicode 小字不能替代原生上下标。
- 复杂任务先生成轻量预览，再做目标图和最终宿主的视觉检查。保存重开、文件哈希或 OLE 数量不能单独证明显示正确。
- 构建完成后可运行 `python scripts/origin_delivery.py output_folder`，自动核对图页映射、源图页到粘贴 OLE 的内容指纹、OLE/EMF 资源、比例、来源文件和临时文件。失败时先修复脚本报告，避免重复人工检查。

## 输出边界

Native PPT 对象保持独立可编辑。ChemDraw OLE 保持化学编辑器边界。VTK、Cube 等复杂三维主体是单个图片对象，外围文字、箭头和图例可继续使用 PPT 原生对象。不能把位图预览描述成逐对象可编辑。

## 验证级别

按任务选择最低必要级别。

- `quick` 适用于新建单图和低风险草图，检查输入、文件生成和基本结构。
- `review` 适用于已有图局部修改，检查来源指纹、目标映射、保存重开和目标预览。
- `native` 适用于用户要求宿主编辑或回写，增加 PowerPoint/Origin 实际打开、导出和重开检查。
- `scientific` 适用于复杂机理、三维结构和论文图，增加化学语义、数据一致性、最终尺寸可读性和未验证项记录。

不要为日常绘图运行完整审计。详细规则、限制和案例只在对应路由文档中按需读取。
