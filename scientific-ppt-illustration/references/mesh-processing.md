# 网格诊断、显式处理与原生路径成本

`scripts/mesh_processing.py` 提供不可变的诊断和受控表面处理，无新增第三方依赖。它处理已给出的索引曲面，不推断晶体、材料性质或实验结构，不执行实体布尔、补洞、近似焊接或自交修复。所有修改显式选择，默认 `mesh_scene` 仍走既有 Mesh/Camera 路径。

## 输入与质量报告

`MeshData(vertices,faces,face_materials=())` 与渲染器的 `Mesh` 分开：结构输入允许零面积面、重复点/面等可诊断缺陷；非有限坐标、越界/布尔/非整数索引、空输入及超预算立即拒绝。坐标每轴限制在 ±1e9 模型单位。原始数组复制成元组，后续不修改输入；`to_mesh()` 才进入现有 Mesh 的渲染几何检查。

`inspect_mesh(mesh,limits=ProcessingLimits(),area_epsilon=0)` 接受 Mesh 或 MeshData，返回冻结的 `MeshQualityReport`：

- 边与所有邻接面及边方向、边界边、无方向的简单边界环，以及分叉/异常边界中无法解释成环的边。
- 完全相同坐标的顶点组；忽略循环起点和反向的索引重复面组；精确坐标归一后重合的面组；零面积、重复索引和非平面面。异常自环边记录为无法解析的边界，不误报成简单环。
- 非流形边、顶点处不连续的面扇、相邻面绕向不一致的边。
- 通过共享边连接的面分量、未使用顶点、使用顶点上的 Euler 特征数和面面积总和。

`classification` 区分 `closed_manifold / open_manifold / defective`，描述**索引拓扑**。开放曲面和多个分量本身不是缺陷。重合坐标不自动视为可焊接缝；不同顶点可能刻意表示不同分区。`orientation` 表示相邻面一致性，不表示朝外。`unknown` 明确保留自交、物理有效性和全局朝外方向未检查的状态。报告不认证任意多边形的简单性或曲面几何嵌入。

默认硬输入上限为 100000 顶点、100000 面、400000 索引、每面 3–256 索引；`ProcessingLimits` 可进一步收紧输入/输出和 work 预算。无限迭代输入通过有界读取拒绝。work 是拓扑访问、候选及三角面配对的算法计数，默认每阶段 10000000，非 CPU 指令或墙钟时限。每次诊断、处理及测量准备单独受限；固定管线最多三个处理阶段及其前后诊断，不能通过 JSON 添加任意阶段循环。

## 精确清理与来源映射

```python
from mesh_processing import MeshData, clean_mesh

result = clean_mesh(MeshData(vertices, faces),
    weld_exact=True, remove_duplicate_faces=True, compact_unused=True)
mesh = result.data.to_mesh()
```

四个清理开关默认均关闭：

- `weld_exact` 只合并逐坐标完全相同的点。任何面退化、重复索引或新增非流形拓扑都会拒绝结果。没有距离容差、自动吸附或浮点近似焊接。
- `remove_duplicate_faces` 只删除**同绕向、同材质标签**的重复面，允许循环起点不同。反向重合面和材质冲突保留给诊断，不猜测哪一层有物理意义。
- `compact_unused` 删除未被面引用的点并重排索引。精确焊接自身会移除冗余副本，未使用但不同坐标的点仅在此开关开启时移除。
- `repair_winding` 对流形边邻接求一致方向，保留每个分量最小源面索引的方向。矛盾的方向约束拒绝，不猜测全局朝外或正体积。

`MeshProcessingResult` 保留 data、before/after 报告、原始到结果 `vertex_map / face_map`、移除原因及操作详情。移除的未使用顶点或被折叠掉的面映射为 None；重复点映射到保留点，重复面映射到保留面。显式焊接可能连接原先拓扑分离但坐标吻合的缝，这个变化在前后拓扑报告中保留。清理不会自动删除零面积面、补洞或修复自交。

## 受控三角面简化

```python
from mesh_processing import simplify_mesh

result = simplify_mesh(mesh, target_faces=400, max_error=0.08,
    sharp_angle_degrees=35, max_attempts=10000,
    protected_vertices=(0, 18))
```

只接受干净、相邻绕向一致的流形三角曲面。合法开放曲面可以处理；重复坐标、重复面、退化或非流形输入应先诊断并显式清理。材质标签每面一个字符串，只用于分区保护，不推断填充颜色。

算法按边长、端点索引确定性排序，尝试把内部边折叠到现有端点。保留端点坐标不变；较短边优先减少局部改动，每次仍必须满足以下条件：

1. 输入的全部边界顶点、二面角达到 `sharp_angle_degrees` 的锐边顶点、材质分界顶点，以及 `protected_vertices` 都锁定。两端均未锁定的内部边才是候选。
2. 三角流形 link condition：两个端点的邻点交集必须恰为该边两侧的对顶点，避免把孔、分量或不相邻面扇捏合。
3. 所有原始顶点到最终保留代表点的累计位移不超过 `max_error`。不是只检查当前一条边，因此多次折叠不能绕过阈值。
4. 存活面相对自己的原始法向不翻面，变化不超过 `max_normal_change_degrees`（默认35°，允许0–89°），面积不少于原始的 `min_area_ratio`（默认0.01）。不生成重复面或零面积面。
5. 对每次候选中所有改变的三角面与结果的其他三角面检查新增相交/接触，包括共面重叠；合法的共享顶点/边接触排除。使用包围盒筛选和浮点几何判据，容差为局部边长约1e-10、绝对1e-12及坐标舍入尺度的最大值。它不是精确谓词内核，也没有认证输入原本无自交。
6. 输出重新诊断，要求 Euler 特征数、面分量数和边界环数不变，且无诊断缺陷。边界/锐边/材质点坐标精确保留。

达到 `target_faces` 表示面数不大于目标；一次内部边折叠通常减少两个面。没有安全候选、尝试预算或 work 预算耗尽时，返回已经完成的有效部分结果，并设置 `target_reached=False` 和 `stop_reason`。详情含每类拒绝原因、折叠端点、锁定点与累计位移；不会为了面数目标放松约束或删掉分量。

`max_error` 是有限原始顶点上的完整对应位移检查，**不是全曲面 Hausdorff 严格上界**。端点折叠比较保守，固定边界多、长薄特征或严格误差阈值都可能限制可减面量。

## 共面邻面合并

`merge_coplanar_faces(mesh,plane_tolerance=1e-10,normal_tolerance_degrees=1e-6,max_merges=100000)` 合并只有一条共同边、同材质、近似同法向且符合显式平面容差的相邻面。联合边界必须是简单凸多边形，并符合每面顶点预算。保留边界上的共线顶点，避免改变相邻面的边分段；压缩变成未使用的内部点并提供映射。

洞、凹区域、多个共同边、锐折线、非共面或材质边界均不会跨越。原始面通过 `face_map` 映射到合并面。不能安全合并时保留原面，详情说明 `normal_difference / plane_distance / material_boundary / nonconvex_or_ambiguous_union / face_vertex_budget` 等原因。保留现有 Mesh 用前三点确定平面的接口，输出多边形起点会旋转到非共线三点。

## 误差测量与管线

`measure_mesh_error(before,after,camera=None,max_samples=300,max_tests=1000000)` 返回冻结的采样测量记录。双向从使用顶点与面重心确定性选样，对目标三角面计算最近点距离；凸共面多边形可扇形三角化。计入 max_tests，并在预算内降低采样数；无法至少测量双向各一点时拒绝。

可选相机测量边界边及相邻法向朝向发生变化的投影候选轮廓边，采样其端点和中点。它**未经过遮挡过滤**，可包含被其他面遮住的边，也不是 PowerPoint 像素或精确可见轮廓比较。发生近裁剪时记录遗漏数并不提供该项度量。字段均带 measured，并保留采样数、预算和限制；未采样处的误差可能更大。

`process_mesh(mesh,clean=None,simplify=None,merge_coplanar=None)` 固定顺序 clean → simplify → merge，仅执行显式提供的阶段，返回 `MeshPipelineResult`。管线合成原始到最终映射，并保留每一阶段的移除原因和拓扑报告；输入和输出始终不可变。管线中的 `simplify.protected_vertices` 使用本次管线原始输入的索引，经过 clean 的焊接和重排映射后再锁定；若 clean 已移除某个指定点，管线明确拒绝。简化的保护点须被面引用，不能指定随后会被压缩掉的孤立未使用顶点。

## Scene IR 的显式可选 hook

每个 mesh_scene 层可新增 `processing`，仅影响该层。例如：

```json
{
  "name": "Surface",
  "vertices": [[0,0,0],[1,0,0],[0,1,0]],
  "faces": [[0,1,2]],
  "processing": {
    "clean": {"weld_exact": true, "compact_unused": true},
    "simplify": {"target_faces": "face_budget", "max_error": "model_tolerance"},
    "merge_coplanar": {},
    "max_work": 1000000
  }
}
```

数值选项使用原 Parameters 表达式解析，清理开关须为真正布尔；protected_vertices 是有界的整数索引数组。可选 `face_materials` 标签数组只保护分区，仍是一层一种继承/显式填充；需要不同颜色时沿用多个 MeshLayer。未知属性、代码/文件/回调加载、任意阶段顺序均拒绝。

处理在模型坐标中完成，max_error 和 plane_tolerance 不随页面 scale 或根锚点平移改变；随后仍由原 Camera/共享排序与资源预检生成原生组。原始输入面预算在处理前检查，不能用简化绕过输入预算。处理后的可见面数、路径命令和组计入既有输出预算。

不带 processing 的 payload 和输出路径不变。显式处理时返回兼容 PreparedMeshScene 的冻结子类 `PreparedProcessedMeshScene`，额外 `processing_reports` 为 `(层名,MeshPipelineResult)` 元组；不改 scene_compiler.py 或空间内核。源配置保存在现有场景侧车中，详细处理报告由调用方读取该字段单独存储。处理后 face 名称的索引对应结果网格，应通过映射追溯源面。

## 对比基准与验证边界

```bash
"$SKILL_PYTHON" -B examples/build_mesh_processing_benchmark.py --out-dir <新的目录>
"$SKILL_PYTHON" -B -m unittest discover -s tests -p 'test_mesh_processing.py' -v
"$SKILL_PYTHON" -B -m unittest discover -s tests -p 'test_scene_mesh_processing.py' -v
```

基准提供三类明确标注为示意的解析输入：

- 薄环板：中心孔、0.10厚度、固定内外边缘；端点减面后进行同平面的凸邻面合并。
- 平滑颗粒：递归细分八面体投影得到的解析椭球曲面，演示在误差阈值内减少三角面；原始和结果均为曲面近似，不是计算或实验结构。
- 折叠材质曲面：开放薄片、90°折线和三个材质区域，固定锐边/分区边界并合并共面面片。

每类生成相机、逻辑尺寸及原点完全相同的 before/after PPTX，另有三页双栏对比文件（只改变栏目平移）及显式 JSON hook 案例。记录顶点、面、原生对象数、PPTX字节、处理/编译保存时间、拓扑、关键特征与 measured 误差。所有产物保存为新文件，失败目录保留。原生结构和 Python 保存重读与实际 PowerPoint 显示/编辑分别记录，后者由主会话串行验收。

本轮暴露的主要瓶颈是保守端点候选与锁定点密集时的可达面数，以及逐轮重建邻接和凸合并的候选扫描成本。候选轮廓边度量还需要后续真正的遮挡处理或独立渲染对比才能成为可见轮廓误差；本模块没有添加精确可见性或透明合成能力。
