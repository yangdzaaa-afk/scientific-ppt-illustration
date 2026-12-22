# 能力检索与验证范围

## C122 Graphical Abstract

`C122` 对应 `scripts/graphical_abstract.py`。它把用户提供的图片面板和已有 PPTX 原生面板组合成一页新的 Graphical Abstract，支持原生标题、科学文字、箭头和面板说明。该入口属于 `partial` 工作流，负责确定性组装和可编辑交付，不生成虚构科研内容，也不自动推断机理或期刊布局。详细输入格式和编辑边界见 [Graphical Abstract](graphical-abstract.md)。

## C034 工程尺寸标注

`C034` 现有受限实现 `scripts/dimension_annotations.py`。它根据用户给定的两个水平或垂直端点绘制延长线、双向三角箭头和原生科学标签，适合流动池、MEA、H 型池、晶体界面和材料装置示意。端点、数值和单位必须由用户提供，入口不会从图片测量尺寸或推断比例。详细格式和限制见 [工程尺寸标注](dimension-annotations.md)。

## C055 显微区域轮廓追踪

`C055` 现记录 `scripts/micro_profiles.py` 的受限轮廓提取流程。它接受用户给定的阈值、二值掩膜和前景种子，提取种子所在的四连通区域，保留孔洞并把轮廓叠加到显微图组图。该能力不自动决定阈值，也不把二维轮廓解释成三维真实形貌。完整参数见 [显微组图、频域与定量](visual-micro.md)。

C017 已提供 [Origin 原生图页与论文组图](origin-figures.md)的 Windows 部分实现。C020 的 Origin 排版单独标记范围，不能继承旧版原生图形的验收。以下历史统计保留当轮口径，当前结果以查询脚本为准。

原始编号保留，新增的科研工作流与历史能力分别标注适用范围。目录数量按每次查询生成。先用 `scripts/query_capabilities.py` 查当前任务，再只读命中的参考和必要函数。完整数据在 `assets/capabilities.json`，可复用技法在 `assets/techniques.json`；无需把整个 JSON 读进上下文。

有关键词时先按名称、编号、别名、入口与标签匹配程度排序，同等匹配优先有实现和验证记录的条目。默认最多 8 条，`--limit 3` 可缩短输出。摘要只列部分实现路径和限制，`example` 可能是样图或配置。完整条目用 `--id C070 --full`，技法查询加 `--techniques`。验证范围以具体证据为准。

优先输入简短的任务词，如 `VESTA 批量`、`Origin 轴`、`PPT 单原子` 或 `多面板`。普通查询没有完整命中时，会在同一筛选范围内用登记的关键词给出最多三个建议，matched_terms 列明依据。建议只用于定位文档。加 `--exact` 关闭建议。`--id`、`--full` 和 `--verified` 始终要求完整匹配。不把默认排序或程序回归作为 PowerPoint 实机验证证明。

```bash
"$SKILL_PYTHON" -B scripts/query_capabilities.py --query 控制柄 --full
"$SKILL_PYTHON" -B scripts/query_capabilities.py --category editing
"$SKILL_PYTHON" -B scripts/query_capabilities.py --techniques --query glass
"$SKILL_PYTHON" -B scripts/query_capabilities.py --enumerate-native
"$SKILL_PYTHON" -B scripts/query_capabilities.py --validate
```

每条记录区分原生/算法/工作流，实现入口、参数来源、可编辑粒度、示例、平台和限制。`implemented` 只表示该条限定范围内有实现；`partial` 表示仅实现标题中的一部分；`workflow` 是决策和操作规范；`planned` 没有专用实现；`experimental` 是尚未形成稳定方法的试验。参数以函数签名和关联文档为准，提案里的伪代码不是 API。

实机状态另行记录：`powerpoint-case-passed` 仅覆盖指定案例的生成、PowerPoint 导出和往返；`historical-case-only` 是保留的历史代表案例；`new-probe-pending` 尚待实机确认；`not-qualified` 不支持实机结论。Windows、Web、WPS 默认均为未验证，不能从 Mac 结果推断。OOXML 可表达、PowerPoint 可渲染和用户可直接编辑是不同的证据层。

第十一轮在既有编号内部增加受限子范围：C010 的[真实平面接收域投影阴影](planar-shadows.md)、C022/C088 的[平面 C1 连续弯曲扫掠](curved-sweep.md)，以及 C022 的[真实内外壁旋转体](hollow-revolution.md)。C077 记录对应的调用方显式 Scene 注册，不改变默认 registry。实现状态仍为 **2 implemented、64 partial、29 workflow、15 planned**；接口存在与具体实机资格分别查询。连续弯管仍有细小分区亮缝，有限方向阴影仍呈阶梯 penumbra；真实空腔的 private 可见性内核桥接、独立浮点/原生拓扑边界保留在专属 reference，不能把新入口泛化为无缝、物理软影或任意 CAD/CSG。

对应的[弯管证据](../assets/validation/round11-curved.json)、[空腔证据](../assets/validation/round11-hollow.json)及[阴影证据](../assets/validation/round11-shadows.json)各包含六个实际 PowerPoint 页面、保存独立重开与两个原生编辑探针。`visual_inspection=pass` 指列出的受限科学几何/外观检查通过，细小亮缝和阶梯 penumbra 仍是明确限制；不作为精致度评分或全域误差证明。

C018/C019 另包含[显式三维结构输入与球棍](ball-stick-scene.md)：严格 3D V2000 或单帧 XYZ 加显式键表及单位，保留源字节/sidecar 哈希、科学身份和变换记录；sidecar 可选的 `source_sha256` 提供时须匹配。默认 Scene IR `ball_stick` 使用有限圆柱键和原生球面，支持 `automatic_view` 选视角；Python 直接调用 `prepare_ball_stick` 的旧式 ribbon 计划仍保留作兼容接口。二维结构另见 [C069 ChemDraw OLE](chemdraw-ole.md)，周期输入见 [CIF 与 POSCAR](periodic-structures.md)。源哈希只标识输入字节，不证明实验归属；理想数据库水分子与作者概念结构分别声明。

[球棍实机证据](../assets/validation/round11-ball-stick.json)包含六页及三个原生编辑探针；旧 A 固定渐变/阴影与新 B 世界光向不是同等照明模型。[R11 完整组合证据](../assets/validation/round11-integrated-figure.json)另有四页有影/无影图及三个编辑探针，真实图面仍保留内壁面片/细白缝和弯曲主体细亮缝。组合通过不升级每个模块的通用几何或无缝显示范围。

[陌生参考图保留测试](heldout-scientific-reconstruction.md)在冻结的 R10 运行时上完成，一个独立选题/执行/首评案例取得 97/100 并通过实际编辑与往返；[证据](../assets/validation/round11-heldout.json)只支持这一例。它没有使用 R11 新内核，不能将分数当作 R11 新入口的资格、统计泛化或所有科研图的完成率。

本轮 8 个有界案例已在 macOS PowerPoint 16.115.2 导出、逐页查看、保存并独立重开；原生审计无错误或警告。记录见 [验证数据](../assets/validation/capability-benchmark-macos-20261203.json)。其中控制柄经原生 `adjustment_value` 接口从 .15 改到 .30，并验证重开后保留；没有做鼠标拖柄。局部编辑只改变指定 RGB 纯色电极的颜色和位置，保留邻近容器旋转、化学式、其他对象及非目标包成员。多条能力可引用同一案例，不能把引用条目数当成独立测试数。

`--validate` 会拒绝缺失证据、越界路径、未知案例或未通过显示/视觉检查/保存重开的实机声明。`automated-tests-passed` 用于目录检索等纯程序行为，不表示完成了 PowerPoint 渲染。证据中的生成器及运行时代码哈希记录当次构建版本；后续修改后按受影响能力重新验证。

本轮又补入二维布尔/偏移、开放截面扫掠、程序化阵列、二维原生连接符、二维标量热图与等值线、Gaussian Cube 单标量读取/切片/等值面。当前 110 条维护记录分为 **2 项 implemented、54 项 partial、30 项 workflow、24 项 planned**。目录条目引用的是有界案例；引用条目数不能当作独立测试数。相应 PowerPoint 16.115.2 证据分别见 `assets/validation/general-geometry-macos-20261203.json` 与 `assets/validation/scientific-data-macos-20261203.json`。

一般几何案例涵盖多岛/真实孔洞、开放样条扫掠、语义实例组、带间隙概念粒子、顶层二维附着连接符及解析单标量 Cube 等值面。连接符在 Mac PowerPoint 内实际移动目标并保存重开后端点跟随，尚不外推到分组、三维或复杂避障。等值面案例把已提取三角网格投影为固定视角的原生形状组；仅用解析球体夹具，不表示真实 DFT 或实验数据，亦不支持交互式三维编辑或网格修复。数据案例不是实验或真实 DFT/CFD 结果。Cube 单位约定冲突、非正交局部切片、标量数值不随长度单位转换及轨道/多数据集限制见 `cube-data.md` 和 `volume-geometry.md`。

R12 在原 110 个编号内增加 `subcapabilities`：每个有独立 ID、限定 scope、状态和逐例证据。检索可命中这些子范围；校验拒绝外属/重复 ID、planned 冒称实机通过、缺失案例或 pending/fail 阶段。新增等径空腔连续角色场、弯管内部覆盖、圆柱键杆、周期输入、弧长变宽箭带和单方向原生羽化的范围见各专属 reference；主目录状态保持 **2 implemented、64 partial、29 workflow、15 planned**。旧轮次段落及模块级拒绝仍表示原接口当时范围，不否定独立新入口。

## 2026-12-05 同源二维视图与显式过程图增量

C035/C043 仅在原 110 个父编号内由 workflow 改为 partial；C069 按部分实现登记，[有机合成图](organic-synthesis.md)与 [ChemDraw 编辑](chemdraw-ole.md)均列明支持范围。当前状态为 **2 implemented、68 partial、27 workflow、13 planned**。下文各轮次的数量是历史快照，不作为当前计数。新范围分别见 [同源二维区域视图](source-region-views.md)、[显式科学过程图](scientific-process-graph.md)及[组合合同](source-process-composition.md)。逐例实机状态在 `assets/validation/literature-source-process.json` 的 `region-views`、`process-graph`、`composition` 中分别记录；接口存在、待验证引用和实际通过证据分开。只查 `--verified` 不能把旧阅读/参数图证据借给这些入口。

## 可编辑粒度

最新扩展将 C077 从 planned 改为 partial：已有可执行 JSON Scene IR v1、参数依赖、局部平移/均匀缩放、样式继承、显式生成器注册及原生身份映射。微流控分流、折叠光路和层状传感器经同一编译器生成，完成 PowerPoint 显示、组件移动及保存重开；它们不是独立陌生任务盲测。正负 Cube 等值面也已接入多网格共享相机和共同面片排序。当前目录为 **2 implemented、55 partial、30 workflow、23 planned**。对应证据为 `assets/validation/scene-compiler-macos-20261203.json` 和 `assets/validation/signed-surfaces-macos-20261203.json`。下一阶段按 [development.md](development.md) 优先接入约束、锚点、依赖与其他模块；不会将有限适配器称为全功能统一引擎。

本次进一步补入根对象边界锚点、依赖图和全场景参数重新求值，并将原生连接符纳入 JSON 协议。C033/C036/C077 的有界证据更新为 `assets/validation/anchor-scene-macos-20261203.json`；状态计数不变。实机校准发现椭圆连接点是八个原生编号，已修正 helper 和相关案例。布局的平移依赖在重新编译时更新，PPT 内动态跟随仅指真正附着连接符；不表示标签、JSON 参数或完整装配约束在 PPT 内自动同步。

区域适配器将既有 C003/C026 的平面算法接入 C077：JSON 现在可嵌套 polygon、布尔、offset 和 stroke，保留真实孔洞、多岛、样式及锚点。普通路径和区域共同计入命令预算，并检查输出量化后的拓扑；证据见 `assets/validation/region-scene-macos-20261203.json`。此批完善组合能力，目录状态计数仍不变；曲线布尔、三维布尔、自动间距/壁厚约束、Mesh/数据适配和双向编辑仍待实现。

C002/C018 进一步具备 SVG path d 到原生路径的有界实测：完整路径命令、相对/平滑形式、椭圆弧三次近似及几何矩阵可通过 C077 调用。证据见 `assets/validation/svg-path-scene-macos-20261203.json`；目录状态计数仍不变。此入口不解析完整 SVG 文档、CSS、裁剪或文字，也不提供弧线通用屏幕误差保证。

C018/C077 现进一步支持严格 SVG XML 几何子集，经三份文档验证 viewBox、基本形状、嵌套组、变换、继承纯色/透明度及端帽/连接；证据见 `assets/validation/svg-document-macos-20261203.json`。完整CSS、引用、裁剪、渐变、文字和组透明度仍明确拒绝；能力状态计数保持不变。

- E0：整图位图。
- E1：局部位图与可编辑文字。
- E2：SVG 等整体矢量对象，内部未必可编辑。
- E3：原生形状和文本，局部对象可编辑。
- E4：E3 加按实际操作组织的语义命名与分组，默认目标。
- E5：E4 加可重新生成的参数、明确关系和任务相关约束。生成器参数、PPT 内控制柄与动态连接符分别说明；不把保存了 JSON 等同于所有关系都会在 PPT 内自动联动。

## 能力探针与技法沉淀

新增功能先建立一个能独立生成的最小对象，固定其他变量，对照改变一个参数族。运行结构检查，使用 PowerPoint 自有容器导出，查看结果，按需要编辑、保存重开并重审计。保存源代码、参数、原生文件、渲染器版本、实际检查与问题记录，再把相应案例标为通过。失败的组合也保留限制，不能仅因 XML 数值存在就升级状态。

`examples/build_capability_benchmark.py` 展示本轮新增构造，与已有 atlas、recipes、material architectures 互补。每页探针有明确任务，不生成全部参数的笛卡尔积，也不将所有枚举项标成已实测。原生枚举来自已安装库和包内允许值，不等于已穷举规范。

技法版本以案例生成器哈希和验证清单追踪。只有可迁移、重复有用且经过验证的技巧才回写资源；单次成功不自动变成通用支持。几何、材质、科学依据与验证证据分别管理，沿用现有模块，不为 110 个标题建立 110 个空文件。

遇到缺少高层接口的需求，先核对官方 DrawingML 和平台接口，组合已有原生路径或建立小探针。外部算法可计算几何，再输出原生形状；只有用户接受时才改成位图或混合。替代表示必须重验并说明编辑边界，渲染器失败不自动切换其他 Office 引擎。
