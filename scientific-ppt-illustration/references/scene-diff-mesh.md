# mesh_scene 的有界比较适配

`scene_diff.py` 接受内置 `mesh_scene`。它仍通过 `SceneCompiler.prepare()` 验证场景、求值参数、应用父组变换及布局平移，并由现有 `prepare_mesh_scene()` 生成冻结的 `PreparedMeshScene`；比较过程不创建 Canvas 或 PPTX。新适配器在 `scripts/scene_diff_mesh.py`，不修改网格编译器或内核。

## 显式协议与字段

`MeshSceneComparisonAdapter` 为所有模式使用共同的比较结构版本 `builtin.mesh_scene/output-v2`，旧protocol标记保持兼容，见后文。`numeric_slots(geometry)` 明确列举参数表达式位置，`snapshot(raw_geometry, node, parameters, compiler)` 返回 JSON 数据；不使用 `repr` 或任意对象序列化。只接受明确的精确内置payload类，核对面片结构、路径、层名/面索引、规范化 RGB、payload 边界和声明的形状/路径成本。未知第三方节点类型继续由差分白名单拒绝；本协议没有开放插件注册入口，也不是不可信 Python 代码的安全隔离。

每个网格节点保留 `_scene_snapshot()` 的现有 `type / geometry / style / bounds / native3d / metadata / hierarchy / parameters` 字段。网格的 `geometry` 是按实际绘制顺序排列的可见面片层名、源面索引及最终页面 M/L/Z 路径，`style` 是同序逐面明暗 RGB 与最终缝线宽。内部面片不是独立 Scene ID，不依靠形状名跨 PPTX 匹配它们。

附加的 `builtin_comparison` 包含：

| 字段 | 比较证据 |
| --- | --- |
| `protocol` | 明确的内置适配协议版本 |
| `raw_geometry` | 完整原始几何 JSON，包括表达式、显式选项及预算，没有丢弃未使用字段 |
| `resolved_geometry` | 参数求值后的模型空间顶点、面索引和层名，包括背面、未引用顶点及裁剪后不可见部分 |
| `camera` | 默认值已补全的模型局部相机，origin/scale 尚未施加父组页面变换 |
| `layer_styles` | 层覆盖或继承后规范化的原始 RGB，尚未做面片明暗处理 |
| `options` | 求值后的模型空间光向量、ambient、cull_backfaces 和源 seam_width |
| `budgets` | 已求值且受编译器全局上限进一步限制的预算 |
| `prepared_faces` | 内核输出的全部可见面，保留平均深度、排序、层名、面索引、最终路径及明暗 RGB |
| `preparation_cost` | 实际输出 shape_count（含外组）与 path_commands（近裁剪之后） |

模型顶点、相机角度/原点/尺度/距离、光向量、ambient、seam_width 和预算可以产生参数依赖。层名、六位 RGB、projection 枚举、面索引与 cull_backfaces 布尔值不被解析成表达式。传递参数依赖、父组、布局和连接符仍使用现有差分依赖图。

## 声明变化与实际输出变化

显式包含层级 `processing` 的场景使用 `builtin.mesh_scene/processed-v1`。适配器只额外接受内置的精确 `PreparedProcessedMeshScene` 类型，并核对 processing reports 与声明处理的层逐一对应；未知子类不因继承关系而被接受。原始 JSON 保持在 `raw_geometry`，参数求值后的原始顶点/面保持在 `resolved_geometry`，处理后送入投影内核的顶点/面/材料标签另存为 `processed_geometry`。`processing_reports` 保留管线与各阶段的完整数据、前后诊断、移除原因及源到结果映射；`prepared_faces` 和成本继续对应最终实际输出。

处理数值选项和 `max_work` 进入参数依赖图，布尔清理开关、保护点索引和材料标签保持字面值。处理选项或诊断/映射变化成为 `builtin_processing_reports`、`builtin_processed_geometry` 等声明证据；当最终路径、顺序、样式、边界及成本相同，仍不列为实际输出变化。面索引按处理后的面数组验证。可被显式处理步骤接受的原始多边形不会先交给要求更严格的 `Mesh` 构造器；例如首三个点共线的共面多边形经显式合并后可投影，其原始输入仍完整保留。

上述附加证据的变化分别成为 `builtin_raw_geometry / builtin_resolved_geometry / builtin_camera / builtin_layer_styles / builtin_options / builtin_budgets / builtin_prepared_faces / builtin_preparation_cost` 类别，协议变化则为 `builtin_protocol`。这些类别保留源语义和准备过程的变化，进入 `declared_changed_ids` 与依赖候选计算。原有 `source_geometry` 等声明类别继续保留。

`affected_ids` 仍按实际准备后输出判断：路径/顺序/面名称、明暗 RGB、缝线宽、边界、实际输出成本，以及原有类型、元数据和层级字段。以下变化会报告源/准备证据，但不会单独声称输出发生变化：

- 背面或未引用顶点变化，准备后的可见路径与颜色相同。
- 正交投影中未使用的 focal_distance/near 变化。
- 各面平均深度变化，但最终排序、路径及样式相同。
- 更紧的预算仍容纳相同输出。
- 将参数表达式改写为同值的另一个参数。

父组页面变换、布局第二次 prepare、透视近裁剪、背面剔除、跨层排序和同色缝线均通过最终 payload 比较，不以原始包围框或源数组长度代替。继承色被所有层显式 RGB 覆盖时，不将该继承色变化误列为网格实际变化；通用字号、文字色和线宽也不会改变网格输出。

## 检查命令与边界

从 skill 根目录执行：

```bash
"$GEOMETRY_PYTHON" -B -m unittest discover -s tests -p 'test_scene_diff_mesh.py' -v
"$GEOMETRY_PYTHON" -B -m unittest discover -s tests -p 'test_scene_diff.py' -v
```

测试复用 `mesh-polyhedra.json`、`mesh-surface-patches.json`，还覆盖隐藏面、相机无效输出变化、层色覆盖、近裁剪后的成本变化、跨层面次序、父组变换和布局第二次准备。这些是文件/内存级检查；没有 PowerPoint 渲染、真实编辑或保存重开验收。

处理组合测试额外复用 `mesh-processing.json`，覆盖处理后协议、清理/合并映射、处理参数依赖、首三点共线原始多边形、实际成本变化、布局第二次准备及未知 payload 子类拒绝。

本适配只提升场景差分的可组合性。它不从 PPTX 面片恢复相机、模型顶点、拓扑或 3D 参数，也不使网格重建自动成为可安全应用的局部更新。PPTX 的未知基线或修改侧对象、重复身份、父组变换和未分析包上下文仍按现有保守检查处理。输出面片沿用不透明质心排序内核的适用范围，不增加精确相交可见性、透明体或 CAD 几何能力。

## Scene IR opaque 模式的统一输出协议

显式 `opaque_visibility.mode=local_depth` 的准备/发射见 [scene-mesh](scene-mesh.md)。所有内置mesh快照新增共同的 `comparison_schema:"builtin.mesh_scene/output-v2"`，`mode` 明确区分 centroid 与 opaque_local_depth。已有 protocol 值 builtin.mesh_scene/v1 和 builtin.mesh_scene/processed-v1 保留为旧调用方兼容标记；输出与证据的共同比较结构由 output-v2 版本定义。没有开放第三方注册协议。

opaque payload仅接受精确的内置 `PreparedOpaqueMeshScene` 包装类；独立 PreparedOpaqueScene 或未知继承类不能伪装成带Scene IR上下文的payload。比较适配器使用包装中最终page_transform重放同一受信任prepare，并核对整个payload、处理报告、已求值选项、深度报告、源面索引、边界与声明成本。processing报告同时从原始求值模型和显式选项重算核对，避免用一个结构正确但来源不符的报告替换另一个层。比较只prepare，不创建Canvas或自动改PPT。

opaque输出的 `geometry` 以真实发射顺序包含：

- 可见面：源层/处理后face_index、最终页面复合M/L/Z路径，包含每个洞和岛。
- 非空源边：源索引、可见子路径、几何边/边界/剪影/材质分界类别和邻接来源。
- 生成标记：真实发射的kind、role、序号及子路径，区分遮挡切分和深度裁剪，不能冒称原始几何边。

同序 `style.objects` 保存实际填充、描边、线宽（已经页面缩放）和无填充状态。完全隐藏的源面及空边不进入实际输出几何或shape_count。preparation_cost为实际可见填充+非空源边+生成标记+外组，以及其全部命令；等于最终原生XML递归对象数和路径命令数。

证据区保留 raw_geometry、resolved_geometry、processed_geometry、processing_reports、camera、layer_styles、options、budgets、prepared_faces，另有 visibility_options（默认补全、参数已求值、有效预算）和 visibility_report（投影/可见区域/洞岛、源边区间、生成边、深度配对证据、数值诊断和实际工作计数）。raw与processed之间的vertex_map/face_map始终保留；visible-region索引指向processed面数组。来源与深度变化不会被错误合并成可见轮廓变化。

numeric_slots显式包含visibility的edge_width、depth_clip、sharp_angle_degrees，以及所有已白名单校验的tolerance/budget数值。mode、edge_mode、RGB、bool、层名、材料标签、顶点/面/保护点索引始终为字面值。传递依赖、根layout、父组仍走原依赖图。

一个完全隐藏面改变坐标、填充或经清理移除的源点/面时，若当前实际输出相同，affected_ids保持空；builtin_raw_geometry、builtin_resolved_geometry、builtin_processed_geometry、builtin_processing_reports、builtin_visibility_report等声明类别和dependency_candidates仍能说明其来源。类似地，保持输出的预算/容差变化只更新声明证据。可见交线、相机/裁剪、边模式或实际线色/线宽发生改变时，比较对应geometry/style/bounds/cost，不把隐藏深度改变冒称可见几何变化。

scene_update仍按原白名单拒绝mesh重建；本轮只把mesh_visibility.py加入其RUNTIME_FILES。现有_runtime_hashes及复用它的scene_baseline.version_state因此覆盖可见性算法，旧计划/基线包遇到运行时哈希变化会按原保护失效。没有修改update策略、bundle结构、accepted-baseline算法或apply/revert。

新测试 `test_scene_mesh_visibility.py / test_scene_diff_mesh_visibility.py` 覆盖严格输入、完整发射器、双孔/双岛、clean/merge来源、完全遮挡成本、独立射线、未知/损坏payload拒绝、声明与实际输出差别、参数依赖、失败回滚、身份唯一和运行时变更失效。独立几何边界沿用mesh-visibility的正交不透明受限域；差分报告仍不认证物理结构或精确可见性。
