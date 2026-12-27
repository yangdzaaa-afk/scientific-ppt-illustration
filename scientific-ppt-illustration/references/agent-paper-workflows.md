# 正文、SI、Origin 与稿件级工作流

从 Skill 根目录执行以下命令。只读与当前任务相关的小节。

Word 全文任务先区分只读提取、检查和实际排版。见[论文语义与原生样式](manuscript-semantics-lint.md)。提取摘要、关键词用 `manuscript_semantics`。正文与 SI 互引核查同时传入两份 DOCX。批量排版用 `manuscript_format`，混合段只改域和对象之外的普通文字。JACS 无模板 Article 可按名称选用内置规则，其他期刊先查官方指南或作者模板，按核实的要求生成规范。图稿配色与正文、SI 排版一起做时走 `paper_series.step` 的 `word_styles`、`palette_bindings` 和 `origin_palette`。报告保护项及未验证的分页和图稿。只要求检查时禁止写稿。

有真实 Gaussian Cube 并要求 PPT 原生可编辑等值面时，直接将 Cube 与明确的单阈值或正负幅值交给统一入口；它会用共享相机生成可编辑面片，不默认转成 PNG。单位、预算和再编辑见[原生体数据等值面](volume-geometry.md)。

需要“拖动小圈，大圈数据跟着变”或“拖大圈，曲线一起移动”时用 [Origin 联动放大图](origin-figures.md) 和 `scripts/origin_lens.py`。默认小圈调整范围，大圈移动整层。旧版双层工程可用 `--upgrade` 在新文件修复。 可以按显示顺序选多条谱，例如“第4列和第2列”；缩放范围仅据所选曲线。此入口是独立 OPJU，不把独立线条当作原生曲线组，也不代替在 PPT 中可回写的 Origin OLE。

Origin 图放进 PPT 时，默认使用带源数据表的嵌入式 Origin Graph OLE 和 EMF 矢量预览。新图、改图和换数据都走 `origin_figures.transfer`，在私有实例临时启用工作簿保存，不依赖用户的系统变量。核对实际嵌入内容、工作表和必要公式。仅有静态图片、外链或隐藏曲线数据时明确说明缺口。没有源表的旧图不能宣称恢复了工作表。

科研图稿的追问沿用本 Skill、用户最后指定的目录和最新手调稿。将“再往下”“拖不动”等短句与已确认的图号、目标和固定项一起交给统一入口。用户只问怎么操作时先查对象类型，再说明对应软件中的可行步骤，不写回文件。SI 是范围提示，不能据此扩展到 Word 或其他版本。

谱图局部修改和 Origin 饼图先看[源图定位与饼图](origin-figures.md)。取样圈、放大窗和放大数据范围分别确认。禁止用整页 PNG 替换原有 OLE 或用移动整张图片代替图内修改。手动改过 PPT 后，先重新读取保存稿和指纹，明确要求同步时才更新图片与图注。文件占用或指纹变化时保留候选稿，禁止绕过锁强行覆盖。

XRD 参考峰标注、XPS/XANES/EXAFS 曲线及填充修改用 `origin_spectra`，先定位工程和数据集；XRD 可直接按物相名或 CIF 从内置 COD 物相库生成参考晶面标签，也可对原始扫描自动寻峰并按候选物相给出证据，候选物相筛选、辐射换算与科学边界见 [XRD 物相库](xrd-phases.md)。XANES 吸收边/白线与放大窗口用 `origin_spectra xanes`，EXAFS 轴标题与相位校正提示见 [Origin 图表](origin-figures.md)；“XANES 近边放大并保留 Origin 联动”可由 `origin_lens.magnify_from_data`（或 JSON 规格 `technique: XANES`）自动分析并建双圈；“原始 XRD 识别物相并生成带晶面标注和棒图的 Origin 工程”由 `xrd_pipeline.run` 串联寻峰、筛选与原生标注。对数轴或断轴联动放大图用 `origin_lens` 的 `axes`。查刊用 `journal_guidelines`，50 本常用期刊可先用 `journal_library` 离线取官方指南规范（规则带原文引用与快照日期），复核后把规范传给 `manuscript_format`；合规值不改写、推荐类规则不强制，章节、复杂表头、分节页眉页脚及目录用 [layout](manuscript-semantics-lint.md)。从正文、SI 自动建立 PPT 和 Origin 配色绑定用 [auto_bind_manuscript](paper-series.md)，保留歧义项供复核。

优先把用户提供的数据、坐标与图稿做成可发表的图。已有分析任务配置、只想先看数值结果时，用统一入口说“按这份任务配置只做数据分析，不画图”，可在不启动 Origin 的情况下输出报告、派生表和后续[建图请求](origin-research.md)。日常绘图只检查画面、标注、排版和交付文件能否正常使用，保留原始数据，不主动开展数据审查、实验合理性评判或归档清理。用户给出批量计算构型并要求加入 SI 时，先看 [VESTA 批量组图](vesta-si.md)。

先确定用户要交付的对象、来源文件、不可修改范围和验证级别。保护原件，所有编辑在副本中进行。只加载当前任务需要的一个入口文档和一个技术文档，不预读 references、assets 或完整能力数据库。

“检查文章格式一致性”“全文统一符号、名称、缩写和空格”“正文、SI 和图一起改”都属于本 Skill 的论文核查与联动流程。用户只给投稿目录时，从已存在的正文、SI、图版和 PDF 开始盘点，按任务准备小型核查表。期刊规则、作者用语和明确的修改授权决定哪些发现应进入修订稿。

纯文字和原生格式核查优先读取文件结构。Windows 改稿看图优先用 `origin_figures.py preview --quick` 导出受影响的页，多份 PPTX 用 `preview-batch --quick`。多轮换图可用 `paper_series.py step ... --quick` 或 `figure_revision.py ... --quick`，文件发布后由独立进程完成清理。图片就绪后立即查图，下一次启动 PowerPoint 或交付前核对 `cleanup.json`。整套高清稿在最终版本统一导出，具体步骤见[论文图稿验证](quality-gates.md)。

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

Native PPT 对象保持独立可编辑。ChemDraw OLE 保持化学编辑器边界。VTK 等渲染后的三维主体是单个图片对象；明确选择原生 Cube 等值面时，按原生面片的实测能力报告。渲染主体为图片时，外围文字、箭头和图例可继续使用 PPT 原生对象。不能把位图预览描述成逐对象可编辑。

## 验证级别

按任务选择最低必要级别。

- `quick` 适用于新建单图和低风险草图，检查输入、文件生成和基本结构。
- `review` 适用于已有图局部修改，检查来源指纹、目标映射、保存重开和目标预览。
- `native` 适用于用户要求宿主编辑或回写，增加 PowerPoint/Origin 实际打开、导出和重开检查。
- `scientific` 适用于复杂机理、三维结构和论文图，增加化学语义、数据一致性、最终尺寸可读性和未验证项记录。

不要为日常绘图运行完整审计。详细规则、限制和案例只在对应路由文档中按需读取。

### 一页组会简报：核查 Word/SI 引用并汇总 XANES 半高交点

传入两份明确角色的 DOCX（例如 `main.docx`、`SI.docx`）和一份共享能量轴 CSV/TSV；其他文件名可在请求中明确写成“正文=article.docx 和 SI=appendix.docx”。走同一入口 `scripts/scientific_ppt.py --brief --execute --request ...`，每个文件一个 `--source`，`--output` 给现有父目录下的新子目录。比如：“只读核查正文和 SI 的交叉引用；分析三条 XANES 谱的半高边位，首列能量单位为 eV；将上述结果汇总成单页原生 PPT。另存所有交点明细。”不要先运行只读审查又期待其直接写演示稿；这是明确绑定三份来源后新增的联合报告操作。

`briefing.pptx` 的两张表和共享 X 的 XY 曲线可编辑，嵌入工作簿保留原始顺序的全部样品值，横轴换算至 eV。每条 XY 系列直接引用同一列能量，样品信号各占一列；可明确说“原生图的三条谱线共用一列能量”。改一个能量单元格不必逐条谱重复修改；半高结果表和 JSON 是原文件分析时的快照，如输入变化请重新生成，不能靠改图自动重算。`references.json` 与 `crossings.json` 保存完整的引用和穿越记录；`receipt.json` 列出各输入角色、哈希和宿主验证状态。首次上穿仅在能量轴升序下作为约定；0.5 只有在吸收边阶归一化至 0–1 的条件下才是半高。未寻见的书签仅限活动主文档故事，不视为所有故事均无目标。此入口不修改或刷新原件，不启动 Word/Origin。可单列“只允许用私有 PowerPoint 验证”并显式给 `--allow-host`，进行真实 Windows 重开和导出；没有宿主证据只称原生文件结构和数据通过，不称视觉验收通过。

**从原始谱表明确指定 Origin 联动放大区间。** 例如“把 XANES 在 8990.5 至 8992 eV 放大，保留 Origin 原生联动”。在原表实测范围内，取样圈几何保留数值坐标，不把标签的小数显示位数当作数据精度；同一电流从 nA 换成 A 不应令取样圈变成零高度。区间需要至少两个不同的实测横坐标，多条通道在同一个能量点不等于两个位置。局部恒值按选中曲线的量值尺度留边，若选中的全部曲线纵轴没有跨度，就请求明确的纵轴和窗口，不插值补点、不修改原稿。云端可以检查区间及放大窗准备步骤；既有 OPJU 的真实激活、拖动和保存重开仍需 Origin 实机。

XANES 半高交点报告和上述 Word/SI 联合简报直接读取 CSV/TSV 中按分隔文本规则加引号的样品名。例如 CSV 表头中的 `"Foil A, 1st scan"` 是一个样品，字段内的 `""` 表示样品名中的一个双引号。报告、原生图和工作簿使用解码后的同一名称；不必为出图另改表头。重复名称、计数通道、矛盾的能量单位及不完整的数值行仍需提供可核实的原表。
