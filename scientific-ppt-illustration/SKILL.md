---
name: scientific-ppt-illustration
description: pptskill。科研 Word 正文与 SI 按 JACS 等期刊排版、原生 REF 域和书签错绑核查，OriginPro 原始 CSV 谱图分析、XANES 边位、OPJU 原生分组曲线调色和联动图例，均可独立使用，无需 PPT。科研改稿中说“我们自己的 PPT skill”、只报 Figure 或 SI 子图号、接着截图要求微调时使用。处理 Origin/OPJU 和 PPT 嵌入图的晶面标注、曲线渐变、谱图取样圈、放大窗、饼图、语义配色、坐标轴与图例。用于“用pptskill做一个这个图”、从自然语言创作科研示意、原理与空间结构图、科研图美化与科学关系核对、参考图复刻、拆成可编辑 PPT、视觉验收、多面板组图、单原子与标签精修、正文和 SI 手改稿换图、Word 图注和交叉引用、印刷 PDF 与学术汇报。也用于 VESTA 批量渲染 POSCAR、CONTCAR 或 .vesta 构型，ChemDraw、分子、催化机理、实验装置、管线回流与部件移位、显微图与学术动画。
---

# Scientific PPT Illustration

把原始数据、结构或参考图做成可继续编辑的科研稿件；已有稿优先局部改，不重画未指定部分。下列命令从本 Skill 根目录运行。

**已有科研 PPTX 的确切局部改色/改字/移动，先用统一入口 `python scripts/scientific_ppt.py --brief --execute --request "用户原话" --source 原稿.pptx --output 新稿.pptx`；即使通用演示文稿 Skill 同时加载，也不先另写 XML/Python。** 返回未绑定、拒绝或不适用时按定点修改短卡核实唯一原生对象，再决定最低必要的回退；必要的源权限/安全拒绝不能绕过。

## 先看图会让人相信什么

**先辨认每个面板要说什么，再决定是否调研，不按软件分。** 从零画示意或解释图，尤其只有一句话时，**绘制前先做针对性调研**：查清对象是什么、如何工作、成立条件和不能画错的关系，再选能如实表达它的构图。先查已有适用资料，缺依据再查原始论文、技术手册或标准的对应部分；模板、参考图与生成成功都不是验证。审图、美化、还原也要核实原理；普通还原不等于原样照抄，按[先核实再表达](references/scientific-design.md#先核实再表达)处理确证错误与歧义。有误读风险时，先锁定事实与可变表达；导出后按[成图反读](references/render-readback.md)只给独立读者看图和中性问题，读错就定位、局改、重新盲读。未复核不视为通过。

**先排除一种会误导读者的画法。** 按 `figure_review.checks` 对照具体来源和工况，先推导应有的方向、界面或相对位置，不拿已画的图作依据。对可绑定的连通/隔离与遮挡，按[路径与视线核对](references/scientific-design.md#路径与视线核对)检查整段；遇到冲突先定位、再修订和复查。明确要求原样时不擅改，疑点另报。

**先判断实物，再决定怎样让人看见。** 即使入口没提示，也按图意主动判断。根据对象找出最容易画错、足以改变理解的关系，先用原理或来源检验，再决定面、层、视角、比例与取舍。允许有意透视内部、半透明、剖切、拆解；改变的是可见性，不能借此挪动结构、接错路径或虚构证据。空间图先读[实物与视图](references/scientific-design.md#实物与视图)，有依据的遮挡点通过场景回读；渲染后必须确认读者能分辨显露方式。解释与调研记录留在稿外。

只按已有数据作图或换算，核对数据、单位、公式与映射；给定分子按结构核身份、原子、键及立体化学。两者不加调研步骤。明确局改只核相关处。判断由 Agent 完成，不要求用户填表。 混合任务按面板独立处理；调研只针对新增的解释。已有稿的保护范围不随新任务扩大。材料不足只暂缓依赖那条关系的内容；若缺它整图失去意义，才追问一个决定性问题。

在工作记录中将核实到的关键关系与实际画法分开。能绑定到对象时，[按图中对象复核关系](references/scientific-design.md#关系回读)；收到疑点不静默反转或改原始数据。交付前分开检查科学含义、实际尺寸下的阅读和承诺的回编方式，不能以一项通过替代另一项。

## 一次进入正确流程

显式点名时，把开头的技能提及和任务内容分开。向 --request 只传任务原话，保留所有条件、否定和授权范围。三个入口共用本目录的 scripts/scientific_ppt.py。科研 Word/SI 只读核查或 XANES 数据分析不需要制作 PPT。用户要求保存只读报告时用 --audit-json 和新路径。若已知解释器可用，避免重复输出整份环境清单；需核对时只取相关版本和依赖行。根据实际缺项查参考文档，不重复打印已经返回的核查明细。

- **研究方法流程图**：已明确的步骤和关系可直接写成「画一张可编辑的研究流程图：取样→过滤→留样」，不需要背景图。多输入、判断和汇合用[明示箭头和条件](references/scientific-process-graph.md)；未给定的机理、连接或条件不补全。

- **按图名换已有 PPT、沿用 Origin 手调布局、检查 Excel 误差列、提取参考图样式**：见[Origin 局部交付](references/origin-figures.md#named-origin)。例如“从同一份 OPJU 里取 LSV 和 Nyquist，替换 Figure 3 的 b、c”，附工程和原稿；只问未绑定的图名或板位，不把页序当图号。只读配对无需宿主。图注事实表按需导出，不要求另一 Skill。

- **按同组图改一个 Origin 子图，或按最新版 PPT 更新 Word 组图**：按[同组实测与换图](references/peer-figure-sync.md)直接传完整原话（保留目录路径）。指定主图 PPT 和 DOCX、仅预览且已允许私有 PowerPoint 时，用 scientific_ppt.py --brief --execute --allow-host 和新输出目录一次生成全图/局部审阅包，再凭明确授权和收据指纹生成 Word 候选稿；同组曲线另存新 OPJU。占位图不能定规格，核实原图全幅与局部后再判断标注。简报已列全图、局部路径和指纹，无需再读脚本源码或整份收据。

- **材料齐全、动作明确**：按上述范围核实后，同一条命令带用户原话、全部授权源文件和新输出，直接 `--brief --execute`。它会先路由和绑定，不必先跑 `task_router.py`、完整 plan 或读取全目录。只读检查不传 `--output`；不修改源稿。
- **从数据、结构或文字材料新绘科研图**：若用户已给科学问题和材料，但普通原话未命中专用执行器，先读[科学语义与构图](references/scientific-design.md)，由 Agent 选择能回答问题的视觉比较（共享坐标、结构局部、直接标注等），把实际科学对象和证据生成内部场景或数据图计划，再用同一入口编译。无需让用户补写技术命令或 JSON；只询问真正缺少的科学含义，导出图后再判断是否需要修改。配对或阶段类别数据可按已确认的样品身份和缺测规则生成[原生类别点线图计划](references/figure-reconstruction.md)：样品对应同一系列，缺测保留空值；不把技术重复当独立样本或默认连接不同样品。
- **缺材料、含糊或仅问怎么做**：用 `--brief` 而不执行，仍传现有 `--source`；看 `source_binding`、`input_issue`、缺项和宿主边界。缺新输出路径不等于缺原始数据。只问无法从提供材料确定的科学含义或权限，不让用户代写 JSON。
- **路由未命中或任务跨领域**：先看拒绝原因，不假装完成后续步骤。按窄关键词运行 `python scripts/query_capabilities.py --query "关键词" --limit 3`；只读匹配的 `doc`/示例或 `--id Cxxx --full`。所有细项仍可在[任务与底层入口索引](references/agent-capability-index.md)找到，无须把整份索引或 `assets/capabilities.json` 放进上下文。路由命中只代表建议，不代表已生成、可编辑或已验收。

```powershell
python scripts/scientific_ppt.py --brief --execute --request "画一张 H 型电解池示意图，放在一页可编辑的 PPT 里。" --output cell.pptx
python scripts/scientific_ppt.py --brief --request "按这张参考图原样重建可编辑的 PPT" --source reference.png --reference-json observations.json
```

单张陌生参考图先用上面的只读命令，按需从新文件读取观察坐标和模板。不要重复跑完整检查，候选轮廓的科学含义仍需确认。

主文/SI 只读核查时，简报保留全部异常，已匹配的重复引用显示总数和示例。如需完整逐项记录，在同一条 `--brief --execute` 命令加 `--audit-json 新报告.json`；不指定则仍只写 stdout。

具体参数与多步交接见[统一执行示例](references/workflow-execution.md)。同一数据既要新图又要正文或图注时，由 Agent [按源拆步](references/workflow-execution.md#source-to-figure-and-prose)，不要求用户拆命令。点名 Figure 5b 换图并联动文稿时，用[已登记的系列](references/paper-series.md)核对当前图号、字母和实验键，不按旧字母或文件名猜。识别结果能执行时不用另写脚本。多处修改尽量一次绑定，一次批量编辑，一次看轻量预览；未改的页、原生对象和嵌入源保持不变。

## 按实际任务选读

| 当前任务 | 先读或执行 |
| --- | --- |
| 新绘科研流程图、模型架构图或重设计去 AI 味 | [流程图表达与审图](references/scientific-process-graph.md)。先核对主线、分支与变化，用结构表达已知关系。忠实复刻保留原图风格。 |
| 装置参考图重绘与局部调整 | [装置图局部编辑](references/apparatus-map.md)。先核对端口和引线；简单图可直接恢复。缺图谱时由 Agent 读图补足，不让用户写配置。 |
| 按 PNG/JPEG 复刻，或改已有参考稿 | [参考图重建](references/figure-reconstruction.md)。先看源指纹、像素候选和能力交接；复杂图由 Agent 审图并给出源绑定语义计划。只有受支持的精确扁平形状才可直接还原。不能把整张位图贴入 PPT 冒充原生重建。 |
| 科研三维、晶格、颗粒、机理和遮挡 | [参考图/材质/迭代验收](references/agent-reference-workflows.md)、[投影表面](references/projected-surface.md)、[真正的体数据](references/volume-geometry.md)。有 CIF/坐标/Cube 才宣称真实结构；化学编辑与外观照图分开，见[有机合成](references/organic-synthesis.md)。 |
| 已保存 PPT 局部改稿 | 页、对象、修改均明确，先直接执行上面的简报命令。只改已有 PPT 材质却提示参考图重建，或缺 operations、源 Scene 标签、需按父组绑定，看[定点修改短卡](references/local-edit-quick.md)；复杂材质、面板重排、图表数据按[详册](references/local-editing.md)的小节标题选读，不必通读。仅要印刷才看[整页导出](references/figure-print.md)。 |
| Origin、XRD/XANES/EXAFS 或数据分析 | [Origin 编辑、OLE 与联动放大](references/origin-figures.md)、[数值分析与派生表](references/origin-research.md)、[XRD 物相](references/xrd-phases.md)。原生曲线组、工作表、图层、图例不能用独立色线或预览代替。只查 XRD 实测峰与明确候选物相的匹配证据也不必建图或启动 Origin，须给出辐射条件。 |
| Word 主文、SI、期刊规则、图表引用、跨文件一致性 | [Word 语义与核查](references/manuscript-semantics-lint.md)、[稿件级联动](references/agent-paper-workflows.md)。明确只读/写稿、稿型与作用范围；多稿按命令所要求的角色传入，保护原生域、公式、Zotero 和上下标。 |
| 显微、VESTA、场图、审稿回复或其他专项 | 由统一入口定位[完整任务索引](references/agent-capability-index.md)中相应的一项，仅加载那项所需文档；实测数据不是像素描出的估值。 |

## 不省略的边界

1. 默认匹配参考图的视觉风格。仅在要求原样复现、只改样式或局改范围外时保留已确证的原图表达错误，另报疑点。不替朴素图加 AI 光泽、渐变或阴影；只复原原图可见光照、层次和质感。结构、方向、连接、单位、符号和图注未经核实不猜、不补、不平滑。必要时区分待审的显示近似与真实数据/模型。
2. 保留原件及哈希，只写新候选。用户只要 OPJU 不同步到 PPT；只读不改稿。外部链接和跨文件目标必须独立绑定。宿主仅显式授权才启动受支持的私有会话，只关闭本任务创建的实例和文件。
3. 对每项交付区分 **Native、Hybrid、Rendered**。PPT 文字、箭头可编辑不代表底图、化学键或嵌入工程已验证；ChemDraw/Origin 对象的再次编辑有各自宿主边界。原生上下标用原生属性。只给“计划”“候选”“结构通过”“真宿主可用”中的实际结果。
4. 参考图实际导出并与原图同尺寸逐区比较遮挡、轮廓、文字、色/质感；在保存稿上试改一个目标并检查其余部分。必要时运行 `python scripts/audit_pptx.py file.pptx --require-split --strict`。未达到视觉目标明确列出差异，不能以对象数量或测试数替代。简单草图用 quick；复杂稿或科研身份用 review/scientific；宿主编辑回写用 native。云端检查与 PowerPoint/Origin/Word 实机验收分开；[验收与预览](references/quality-gates.md)。
