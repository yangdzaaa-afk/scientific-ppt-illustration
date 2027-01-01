# 参考图、三维材质与迭代验收

从 Skill 根目录执行以下命令。只读与当前任务相关的小节。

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

复杂组图中每个面板 ID 必须唯一，指定的源文件须在冻结清单内。完成内容、版面及约定回编检查后，按实际审阅文件在 `review.output_sha256` 记录原输出相对路径到文件摘要的对应。交付前用 `validate figure_contract.json --require-current-review` 核对当前文件。普通 `valid` 只说明契约本身可用；`review_current` 才表示复查记录对应这份文件，不能证明结论科学正确。图件改动后只重核受影响部分，不复用旧的交付结论。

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

显微原图不做“矢量真值”重建。要从 SEM/TEM TIFF、PNG 或 JPEG 做文章 panel 时，若用户同意保留原图，使用[原始图像→可编辑比例尺和 ROI](visual-micro.md)；无可信物理标定不画物理标尺，不凭外观报粒子数/真实立体尺寸。


用户给图说“做一个这个图”时，先用带源文件的统一发现 `python scripts/scientific_ppt.py --brief --request "用户原话" --source reference.png`，取得 `reference_inspection`（指纹、像素候选区域及现有 `capability_handoffs`）；再读[参考图重建](figure-reconstruction.md)。复杂参考使用 Agent 自己审视原图并整理计划，不要求用户手写日常 JSON。`--execute` 遇到无法精确恢复的裸参考图会返回这个可执行下一步提示，不把平面色块或整页图当重绘成果。将审阅后的计划 JSON 与原图一起传入统一入口（两个 `--source`），会真正调用专用重建器的材质、关系、渐变尾迹、粒子场及构图模块；需要其他高级原生几何时直接在同一重建计划内提供 `scene_ir`（`advanced_plan_template`），保持原图指纹、页面比例、实际扩展注册表及输出的 `scene.source.json`、`scene.record.json`、PPTX、必要侧车。再编辑优先用 `scene_workflow` 的受支持源属性或 `edit_native` 的稳定语义 ID；复杂属性更新要明确核对，不能用旧 `refresh` 静默改写高级场景。 若用户已经亲手修改高级组件，先按[接受基线](scene-baseline.md)检查并明确接受实际修改，再把已验证的 `accepted-1/scene.json` 传给统一自然语言入口，续用接受的原生 PPTX，而不是从干净场景重新编译。`python scripts/scene_compiler.py --list-kinds` 展示当前可注册的实际生成器与字体回执，直接 `--scene scene.json --output result.pptx` 默认使用扩展注册表，只有明确需要核心轻量注册表才加 `--registry core`。注意注册种类不等于所有可选宿主依赖已安装。在安装目录运行脚本，避免复制单个脚本到任务目录。逐个面板列出主体轮廓、遮挡、光照、波形、箭头起止、图例与差异。球阵列用同一投影面的 surface，粒子用 sphere，避免用等大平涂圆点替代具有明暗的曲面。对照组的物种、数量、迁移路径需分别查图，不能整组平移复制。 当用户说“照参考图画晶胞/球棍”时，PNG/JPEG 是视觉来源，按参考图计划重建（非真实坐标推断）；CIF/POSCAR 则进入晶体结构编译。两种来源同时给出而未明确绑定时，分别保留并说明边界，不将图片当结构或静默忽略。

参考图默认匹配原有风格，不默认美化。科学含义按[先核实再表达](scientific-design.md#先核实再表达)核对，普通还原不等于照抄错误。平面、线稿、朴素论文示意图使用简单原生形状、源线宽和实色，不因具备光泽、阴影或三维能力就擅自加入。只有参考图实际具有相应视觉特征，或用户明确要求美化增强时才选高级材质、投影、光照。测试复杂高光示意是为了验证能力上限，不是每张图的固定模板。复核源图和输出的风格边界、信息密度、遮挡和科学语义，优先保真。 实际参考图计划默认 `style_policy:{"mode":"preserve"}`，若本轮用户明确要求新增效果，记录并核对 `style_policy:{"mode":"enhance","requested_change":"用户明确要求的变化"}`；不能让旧计划覆盖当前“保持原样”，也不能把要求增强的裸图平面复刻就称为完整交付。

若问题是已知三个结构位点形成的夹角，普通斜视图只用于定位，不能从图面量三维角度。可保留全景，再按源位点身份准备[正对三点平面的原生局部视图](ball-stick-scene.md)；仅凭一张图片不能反推未给出的空间夹角。

参考图中的斜视颗粒阵列、催化剂基底与层状表面，没有 CIF/XYZ 而有可观察的行列和轮廓时，可选 [projected_surface 投影排布](projected-surface.md)：依明确遮挡次序绘制、整面共享光向，仍可按行、列、材质键批量再编辑。不要把屏幕排布当成真实晶格。

参考图重建的专用入口如下。先 `inspect` 获取源图哈希，再由用户或审阅后的
计划列出对象，最后 `build`。复杂三维主体可以交付 Hybrid，不能把整张参考图
直接放入页面后声称已经完成原生重建。

```powershell
python scripts/reference_reconstruction.py inspect reference.png
python scripts/reference_reconstruction.py plan request.json plan.json
python scripts/reference_reconstruction.py build request.json output_folder
```

复杂参考图先核对 `scene_candidates` 的面板、共享图例和主体候选。按原图分别记录每个对照组的实体、方向与条件。用 `appearance=auto` 选择球体材质，用 `relations` 生成已确认的机理连线，`trail` 表达流动或扩散，`relation_field` 联动条件和物种。已有重建稿改动活性位点或中间体用 `reference_reconstruction.py refresh` 局部更新路径和标注。用 `anchor_id` 避让未固定标签。图例与圆形对象的相近色仅作候选。明确要求示意性粒子时用 `particle_fields` 分区避障，`light_from` 控制球体光影。实测坐标保持原位。对允许移动的示意节点，用 `composition.movable` 比较多种构图。需要实机择优时设 `visual_review=true` 和 `composition.preview_count=3`，在同一 Windows PowerPoint 会话里优先比较实际遮挡、标签对比度，再比较重心和参考细节。混合图中用 `preview_layout` 复查实际底图上的自动标注和箭头。核对实际预览的视觉重心、留白、层次和细节损失，查看 `label_feedback` 中的局部对比度修正及保留项。见[场景编排与复核](figure-reconstruction.md)。

所有新建或修改的 PPT 交付报告都要写明 `delivery_mode`，取值只能是
`Native`、`Hybrid` 或 `Rendered`。要求可拆分时运行
`python scripts/audit_pptx.py file.pptx --require-split --strict`。该门禁会
检测整页图片覆盖，区分图片主体与原生对象。通过结构门禁不等于 PowerPoint
视觉正确。重建后打开实际导出的 review/page-1.png 与源图逐区对照。发现空白图框、悬空阵列、箭头错连、图例挤压或复制了本应不同的机理，就修正对应对象再查图。未完成对照只能报告草稿，最终声明编辑范围、实机状态、实看结果和未还原处。禁止用对象数量代替质量判断。
