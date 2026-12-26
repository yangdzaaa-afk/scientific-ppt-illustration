---
name: scientific-ppt-illustration
description: pptskill。科研改稿中说“我们自己的 PPT skill”、只报 Figure 或 SI 子图号、接着截图要求微调时使用。处理 Origin/OPJU 和 PPT 嵌入图的晶面标注、曲线渐变、谱图取样圈、放大窗、饼图、语义配色、坐标轴与图例。用于“用pptskill做一个这个图”、参考图复刻、拆成可编辑 PPT、视觉验收、多面板组图、单原子与标签精修、正文和 SI 手改稿换图、Word 图注和交叉引用、印刷 PDF 与学术汇报。也用于 VESTA 批量渲染 POSCAR、CONTCAR 或 .vesta 构型，ChemDraw、分子、催化机理、实验装置、显微图与学术动画。
---

# Scientific PPT Illustration

Word 全文任务先区分只读提取、检查和实际排版。见[论文语义与原生样式](references/manuscript-semantics-lint.md)。提取摘要、关键词用 `manuscript_semantics`。正文与 SI 互引核查同时传入两份 DOCX。批量排版用 `manuscript_format`，混合段只改域和对象之外的普通文字。JACS 无模板 Article 可按名称选用内置规则，其他期刊先查官方指南或作者模板，按核实的要求生成规范。图稿配色与正文、SI 排版一起做时走 `paper_series.step` 的 `word_styles`、`palette_bindings` 和 `origin_palette`。报告保护项及未验证的分页和图稿。只要求检查时禁止写稿。

有真实 Gaussian Cube 并要求 PPT 原生可编辑等值面时，直接将 Cube 与明确的单阈值或正负幅值交给统一入口；它会用共享相机生成可编辑面片，不默认转成 PNG。单位、预算和再编辑见[原生体数据等值面](references/volume-geometry.md)。

需要“拖动小圈，大圈数据跟着变”或“拖大圈，曲线一起移动”时用 [Origin 联动放大图](references/origin-figures.md) 和 `scripts/origin_lens.py`。默认小圈调整范围，大圈移动整层。旧版双层工程可用 `--upgrade` 在新文件修复。

Origin 图放进 PPT 时，默认使用带源数据表的嵌入式 Origin Graph OLE 和 EMF 矢量预览。新图、改图和换数据都走 `origin_figures.transfer`，在私有实例临时启用工作簿保存，不依赖用户的系统变量。核对实际嵌入内容、工作表和必要公式。仅有静态图片、外链或隐藏曲线数据时明确说明缺口。没有源表的旧图不能宣称恢复了工作表。

科研图稿的追问沿用本 Skill、用户最后指定的目录和最新手调稿。将“再往下”“拖不动”等短句与已确认的图号、目标和固定项一起交给统一入口。用户只问怎么操作时先查对象类型，再说明对应软件中的可行步骤，不写回文件。SI 是范围提示，不能据此扩展到 Word 或其他版本。

谱图局部修改和 Origin 饼图先看[源图定位与饼图](references/origin-figures.md)。取样圈、放大窗和放大数据范围分别确认。禁止用整页 PNG 替换原有 OLE 或用移动整张图片代替图内修改。手动改过 PPT 后，先重新读取保存稿和指纹，明确要求同步时才更新图片与图注。文件占用或指纹变化时保留候选稿，禁止绕过锁强行覆盖。

XRD 参考峰标注、XPS/XANES/EXAFS 曲线及填充修改用 `origin_spectra`，先定位工程和数据集；XRD 可直接按物相名或 CIF 从内置 COD 物相库生成参考晶面标签，也可对原始扫描自动寻峰并按候选物相给出证据，候选物相筛选、辐射换算与科学边界见 [XRD 物相库](references/xrd-phases.md)。XANES 吸收边/白线与放大窗口用 `origin_spectra xanes`，EXAFS 轴标题与相位校正提示见 [Origin 图表](references/origin-figures.md)；“XANES 近边放大并保留 Origin 联动”可由 `origin_lens.magnify_from_data`（或 JSON 规格 `technique: XANES`）自动分析并建双圈；“原始 XRD 识别物相并生成带晶面标注和棒图的 Origin 工程”由 `xrd_pipeline.run` 串联寻峰、筛选与原生标注。对数轴或断轴联动放大图用 `origin_lens` 的 `axes`。查刊用 `journal_guidelines`，50 本常用期刊可先用 `journal_library` 离线取官方指南规范（规则带原文引用与快照日期），复核后把规范传给 `manuscript_format`；合规值不改写、推荐类规则不强制，章节、复杂表头、分节页眉页脚及目录用 [layout](references/manuscript-semantics-lint.md)。从正文、SI 自动建立 PPT 和 Origin 配色绑定用 [auto_bind_manuscript](references/paper-series.md)，保留歧义项供复核。

优先把用户提供的数据、坐标与图稿做成可发表的图。已有分析任务配置、只想先看数值结果时，用统一入口说“按这份任务配置只做数据分析，不画图”，可在不启动 Origin 的情况下输出报告、派生表和后续[建图请求](references/origin-research.md)。日常绘图只检查画面、标注、排版和交付文件能否正常使用，保留原始数据，不主动开展数据审查、实验合理性评判或归档清理。用户给出批量计算构型并要求加入 SI 时，先看 [VESTA 批量组图](references/vesta-si.md)。

先确定用户要交付的对象、来源文件、不可修改范围和验证级别。保护原件，所有编辑在副本中进行。只加载当前任务需要的一个入口文档和一个技术文档，不预读 references、assets 或完整能力数据库。

“检查文章格式一致性”“全文统一符号、名称、缩写和空格”“正文、SI 和图一起改”都属于本 Skill 的论文核查与联动流程。用户只给投稿目录时，从已存在的正文、SI、图版和 PDF 开始盘点，按任务准备小型核查表。期刊规则、作者用语和明确的修改授权决定哪些发现应进入修订稿。

纯文字和原生格式核查优先读取文件结构。Windows 改稿看图优先用 `origin_figures.py preview --quick` 导出受影响的页，多份 PPTX 用 `preview-batch --quick`。多轮换图可用 `paper_series.py step ... --quick` 或 `figure_revision.py ... --quick`，文件发布后由独立进程完成清理。图片就绪后立即查图，下一次启动 PowerPoint 或交付前核对 `cleanup.json`。整套高清稿在最终版本统一导出，具体步骤见[论文图稿验证](references/quality-gates.md)。

## 统一主入口与完整能力感知

Agent 首次接到科研绘图或科研文档请求时，先运行统一入口。材料齐全就用 `--brief --execute` 一次生成候选文件或检查报告。只有需要查入口和材料时才单用 `--brief`。不要为已支持的任务另写调用脚本。

查入口时也传同一批 `--source`。若返回 `source_binding`，其中的 executor、已绑定参数和 run_output 对应实际入口；缺少执行用的 `--output` 不等于缺少原始数据。若有 `input_issue`，先处理已提供文件的具体问题。绑定不是出图或验收。

```powershell
python scripts/scientific_ppt.py --brief --request "用户原话"
python scripts/scientific_ppt.py --brief --execute --request "画一张 H 型电解池示意图，放在一页可编辑的 PPT 里。" --output cell.pptx
python scripts/scientific_ppt.py --brief --execute --request "用 SMILES CC(=O)N 画分子结构" --output molecule.pptx
```

H 型池、三电极池和流动池可直接生成带中文标注的概念图。用户指定尺寸或额外部件时，提供场景配置。单个明确的 SMILES 可直接生成 ChemDraw 嵌入对象，合成路线仍须提供结构和步骤。显微图、场数据和三维构型需成稿时加 `--assemble` 并指定新目录。跨图配色、审稿回复、ChemDraw 替换及桌面软件权限见[统一执行示例](references/workflow-execution.md)。

省略 --brief 可返回强触发任务路由、完整能力目录候选、组合工作流、所需文档和 Native、Hybrid、Rendered 交付边界；`--brief` 同时给出 `parameters`（journal、documents、targets、entities、xrd、operations 等已解析参数）、`missing_inputs` 与 `protected_scope`/`preserve_unspecified` 保护范围，执行时须保持不变。路由结果是建议，遇到复合任务、否定条件或首次未命中的自然语言，应继续查看 `capabilities`、`matches` 和相关分类，不得据此判断项目不支持。只有在目录、入口脚本和参考文档均未提供可复用路径时，才考虑写新的小脚本。

按实际步骤说明 Skill 做了什么。路由、只读清点、调用会话管理器、预览和结构校验都不能证明完成改图。报告实际执行修改的入口、对象及保留的编辑能力。若专用操作需要额外脚本，说明该部分的实现和验证范围，不能事后对图片做无关微调来声称原生修改。

`assets/capabilities.json` 是持续维护的细粒度能力数据库。它同时记录科研领域、术语和别名、输入输出、调用入口、依赖、平台要求、实现状态、验证证据和可编辑边界。`query_capabilities.py` 的严格查询用于精确或验证场景，`discover()` 用于首次自然语言规划。详细参数、算法约束和示例按需读取对应 `references/*.md`，功能本身保持在能力地图中可见。

持久对象身份使用 `scripts/semantic_registry.py` 建立。样品、元素、分子、反应位点、数据系列和子图可通过 `semantic_id`、`role`、`element`、`metadata` 绑定到源文件对象。源文件 SHA-256 变化时旧索引会拒绝复用，避免把上一版对象误用于新图稿。

原生对象的批量修改优先使用 `scripts/edit_native.py` 的 `batch_edit` 或 `style_batch`。可按语义绑定、名称前后缀、元素、角色和元数据选择对象，并用 `expected` 数量保护修改范围。多个对象的字体、字号、颜色、填充、描边、线宽、透明度、渐变站点、位置、文本和公式修改应在一次调用中完成，失败时不得发布半成品。

本地架构基准位于 `docs/benchmarks/architecture_measure.py`，结果写入
`docs/benchmarks/architecture_latest.json`。它只报告本地路由、索引和 OOXML 批量编辑耗时，不冒充 PowerPoint、Origin 或 VESTA 实机耗时。

### 科研图稿的快速迭代路径

复杂图稿反复修改时，先把同一轮的结构、颜色、标签和文字修改合并为一次批量操作，再用一次批量预览比较候选稿。不要每改一个球、标签或箭头就重新启动 PowerPoint、重新导出 PDF 和重新执行完整审查。

```powershell
python scripts/iteration_preview.py iteration.json preview --cache-dir .preview-cache
```

`iteration.json` 使用 `decks` 列表，每项包含 `source`，可选 `slides`、`width_px`、`label` 和 `roundtrip`。该入口按源文件 SHA-256、页码、预览宽度和 roundtrip 选项缓存结果。未变化的候选稿直接复用 PNG，变化的候选稿在同一个私有 PowerPoint 会话中批量导出。迭代预览默认只导出受影响页面和 PNG，不生成 PDF，也不做完整审查。

迭代阶段使用 `iteration_preview.py` 或 `figure_panels.py preview-batch --quick`。最终候选确定后只运行一次 `powerpoint_visual_review.py`，执行重开、对象清单、PNG 和 PDF 验收。Word 预览同样只导出受影响页，Origin 和 VESTA 批量任务复用同一软件会话。禁止在临时脚本中反复直接调用 `win32com.client.DispatchEx`，统一使用 `office_session.py`、批量入口和缓存入口。

每一轮预览应先汇总碰撞、遮挡、越界、字号和科学语义问题，再一次性提交修复。不要把“生成候选、导出、查看、只改一个对象”串成几十个独立回合。路由结果中的 `performance_mode=cached_batch_preview` 和 `iteration_entry` 是所有复杂图稿任务的默认执行提示。

### 复杂图稿任务契约

参考图、已有论文组图和三维机理图在编辑前先冻结任务契约。契约用于保存来源哈希、任务范围、排除范围、不可变视觉约束、面板科研角色、交付边界和验收门禁。它解决了多轮修改中反复丢失用户要求、误把局部修补当成整体重建以及把结构检查当成视觉验收的问题。

```powershell
python scripts/figure_task_contract.py prepare figure_request.json figure_contract.json
python scripts/figure_task_contract.py validate figure_contract.json --require-outputs
```

`figure_request.json` 至少列出 `sources`、`outputs`、`scope.include`、
`scope.exclude`、`constraints`、`panels`、`delivery_mode` 和
`verification`。复杂三维面板的约束必须写明是否保留材质、光照、前后深度、
空间连续性、局部配位和参考图的视觉重心。契约中的源文件哈希变化或必需门禁
缺失时，编辑结果不得发布。

契约不能推断化学结构，也不能替代人工确认。它的作用是锁定已经确认的决定，
并让后续脚本能够拒绝越界修改。`review.status=pass` 只有在
`reference_comparison`、`print_scale`、`semantic_objects` 和
`delivery_boundary` 等实际完成项都被记录后才有效。

### 现有 PPT 的三维与材质修改边界

`edit_native.py` 的批量渐变修改只改变已有原生形状的外观。它不能把一组没有
语义和深度信息的渐变球自动变成真实的填充模型、氧化物结构或连续三维表面。
对已有 PPT 进行 CPK、Jmol、space-fill 或氧化物区域修改时，先建立
`semantic_registry.py` 索引和 `semantic_bind`，再决定使用
`edit_native.py batch_edit` 还是 `reference_reconstruction.py refresh`。
没有结构坐标、键连接、深度层或局部配位定义时，只能报告“颜色和材质已修改”，
不能报告“结构已重建”。

当参考图包含球体光照、遮挡、表面厚度、连续颗粒或材料界面时，必须把这些
内容列为视觉验收项。`audit_pptx.py` 通过只代表 OOXML 结构通过，不能代表
三维效果、科学语义或印刷尺寸下的审美通过。应在同一轮保存结构报告、实际
PowerPoint 预览和目标物理尺寸预览，并分别标记 `structural`、`host_visual`
和 `print_scale` 状态。

显微原图不做“矢量真值”重建。要从 SEM/TEM TIFF、PNG 或 JPEG 做文章 panel 时，若用户同意保留原图，使用[原始图像→可编辑比例尺和 ROI](references/visual-micro.md)；无可信物理标定不画物理标尺，不凭外观报粒子数/真实立体尺寸。

## 任务路由

### 主入口与强触发词

遇到以下请求时，先调用 `scripts/task_router.py` 或
`query_capabilities.route_task()`，再进入对应工作流。强触发词优先于通用的
图片插入或普通 PPT 生成入口。

| 用户表达 | 强制入口 | 交付约束 |
| --- | --- | --- |
| `pptskill`、`用 pptskill` | `scripts/task_router.py` | 继续按科研任务路由 |
| `按参考图做 PPT`、`参考图重建`、`科研图复刻` | `scripts/reference_reconstruction.py` | Native 或 Hybrid，禁止整页图片冒充重建 |
| `可拆分编辑`、`可编辑科研图`、`原生 PPT 对象` | `scripts/reference_reconstruction.py` 或 `scripts/edit_native.py` | 运行 split-editable 交付门禁 |
| `整图转可编辑`、`不要只放图片`、`拆分成文字、箭头、线条` | `scripts/reference_reconstruction.py` | 必须声明对象级编辑边界 |
| `填充模型`、`CPK`、`Jmol`、`space-fill`、`球棍材质`、`氧化物表面` | `scripts/scientific_ppt.py` → `semantic_registry.py` → `edit_native.py` 或 `reference_reconstruction.py refresh` | 先确认结构坐标、局部配位、深度和材质边界，禁止只改渐变后声称完成三维重建 |
| `把图片放到 PPT`、`插入图片` | `scripts/graphical_abstract.py` | 可以 Rendered，但报告仍需声明边界 |

用户给图说“做一个这个图”时，先用带源文件的统一发现 `python scripts/scientific_ppt.py --brief --request "用户原话" --source reference.png`，取得 `reference_inspection`（指纹、像素候选区域及现有 `capability_handoffs`）；再读[参考图重建](references/figure-reconstruction.md)。复杂参考使用 Agent 自己审视原图并整理计划，不要求用户手写日常 JSON。`--execute` 遇到无法精确恢复的裸参考图会返回这个可执行下一步提示，不把平面色块或整页图当重绘成果。将审阅后的计划 JSON 与原图一起传入统一入口（两个 `--source`），会真正调用专用重建器的材质、关系、渐变尾迹、粒子场及构图模块；需要其他高级原生几何时直接在同一重建计划内提供 `scene_ir`（`advanced_plan_template`），保持原图指纹、页面比例、实际扩展注册表及输出的 `scene.source.json`、`scene.record.json`、PPTX、必要侧车。再编辑优先用 `scene_workflow` 的受支持源属性或 `edit_native` 的稳定语义 ID；复杂属性更新要明确核对，不能用旧 `refresh` 静默改写高级场景。 若用户已经亲手修改高级组件，先按[接受基线](references/scene-baseline.md)检查并明确接受实际修改，再把已验证的 `accepted-1/scene.json` 传给统一自然语言入口，续用接受的原生 PPTX，而不是从干净场景重新编译。`python scripts/scene_compiler.py --list-kinds` 展示当前可注册的实际生成器与字体回执，直接 `--scene scene.json --output result.pptx` 默认使用扩展注册表，只有明确需要核心轻量注册表才加 `--registry core`。注意注册种类不等于所有可选宿主依赖已安装。在安装目录运行脚本，避免复制单个脚本到任务目录。逐个面板列出主体轮廓、遮挡、光照、波形、箭头起止、图例与差异。球阵列用同一投影面的 surface，粒子用 sphere，避免用等大平涂圆点替代具有明暗的曲面。对照组的物种、数量、迁移路径需分别查图，不能整组平移复制。 当用户说“照参考图画晶胞/球棍”时，PNG/JPEG 是视觉来源，按参考图计划重建（非真实坐标推断）；CIF/POSCAR 则进入晶体结构编译。两种来源同时给出而未明确绑定时，分别保留并说明边界，不将图片当结构或静默忽略。

参考图的**默认目标是忠实还原原有风格与含义，而不是统一美化**。平面、线稿、朴素论文示意图使用简单原生形状、源线宽和实色，不因具备光泽、阴影或三维能力就擅自加入。只有参考图实际具有相应视觉特征，或用户明确要求美化增强时才选高级材质、投影、光照。测试复杂高光示意是为了验证能力上限，不是每张图的固定模板。复核源图和输出的风格边界、信息密度、遮挡和科学语义，优先保真。 实际参考图计划默认 `style_policy:{"mode":"preserve"}`，若本轮用户明确要求新增效果，记录并核对 `style_policy:{"mode":"enhance","requested_change":"用户明确要求的变化"}`；不能让旧计划覆盖当前“保持原样”，也不能把要求增强的裸图平面复刻就称为完整交付。

参考图中的斜视颗粒阵列、催化剂基底与层状表面，没有 CIF/XYZ 而有可观察的行列和轮廓时，可选 [projected_surface 投影排布](references/projected-surface.md)：依明确遮挡次序绘制、整面共享光向，仍可按行、列、材质键批量再编辑。不要把屏幕排布当成真实晶格。

参考图重建的专用入口如下。先 `inspect` 获取源图哈希，再由用户或审阅后的
计划列出对象，最后 `build`。复杂三维主体可以交付 Hybrid，不能把整张参考图
直接放入页面后声称已经完成原生重建。

```powershell
python scripts/reference_reconstruction.py inspect reference.png
python scripts/reference_reconstruction.py plan request.json plan.json
python scripts/reference_reconstruction.py build request.json output_folder
```

复杂参考图先核对 `scene_candidates` 的面板、共享图例和主体候选。按原图分别记录每个对照组的实体、方向与条件。用 `appearance=auto` 选择球体材质，用 `relations` 生成已确认的机理连线，`trail` 表达流动或扩散，`relation_field` 联动条件和物种。已有重建稿改动活性位点或中间体用 `reference_reconstruction.py refresh` 局部更新路径和标注。用 `anchor_id` 避让未固定标签。图例与圆形对象的相近色仅作候选。明确要求示意性粒子时用 `particle_fields` 分区避障，`light_from` 控制球体光影。实测坐标保持原位。对允许移动的示意节点，用 `composition.movable` 比较多种构图。需要实机择优时设 `visual_review=true` 和 `composition.preview_count=3`，在同一 Windows PowerPoint 会话里优先比较实际遮挡、标签对比度，再比较重心和参考细节。混合图中用 `preview_layout` 复查实际底图上的自动标注和箭头。核对实际预览的视觉重心、留白、层次和细节损失，查看 `label_feedback` 中的局部对比度修正及保留项。见[场景编排与复核](references/figure-reconstruction.md)。

所有新建或修改的 PPT 交付报告都要写明 `delivery_mode`，取值只能是
`Native`、`Hybrid` 或 `Rendered`。要求可拆分时运行
`python scripts/audit_pptx.py file.pptx --require-split --strict`。该门禁会
检测整页图片覆盖，区分图片主体与原生对象。通过结构门禁不等于 PowerPoint
视觉正确。重建后打开实际导出的 review/page-1.png 与源图逐区对照。发现空白图框、悬空阵列、箭头错连、图例挤压或复制了本应不同的机理，就修正对应对象再查图。未完成对照只能报告草稿，最终声明编辑范围、实机状态、实看结果和未还原处。禁止用对象数量代替质量判断。

| 任务 | 入口脚本 | 首选文档 |
| --- | --- | --- |
| 三维材料与吸附构型、PBR 材质、环境光照、遮挡、透明等值面 | `rendered_scientific_3d.py` 的 `render_scientific_3d_png` 或 Scene IR 同名节点 | [光照与深度](references/rendered-3d.md) |
| Origin 多曲线配色、符号疏排、坐标范围、图例换序与出版字号 | 明确要求同框曲线原生分组、回 Origin 组内换色时，告诉统一入口“第一列为 X，其余列为 Y，纵轴为‘实际名称及单位’”，自动采用 `group_curves=require`；普通图保留原路径。已有单层原生组可用 `group_palette` 整组改色。 `scripts/origin_figures.py build`，可在请求中用 `semantic_palette` 复用实体色板 | [原生科研曲线](references/origin-curves.md) |
| 按明确科学实体规划语义配色、点型、线型并检查灰度/色觉辨识度 | `scripts/semantic_palette.py request.json palette.json` | [语义配色与视觉编码](references/semantic-palette.md) |
| 生成可供 Origin、Adobe、SVG、PowerPoint 和论文预览复用的色板与样式资产 | scripts/semantic_palette.py --export-dir assets --formats ...、scripts/palette_assets.py | [语义配色与视觉编码](references/semantic-palette.md) |
| 为热图、差分电荷密度、EXAFS 小波图等矩阵显式绑定共享/独立色标、单位、中心和归一化 | scripts/scientific_scales.py、scripts/origin_analysis.py、scripts/scalar_fields.py | [语义配色与视觉编码](references/semantic-palette.md) |
| 批量 VASP/POSCAR 吸附构型、VESTA 工程与单原子改色、SI 计算结构组图 | 从目录或 ZIP 用 `scripts/vesta_plan.py`，已有清单用 `scripts/vesta_si.py`，白底组图用 `--renderer direct`，重复排版用 `--reuse 上轮目录`，保留手改稿并跨文档换图用 `scripts/vesta_revise.py`；Python 结构入口可传入 `semantic_palette` | `references/vesta-si.md` |
| Origin 单图、局部改图、正文/SI 组图 | `scripts/origin_figures.py`，批量独立 OPJU 与导出用 `projects`，宽窄图混排用 `request.flow=balanced` | `references/origin-figures.md` |
| PPTX 局部编辑、单原子改色、语义色板绑定、编组、已有 Figure 重排和导出 | `scripts/edit_native.py`、`scripts/figure_styles.py`、`scripts/figure_panels.py` | `references/local-editing.md`、`references/semantic-palette.md`、`references/quality-gates.md` |
| 多轮改稿、单面板增量重绘、Origin 曲线换数据、面板换序及正文、SI、汇报联动 | `scripts/paper_series.py` 的 `artwork` 按实验键换图或换原生组，`semantic_palette` 记录版本化实体映射 | `references/paper-series.md` |
| 已有多面板 PPT 按印刷宽度导出 PDF、PNG、TIFF，保留原图像素或只重导修改页 | `scripts/origin_figures.py print`，重复导出加 `--reuse 上轮目录` | [整页投稿图](references/figure-print.md) |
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
| 桥联配体、配位几何、η/κ/μ、cis/trans 和 fac/mer | `coordination_diagram` 生成 PowerPoint 原生组合，按给定槽位连线 | [配位示意与端点顺序](references/organic-biomolecules.md) |
| 原生球棍图 | `scripts/scene_ball_stick.py`、`scripts/cylinder_bonds.py` | `references/ball-stick-scene.md` |
| 可执行 Scene IR（`schema_version:1` + `page` + `objects`）→ 原生 PPTX；`scene_compile` 路由经扩展注册表（以 --list-kinds 实测为准） | `scripts/scene_compiler.py`、`scripts/scene_registry.py` | `references/scene-compiler.md` |
| CIF/POSCAR 晶胞、配位多面体、晶轴与 Miller 面（VESTA 配色）；`crystal_structure` 路由 | `scripts/crystal_scene.py`、`scripts/periodic_structure.py` | `references/scene-compiler.md`、`references/periodic-solids.md` |
| 场景工作流：读取 Scene IR 和可选的真实手改 PPTX（不制造模拟编辑）→三方差异→有限更新或真实冲突解析；仅显式接受才生成新基线；`scene_workflow` 路由 | `scripts/scene_workflow.py`、`scripts/scene_update.py`、`scripts/scene_resolution.py`、`scripts/scene_baseline.py` | `references/scene-compiler.md`、`references/scene-baseline.md`、`references/scene-resolution.md` |
| VTK 分子、晶体、吸附、Cube | `scripts/rendered_structure.py`、`scripts/rendered_structures.py`、`scripts/rendered_fields.py` | `references/rendered-3d.md` |
| 其他几何或材料插图 | `scripts/query_capabilities.py --query "关键词"` | 只读查询结果指向的文档 |
| 记录语义色板、联合分析和代表性工作流的端到端耗时与源代码 Token 估计 | `docs/benchmarks/workflow_measure.py` | `references/performance-benchmark.md` |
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

## 论文级视觉设计系统

统一入口会同时返回声明式工作流计划。该计划默认只冻结任务边界和数据接线，不启动专业软件，也不把路由命中当作完成。未注册的 route action 会生成安全的直接入口交接记录，已有参数的原生 PPT 局部编辑可由内置适配器直接调用 `edit_native.patch_pptx`。需要实际宿主或自定义工作流时，再通过 `scripts/workflow_actions.py` 显式注册 route action。需要跨文件身份时，先用 `scripts/scientific_entity_graph.py` 登记实体、别名、来源哈希和对象定位。已有 DOCX、PPTX、XLSX、PDF、CSV 和 VESTA 来源可先用 `scripts/entity_source_scanner.py` 生成候选，再把确认后的实体图通过 `paper_series.py register` 固定到论文系列。唯一别名可进入执行，歧义和未命中必须保留为 review 或 pending，文件名和图片外观不能单独确认身份。多文件 candidate 发布使用 `scripts/delivery_protocol.py` 的哈希门禁和恢复事务。可恢复执行协议见 `references/workflow-execution.md`。

当任务涉及整篇论文的颜色、实体身份、图稿排版或多轮改稿时，优先组合以下入口。

| 目标 | 入口 | 产出与边界 |
| --- | --- | --- |
| 化学式、别名及跨文件实体统一 | `scripts/scientific_entities.py` | 归一化 Unicode 下标、电荷、空格和斜杠，冲突别名直接报错，不推断科学结论 |
| 语义配色和全文颜色锁定 | `scripts/semantic_palette.py`、`scripts/paper_series.py` | 记录类别、顺序、发散极性、颜色策略、色觉障碍筛查及 locked 实体，锁定颜色变化会拒绝 |
| 数值域连续色标 | `scripts/scalar_fields.py`、`scripts/scientific_scales.py` | 显式 domain、center、clip、stops 和 interpolation space，支持 RGB 或 OKLab 插值 |
| 正文、SI 与 Figure 语义索引 | `scripts/manuscript_visual_semantics.py` | 提取实体、Figure/Scheme/Table、面板、证据角色和可审阅的配色建议，proposal 不等于科学结论 |
| 已有 PPT 自动语义绑定 | `scripts/semantic_bindings.py` | 只对唯一别名命中生成 binding，多命中进入 review，零命中进入 pending，不自动猜测 |
| 证据感知组图 | `scripts/evidence_layout.py`、`scripts/figure_reflow.py` | 由用户或语义索引提供 design、structure、performance、theory、mechanism 等角色，保留全部面板 |
| 自然语言复合任务路由 | `scripts/query_capabilities.py` | 支持中文、英文、缩写、化学式和复合路由，返回 matched terms、entities 和 route hints 供审阅 |
| 真实案例与端到端耗时 | `docs/benchmarks/visual_publication_validation.py`、`docs/benchmarks/end_to_end_delivery.py` | 使用仓库论文案例做结构级验证和交付计时，明确记录未启动的桌面软件 |

连续色标的数值范围必须由数据或用户明确提供。不同 Figure 只有在共享同一 domain、unit、normalization 和 center 时才可作定量颜色比较。`locked` 颜色及 marker、line style 一并保护，更新前由 `paper_series.py` 检查。色板建议始终保留图例、点型或线型等冗余编码。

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
