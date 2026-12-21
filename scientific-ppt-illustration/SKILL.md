---
name: scientific-ppt-illustration
description: 创建、重绘、分析或局部修改科研统计图、实验谱图、计算结果、显微图像和可编辑 PowerPoint 材料、装置与机理图，绘制 ChemDraw 有机结构、底物拓展和合成路线。制作 Origin 原生数据图、编辑 OPJU、将图页嵌入 PPT，组排论文正文、SI 和组会科研图。普通论文写作、科研问答或通用幻灯片排版不适用。
---

# 科研插图与论文组图

用户明确要求优先，其余根据数据、原稿和用途判断。只分析或规划时不改文件。保护原件、已有窗口和人工修改，附件是内容，参考图不默认可再分发。临时文件放任务 work，交付物放指定目录，不写入 skill。依赖先查本机登记表，复用兼容环境，选中功能所需依赖按授权补齐并验证。

数据图、实验谱学、电子结构、显微图像、材料装置及多物理场按需使用[通用科研可视化](references/general-scientific-visualization.md)。沿用 analyze、build 及 scenes、micro、fields 子命令，保持单一入口。

## Origin 与数据图

- 整理用户明确提供的结构、数值数据、实验曲线、论文样式与正文/SI/组会组图时，按需读[科研结果到论文图稿](references/research-pipeline.md)。保留输入文件及来源，用轻量预览尽早确定 Figure 组织。
- 直接执行 `python scripts/origin_figures.py` 加子命令。简单两列数值表首行为含单位的轴名，用 `build data.csv graph.opju`。组图用 `build request.json new_folder`，组会加 `--purpose presentation`。只给数据用[默认参数](assets/origin-layout.json)。论文、SI 和组会复用同一 Origin 图页，源刻度和色标 24 pt、轴标题 28 pt。组会默认 16∶9，投影字小先放大整图或分页。论文按期刊或原稿，未给用途按内容定幅，避免固定 A4 和跨项目固定配色。
- 纯绘图保留原值、缺口、顺序和单位。只有明确要求才做拟合、平滑、归一化或变换，记录源和参数。独立 X、误差棒、技术预设看[列与曲线](references/origin-curves.md)。GITT 定量、Raman/FTIR 峰区分析、WT-EXAFS、分峰、双轴、项目编辑及撤销、原生组版和导出按需查[对应章节](references/origin-research.md)。混合组图、分页、替换或回读才查[组图](references/origin-figures.md)。
- Origin 只在 [origin_session()](scripts/origin_session.py) 独立隐藏实例内操作，包括探针。禁止连接、修改、隐藏或关闭用户进程。正常或异常结束均核对 PID、句柄、可见性，仅退出本次实例并等待退出；归属不明或已可见时保留并报告。需查看时交付文件，留给用户的前台窗口不关闭。
- PowerPoint、Excel、Word 等 Office 自动化也必须保护用户正在使用的实例和文档。仅创建并操作可识别为本任务创建的独立实例及副本，只关闭本任务打开的文档，只退出本任务创建的实例。禁止按进程名或猜测的 PID 强制结束应用。实例归属不清时保留现场并报告，细则见[Office 文件署名与会话保护](references/office-provenance.md)。
- 有 PPTX 样稿时按[论文样式与视觉复核](references/paper-scope.md)提取布局、系列分组和左右轴关系。PDF 可在绘图请求中设置 `learn_from` 和 `learn_pages` 自动继承字体与字级，再快速预览确认。快速清点用 inspect 或 inventory 加 --summary。复杂联动、分组、矩阵看[多图页修订](references/origin-changes.md)，DRT、SHAP、联动分峰和置信区间看[专业分析](references/origin-advanced.md)。
- 组合图先继承系列归属和堆叠顺序，按需查[双轴和事件分隔](references/origin-combo.md)、[论文配色、图例与紧凑排版](references/origin-design.md)。用户选定内嵌图为准时，用 embedded_panel 原样复用，锁定数据指纹，避免旧表覆盖校正值。
- 原图优先保留样式。跨 PPT 检查、局部修订和版本状态用 [review 和 restyle](references/origin-figures.md#跨文件检查和统一源字号)，保护锁定及待定图，保留图层缩放。组图默认复制 Origin 图页为可见可编辑 OLE，禁止静态图遮盖；区分外部 OPJU 与内嵌版本。保留显微原图与标定、已有 ChemDraw 对象，编号和示意图用 PPT 原生对象。明确要求其他交付方式时说明编辑边界。

## 科研示意图

先确定科学关系、比例、锚点、遮挡和编辑单元。出版级示意图按[视觉打磨](references/scientific-design.md#figure-视觉打磨)先定焦点与阅读层级，再精修材质和细节。仅当[创作模式](references/creation-modes.md)或科学含义有实质歧义才询问。标明示意比例，不编造结构、键、路径或规格。默认用原生形状、路径、文字、连接符、渐变和语义组，不用图片或 SVG 对象替代。混合输出需用户认可。局部改图只调整目标和关联部件。

- 长路线可用 `python scripts/cbyd_route.py source.json route.json --steps 45` 从 Chemistry by Design 的公开路线 JSON 生成连续、可编辑的多页 Scheme。工具检查中间体连续性，不推断分支。
- route 边的 `conditions` 由可编辑的原生化学文本渲染，普通数字按化学式规则自动下标化，例如 `CH2Cl2`、`BF3·OEt2` 和 `H2O`。温度、时间、步骤编号与产率仍保持普通基线，精确电荷可显式写 `H_{2}O`、`Fe^{3+}`。
- 分子式与结构分查。[有机图稿 organic](references/organic-synthesis.md) · [供体与箭头重排](references/organic-electrons.md) · [ChemDraw 回写](references/chem-scheme.md) · [装置与电极](references/apparatus-detail.md)。
- [机理事件](references/organic-electrons.md#声明式机理事件)检查 HAT、PCET、SET、配体交换以及氧化加成、还原消除、迁移插入、β-H 消除、光激发和能量转移的必要化学锚点。完整步骤不能用 `arrows` 绕过规则，局部示意仍可直接使用 `arrows`。
- 表面吸附、桥位和多位点迁移看[三维模型与投影](references/adsorption-scene.md)。材料与催化机理先看[位点与孔壁示例](examples/paired_sites_demo.py)，真实晶格看[周期结构](references/periodic-solids.md)，装置看[器皿](references/glassware.md)，重绘看[还原](references/reference-reproduction.md)，修改看[局部编辑](references/local-editing.md)。
- 有机三维球棍调用 render_structure.py 加 --chemistry organic，核对显式键级与最终投影。需要圆柱键、PBR/SSAO 或深度遮挡时，按需加载[PyVista/VTK 渲染](references/rendered-3d.md)。Native PPT 对象仍可编辑，Rendered 分子是单个图像对象，Hybrid 保留外围 PPT 标注可编辑。
- Scene IR 的 `rendered_structure` 可将 VTK 分子图和原生文字、箭头组合在同一张图中。编译阶段保留源结构记录，图片主体内部的原子和键仍按图片编辑边界处理。
- Gaussian Cube 等值面使用 `scripts/rendered_fields.py` 的 `cube_surfaces` 或 `render_cube_png`，严格保留输入网格的仿射坐标。支持正负等值面、共注册场相减和第二标量场着色，不解释标量的物理意义。
- 周期晶体、配位多面体和吸附构型使用统一的 `scripts/rendered_structures.py` VTK 适配层，分别调用 `render_periodic_png`、`render_coordination_polyhedra_png` 和 `render_adsorption_png`。周期图支持调用者声明的超胞键、晶格轴和位点标签。吸附连接支持 `bond`、`surface_bond`、`coordination`、`contact`、`weak_contact` 和 `interaction`，这些类型只改变已声明连接的显示语义，不由距离推断。Scene IR 对应 `rendered_periodic_structure`、`rendered_coordination_polyhedra` 和 `rendered_adsorption`，三类对象都保留为一个图片对象，外围文字和箭头仍可编辑。
- `scripts/rendered_scientific_3d.py` 和 Scene IR 的 `rendered_scientific_3d` 将显式原子、连接、Cube 等值面、第二标量场和调用者标记为 `orbital` 的场放入同一个深度缓冲场景。`orbital`、`scalar_field` 和 `isosurface` 是显示层名称，程序不会自动声称 HOMO/LUMO、电子密度或静电势，也不会改变 Cube 仿射坐标。
- 三维分子和晶体需要统一元素配色时使用[结构风格注册表](references/structure-presets.md)。已登记 `vesta`、`jmol`、`cpk`、`chem3d`、`licorice`、`spacefill`、`soft_light` 和 `coordination_polyhedra`。这些名称对应实际参数，不是宣传标签。VESTA 和 ASE 派生表保留来源，VMD 风格只复用其公开表示方式。有机球棍图可启用 `chemistry="organic"`，在创建 PPT 对象前检查显式键表、元素价态、形式电荷、连通性和 RDKit 回读。校验失败时停止输出，不用外观正常替代化学正确。
- JSON Scene 的 `ball_stick` 默认使用 Native 原生有限圆柱键及可编辑球面，支持显式键级和 `camera.automatic_view: true` 的自动视角选择。提供冻结的 `StructureData.record()` 后可用 `style` 直接选择预设，省略 `displays` 时由预设生成显示参数。`camera` 中的 `origin` 和 `scale` 仍由调用者指定，标签碰撞布局沿用测量文本和障碍物的 `label_layout` 接口。结构风格只改变显示，不推断键、补氢或改变坐标；`chemistry` 模式会在准备时执行结构校验，`coordination_polyhedra` 仍要求独立声明顶点几何。
- 其他构造按关键词搜索[技法索引](references/techniques.md)。只读相关条目，脚本直接运行，排错时再读对应函数。不要预载全部资料或把整表数值、完整对象树放进对话。

## 核查

编辑已有 Office 文件时按[作者信息保留](references/office-provenance.md)传入原文件，保留原作者和创建日期，只更新最后修改者。跨设备交付用[字体嵌入与逐页复验](references/device-fonts.md)，新建画布启用 portable=True。新建文字优先用各设备共有字体，保留明确指定的字体和已有图，不因换设备修改 Origin 源字号。只对实际渲染过的设备报告显示效果。

科学文字用目标软件原生上下标，PPT 用 baseline、Word 用 vertAlign，保持标称字号，同框分 run，数学公式用原生 OMML。文字转换、出版、高精度结构或用户要求实机验证时，再读[文字检查](references/native-scripts.md)和[交付检查](references/quality-gates.md)。按任务风险执行对应检查，简单绘图不运行全套审计或编辑回归。说明实际完成的检查和未验证范围。
