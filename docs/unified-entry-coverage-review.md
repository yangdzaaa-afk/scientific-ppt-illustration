# 统一入口覆盖审计（review P1）

> **复审说明：** 第 2 节和配套 JSON 按源码复算当前入口数。能发现、执行器接受、有派发分支是三件不同的事；三者都满足也不是任意复合指令的完成率。64/64 为旧环境的人工判据。现在的探针分别记录运行结果、产物、实际算法调用和产物断言，缺少主机不能算通过。读源码不能替代原生 Office/Origin 验收。
>
> 显式两步例：给校准的 TEM PPTX 加 100 nm 比例尺，然后按 90 mm 宽导出 PDF。提供原 PPTX、校准 JSON 和一个新输出路径，启用宿主后，第二步仅消费第一步产生且哈希已核对的 PPTX。指定 `figure.pptx` 时导出在同级 `figure.print/`；指定新目录时生成 `candidate.pptx` 和 `print/`。缺输入在写文件前报告；后端失败保留逐项结果，不将已有 PPTX 当成 PDF 已交付。这个串联不代表支持任意跨路由链。对未支持的后续请求请拆分并核对所需交付物。

**如何核对当前版本**：第 2 节是机器生成的统计；[审计 JSON](entry-coverage.json) 的 `routes` 逐条列出入口、宿主门槛与派发分支。以下 WS 开发记录、人工示例和旧版主机记录保留其历史口径，不作为当前实际运行证明。

> **WS12 接线（2026-12-25）**：①–④ 中的 ①②③ 与 `powerpoint_motion` 已接入统一入口并通过测试（`tests/test_entry_gaps_wired.py`）。① `_ORIGIN` 分支识别 `{"jobs": [...]}` 分析配置：`origin_analysis.analyze` → `origin_figures.build`（派生表保留在产出目录 `analysis/`，`index.json` 的 `source_base="analysis"`），`origin_curve_analysis` 词表扩到分峰/DRT/Arrhenius/火山图/Rietveld/Tauc/operando/PCA/SISSO/自由能/DOS/能带/EIS 拟合等（`capability_ids` 内联建议新增 `C121`）；② 新增声明路由 `figure_print`（`C075`，宿主）：PPTX 整页按 mm 宽度与 300/600 dpi 导出 PDF/PNG/TIFF，`run_request` 从请求文本解析 width_mm/dpi/formats/slides，可选 spec JSON 覆盖；③ `microscopy` 在源为 `.pptx` 时改走 `micrograph_scale.run`（给了 spec 写新 PPTX，未给只读清点；配置 JSON 仍走 `visual_micro.run`），比例尺请求在 `_local_route` 中先于目录回退命中 `microscopy`；④ 新增声明路由 `powerpoint_motion`（`C092`，宿主）：`powerpoint_motion.apply` 输出新 PPTX。`template_profile`、`paper_visual`、`origin_decks`、`document_audit` 仍为直接脚本（见 P1-3/P1-4/P2-3）。

> **WS14 接线（2026-12-25）**：WS11 指出的剩余四类缺口已全部接入统一入口并通过测试（`tests/test_entry_gaps_round2.py`，含 3 项真实宿主实测：PowerPoint `reuse-master`、PowerPoint 原生文本几何探针、Origin `origin_batch`）。新增 9 条声明路由：`template_style`（C102）、`paper_visual`（C123）、`origin_decks`（C017）、`origin_batch`（C017）、`document_audit`（C118）、`manuscript_review`（C126）、`origin_delivery`（C017）、`figure_contract`（C130）、`iteration_preview`（C129）；一致性修复：`vesta_batch_si` 的 primary 改为实际执行的 `vesta_si.py`（`vesta_plan.py` 列 secondary）、`reference_figure_reconstruction` 声明 `capability_ids=(C041, C128)`、`research_talk` 声明 `C120`，6 条 primary 未编目路由补 `capability_ids`（`document_comparison`→C118、`entity_provenance`→C125、`native_scene`→C113、`review_response_mapping`→C126、`word_document_revision`→C016+C126、`publication_pdf_review` 原有 C075）。声明路由 34→43、可执行 40→49、A 档 22→26、B 档 63→59、primary 不在闭包 1→0、primary 未被能力收录 6→11（5 条新路由的 primary 尚未写进 `capabilities.json` 的 implementation，属目录缺口）。行为变化：C128 进入声明能力后，`_catalog_fallback` 会把 C128 目录命中升级为 `reference_figure_reconstruction` 建议（例：`给扩散路径画出渐隐的尾迹`）；`reference_figure_reconstruction` 的顶层 `route()` 在高风险管理路径仍返回 `primary=scripts/reference_reconstruction.py`（C128 CLI），`run_request` 实际执行 `figure_reconstruction.reconstruct`。`paper_pdf_regions`（P3）仍保留直接 CLI。
> **WS16 Scene Compiler 贯通（2026-12-25，对应 d6911e70 评审 P0）**：评测指出 63 项间接能力中大量高级绘图算法只被导入、从未执行，根因是 `scene_compiler.py`（Scene IR 编译）没有统一入口、`_device_recipe` 仍用固定配方。本轮新增三条声明路由并统一执行链：
> - `scene_compile`（`scripts/scene_compiler.py`，C077+C109）：Scene IR JSON（`schema_version:1` + `page` + `objects`）→ 可编辑原生 PPTX；`scripts/scene_registry.py` 把 13 个既有科学适配器（periodic_structure、material、sphere_material、curved_sweep、hollow_revolution、hollow_surface、spatial_sweep、planar_shadows、shadow_feather、cylinder_bonds、label_scene、curve_arrow_scene、variable_arrow_scene）注册成 26 种可用生成器；`default_registry()` 仍保持不加载可选渲染器。
> - `crystal_structure`（`scripts/crystal_scene.py`，C070）：CIF/POSCAR → `periodic_structure` Scene IR（VESTA 元素配色、晶胞棱/原子点阵/晶轴标号/Miller 面），声明的对称操作经 `periodic_symmetry.expand_cif` 显式展开；超胞、晶面 (hkl)、相机角度只取请求中明确写出的值。
> - `scene_workflow`（`scripts/scene_workflow.py`，C047+C077+C079）：场景工作流 JSON（`scene` / `ops` / `accept` / `resolve`）把独立场景 CLI 串成一轮——编译基线→模拟一次文件级手工编辑→`scene_diff` 三方差异→`scene_update` 受 guards 约束的有限更新（guarded 轮次，ops 与手工编辑不同属性）或 `scene_resolution` 显式 B/A/C/D 冲突解析（resolve 轮次，逐项 keep_local/take_source）→`scene_versions` 保存差分→`scene_baseline` 逐项接受 token 生成 `accepted-1` bundle。另给 SceneCompiler 增补：region `op:curve`（`path_geometry.flatten_path`）、path `ribbon`/`smooth`（`path_algorithms`）、`theme` 主题色（`Canvas.apply_theme`）、`world` 渐变、`sphere_material` 的 `native_metal` 外观（`native_metal_sphere` + `contact_shadow`）；`path_text` 增加 `smooth`/`ribbon` 选项。
> - 高对称 CIF 展开后 `PeriodicStructure.record()` 超 16 KiB 对象元数据上限（NaCl Fm-3m 192 个对称操作的 `site_aliases` 占 49 KB）：`scene_periodic_structure.compact_record` 把 `source_details` 换成带协议标签和 SHA-256 的摘要并重新封签，`from_record` 仍可回读；完整记录写入 `*.sidecar.json`（单文件输出）或 `scene.sidecar.json`（目录输出）。低对称结构保持原样完整记录。
> - `scene_compiler` 现在**合并**适配器已写的语义元数据（此前编译器写 `scene_id` 时会覆盖 group 上的 `periodic_structure` 记录）；`PreparedGeometry.sidecar_records` 把被摘要化的完整记录传回编译器并以 `CompiledScene.sidecar_records` 暴露。
> - 自然语言跨领域误判修复：晶体请求（CIF/POSCAR/晶胞/晶轴/配位多面体/VESTA 风格）不再被 `reference_figure_reconstruction`（「原生 PPT 对象」）或 `origin_spectra`（「晶面标注」）抢走；「箭头改为渐变曲线」不再命中 `plot_fill`（「曲线+渐变」仅在无箭头语境时作填充）；XANES 近边放大请求里出现「参考/差异/foil」时也走 `origin_lens`（不再强制要求 Origin/联动字样）。「批量 VESTA 构型加入 SI」仍走 `vesta_batch_si`。
> - 声明路由 43→46、可执行 49→52、A 档 26→31（+C047、C070、C077、C079、C109）、B 档 59→55（新进闭包的 C053 加入探针集），`capabilities.json` 的 C070/C109 implementation 收录 `crystal_scene.py`/`scene_registry.py`、C047/C077/C079 收录 `scene_workflow.py`；测试见 `tests/test_scene_compiler_entry.py`（22 项）与 `tests/test_scene_workflow.py`（16 项）。
> - 探针（`tools/indirect_capability_probe.py`）新增 `scene_ir`/`scene_mesh`/`scene_sweep`/`crystal`/`scene_workflow`/`scene_workflow_conflict`/`path_text` 场景并把 20+ 条能力切到新路由；`--assemble-from` 可从多次运行的结果目录拼装报告（环境 guard 会中断少量 worker）。报告已重生成（64 条，含因 `path_algorithms` 进入 `scene_compiler` 闭包而从 C 档升为 B 档的 C053）：executed 64 / imported_only 0 / not_reached 0（特征模块全部执行），功能证据 yes 64 / partial 0 / no 0——此前 8 条 partial 的缺口全部接通：contact_shadow/native_metal_sphere（C028/C083）、主题 API（C038）、scene_update/versions/baseline/resolution（C047）、path_algorithms/path_geometry（C026 的 curve region 与 ribbon path / C053）、world 渐变（C085）；C129 用真实 PowerPoint `iteration_preview` 渲染预览。

> **WS13 间接能力逐项验证（2026-12-25）**：`docs/entry-coverage.json` 的 B 档（导入闭包内但无路由引用）共 59 条（快照 4934008 的 63 条减去被 WS14 提升为 A 档的 C102/C120/C129/C130）。`tools/indirect_capability_probe.py` 为每条构造一个真实 `run_request` 任务，在独立子进程里用 `sys.monitoring` 记录能力实现模块的函数是否真正被进入；逐项判定、特征模块分析、未执行原因见 `docs/indirect-capability-verification.md` 与 `tools/indirect_capability_probe.py --check`。结论（63 条全部 `run_status=succeeded`）：executed 40 / imported_only 17 / not_reached 6；功能证据人工复核 yes 17 / partial 13 / no 33（no 表示只调到共用底座或辅助函数）。未达成的典型是 native3d 系列（仅导入）、Scene IR 系、advanced_drawingml 系、C027 多层材质等——这些是「导入闭包 ≠ 功能执行」的证据，仅靠路由可达不能宣称能力可用。

> 快照：2026-12-25 工作区（含 WS9 等未提交改动）。行号随工作区变动，所以引用以函数名/路由名为主。维护命令：`python tools/entry_coverage_audit.py --write-json docs/entry-coverage.json --update-report docs/unified-entry-coverage-review.md`。

## 1. 方法

审计脚本 `tools/entry_coverage_audit.py`（只读，不启动 Origin/PowerPoint，约 3 秒）汇总四类事实：

| 来源 | 用途 |
| --- | --- |
| `task_router.ROUTES` + AST 扫描路由函数字典和直接传给 `_route_summary` 的模块级字典，以及 `query_capabilities.route_task` | 区分已发现的声明、内联、顶层路由和仅建议回退；不将未使用的模块级条目冒充可发现入口 |
| `workflow_actions` 的 `_FILE_ROUTES`、`_READ_ONLY`、`_HOST_BUILDS`、`_EXTRA_SOURCES`、`_OPTIONAL_SOURCES`，以及 `_route_handoff` 的 `if assembled … else: raise MissingWorkflowAction(route)` 派发链（AST） | 路由是否被 `run_request` 接受、空参数时缺什么输入、由哪些模块执行 |
| `assets/capabilities.json` | 130 条能力的 implementation / 状态 / 类别，并检查实现文件是否存在 |
| `tests/*.py` | 路由名或主脚本名是否被测试提及；常量 `run_request("…")` 文本命中的路由 |

**口径**（全文统一）：

- **可执行路由（reachable）**：`route in _FILE_ROUTES ∪ _READ_ONLY` 且 `_route_handoff` 有派发分支。其余所需输入由 `_missing_parameters("route:<id>", {})` 给出（空参数时缺失字段，含 `--allow-host`、`operations`）。
- **执行链闭包**：把该路由派发分支直接 import 的本地模块做传递闭包（含函数内 lazy import；`_ORIGIN` 分支经 `_origin_build` 补入 `origin_figures`）。闭包只说明静态导入图存在一条路径，不等于有触发词或契约。
- **能力档位**：`A_route` = 能力 id 被任一路由的 `capability_ids`（含内联/建议摘要）引用；`B_indirect` = 未被引用但 ≥1 个实现脚本在执行链闭包内；`C_script_only` = 未被引用且实现脚本都在闭包外；`D_planned_or_no_script` = `planned` 或无 `.py` 实现。
- **测试列**：`文件数 / 常量 run_request 例数`。前者是 `tests/*.py` 中出现路由名或主脚本名的文件数；后者是测试里能静态解析出请求文本且 `route()` 命中该路由的 `run_request("…")` 调用数（变量、参数化请求不计入，0 不代表没有测试）。

**局限**：静态审计，不证明任何路由在真实 Origin/PowerPoint 上可跑通；"B 档"是粗粒度间接（例如 `origin_analysis` 在闭包内，但 `analyze()` 只由 `origin_figures.py` 主程序调用，见 P0-1）；`capabilities.json` 中 capability 与路由的绑定质量不在判定范围。

## 2. 关键计数

<!-- audit-snapshot:start -->
| 指标 | 数值 |
| --- | --- |
| 能力总数（capabilities.json） | 130 |
| 规划中（planned）能力数 | 9 |
| 实现文件缺失数（能力 implementation 列表） | 0 |
| 声明路由数（task_router.ROUTES） | 46 |
| 内联路由数（_local_route/_route_uncached） | 18 |
| route_task 顶层路由数 | 1 |
| 仅建议回退（不可执行）路由数 | 1 |
| 可执行路由总数 | 65 |
| run_request 可接受的路由数 | 65 |
| 可被执行器接受但未在路由清单发现的路由数 | 0 |
| 有派发分支但不可执行的路由数 | 0 |
| 可执行但缺派发分支的路由数 | 0 |
| primary 脚本缺失的路由数 | 0 |
| primary 不在执行链迁移闭包内的路由数 | 0 |
| primary 未被任何能力 implementation 收录的路由数 | 16 |
| 被声明路由 capability_ids 引用的能力数 | 30 |
| 被任意路由（含内联/建议）引用的能力数 | 32 |
| 未被声明路由引用的能力数 | 100 |
| 档位 A（路由可达）能力数 | 32 |
| 档位 B（经执行链间接导入）能力数 | 57 |
| 档位 C（仅直接脚本）能力数 | 7 |
| 档位 D（规划中或无实现脚本）能力数 | 34 |
| 路由执行链传递导入闭包脚本数 | 441 |
| scripts 目录 Python 文件数 | 484 |
| 未被任何能力 implementation 收录的脚本数 | 254 |
| science 类未被声明路由引用的能力数 | 10 |
<!-- audit-snapshot:end -->

（本表由 `tools/entry_coverage_audit.py` 生成；`tests/test_entry_coverage_report.py::test_report_snapshot_matches_recomputed_audit` 逐行复算比对。）

读法：统计分别来自路由描述、执行器允许集合及静态派发分支。只有三者相交才计入可执行总数；建议回退不计入。以下为历史 WS16 实验，不代表当前执行结果：WS16 新增 `scene_compile`（C077+C109）、`crystal_structure`（C070）与 `scene_workflow`（C047+C077+C079，C047 升为 A 档）。B 档 55 是"模块可被导入"的粗粒度间接，不等于功能被执行：`docs/indirect-capability-verification.md`（快照 4934008 的 63 条）逐条构造 `run_request` 任务实测。WS16 把 Scene IR 编译路由 `scene_compile`/`crystal_structure` 与场景工作流路由 `scene_workflow`（C047+C077+C079）接入后按新场景复跑（64 条，含新进入闭包的 C053 可变宽度路径）：executed 64 / imported_only 0 / not_reached 0，功能证据 yes 64 / partial 0 / no 0——较 WS13 的 yes 17 明显提升；原 8 条 partial 的未执行部分（contact_shadow/native_metal_sphere、主题 API、scene_update/versions/baseline/resolution、path_algorithms/path_geometry、world 渐变）均已接进统一入口并由探针任务实测执行。

四个近期新增的脚本属于现有能力内部的执行步骤，并非四条独立入口。已有的端到端用例从统一入口实际调用了 `xrd_windows`（C017，核对观测窗口）、`xdi_transmission`（C017，绑定 XDI 已声明的信号列）、`native_panel_photo`（C122，验证获准保留的面板像素）和 `group_pigment`（C117，为指定组绑定可逆色阶）。能力查询可分别用 `scan_window`、`XDI`、`保留原始照片像素`、`组内色阶` 定位；不把导入可达或查询命中当成成功产物。

## 3. 路由覆盖总表

**历史明细的读法**：下表保留早期验收记录与路由示例；表内行号、输入和测试数不是当前版本接口。当前每条的 `primary`、`run_request.required_at_zero`、`dispatch.lines`、`tests` 请查[同版 JSON](entry-coverage.json)。

`来源`：`ROUTES`（声明）/ `inline`（`_local_route`、`_route_uncached` 内联字典）/ `route_task`（`query_capabilities.route_task` 顶层）/ `advisory`（仅建议回退）。`run_request` 列先写通道（只读 → stdout；宿主 → 需 `--allow-host`；原生/文件 → 写新文件），再列空参数时缺失字段；`（内联: …）` 表示可由请求文本自动填入的参数。`派发分支` 是 `_route_handoff` 中命中该路由的 `elif` 行号（当前工作区）及其 import 的本地模块。

| 路由 | 主脚本（route() 声明） | 来源 | run_request：方式；空参数时缺失输入 | 派发分支（行: 执行模块） | 测试文件 / run_request 常量例 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| `coordination_diagram` | `scripts/organic_biomolecules.py:render_biomolecules` | ROUTES | 原生/文件；source, destination | L798: check_chemdraw, chemdraw_ole, organic_biomolecules, organic_synthesis, pptx_primitives | 1 / 2 |  |
| `crystal_structure` | `scripts/crystal_scene.py` | ROUTES | 原生/文件；source, destination | L1083: crystal_scene, scene_compiler, scene_registry | 1 / 1 | 新增（WS16/P0）：CIF/POSCAR → periodic_structure Scene IR（VESTA 配色、晶胞棱/原子/晶轴/Miller 面），由 SceneCompiler 编译成可编辑原生 PPTX；高对称 CIF 记录超 16 KiB 时写 `*.sidecar.json`；capability_ids=C070 |
| `document_audit` | `scripts/document_audit.py` | ROUTES | 只读；source | L1075: document_audit | 2 / 1 | 新增（WS14）：C118 合并 series+bindings 与 Word/PPT 版本审计，不改文档 |
| `document_comparison` | `scripts/presentation_compare.py` | ROUTES | 只读；source, revised | L927: manuscript_objects, presentation_compare | 3 / 2 | primary 未被能力收录；capability_ids=C118（WS14） |
| `entity_provenance` | `scripts/scientific_entity_graph.py` | ROUTES | 只读；source | L511: entity_source_scanner | 4 / 0 | primary 未被能力收录；capability_ids=C125（WS14） |
| `experimental_device_scene` | `scripts/scientific_components.py` | ROUTES | 原生/文件；source, destination（内联: device） | L859: visual_scenes | 5 / 1 |  |
| `field_panels` | `scripts/visual_fields.py:run` | ROUTES | 原生/文件；source, destination | L499,680: micrograph_scale, panel_delivery, visual_fields, visual_micro | 3 / 1 |  |
| `figure_contract` | `scripts/figure_task_contract.py` | ROUTES | 原生/文件；source, destination | L677: figure_task_contract | 2 / 2 | 新增（WS14）：C130 冻结图稿任务契约；路由摘要的 `contract_entry` 现在对应可执行路由 |
| `figure_local_revision` | `scripts/figure_revision.py` | ROUTES | 原生/文件；source, destination, operations | L504: edit_native | 10 / 0 |  |
| `figure_print` | `scripts/figure_print.py` | ROUTES | 宿主；source, destination, allow_host；可选 spec | L644: figure_print | 8 / 3 | 已核对的两步制图首件可只续印；新的印刷页仍需 Windows PowerPoint。 |
| `figure_reflow` | `scripts/figure_reflow.py` | ROUTES | 原生/文件；source, destination, operations | L504: edit_native | 5 / 0 |  |
| `graphical_abstract` | `scripts/graphical_abstract.py` | ROUTES | 原生/文件；source, destination | L834: graphical_abstract | 1 / 0 |  |
| `iteration_preview` | `scripts/iteration_preview.py` | ROUTES | 宿主；source, destination, allow_host | L682: iteration_preview | 2 / 0 | 新增（WS14）：C129 缓存迭代预览；路由摘要的 `iteration_entry` 现在对应可执行路由 |
| `journal_guidelines` | `scripts/journal_guidelines.py` | ROUTES | 原生/文件；source, destination | L527: journal_guidelines | 4 / 1 |  |
| `localized_style_edit` | `scripts/edit_native.py` | ROUTES | 原生/文件；source, destination, operations | L504: edit_native | 41 / 1 |  |
| `manuscript_format` | `scripts/manuscript_format.py` | ROUTES | 原生/文件；source, spec, destination | L910,927: cli_runtime, manuscript_format | 11 / 5 | 重复格式化若无实际改动则保留 DOCX 完整字节；有明确版式变化时仍产生对应改动。 |
| `manuscript_lint` | `scripts/manuscript_lint.py` | ROUTES | 只读；source；可选 spec, companion | L933: caption_bindings, manuscript_lint | 14 / 5 | 明确联合检查时按输入顺序绑定正文与 SI；未声明的 panel 不因父题注存在即视为已核实。 |
| `manuscript_review` | `scripts/manuscript_review.py` | ROUTES | 只读；source；可选 previous | L1079: manuscript_review | 5 / 5 | 新增（WS14）：C126 正文/SI/PPT 跨文件审查清单（对象身份、数值、配色、图注） |
| `manuscript_semantics` | `scripts/manuscript_semantics.py` | ROUTES | 只读；source | L904: manuscript_semantics | 9 / 1 | 对限定摘要、关键词等字段只回对应数据，边界不明提示复核；全索引请求不截断。 |
| `microscopy` | `scripts/visual_micro.py:run` | ROUTES | 原生/文件；source, destination；可选 spec | L499,680: micrograph_scale, panel_delivery, visual_fields, visual_micro | 6 / 5 | PPTX 源走 `micrograph_scale.run`（可选 spec；无 spec 只读清点）；配置 JSON 仍走 `visual_micro.run` |
| `native_scene` | `scripts/visual_scenes.py:run` | ROUTES | 原生/文件；source, destination | L859: visual_scenes | 6 / 0 | primary 未被能力收录；capability_ids=C113（WS14） |
| `organic_mechanism` | `scripts/organic_arrows.py:render_mechanism` | ROUTES | 原生/文件；source, destination（内联: smiles） | L798: check_chemdraw, chemdraw_ole, organic_biomolecules, organic_synthesis, pptx_primitives | 2 / 3 |  |
| `organic_synthesis_route` | `scripts/organic_routes.py:render_routes` | ROUTES | 原生/文件；source, destination | L798: check_chemdraw, chemdraw_ole, organic_biomolecules, organic_synthesis, pptx_primitives | 3 / 0 |  |
| `origin_batch` | `scripts/origin_batch.py` | ROUTES | 宿主；source, destination, allow_host；可选 reuse | L660: origin_batch | 2 / 5 | 新增（WS14）：C017 逐面板建 OPJU，按文本解析的 formats/width_mm/dpi 导出，`reuse` 指向上次输出 `index.json` |
| `origin_curve_analysis` | `scripts/origin_figures.py` | ROUTES | 宿主；source, destination, allow_host | L786: origin_analysis, origin_figures | 17 / 4 | jobs JSON → `origin_analysis.analyze` + `origin_figures.build`；figures 请求 → `build`；C121 经内联建议引用 |
| `origin_decks` | `scripts/origin_decks.py` | ROUTES | 宿主；source, destination, allow_host；可选 report | L641: origin_decks | 2 / 0 | 新增（WS14）：C017 PPT 内嵌 Origin 图页读回评审（review）或按评审 JSON 重排（restyle，需 report） |
| `origin_delivery` | `scripts/origin_delivery.py` | ROUTES | 只读；source | L1085: origin_delivery | 3 / 3 | 新增（WS14）：C017 交付文件夹确定性校验（source 为 `figures.pptx` 或 `index.json`） |
| `origin_embedded_replacement` | `scripts/saved_origin_pair.py` | inline | 原生/文件；source, donor, origin_pair_binding, destination | `saved_origin_pair.apply` → `origin_package.replace` | tests/test_saved_origin_pair.py | 明确两份 PPTX 文件名、页码、图框名；不启动 Origin 或 PowerPoint、不修改内部层或其他图形。 |
| `origin_spectra` | `scripts/origin_spectra.py` | ROUTES | 宿主；source, spec, destination, allow_host | L566: origin_spectra, xrd_pipeline | 8 / 2 |  |
| `paper_linked_revision` | `scripts/paper_series.py` | ROUTES | 宿主；source, changes, destination, allow_host | L653: paper_series | 9 / 1 |  |
| `paper_visual` | `scripts/paper_visual.py` | ROUTES | 只读；source, revised；可选 previous | L1063: paper_visual | 2 / 5 | 新增（WS14）：C123 跨文档（正文 vs SI）图稿视觉对比；请求含原生测量/溢出时需 --allow-host（PowerPoint + Origin） |
| `paper_visual_consistency` | `scripts/semantic_palette.py` | ROUTES | 原生/文件；source, destination | L894: palette_apply, semantic_palette | 15 / 4 |  |
| `path_text_edit` | `scripts/path_text.py` | ROUTES | 原生/文件；source, destination | L889: path_text | 2 / 1 |  |
| `powerpoint_motion` | `scripts/powerpoint_motion.py` | ROUTES | 宿主；source, changes, destination, allow_host | L551: powerpoint_motion | 2 / 2 | 新增（WS12）：C092 原生运动路径时间线；PowerPoint 宿主 |
| `publication_pdf_review` | `scripts/paper_pdf_review.py` | ROUTES | 只读；source；可选 word | L936: paper_pdf_review | 3 / 0 | primary 未被能力收录 |
| `reference_figure_reconstruction` | `scripts/figure_reconstruction.py` | ROUTES | 原生/文件；source, destination | L1013: figure_reconstruction | 7 / 4 | WS14：capability_ids=C041+C128；`run_request` 执行 figure_reconstruction.reconstruct；高风险管理路径 entry 仍为 reference_reconstruction.py（C128 CLI，列 secondary） |
| `scene_compile` | `scripts/scene_compiler.py` | ROUTES | 原生/文件；source, destination | L1075: scene_compiler, scene_registry | 42 / 3 | 新增（WS16/P0）：Scene IR JSON → 可编辑原生 PPTX；扩展注册表 26 种（含 periodic_structure、material、sphere_material、curved_sweep、hollow_revolution、spatial_sweep、planar_shadows、shadow_feather、cylinder_bonds、label_scene、curve_arrow_scene、variable_arrow_scene）；capability_ids=C077+C109 |
| `scene_workflow` | `scripts/scene_workflow.py` | ROUTES | 原生/文件；source, destination | L1103: scene_workflow | 1 / 4 | 新增（WS16 续）：场景工作流 JSON（scene/ops/accept/resolve）→ 编译基线→模拟手工编辑→scene_diff 三方差异→scene_update 有限更新（guarded）或 scene_resolution 显式 B/A/C/D 冲突解析→scene_baseline/scene_versions 逐项接受生成 accepted-0/accepted-1；capability_ids=C047+C077+C079 |
| `rendered_3d_scene` | `scripts/rendered_scientific_3d.py:render_scientific_3d_png` | ROUTES | 原生/文件；source, destination | L499,911: panel_delivery, rendered_scientific_3d | 4 / 0 |  |
| `native_cube_surface` | `scripts/native_cube_surface.py` | inline | 原生；实际 Cube + 明示单一阈值或正负幅值 | read_cube → extract_isosurfaces → mesh_scene | tests/test_native_cube_surface.py | 固定视角可编辑面片，不承诺任意旋转/透明体积 |
| `research_talk` | `scripts/research_talk.py` | ROUTES | 宿主；source, destination, allow_host | L542: research_talk | 2 / 0 | WS14：capability_ids=C120 |
| `review_response_mapping` | `scripts/manuscript_objects.py` | ROUTES | 只读；source, revised, request | L636: manuscript_objects | 10 / 0 | primary 未被能力收录；capability_ids=C126（WS14） |
| `scientific_data_plot` | `scripts/origin_figures.py` | ROUTES | 宿主；source, destination, allow_host | L786: origin_analysis, origin_figures | 17 / 0 | 与 origin_curve_analysis 同一 `_ORIGIN` 分支（jobs JSON 或 figures 请求） |
| `scientific_text_formatting` | `scripts/chemistry.py` | ROUTES | 原生/文件；source, changes, destination | L522: manuscript_objects | 7 / 1 |  |
| `style_audit` | `scripts/figure_styles.py` | ROUTES | 只读；source | L940: edit_native, figure_styles | 5 / 0 |  |
| `template_style` | `scripts/template_profile.py` | ROUTES | 原生/文件；source, roles JSON or profile JSON, destination（按源后缀绑定 learn/apply/check/learn-apply；reuse-master 另需 allow_host） | L584: template_profile | 2 / 15 | 新增（WS14）：C102 从参考 PPT/POTX 学习统一字段并套用；冲突需 overrides，不写文件 |
| `vesta_batch_si` | `scripts/vesta_si.py` | ROUTES | 宿主；source, destination, allow_host | L840: vesta_si | 8 / 1 | WS14：primary 改为实际执行的 vesta_si；vesta_plan（生成 job）列 secondary |
| `word_document_revision` | `scripts/manuscript_objects.py` | ROUTES | 原生/文件；source, changes, destination | L522: manuscript_objects | 11 / 1 | primary 未被能力收录；capability_ids=C016+C126（WS14） |
| `analysis_jobs_prepare` | `scripts/origin_analysis.py` / `scripts/condition_mean.py` | inline | 原生/文件；数值 jobs JSON 或明确源表、条件、指标及所需交付，无需 host | `analysis_handoff` / `condition_mean.run` | tests/test_condition_mean.py、tests/test_grouped_condition_slide.py | 一般 jobs 生成分析交接；明确双组均值请求可实际输出原生 PPT 柱状图及可编辑统计表，不称作 Origin 原生图 |
| `chemdraw_revision` | `scripts/chemdraw_update.py` | inline | 宿主；source, cdx, changes, destination, allow_host | L645: check_chemdraw, chemdraw_update | 4 / 0 |  |
| `figure_source_inspection` | `scripts/pptx_object_inventory.py` （其它源图意图保留 `scripts/origin_figures.py`） | inline | 只读；source | L1081: edit_native, origin_figures, pptx_object_inventory | 6 / 1 | 统一 CLI 接收只读 PPTX 盘点；仅凭包内结构不推断 Origin 分组、数据或宿主激活。其它既有源图意图仍分别派发。 |
| `image_placement` | `scripts/graphical_abstract.py` | route_task | 原生/文件；source, destination | L834: graphical_abstract | 3 / 1 |  |
| `origin_curve_style` | `scripts/origin_figures.py` | inline | 宿主；source, spec, destination, allow_host | L558: origin_projects | 15 / 0 |  |
| `word_figure_sync` | `scripts/figure_sync.py` | inline | 一份已保存 DOCX + PPTX、完整图号、全新审阅目录 + allow_host；授权后再提供收据、指纹和候选路径 | 整图/局部核对；凭已审阅指纹另存候选稿 | tests/test_peer_sync_entry.py | 不用阴性识别判缺失；保持裁剪、正文、题注及引用 XML；Word 分页未验证 |
| `origin_named_panels` | `scripts/origin_named_panels.py` | inline | OPJU、原稿 PPTX、图名和子图号、allow_host | 命名图页原位替换 OLE/EMF | tests/test_origin_named_panels.py | 新副本，核对图页身份、原始数据、框位与字号 |
| `origin_layout_page` | `scripts/origin_projects.py` | inline | 方案、列出的工程、复用收据、allow_host | 新建或复用布局 | tests/test_origin_named_panels.py | 仅私有 Origin，工程可能含未选数据 |
| `origin_author_style` | `scripts/origin_author_style.py` | inline | 参考图或样式 JSON | 汇总作者样式 | tests/test_origin_named_panels.py | 打开工程需授权 |
| `origin_error_preview` | `scripts/origin_errors.py` | inline | Excel | 核对误差列配对 | tests/test_origin_named_panels.py | 只读，不建图 |
| `origin_peer_style` | `scripts/origin_peer_style.py` | inline | 目标 OPJU、明确同类 peers（独立原生文件或同页唯一名称）、新 OPJU、allow_host | 实测有效绘图区和字号/线宽，保持原有数据分组 | tests/test_peer_sync_entry.py | 返回整页放置尺寸，不写回原 PPT 或以占位尺寸作规范 |
| `word_xanes_briefing` | `scripts/word_xanes_report.py` | inline | 主文与 SI DOCX、共享能量轴 XANES、明确谱数/单位和新目录 | 只读核查 + 半高交点 + 原生 XY 图与表 | tests/test_word_xanes_report.py | 完整证据另存；可选私有 PowerPoint 验证，不启动 Word/Origin |
| `xanes_report` | `scripts/origin_spectra.py` | inline | 只读；有明示轴单位的能量/吸收表 | raw_xanes_report → xanes_zoom | tests/test_xanes_report_workflow.py | 不启动 Origin；局部白线 FWHM 未独立解析时不报告数值 |
| `xrd_candidate_report` | `scripts/xrd_readonly.py` | inline | 只读；单份实测扫描、明确候选物相与辐射参数 | `xrd_readonly.run` → stdout | tests/test_xrd_readonly_entry.py | 不生成图稿、不启动宿主；候选匹配不等于物相确证 |
| `xrd_peak_figure` | `scripts/xrd_pipeline.py` | inline | 实测 2θ/强度、候选物相、辐射、新目录 | identify_scan → 原生 XY 图及点绑定 hkl | tests/test_xrd_native_chart.py | 无宿主；非 Origin OLE，无自动物相确证 |
| `origin_lens` | `scripts/origin_lens.py` | inline | 宿主；source, destination, allow_host；可选 reference | L731: origin_lens, route_support | 7 / 6 |  |
| `origin_pie` | `scripts/origin_pie.py` | inline | 宿主；source, destination, allow_host | L781: origin_pie | 1 / 0 |  |
| `scientific_ppt_illustration` | `scripts/query_capabilities.py` | advisory | 原生/文件；explicit action or direct script required | — | 8 / 0 | 仅建议回退，不可执行 |

**历史观察（对应当时的工作树，不是当前统计）**

1. **无孤儿分支、无可执行缺口**：51 条可执行路由全部落在派发分支里；`_FILE_ROUTES ∪ _READ_ONLY` 恰好等于"路由层能产生的可执行 route id"，`route_support.ROUTE_SUPPORT` 的键对应 51 条可执行路由 + `scientific_ppt_illustration`。
2. **`vesta_batch_si` 的 primary**（WS14 已修）：primary 改为实际执行的 `scripts/vesta_si.py`，`vesta_plan.py`（生成 job 的独立 CLI）列 secondary；审计的"primary 不在执行链"计数 1→0。
3. **`reference_figure_reconstruction`**（WS14 部分统一）：ROUTES 声明的 primary 为 `scripts/figure_reconstruction.py`，capability_ids=(C041, C128)，secondary 列出 `scripts/reference_reconstruction.py`；但走高风险 top 路径时 `route()` 的 entry 仍是 `reference_reconstruction.py`（C128 CLI），`run_request` 实际执行 `figure_reconstruction.reconstruct` —— 这一点仍是计划层与执行层的已知差异（改它会破坏 `test_query_capabilities.py` 与 `test_reference_workflow.py` 的既有断言）。
4. **11 条路由的 primary 未被任何能力收录**（WS14 已给其中 6 条补 capability_ids，但 `capabilities.json` 的 implementation 未改，故审计计数 6→12；WS16 把 `crystal_scene.py` 写入 C070、`scene_registry.py` 写入 C109，计数 12→11）：原 6 条（`document_comparison`→C118、`entity_provenance`→C125、`native_scene`→C113、`review_response_mapping`/`word_document_revision`→C126、`publication_pdf_review` 已有 C075）+ WS14 新 5 条路由的 primary（`paper_visual.py`、`origin_decks.py`、`origin_delivery.py`、`document_audit.py`、`manuscript_review.py`）。要降只能改 `assets/capabilities.json` 的 implementation，属目录缺口。
5. **`research_talk` 已声明 C120**（WS14 修复）；`_catalog_fallback` 现可用 C120 反查。
6. **工作区新增（WS9，未提交）**：`origin_curve_style`（内联、宿主）；`origin_lens` / `origin_spectra` 的 raw 模式（直接给 CSV 等原始谱图时不需要 spec，`route_support.raw_spectra_plan`）。本表"空参数缺失输入"仍按无 raw 的默认路径显示。
7. **测试**：40 条可执行路由都至少被 1 个测试文件提及；多数另有常量 `run_request("…")` 例，没有常量例的路由清单见 `docs/entry-coverage.json` 的 `summary.routes_without_run_request_example`（多为宿主路由或通过参数化/变量请求测试）。
8. **WS12 新增**：`figure_print`（L532）与 `powerpoint_motion`（L551）为声明路由；`field_panels` / `microscopy` 共用 L680 分支（PPTX 源走 `micrograph_scale`），`_ORIGIN` 分支（L786）现在同时 import `origin_analysis` 与 `origin_figures`。`figure_print` 表单里"可选 spec"是 `_OPTIONAL_SOURCES`；`powerpoint_motion` 的 `changes` 是 `_EXTRA_SOURCES`。

### 未接入 run_request 的路由

- `scientific_ppt_illustration`：`route()` 无匹配时的建议回退（`advisory`，`_missing_parameters` 返回 `["explicit action or direct script required"]`）。`run_request` 执行它只会得到 `status=needs_input`（本轮实测：`帮我处理一个没有说明类型的科研文件`、`给 PPT 里的分子加上运动路径动画`）。

当前不存在"在 `task_router.ROUTES` 里、既不在 `_FILE_ROUTES`/`_READ_ONLY`、也没有派发分支"的路由。

## 4. 能力覆盖（历史分类明细，现版以第 2 节与 JSON 为准）

- 130 条能力：`implemented` 18 / `partial` 76 / `workflow` 27 / `planned` 9；`implementation` 列出的文件全部存在（缺失 0）。
- 被声明路由 `capability_ids` 引用 25 条：`C016 C017 C030 C041 C057 C069 C075 C091 C092 C102 C113 C115 C116 C117 C118 C119 C120 C122 C123 C124 C125 C126 C128 C129 C130`（WS14 新增 `C102 C120 C128 C129 C130`）；加内联建议里的 `C121`（origin_curve_analysis）共 26 条（A 档）。
- 未被声明路由引用的 105 条里，science 类 11 条：`C019 C031 C043 C067 C070 C072 C076 C090 C095 C097 C121`（`C121` 仅经内联建议可达）；workflow 类 1 条：`C127`。其中 B 档 59 条的逐项执行验证见 `docs/indirect-capability-verification.md`。
- **未被引用的能力不会被 `_catalog_fallback` 接住**：`_catalog_fallback`（`task_router.py:555`）用 `ROUTES[*].capability_ids` 建 `by_capability` 反查，只有"恰好被 1 条路由引用"的能力才会被升级为组合建议；未引用能力 `choices == []` 直接 `continue`，只能在 `plan["capabilities"]`（`matches`）里出现。因此未引用能力要进统一入口，只有补 `capability_ids`（已有路由覆盖、但没声明）或新增路由 / 执行链分支。
- 档位 C（11 条，仅直接脚本）：`C025`（instance_arrays）、`C029`（optical_layers/scene_optical）、`C034`（dimension_annotations）、`C035`（source_region_views）、`C053`（path_algorithms）、`C066`（surface_coordinates/surface_texture）、`C067`（grain_texture/procedural_texture/visual_region/scene_visual）、`C080`（query_capabilities）、`C103`（catalog_native3d）、`C108`（query_capabilities/task_router/scientific_ppt/workflow_actions）、`C127`（workflow_benchmark）。WS14 复核：其中 9 个模块无 `__main__` CLI，属内部几何库/元工具/基准脚本，无用户级独立入口，不接线。
- 档位 D（34 条）：9 条 `planned`（`C023 C040 C052 C058 C059 C060 C068 C081 C089`）+ 25 条 `workflow`/无脚本设计规范（如 `C073 C074 C076 C095 C097 C114` 等）。
- 未编目脚本 82 个（全表见 `docs/entry-coverage.json` 的 `summary.uncatalogued_script_names`）；多数是内部库（`origin_session`、`origin_native`、`office_output`、`route_support`、`word_math`、`word_tables` 等）。

**科学 / 工作流 / 出版 / 三维能力明细**（档位 + 关联路由 + 核实说明）：

| 能力 | 名称 | 类别 | 状态 | 档位 | 路由 | 核实说明 |
| --- | --- | --- | --- | --- | --- | --- |
| C017 | Origin 科研曲线、坐标轴与图例 | science | partial | A_route | analysis_jobs_prepare, figure_source_inspection, origin_curve_analysis, origin_curve_style, origin_lens, origin_pie, origin_spectra, scientific_data_plot | `origin_figures` 是 3 条路由的主脚本；分析派生链已接入（WS12，P0-1） |
| C019 | 科研参数化对象 | science | partial | B_indirect | — | `experimental_device_scene` 主脚本收录；无独立路由 |
| C030 | 科学场可视化 | science | partial | A_route | field_panels | `field_panels`；`neb`/`neb_projection`/`free_energy`/`bands`/`dos`/`pdos` 经 `visual_fields` 间接到 `origin_analysis.derive` |
| C031 | 等值面与体数据 | science | partial | A_route | native_cube_surface | 明示原生交付走 Cube→可编辑 mesh；渲染仍走既有路径 |
| C043 | 科研语义关系 | science | partial | B_indirect | — | `scientific_process_graph` 仅被内部场景链导入 |
| C067 | 程序化形态 | science | partial | C_script_only | — | 程序化纹理/形态脚本不在任何执行链（P2） |
| C069 | 二维化学结构 | science | partial | A_route | chemdraw_revision, coordination_diagram, organic_mechanism, organic_synthesis_route | ChemDraw 修订 / 有机机理 / 配位图 / 合成路线 |
| C070 | 晶体学表达 | science | partial | B_indirect | — | 随 VESTA/3D 链间接到 `crystal_geometry`；无晶体结构专用路由（P1-2） |
| C072 | 数据到视觉映射 | science | partial | B_indirect | — | `scalar_fields`/`cube_data` 经场图/3D 链可达 |
| C073 | 最终尺寸可读性 | publication | workflow | D_planned_or_no_script | — |  |
| C074 | 出版色彩管理 | publication | workflow | D_planned_or_no_script | — |  |
| C075 | PowerPoint 整页投稿图导出与分辨率检查 | publication | partial | A_route | figure_print, publication_pdf_review | `publication_pdf_review` 只读检查；整页导出/印刷走 `figure_print`（WS12，P0-2） |
| C076 | 科学来源追踪 | science | workflow | D_planned_or_no_script | — |  |
| C090 | 多相界面 | science | partial | B_indirect | — | `material_architectures` 经设备/场景链内部导入 |
| C091 | 液体液滴气泡 | science | partial | A_route | experimental_device_scene | `experimental_device_scene` |
| C092 | PowerPoint 科研动画与运动路径 | science | partial | A_route | powerpoint_motion | 新增 `powerpoint_motion` 路由（WS12，P1-1），宿主需 `--allow-host` |
| C095 | 跨学科科学符号 | science | workflow | D_planned_or_no_script | — |  |
| C097 | 真实尺度与显示尺度 | science | workflow | D_planned_or_no_script | — |  |
| C111 | VTK 周期晶体与 VESTA 风格标注 | 3d-structures | implemented | B_indirect | — | `rendered_structures`/`adsorption_scene` 经 `rendered_3d_scene` 链可达 |
| C112 | 催化剂吸附差异化成键 | 3d-structures | implemented | B_indirect | — | 同上；无吸附差异化成键专用触发 |
| C113 | 结构与标量场统一混合渲染 | 3d-structures | implemented | A_route | rendered_3d_scene | `rendered_3d_scene` |
| C114 | Native 与 Rendered 三维作品库 | 3d-structures | implemented | D_planned_or_no_script | — |  |
| C115 | VESTA 批量构型排版与 SI 插图 | science | implemented | A_route | vesta_batch_si | `vesta_batch_si`：primary 改为 `vesta_si.py`（实际执行），`vesta_plan.py` 列 secondary（WS14） |
| C116 | 多面板 Figure 智能组图与已有图稿重排 | publication | implemented | A_route | figure_reflow | `figure_reflow`；`scientific_data_plot`/`origin_curve_analysis` 亦可组图 |
| C119 | 显微图排版、局部放大与比例尺 | science | implemented | A_route | microscopy | `microscopy`：配置 JSON 走 `visual_micro`，PPTX 源走 `micrograph_scale.run`（WS12，P0-3） |
| C120 | 从科研图稿编排学术汇报 | publication | implemented | A_route | research_talk | 路由 `research_talk` 主脚本即 `research_talk.py`，已声明 C120（WS14）；WS13 实测 `academic_talk.build`/`research_talk.build` 执行 |
| C121 | 科研数据筛选与模型结果图 | science | partial | A_route | analysis_jobs_prepare, origin_curve_analysis（内联建议） | `origin_screening`/`origin_publication` 经 `origin_analysis.analyze` 可达（WS12，P0-1）；未写入声明 `capability_ids` |
| C122 | Graphical Abstract 与已有科研面板组合 | publication | partial | A_route | graphical_abstract, image_placement | `graphical_abstract` + `image_placement` |
| C125 | 科研实体统一身份与别名注册 | workflow | implemented | A_route | paper_visual_consistency, style_audit | `paper_visual_consistency` / `style_audit` |
| C126 | 正文、图注、SI 与 PPT 联合语义分析 | workflow | implemented | A_route | journal_guidelines, manuscript_format, manuscript_lint, manuscript_semantics, paper_visual_consistency, style_audit | 期刊 / 文稿 / 语义 / 配色多条路由 |
| C127 | 科研工作流端到端性能与源 Token 基准 | workflow | implemented | C_script_only | — | `workflow_benchmark.py` 仅基准脚本（P3） |
| C128 | 参考图可拆分重建与交付边界验收 | workflow | partial | A_route | reference_figure_reconstruction | WS14 已写入声明 `capability_ids`；`run_request` 执行 `figure_reconstruction.reconstruct`，高层 `route()` entry 仍为 `reference_reconstruction.py`（C128 CLI） |
| C129 | 科研图稿迭代预览缓存与批量软件会话复用 | workflow | implemented | A_route | iteration_preview | 新增 `iteration_preview` 路由（WS14，宿主）；路由摘要的 `iteration_entry` 现对应可执行路由；WS13 探针用非宿主 figure_reflow 任务，功能证据 no（仅 `figure_panels.contain` 等） |
| C130 | 科研图稿任务契约与三维材质边界 | workflow | implemented | A_route | figure_contract | 新增 `figure_contract` 路由（WS14）；`contract_entry` 现对应可执行路由；WS13 实测 `figure_task_contract.prepare` 等 5 个函数执行 |

## 5. 缺口清单与建议（历史复审记录，勿直接作为现版待办）

> **WS12 状态（2026-12-25）**：P0-1（Origin 分析链）、P0-2（`figure_print`）、P0-3（`micrograph_scale`）、P1-1（`powerpoint_motion`）已接入 `route()` + `run_request()`，验证见 `tests/test_entry_gaps_wired.py`（单元 + 真实 PowerPoint；真实 Origin 用 `SPI_REAL_ORIGIN=1` 开启，本机已实跑通过）。
>
> **WS14 状态（2026-12-25）**：P1-3（`paper_visual`）、P1-4（`template_style`）、P2-1（`capability_ids` 对账）、P2-2（`iteration_preview`/`figure_contract` 成为可执行路由）、P2-3 大部分（`origin_decks`、`origin_batch`、`origin_delivery`、`document_audit`、`manuscript_review`）已接入并通过 `tests/test_entry_gaps_round2.py`。仍保留：P1-2 晶体结构专用路由（`C070`/`C111`/`C112` 仍是 B 档间接可达）、`paper_pdf_regions`（P3）、journal-PDF 风格学习（`paper_pdf_style` 只有 extract 无 apply 路径）。以下各节保留 WS11 审计时的原始证据与建议。

### P0-1　Origin 分析派生链不可达（XPS 分峰、DRT、SHAP、PCA、自由能、DOS/能带、operando、SISSO、EIS 拟合、BET、GITT、小波、Rietveld、Tauc、火山图…）

- **影响能力**：`C121`（B 档；`origin_screening` / `origin_publication` / `origin_figures`）、`C017`、`C123`。实现模块 `origin_analysis.py` + `origin_advanced`、`origin_special`、`origin_operando`、`origin_sisso`、`origin_electronic`、`origin_measurements`、`origin_screening`、`origin_specialty`、`origin_distributions`、`origin_curves`、`origin_domains` 共 12 个，全部不被任何路由直接执行。
- **现状证据**：
  - 唯一入口是 `origin_figures.py` 的 `analyze` 子命令（`origin_figures.py:1584` 注册，`:1834` 调 `origin_analysis.analyze`）；文档见 `references/origin-research.md:88`。`analyze(config, folder)`（`origin_analysis.py:581`）按 `jobs[].mode` 分派到 `derive()`（`:279`）：`peaks`（分峰/伪 Voigt/Shirley 基线），`drt` / `shap` / `replicate_ci`（→ `origin_advanced`），`gitt_diffusion` / `spectral_metrics` / `bet` / `eis_fit` / `wt_exafs` / `xrd_waterfall`（→ `origin_special`），`parity`、`pca`、`free_energy`、`dos` / `pdos` / `bands`、`sisso`（→ `origin_sisso`）、`operando`（→ `origin_operando`），以及 `origin_measurements.MODES`（27 种）、`origin_screening.MODES`（22 种）、`origin_electronic.MODES`（`cohp/coop/icohp/phonon/levels`）。
  - `run_request` 的 `elif route in _ORIGIN:`（`workflow_actions.py:728-729`）→ `_origin_build`（`:928`）→ `origin_figures.build`；`build` 的 `_request` 强制 `cfg["figures"]`（`origin_figures.py:833`），而 jobs 配置没有 `figures`。
  - **实测复现**：`run_request("用 Origin 对 XPS 的 C1s 谱做分峰拟合", sources=[jobs.json], destination=新路径, allow_host=True)` → `status=failed`，`KeyError: 'figures'`（0.2 s）；该请求的 `route()` 是 `scientific_data_plot`。
  - 路由缺口（`route()` 实测）：`对 XPS 数据做 Shirley 背景扣除和分峰`、`用 Arrhenius 公式拟合活化能`、`画一个火山图`、`对 XRD 做 Rietveld 精修`、`画 Tauc plot 求带隙`、`用原位拉曼画 operando 等高线图`、`对电化学数据做 DRT 分析`、`用 Origin 画自由能台阶图`、`用 Origin 的散点数据做正态分布拟合和箱线图` 全部落到 `scientific_ppt_illustration`；`Tafel` / `EIS` / `DOS` / `XPS 分峰` 能命中 `origin_curve_analysis` 或 `scientific_data_plot`，但同样卡在 `build`。
  - 现有间接近路只有一条：`field_panels` 路由的 field job（`visual_fields.py:731` 的 `neb_projection`；`:735-745` 的 `free_energy / bands / dos / pdos` 调 `origin_analysis.derive`），覆盖不到 `analyze` 的其余 mode。
- **建议**：
  1. `workflow_actions.py`：新增 `_origin_analysis_build(source, destination)`，在 `elif route in _ORIGIN:` 里先读 source：`isinstance(data, dict) and "jobs" in data and "figures" not in data` 时 `from origin_analysis import analyze`，临时目录 `analyze(source, stage / "derived")`，再 `build(stage / "derived" / "request.json", target)`；OPJU 目标沿用 `_origin_build` 约定；`_HOST_BUILDS` 不变（仍需 `--allow-host`）。
  2. `task_router.py`：把 `origin_curve_analysis` 的 patterns 从 6 个扩到覆盖分析词：`分峰`、`峰拟合`、`峰面积`、`shirley`、`基线`、`drt`、`shap`、`pca`、`t-sne`、`umap`、`自由能`、`台阶图`、`dos`、`pdos`、`能带`、`parity`、`sisso`、`operando`、`原位`、`eis`、`等效电路`、`bet`、`gitt`、`小波`、`rietveld`、`tauc`、`mott`、`arrhenius`、`火山图`、`pourbaix`、`rrde`、`kl`、`cdl`；并在 `_local_route` 加一条前置分支：命中上述分析词且与 `origin | 谱 | xps | xrd | eis | raman | 电化学 | 拟合 | 数据` 同现、且不是"画出 / 绘制 / 新建"时 → `origin_curve_analysis`。请求示例：`用 Origin 对 XPS 的 C1s 谱做分峰拟合，给出峰面积和残差图`、`对电化学数据做 DRT 分析`、`用 VASP 的 DOS 数据画投影能带图`。
  3. `route_support.py:150`：`ROUTE_SUPPORT["origin_curve_analysis"]` 的 `required_inputs` 补 `jobs.json（jobs[].mode=peaks/…）或 figures 请求`，`execution` 写 `origin_analysis.analyze + origin_figures.build`，`missing_defaults` 同步。
  4. 测试：`tests/test_direct_execution.py` 增加"jobs 配置 → 路由 `origin_curve_analysis` → 分派到 `analyze`"的断言（monkeypatch `origin_analysis.analyze` / `origin_figures.build` 记录调用，不启动 Origin），并把 `KeyError: 'figures'` 作为反例去掉。
- **优先级**：P0。

### P0-2　投稿整页导出/印刷（`figure_print`）没有路由，C075 只覆盖"只读检查"一半

- **影响能力**：`C075`（A 档，但只挂 `publication_pdf_review` 只读 PDF 检查）；脚本 `figure_print.py`、`figure_pdf.py`、`origin_figures.py print / projects`、`origin_batch.py`。
- **现状证据**：
  - `figure_print.print_figures`（`figure_print.py:177`）只被 `origin_figures.py:1756`（`print` 子命令）、`figure_revision.py:420`（请求 JSON 的 `print_figure`）、`figure_panels.py:624`（内部 `_print`）调用；`publication_pdf_review` 派发到 `paper_pdf_review.review`（`paper_pdf_review.py:274`，只收 PDF）。
  - **实测**：`run_request("把 figures.pptx 按 180 mm 宽导出 PDF 和 600 dpi PNG，检查分辨率", sources=[pptx], destination=新路径)` 命中 `publication_pdf_review`，因 `_READ_ONLY` 抛 `ValueError: read-only reports go to stdout`；不给 destination → `status=failed`，`ValueError: Use a readable PDF`。
  - **路由缺口**（`route()` 实测）：`把 PPT 每页导出成 300 dpi TIFF 用于投稿`、`把 Origin 里所有图页批量导出 300 dpi 的 TIFF`、`用 Origin 的 projects 批量导出多张图到 PDF` → `scientific_ppt_illustration`；`用 Origin 导出 300 dpi 的图` → 误中 `figure_reflow`。
- **建议**：
  1. 新增路由 `figure_print`（或 `figure_export`）：primary `scripts/figure_print.py`；patterns：`导出投稿图`、`印刷宽度`、`整页导出`、`导出 pdf`、`导出 tiff`、`600 dpi`、`300 dpi`、`按 mm 导出`、`批量导出图页`、`print figures`；放进 `_FILE_ROUTES`、不进 `_READ_ONLY`；`_EXTRA_SOURCES` 可选 `spec`（`width_mm / formats / dpi / slides`）；派发：`elif route == "figure_print": from figure_print import print_figures; report = print_figures(source, destination, width_mm=…, formats=…, dpi=…, slides=…)`；会启动 PowerPoint，列入 `_HOST_BUILDS`；`ROUTE_SUPPORT` 增条目。
  2. Origin 批量导出：`origin_curve_analysis` / `scientific_data_plot` 的请求 JSON 含 `projects` / `exports`（`{formats, width_mm, dpi}`）时转调 `origin_batch.projects`；或在 `_origin_build` 按 `formats` / `destination` 分派。
  3. 请求示例：`把 figures.pptx 按 180 mm 宽导出 PDF 和 600 dpi PNG`（→ `figure_print`）、`把 Origin 里所有图页批量导出 300 dpi 的 TIFF`（→ `origin_batch_export` 或 `origin_curve_analysis` + `projects`）。
- **优先级**：P0。

### P0-3　显微比例尺/放大绑定（`micrograph_scale`）只有 CLI，`microscopy` 路由接不住 PPTX

- **影响能力**：`C119`（A 档，但只覆盖 `visual_micro` 的面板排版与测量）。
- **现状证据**：`micrograph_scale.py` 提供 `inspect | apply | review`（`main` 在 `:437`，`run(source, specs=None, output=None)` 在 `:350`），但没有任何脚本 import 它（仅 `task_router.py:121` 的 secondary 与 `tests/test_micrograph_scale.py`），不在执行链闭包。
  - **实测**：`run_request("给 TEM 图把比例尺从 50 nm 改成 100 nm 并绑定放大区域", sources=[pptx], destination=新路径)` → `route=microscopy` → `status=failed`，`UnicodeDecodeError`（`visual_micro.run` 把 PPTX 当 JSON 配置读）。
  - 路由：`给 TEM 图加 100 nm 比例尺并放大局部区域` → `localized_style_edit`（错配）；`用微镜图编辑 PPTX 里的比例尺` → `microscopy`（随后同样失败）。
- **建议**：
  1. `workflow_actions.py` 的 `elif route in {"field_panels", "microscopy"}:` 分支（当前 `L644`）里，`route == "microscopy"` 且 `source.suffix.lower() == ".pptx"` 时改走 `from micrograph_scale import run; run(source, spec_or_None, destination)`；`spec` 作为可选源（给 `microscopy` 的 `_OPTIONAL_SOURCES` 加 `("spec",)`，仅 PPTX 源要求）。`inspect`（无 spec）时 `run(source, None)` 只读返回报告。
  2. 或新增 `micrograph_scale` 路由：primary `scripts/micrograph_scale.py`；patterns `比例尺`、`标尺`、`scale bar`、`局部放大`、`放大区域`、`晶格条纹`、`FFT`、`SAED`、`颗粒分割`；在 `_local_route` 里排在 `localized_style_edit` 之前，避免"给 TEM 图加比例尺"被原子改色截走。
- **优先级**：P0（C119 implemented，比例尺编辑是高频真实任务，当前会直接报错）。

### P1-1　PowerPoint 科研动画/运动路径（C092，`powerpoint_motion.py`）

- **现状**：`powerpoint_motion.apply(source, request, output)`（`powerpoint_motion.py:230`，纯 OOXML，不依赖 host）；无路由、无 import，C 档；`给 PPT 里的分子加上运动路径动画`、`给电子转移过程做 PPT 动画`、`给一张带分子结构的 PPT 做电子转移动画` 均为 `scientific_ppt_illustration`（实测）。
- **建议**：新增路由 `powerpoint_motion`：primary `scripts/powerpoint_motion.py`；patterns `运动路径`、`动画`、`motion`、`路径动画`、`电子转移动画`、`分子运动`；`_FILE_ROUTES`（非 host，纯文件补丁）；`_EXTRA_SOURCES = ("changes",)`（motion 请求 JSON）；派发 `from powerpoint_motion import apply; report = apply(source, json.loads(source_path("changes").read_text("utf-8-sig")), destination)`。请求示例：`给 PPT 里的分子加上运动路径动画` + `motion.json`。

### P1-2　晶体结构（CIF/POSCAR）示意路由错位/缺失（C070、C111、C112）

- **现状**：`把 CIF 晶体结构做成可编辑 PPT` → `scientific_ppt_illustration`；`用 VASP 的 POSCAR 画晶体结构并标注晶面` → `origin_spectra`（XRD 晶面分支把 "CIF/POSCAR + 晶面" 误判成 XRD 谱图标注）；`crystal_geometry` / `crystal_annotations` / `periodic_structure` / `scene_periodic_structure` 不在任何路由主脚本，`scene_periodic_structure`、`crystal_annotations`、`periodic_symmetry` 在闭包外。
- **建议**：新增路由 `crystal_structure`：primary `scripts/scene_periodic_structure.py`（或 `scripts/rendered_structures.py`）；patterns `晶体结构`、`cif`、`poscar`、`contcar`、`晶胞`、`配位多面体`、`晶面指数`；在 `_local_route` 里于 `origin_spectra` 大分支之前判断"结构文件 / 晶体结构且无谱图词"；`_FILE_ROUTES`，source 为 CIF/POSCAR 或场景 JSON，destination 为 PPTX。请求示例：`把 CIF 晶体结构做成可编辑 PPT`、`用 VASP 的 POSCAR 画晶体结构并标注晶面`。

### P1-3　跨文档视觉一致性对比（`paper_visual.py`）

- **现状**：`paper_visual.evaluate(data)`（`:74`）/ `text_findings`（`:27`），CLI `python scripts/paper_visual.py main.pptx si.pptx --native --previous measured.json --out review.json`（`references/paper-scope.md:10`）；无 import、无路由、未编目。`对比正文 PPT 和 SI 的图稿面板是否一致` → 未匹配；`批量检查两个 PPT 的配色是否一致，生成视觉差异报告` → `style_audit`（只读单文件清单，接不住多文件对比）。
- **建议**：让 `style_audit` 接受 2+ 源（`_OPTIONAL_SOURCES["style_audit"] = ("revised",)` 之类）并派发 `paper_visual`，或新增 `paper_visual_review` 路由（primary `scripts/paper_visual.py`，`_READ_ONLY`，`_EXTRA_SOURCES = ("revised",)`；`--native` 预览可走 spec JSON 并要求 `allow_host`）。

### P1-4　图稿风格学习与套用（C102，`template_profile.py`）

- **现状**：C102 只是 B 档，因为 `figure_styles.py` 在 `style_audit` 链里；`template_profile.py` 的 `learn / apply` CLI（`:332-338`）无路由、不在闭包；`学习这篇 JACS 论文的图稿风格并应用到我的图` → 未匹配。`origin_figures` 的 `learn_from`（`origin_figures.py:806` 起）可经 `scientific_data_plot` 的请求 JSON 间接学 style，但没有路由触发词。
- **建议**：给 `scientific_data_plot` / `origin_curve_analysis` 加 `learn_from` / `style_source` 的触发与文档（`学习.*风格`、`按这篇论文的图风格`），或新增 `template_profile` 路由（`learn | apply`，`_EXTRA_SOURCES = ("profile", "rules")`）。

### P2-1　路由 `capability_ids` 与目录对账

- `research_talk` 的 `capability_ids` 为 `()`，但主脚本 `research_talk.py` 属于 C120（implemented）→ 在 `ROUTES` 补 `("C120",)`（`task_router.py:72-79`）。
- `reference_figure_reconstruction`：把 `C128` 写进声明的 `capability_ids`（当前只在 `_route_uncached` 的 `ref_summary` 建议里），并在 `ROUTE_SUPPORT` 与 `primary` 上说明"实际执行 `figure_reconstruction.reconstruct`，C128 CLI 用于独立重建/验收"；`ref_summary.primary` 与 `ROUTES.primary` 建议统一，避免计划层与执行层不一致。
- `native_scene`、`document_comparison`、`review_response_mapping`、`entity_provenance`、`word_document_revision`、`publication_pdf_review` 的 primary 脚本未被任何能力收录 → 在 `capabilities.json` 相应能力（C113 / C118 / C075 / C016 / C126 等）的 `implementation` 里补 `visual_scenes.py`、`presentation_compare.py`、`manuscript_objects.py`、`scientific_entity_graph.py`、`paper_pdf_review.py`，让"路由 primary"与"能力 implementation"可互相对账。

### P2-2　计划层广告了、但统一入口不执行的"伴随入口"

`task_router._route_summary`（`task_router.py:510-515`）给每条路由都写了 `iteration_entry: scripts/iteration_preview.py`、`contract_entry: scripts/figure_task_contract.py`、`performance_mode: cached_batch_preview`、`contract_required`，但这两个脚本都不在执行链闭包（C129 / C130 只是 B 档，因为 `semantic_registry` / `edit_native` 等被闭包导入），各自只有 CLI（`iteration_preview.py:207-209`、`figure_task_contract.py:186-190`）；请求 `为这次图稿修改生成任务契约，锁定范围和视觉约束`、`用缓存的预览批量检查修改后的图稿` 均未匹配。建议（P2）：要么在 `run_request` 加 `--contract` / `--preview` 可选步骤（或 `contract` / `preview` 路由），要么把 `contract_entry` / `iteration_entry` 的说明改成"agent 侧命令行步骤（不随 run_request 执行）"。

### P2-3　其余仅 CLI 的已实现/已文档脚本

| 脚本 | CLI / 入口 | 文档 | 现状 | 建议 |
| --- | --- | --- | --- | --- |
| `origin_batch.py` | `origin_figures.py projects config folder` | references/origin-research.md | 不在闭包；C017 的 command 示例即用它 | 并入 P0-2 的 `origin_batch_export`，或 `origin_curve_analysis` 的 `projects` 配置 |
| `origin_decks.py` | `origin_figures.py review` / `restyle` | references/origin-research.md | 不在闭包 | P3：直接 CLI 跑；需要时同级挂给交付评审 |
| `origin_delivery.py` | `python scripts/origin_delivery.py output_folder` | references/origin-figures.md:255 | 不在闭包（`delivery_check` 在闭包） | P2：`_origin_build` 成功后自动跑 `origin_delivery`，把确定性校验并入统一入口 |
| `document_audit.py` | `python scripts/document_audit.py request.json` | references/document-audit.md | 被 5 条路由列为 secondary，但不在闭包、未编目 | P2：新增 `document_audit` 路由，或并进 `review_response_mapping` 的复合分支 |
| `manuscript_review.py` | `python scripts/manuscript_review.py manifest --previous --output` | references/scientific-review.md | 仅 `paper_series.audit`（`paper_series.py:1195`）间接触达，未编目 | P2：编目到 C126 / C118，并在 `paper_linked_revision` 文档写明可用 `audit` |
| `paper_pdf_regions.py` | `locate` / `export` / `compare` | references/manuscript-objects.md:78-80 | CLI，不在闭包，未编目 | P3：`publication_pdf_review --extract` 已覆盖提取；区域导出保留直接 CLI |
| `figure_task_contract.py` / `iteration_preview.py` | 见 P2-2 | references/performance-benchmark.md | CLI，不在闭包 | 见 P2-2 |
| `workflow_benchmark.py`（C127） | `python docs/benchmarks/workflow_measure.py` | references/performance-benchmark.md | C 档 | P3 基准脚本，无需路由 |
| `device_review.py`、`emf_native.py`、`compare_reference.py`、`origin_panel_data.py`、`catalyst_states.py`、`periodic_solid.py`、`porous_shell.py`、`scene_spatial_sweep.py` 等 | 各自 CLI 或内部库 | references/device-fonts.md、emf-native.md、techniques.md 等 | 未编目，多数不在闭包 | P3：开发/验收工具与内部几何库，不进统一入口 |

**已通过直接脚本可达、但未接入统一入口的能力（汇总）**

- Origin 分析链（P0-1）：`python scripts/origin_figures.py analyze jobs.json derived [--build out]`（`references/origin-research.md:88`），覆盖 `origin_analysis` 的全部 mode。
- 投稿导出/印刷（P0-2）：`python scripts/origin_figures.py print figures.pptx out --formats pdf,png --width-mm 180 --dpi 600`；`origin_figures.py projects curves.json out --formats … --width-mm …`。
- 比例尺（P0-3）：`python scripts/micrograph_scale.py inspect | apply | review …`（`references/micrograph-scale.md`）。
- 动画（P1-1）：`python scripts/powerpoint_motion.py source.pptx motion.json animated.pptx`。
- 风格学习（P1-4）：`python scripts/template_profile.py learn | apply …`。
- 跨文档视觉对比（P1-3）：`python scripts/paper_visual.py main.pptx si.pptx --native --previous measured.json --out review.json`。
- 其余：`origin_delivery.py`、`manuscript_review.py`、`document_audit.py`、`paper_pdf_regions.py`、`device_review.py`、`emf_native.py`。

## 6. 已通过统一入口可执行的真实入口示例

请求文本均在本轮用 `task_router.route()` 实测（`tests/test_entry_coverage_report.py::test_report_examples_run_through_the_unified_entry` 会再次断言"请求 → 路由 → 主脚本"一致）；`所需输入` 取自 `_missing_parameters("route:<id>", {})` 与 `_EXTRA_SOURCES` / `_OPTIONAL_SOURCES` / `inline_inputs`；`验证` 列给测试出处或本轮实测结果。标"宿主"的路由需 `--allow-host`，本轮未启动 Origin/PowerPoint。

| # | 自然语言请求 | 路由 | 主脚本（route() 返回） | run_request 所需输入 | 验证 |
| --- | --- | --- | --- | --- | --- |
| 1 | 不要重绘，直接插入图片 | `image_placement` | `scripts/graphical_abstract.py` | source(PNG/JPEG) + destination | 本轮实测 succeeded；tests/test_direct_execution.py |
| 2 | 画个 H 型电解池示意图 | `experimental_device_scene` | `scripts/scientific_components.py` | destination（内联 device=h_cell） | 本轮实测 succeeded；tests/test_direct_execution.py |
| 3 | 比较两个 PPT 版本的对象变化 | `document_comparison` | `scripts/presentation_compare.py` | source + revised（只读） | 本轮实测 succeeded；tests/test_scientific_ppt.py |
| 4 | 只检查配色，不要修改 | `style_audit` | `scripts/figure_styles.py` | source(PPTX，只读) | 本轮实测 succeeded |
| 5 | 化学式设置原生上下标 | `scientific_text_formatting` | `scripts/chemistry.py` | source(DOCX) + changes + destination | tests/test_direct_execution.py |
| 6 | 把24个氧原子改为#CC3344，保留O/2不变 | `localized_style_edit` | `scripts/edit_native.py` | source + destination（operations 自动生成） | tests/test_route_discovery.py、test_scientific_ppt.py |
| 7 | 不改颜色，只重新排一下面板 | `figure_reflow` | `scripts/figure_reflow.py` | source + destination + operations、宿主 | tests/test_route_discovery.py |
| 8 | 修改 Figure 3 后同步正文、SI 和汇报 | `paper_linked_revision` | `scripts/paper_series.py` | manifest + changes + destination + allow_host | tests/test_paper_series.py |
| 9 | 请用 SMILES: C[C@H]（O）F 画分子结构 | `organic_mechanism` | `scripts/organic_synthesis.py:build` | destination（内联 smiles） | tests/test_direct_execution.py |
| 10 | 绘制桥联配体和配位几何示意图 | `coordination_diagram` | `scripts/organic_biomolecules.py:render_biomolecules` | 配位 JSON + destination | tests/test_organic_biomolecules.py |
| 11 | XRD标注晶面 | `origin_spectra` | `scripts/origin_spectra.py` | OPJU 或原始扫描 + spec（raw 模式可省）+ destination + allow_host | tests/test_figure_source.py |
| 12 | 把参考图拆成可编辑 PPT | `reference_figure_reconstruction` | `scripts/reference_reconstruction.py` | 参考 PNG 或重建 JSON + 新目录 | tests/test_direct_execution.py；实际执行 figure_reconstruction.reconstruct |
| 13 | 检索期刊规范 | `journal_guidelines` | `scripts/journal_guidelines.py` | 检索 JSON + destination | tests/test_extended_workflows.py |
| 14 | 设置 Word 页眉页脚和自动目录 | `manuscript_format` | `scripts/manuscript_format.py` | DOCX + spec + destination | tests/test_extended_workflows.py |
| 15 | 检查 Word 题注和交叉引用 | `manuscript_lint` | `scripts/manuscript_lint.py` | DOCX（只读） | tests/test_scientific_ppt.py |
| 16 | 跨图统一配色 | `paper_visual_consistency` | `scripts/semantic_palette.py` | 文档/实体配置 JSON + destination | tests/test_direct_execution.py |
| 17 | 让流路标签沿折线保持可编辑 | `path_text_edit` | `scripts/path_text.py` | PPTX + destination | tests/test_scientific_ppt.py |
| 18 | 用 Origin 画饼图 | `origin_pie` | `scripts/origin_pie.py` | 饼图 JSON + destination + allow_host | tests/test_figure_source.py |
| 19 | 把 Origin 曲线线宽改成 1.5 pt并导出 | `origin_curve_style` | `scripts/origin_figures.py` | OPJU + spec + destination + allow_host | tests/test_spectral_pipelines.py（WS9 新增） |
| 20 | 帮我用 Origin 画 EIS 曲线 | `origin_curve_analysis` | `scripts/origin_figures.py` | figures 请求 JSON（jobs 分析配置当前不可用，见 P0-1）+ destination + allow_host | tests/test_route_support.py（路由） |
| 21 | 为基金申请书生成 graphical abstract | `graphical_abstract` | `scripts/graphical_abstract.py` | 面板配方 JSON + destination | tests/test_graphical_abstract.py |
| 22 | 我想把这批构型放进补充材料 | `vesta_batch_si` | `scripts/vesta_si.py` | 构型来源 + job JSON + destination + allow_host | tests/test_direct_execution.py |

补充（本轮 `run_request` 实测成功，非仅路由）：
- `不要重绘，直接插入图片` + PNG → `status=succeeded`，`image_placement` 输出 `placed`。
- `画个 H 型电解池示意图`（无源文件，`inline_inputs` 注入 `device=h_cell`）→ `succeeded`，输出 `scenes.pptx`。
- `比较两个 PPT 版本的对象变化`（两份 PPTX）→ `succeeded`，`inspected`。
- `只检查配色，不要修改`（PPTX）→ `succeeded`，`inspected`。
- 未匹配请求（如 `给 PPT 里的分子加上运动路径动画`）→ `status=needs_input`，`missing_parameters={"route_1_scientific_ppt_illustration": ["explicit action or direct script required"]}`。

## 7. 复现与维护

```sh
python tools/entry_coverage_audit.py                              # 文本摘要
python tools/entry_coverage_audit.py --json                       # 完整 JSON（= docs/entry-coverage.json）
python tools/entry_coverage_audit.py --write-json docs/entry-coverage.json \
    --update-report docs/unified-entry-coverage-review.md        # 刷新归档与第 2 节快照表
pytest scientific-ppt-illustration/tests/test_entry_coverage_report.py -q
```

`tests/test_entry_coverage_report.py` 的断言：快照表逐行等于复算值；`task_router.ROUTES` 的每条路由要么在 `_FILE_ROUTES ∪ _READ_ONLY` 且 `_route_handoff` 有派发分支，要么列在"未接入 run_request 的路由"；所有路由 `capability_ids` 都存在于 `capabilities.json`；档位 A+B+C+D = 能力总数；报告路由总表覆盖审计的每条路由；示例表每条请求经 `route()` 命中对应路由且主脚本存在；`docs/entry-coverage.json` 与复算结果完全一致。

其他工作流（WS9 等）改动 `task_router.py` / `workflow_actions.py` / `route_support.py` / `capabilities.json` 后，若新增或删改路由、`capability_ids`，重跑上面的 `--write-json … --update-report …` 并同步第 3、4 节的表格即可。
