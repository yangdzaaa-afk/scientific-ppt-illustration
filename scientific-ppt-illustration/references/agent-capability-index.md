# 任务、底层入口与首选文档完整索引

从 Skill 根目录执行以下命令。只读与当前任务相关的小节。

以下是路由、底层执行与验收的对照，不是要求额外调用路由器。统一入口在同一次执行中完成发现与绑定。

| 用户表达 | 路由或底层入口 | 交付约束 |
| --- | --- | --- |
| `pptskill`、`用 pptskill` | `scripts/task_router.py` | 继续按科研任务路由 |
| `按参考图做 PPT`、`参考图重建`、`科研图复刻` | `scripts/reference_reconstruction.py` | Native 或 Hybrid，禁止整页图片冒充重建 |
| `可拆分编辑`、`可编辑科研图`、`原生 PPT 对象` | `scripts/reference_reconstruction.py` 或 `scripts/edit_native.py` | 运行 split-editable 交付门禁 |
| `整图转可编辑`、`不要只放图片`、`拆分成文字、箭头、线条` | `scripts/reference_reconstruction.py` | 必须声明对象级编辑边界 |
| `填充模型`、`CPK`、`Jmol`、`space-fill`、`球棍材质`、`氧化物表面` | `scripts/scientific_ppt.py` → `semantic_registry.py` → `edit_native.py` 或 `reference_reconstruction.py refresh` | 先确认结构坐标、局部配位、深度和材质边界，禁止只改渐变后声称完成三维重建 |
| `把图片放到 PPT`、`插入图片` | `scripts/graphical_abstract.py` | 可以 Rendered，但报告仍需声明边界 |


| 任务 | 入口脚本 | 首选文档 |
| --- | --- | --- |
| 三维材料与吸附构型、PBR 材质、环境光照、遮挡、透明等值面 | `rendered_scientific_3d.py` 的 `render_scientific_3d_png` 或 Scene IR 同名节点 | [光照与深度](rendered-3d.md) |
| Origin 多曲线配色、符号疏排、坐标范围、图例换序与出版字号 | 明确要求同框曲线原生分组、回 Origin 组内换色时，告诉统一入口“第一列为 X，其余列为 Y，纵轴为‘实际名称及单位’”，自动采用 `group_curves=require`；普通图保留原路径。已有单层原生组可用 `group_palette` 整组改色。 `scripts/origin_figures.py build`，可在请求中用 `semantic_palette` 复用实体色板 | [原生科研曲线](origin-curves.md) |
| 按明确科学实体规划语义配色、点型、线型并检查灰度/色觉辨识度 | `scripts/semantic_palette.py request.json palette.json` | [语义配色与视觉编码](semantic-palette.md) |
| 生成可供 Origin、Adobe、SVG、PowerPoint 和论文预览复用的色板与样式资产 | scripts/semantic_palette.py --export-dir assets --formats ...、scripts/palette_assets.py | [语义配色与视觉编码](semantic-palette.md) |
| 为热图、差分电荷密度、EXAFS 小波图等矩阵显式绑定共享/独立色标、单位、中心和归一化 | scripts/scientific_scales.py、scripts/origin_analysis.py、scripts/scalar_fields.py | [语义配色与视觉编码](semantic-palette.md) |
| 批量 VASP/POSCAR 吸附构型、VESTA 工程与单原子改色、SI 计算结构组图 | 从目录或 ZIP 用 `scripts/vesta_plan.py`，已有清单用 `scripts/vesta_si.py`，白底组图用 `--renderer direct`，重复排版用 `--reuse 上轮目录`，保留手改稿并跨文档换图用 `scripts/vesta_revise.py`；Python 结构入口可传入 `semantic_palette` | `references/vesta-si.md` |
| Origin 单图、局部改图、正文/SI 组图 | `scripts/origin_figures.py`，批量独立 OPJU 与导出用 `projects`，宽窄图混排用 `request.flow=balanced` | `references/origin-figures.md` |
| PPTX 局部编辑、单原子改色、语义色板绑定、编组、已有 Figure 重排和导出 | `scripts/edit_native.py`、`scripts/figure_styles.py`、`scripts/figure_panels.py` | `references/local-editing.md`、`references/semantic-palette.md`、`references/quality-gates.md` |
| 多轮改稿、单面板增量重绘、Origin 曲线换数据、面板换序及正文、SI、汇报联动 | `scripts/paper_series.py` 的 `artwork` 按实验键换图或换原生组，`semantic_palette` 记录版本化实体映射 | `references/paper-series.md` |
| 已有多面板 PPT 按印刷宽度导出 PDF、PNG、TIFF，保留原图像素或只重导修改页 | `scripts/origin_figures.py print`，重复导出加 `--reuse 上轮目录` | [整页投稿图](figure-print.md) |
| 检查科研论文格式一致性，核对正文、SI、图注和图内的名称、缩写、符号、单位与空格 | 先用 `scripts/manuscript_semantics.py` 建立只读语义索引，再用 `scripts/manuscript_lint.py`、`scripts/manuscript_review.py` 和 `scripts/office_documents.py text` 核对规则 | `references/manuscript-semantics-lint.md`、`references/scientific-review.md` |
| 联合分析正文、图注、SI 与已有 PPT 的科学实体和 Figure 关系 | `scripts/manuscript_visual_semantics.py`，或 `paper_series.py register` 的 `visual_semantics` | `references/manuscript-visual-semantics.md` |
| 按作者确认的规则统一正文、SI 和可编辑图版，必要时替换 Word 图稿并核对投稿 PDF | `scripts/office_documents.py text`、`scripts/figure_revision.py`；已有多轮绑定用 `scripts/paper_series.py` | `references/manuscript-workflow.md` |
| Origin 专业谱学或定量分析 | `scripts/origin_figures.py` | `references/origin-research.md` |
| Word/PPT 术语、图注、备注和 Word 插图更新 | `scripts/office_documents.py text` | `references/office-provenance.md` |
| Word/Excel 字段更新、公式重算和宿主回读 | `scripts/office_documents.py word` / `excel` | `references/office-provenance.md` |
| 跨页样式、层位、主题、路径、连接线与图中图 | `scripts/figure_styles.py`、`scripts/edit_native.py` | `references/local-editing.md` |
| 已有 PPTX 的论文组图、对照并排、共享轴对齐、跨栏与最终印刷字号 | `scripts/edit_native.py patch` 的 `reflow.flow=publication`，结合 `evidence_layout`，可选 `compact_native` | `references/evidence-layout.md` |
| 保留已有科研装置图和机理图的连接关系，局部移动附着组件 | `scripts/edit_native.py patch` 的 `move_connected` | `references/native-connections.md` |
| 低清示意重建、限定 EMF 转换 | `scripts/reference_reconstruction.py`、`scripts/emf_native.py` | `references/figure-reconstruction.md`、`references/emf-native.md` |
| SVG 转原生路径、可编辑文字及科学标注 | `scripts/compile_svg.py` | `references/svg-documents.md` |
| SVG 与 ChemDraw CDXML 显式对象局部改色并保留未选对象与化学属性 | scripts/vector_palette.py、scripts/compile_svg.py |
eferences/semantic-palette.md |
| PPTX 分子、原生形状或对象组的运动路径 | `scripts/powerpoint_motion.py` | `references/powerpoint-motion.md` |
| 从已有 PPT 学习母版、主题和角色样式并审阅后应用 | `scripts/template_profile.py` | `references/template-learning.md` |
| 显微图标定、局部放大图比例尺和裁切复核 | `scripts/micrograph_scale.py` | `references/micrograph-scale.md` |
| PPT 与 Word 版本比较、Origin 内容指纹和动画时间线差异 | `scripts/presentation_compare.py`、`scripts/manuscript_objects.py compare` | `references/presentation-compare.md`、`references/manuscript-objects.md` |
| 合并系列绑定、Word 版本和 PPT 版本的论文级审计 | `scripts/document_audit.py` | `references/document-audit.md` |
| 按批注或文字生成 Word 修订、逐条接受或拒绝 | `scripts/manuscript_objects.py` | `references/tracked-edits.md` |
| Origin、ChemDraw、PPT 与正文/SI 联动修订、子图标号核查 | `scripts/figure_revision.py` | `references/manuscript-workflow.md` |
| 原生 Word 题注、交叉引用、OMML、三线表及正文、SI、工作簿量值核查 | `scripts/manuscript_objects.py`、`scripts/manuscript_review.py` | `references/manuscript-objects.md` |
| Word 段落角色、表格结构、题注编号和引用顺序检查 | `scripts/manuscript_semantics.py`、`scripts/manuscript_lint.py`、`presets/*.json` | `references/manuscript-semantics-lint.md` |
| Word 合并表头、长公式、批注与审稿回复 | `scripts/manuscript_objects.py` | `references/word-revisions.md` |
| 样品名、FE、收率、选择性与 Zotero 域核查 | `scripts/manuscript_review.py` | `references/scientific-review.md` |
| 论文 PDF 质量、Word 对照和原图恢复 | `scripts/paper_pdf_review.py`、`scripts/paper_pdf_restore.py` | `references/pdf-review.md` |
| 文献汇报、组会、开题与答辩 | `scripts/research_talk.py` | `references/research-talk.md` |
| Graphical Abstract、图文摘要、多个独立可编辑 PPT 排成一页文章 Figure（2×2、a–d 等） | `scripts/scientific_ppt.py` 传入依序排列的每个 PPTX；已有审阅计划也可用 `scripts/graphical_abstract.py` | `references/graphical-abstract.md` |
| PDF 图表定位、显示比对及可编辑科研汇报 | `scripts/paper_pdf_regions.py`、`scripts/academic_talk.py` | `references/manuscript-objects.md` |
| 有机结构、机理、全合成路线 | `scripts/organic_synthesis.py`、`scripts/organic_events.py` | `references/organic-synthesis.md`、`references/organic-electrons.md` |
| 桥联配体、配位几何、η/κ/μ、cis/trans 和 fac/mer | `coordination_diagram` 生成 PowerPoint 原生组合，按给定槽位连线 | [配位示意与端点顺序](organic-biomolecules.md) |
| 原生球棍图 | `scripts/scene_ball_stick.py`、`scripts/cylinder_bonds.py` | `references/ball-stick-scene.md` |
| 可执行 Scene IR（`schema_version:1` + `page` + `objects`）→ 原生 PPTX；`scene_compile` 路由经扩展注册表（以 --list-kinds 实测为准） | `scripts/scene_compiler.py`、`scripts/scene_registry.py` | `references/scene-compiler.md` |
| CIF/POSCAR 晶胞、配位多面体、晶轴与 Miller 面（VESTA 配色）；`crystal_structure` 路由 | `scripts/crystal_scene.py`、`scripts/periodic_structure.py` | `references/scene-compiler.md`、`references/periodic-solids.md` |
| 场景工作流：读取 Scene IR 和可选的真实手改 PPTX（不制造模拟编辑）→三方差异→有限更新或真实冲突解析；仅显式接受才生成新基线；`scene_workflow` 路由 | `scripts/scene_workflow.py`、`scripts/scene_update.py`、`scripts/scene_resolution.py`、`scripts/scene_baseline.py` | `references/scene-compiler.md`、`references/scene-baseline.md`、`references/scene-resolution.md` |
| VTK 分子、晶体、吸附、Cube | `scripts/rendered_structure.py`、`scripts/rendered_structures.py`、`scripts/rendered_fields.py` | `references/rendered-3d.md` |
| 其他几何或材料插图 | `scripts/query_capabilities.py --query "关键词"` | 只读查询结果指向的文档 |
| 记录语义色板、联合分析和代表性工作流的端到端耗时与源代码 Token 估计 | 完整仓库根目录：`python docs/benchmarks/workflow_measure.py`（维护基准） | `references/performance-benchmark.md` |
| 科研数据筛选、PCA、UMAP、t-SNE、SHAP、SISSO 与模型诊断图 | `scripts/origin_screening.py`，按用户提供的表格结果绘制，不训练模型 | `assets/capabilities.json` 中的 C121 |
| 实验装置、H 型电解池、流动池、MEA 与反应器示意 | `scripts/apparatus_detail.py`、`scripts/visual_scenes.py` | 先查询 C091 对应入口和限制 |
| 实验装置与材料图的水平、垂直工程尺寸标注 | `scripts/dimension_annotations.py` | `references/dimension-annotations.md` |
| 沿显式折线放置可编辑科研标签 | `scripts/path_text.py` | `references/path-text.md` |
| Word 化学式、科学符号、上下标与 OMML 公式 | `scripts/office_documents.py`、`scripts/word_math.py` | 查询 C016 后按文件类型选择入口 |

能力查询使用确定性脚本，避免把完整 `assets/techniques.json` 放入上下文。

```powershell
python scripts/query_capabilities.py --query "关键词"
python scripts/query_capabilities.py --techniques --query "关键词"
```


## 统一主入口与完整能力感知

Agent 首次接到科研绘图或科研文档请求时，先运行统一入口。材料齐全就用 `--brief --execute` 一次生成候选文件或检查报告。只有需要查入口和材料时才单用 `--brief`。不要为已支持的任务另写调用脚本。

查入口时也传同一批 `--source`。若返回 `source_binding`，其中的 executor、已绑定参数和 run_output 对应实际入口；缺少执行用的 `--output` 不等于缺少原始数据。若有 `input_issue`，先处理已提供文件的具体问题。绑定不是出图或验收。

```powershell
python scripts/scientific_ppt.py --brief --request "用户原话"
python scripts/scientific_ppt.py --brief --execute --request "画一张 H 型电解池示意图，放在一页可编辑的 PPT 里。" --output cell.pptx
python scripts/scientific_ppt.py --brief --execute --request "用 SMILES CC(=O)N 画分子结构" --output molecule.pptx
```

H 型池、三电极池和流动池可直接生成带中文标注的概念图。用户指定尺寸或额外部件时，提供场景配置。单个明确的 SMILES 可直接生成 ChemDraw 嵌入对象，合成路线仍须提供结构和步骤。显微图、场数据和三维构型需成稿时加 `--assemble` 并指定新目录。跨图配色、审稿回复、ChemDraw 替换及桌面软件权限见[统一执行示例](workflow-execution.md)。

省略 --brief 可返回强触发任务路由、完整能力目录候选、组合工作流、所需文档和 Native、Hybrid、Rendered 交付边界；`--brief` 同时给出 `parameters`（journal、documents、targets、entities、xrd、operations 等已解析参数）、`missing_inputs` 与 `protected_scope`/`preserve_unspecified` 保护范围，执行时须保持不变。路由结果是建议，遇到复合任务、否定条件或首次未命中的自然语言，应继续查看 `capabilities`、`matches` 和相关分类，不得据此判断项目不支持。只有在目录、入口脚本和参考文档均未提供可复用路径时，才考虑写新的小脚本。

按实际步骤说明 Skill 做了什么。路由、只读清点、调用会话管理器、预览和结构校验都不能证明完成改图。报告实际执行修改的入口、对象及保留的编辑能力。若专用操作需要额外脚本，说明该部分的实现和验证范围，不能事后对图片做无关微调来声称原生修改。

`assets/capabilities.json` 是持续维护的细粒度能力数据库。它同时记录科研领域、术语和别名、输入输出、调用入口、依赖、平台要求、实现状态、验证证据和可编辑边界。`query_capabilities.py` 的严格查询用于精确或验证场景，`discover()` 用于首次自然语言规划。详细参数、算法约束和示例按需读取对应 `references/*.md`，功能本身保持在能力地图中可见。

持久对象身份使用 `scripts/semantic_registry.py` 建立。样品、元素、分子、反应位点、数据系列和子图可通过 `semantic_id`、`role`、`element`、`metadata` 绑定到源文件对象。源文件 SHA-256 变化时旧索引会拒绝复用，避免把上一版对象误用于新图稿。

原生对象的批量修改优先使用 `scripts/edit_native.py` 的 `batch_edit` 或 `style_batch`。可按语义绑定、名称前后缀、元素、角色和元数据选择对象，并用 `expected` 数量保护修改范围。多个对象的字体、字号、颜色、填充、描边、线宽、透明度、渐变站点、位置、文本和公式修改应在一次调用中完成，失败时不得发布半成品。

本地架构基准位于 `docs/benchmarks/architecture_measure.py`，结果写入
`docs/benchmarks/architecture_latest.json`。它只报告本地路由、索引和 OOXML 批量编辑耗时，不冒充 PowerPoint、Origin 或 VESTA 实机耗时。
