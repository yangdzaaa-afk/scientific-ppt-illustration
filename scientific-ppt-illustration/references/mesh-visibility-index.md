# 正交不透明可见性：确定性空间索引

显式选择不透明局部深度管线后，`mesh_visibility.prepare_opaque_scene()` 默认以 `execution_mode='indexed'` 执行。
低层 Python 调用可显式选择 `execution_mode='brute_force'`，用于独立枚举对照。
两者调用相同的碰撞、GEOS intersection、局部深度切分、隐线求根和原生量化内核。
Scene IR JSON 协议没有增加选项；现有 `opaque_visibility.mode="local_depth"` 入口采用该默认策略，省略 `opaque_visibility` 时继续使用原 centroid 路径。
可选 Shapely 仍到实际 prepare 时才加载；普通导入及默认 centroid 路径无需它。

```python
from mesh_visibility import prepare_opaque_scene, VisibilityIndexBudget
indexed = prepare_opaque_scene(layers, camera)
reference = prepare_opaque_scene(layers, camera, execution_mode='brute_force')
limited = prepare_opaque_scene(layers, camera,
    index_budget=VisibilityIndexBudget(max_candidates=10000))
```

`VisibilityIndexBudget` 只接受对应 dataclass，字段为正整数，拒绝 bool，
只能降低默认上限。未知 mode、索引预算不足均明确拒绝，不切换暴力 fallback。
它不接受 JSON 回调、动态资源路径或可执行代码。

## 保守性与顺序

索引是本模块的有界 AABB 二叉树，每个叶最多八项。构建时选合并 bounds
最长轴，轴相等取最小轴号，按中心坐标和原始 ID 排序后等分。
查询包含 bbox 接触，结果去重且按原始 ID 升序。树节点顺序不进入 payload。

| 查询 | 坐标与 bbox | 窄相位顺序 |
| --- | --- | --- |
| 同层 fan triangles | 世界坐标 3D；存储 box 向外膨胀 | `(face_i, face_j<i, fan_i, fan_j)` |
| 面配对 | 已深度裁剪并按既有 overlay grid snap 的最终 local-screen polygon | `(i,j<i)` |
| 边与面 | 实际裁后的 local-screen segment，复用面索引 | 非 incident projected face 原始升序 |

边和面的索引都排除 `camera.origin`。同一场景在页面大平移时不会改变候选关系。
同层碰撞的膨胀量是整层所有 triangle edge 长度、绝对顶点坐标的最大值所得
`max(1e-12, max_edge*1e-10, max_abs_coordinate*2e-15)`。
每一对的原碰撞 epsilon 均不大于这个上界；每个 min/max 再用 `nextafter`
向外舍入。查询原 triangle bbox 与已膨胀 box，形成原 bbox 早退条件的保守超集。
额外候选仍走原谓词，共享边/点特例、同层接触拒绝、源面错误顺序均保留。
不跨层执行自交检查；有意跨层相交仍由原局部深度管线处理。

## 两组预算

原 `VisibilityBudget` 的上限和含义不变。prepare 在实际筛选前预扣全量逻辑成本：

- `pair_tests = n*(n-1)//2`，n 是剔除/裁剪后参与面的数量。
- `collision_tests = (sum(fan_counts)**2 - sum(count**2))//2`，仅同层不同源面。
- 每条通过原 cull、裁剪、长度检查且确实执行的源边扣除全部非 incident projected faces。
  `edge_mode=none`、裁空边、原逻辑跳过边均不收费。

成功时旧 `statistics.counters` 与父实现逐项相同，原来不存在的零值键仍不存在。
预算失败可比原循环更早发生，不会因候选稀疏而让旧超限输入通过。

新增索引预算默认值：累计 entries 40,000；build work 5,000,000；
query work 50,000,000；累计 emitted candidates 2,000,000；
live structural storage slots 2,000,000。默认值覆盖既有输入/逻辑工作限额下的
索引规模；仍以两组预算全部通过为准，不提高原面数、顶点、工作或输出限额。

entries 在消费输入 iterable 时逐项扣除，避免无界 materialize。
build work 为 box 验证、扫描、树层与排序的显式结构单位；query work
为 node/entry visits 加每次结果排序及碰撞重排的 `n*(1+n.bit_length())`。
这些是确定的算法工作计数，不是 CPU 指令或墙钟承诺。
每次 query 的结果至多 entries 个；仅暂存当前源面的有序碰撞候选，不生成全局 all-pair 数组。

storage slots 是坐标/索引/引用单位的保守结构预留，**不是精确字节或进程 RSS**。
树在建立前为每项预留 `6*dimension+30`，外加读取和 tuple 引用两项，
覆盖 box 坐标、至多 2n 节点、叶 ID、递归切片、key-sort scratch、query stack、
result list/tuple。碰撞另预留每 triangle 24 slots 的 flat/raw bounds scratch；
每条当前源面候选在 append 前预留八项，覆盖 triple、list reference 和 sort scratch。
预留持续至 close，实际峰值内存另由基准的独立 tracemalloc 运行测量；它也不覆盖 GEOS/native 内存。

## 证据与严格等价性

仅 `/statistics/execution` 是策略相关的新路径；它含稳定 mode、budget 和 sorted counts，
不含计时、地址、随机数或树对象。其余完整 dataclass、record 和原生 XML 必须完全相等，
不做坐标 rounding、环方向归一化或 whole-statistics 忽略。
同一实现的 Scene IR prepare、重放、diff 继续比较包括 execution 在内的完整数据。
runtime hash guard 自然使旧 plan/bundle stale；没有修改旧 fingerprint。

execution 分开记录 collision exact calls、face/edge intersection calls、
候选访问、扫描 bbox 排除、索引排除数量、build/query 成本、node/entry visits、
累计 entries/candidates 与 peak entries/query candidates/当前面 collision candidates/storage。
brute force 真正执行旧枚举，与树查询完全无关。face/edge 的原代码本来已有 bbox
早退，所以正确索引减少的是 Python 扫描；两种策略的 GEOS intersection 次数应相同。
collision 原来把 bbox 早退放在 `_triangle_collision` 内，因此该函数的调用数可以减少。

## 六组端到端基准

```sh
GEOMETRY=/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python
"$GEOMETRY" -B examples/build_mesh_index_benchmark.py --out-dir <全新目录> --runs 3 --grid 41
"$GEOMETRY" -B -m unittest discover -s tests -p 'test_mesh_visibility_index.py' -v
```

可选 `--baseline-module <父提交mesh_visibility.py>` 比较父实现完整 payload/record/native XML，
`--parent-root <父提交scientific-ppt-illustration目录>` 生成并比较四个旧 centroid Scene IR 变体。
稀疏48/96 patch、3×3/6×6相交带、开口/密集孔岛场景分别保存 indexed/brute 原生 PPTX。
孔岛例含三个后板岛、各两个孔、深度 slab 裁剪、完全隐藏面；密集变体含14层投影重叠后板。
全部为解析概念结构，不代表实验或模拟数据。

每模式先 warmup，再至少三次交错运行，报告中位数和范围；内存单独测，避免污染计时。
预声明稀疏场景候选访问不超过 brute 的25%，另外完整报告 index node/entry visits
与构建成本。复杂遮挡受 GEOS 和量化开销支配；密集退化可不加速，数据应原样披露。
每例复用独立世界射线/凸半空间 oracle，统计面归属、原生归属和隐藏区间误差及排除点。
采样边界距离属于 measured，不能称严格 Hausdorff 界。精确 payload/native 等价性
独立于采样验证。每份文件执行 native audit、ZIP CRC、所有 XML parse 和 Python 重读。

## 集成验收与性能范围

[第五轮验收证据](../assets/validation/round5-mesh-index-macos-20261203.json) 记录最终集成源码的
659 项回归：geometry 658 通过、1 项条件 skip；Office 538 通过、121 项可选 skip，
两套均启用了真实 PowerPoint 保存 fixture。13 项索引聚焦测试通过；Office 环境普通导入和
centroid 可用，缺少可选 Shapely 时 indexed prepare 明确拒绝。

PowerPoint 16.115.2 已对 sparse-96、ribbons-6x6、apertures-dense 三个 indexed 页面
完成渲染、视觉检查、保存和独立重开。sparse-96 的 `Indexed visibility` 根组通过原生 API
移动后保存重开；apertures-dense 的 `Indexed visibility / Rear panel / face 0` 在独立副本
解除父组后移动并改为 RGB 2878B4，再保存重开，保留原生复合路径。源包、保存包和编辑包
均为零 native audit errors/warnings、零图片/媒体。资格覆盖这些页面及所列编辑；未执行
鼠标拖动或控制点编辑，不外推为所有输入、尺度或预算组合的显示认证。

最终集成基准的 indexed/brute 中位耗时比为 sparse-48 0.463、sparse-96 0.302、
ribbons-3x3 1.022、ribbons-6x6 0.980、apertures-open 0.988、apertures-dense 0.968。
两项稀疏例经过来源/incident 排除后的三类候选访问均为零，索引构建和查询访问仍单列计费。
worker 先前同方法测得 apertures-dense 比值约 1.174；这两次有限测量说明密集负载没有
稳定加速，可能更慢，不是性能上下界。face/edge 的 GEOS intersection 次数保持与参考相同。
结构 storage slots 和独立 tracemalloc 结果均不能解释为包含 GEOS 的进程 RSS。

边界仍是固定正交、不透明、可靠凸平面面；透视、透明合成、共面来源歧义、一般 CSG、
有限宽描边实体遮挡及原生面间微缝控制没有新增支持。采样误差和独立随机复核是有限探针，
不构成所有浮点输入的保守性证明或全局 Hausdorff 证书。
下一瓶颈是复杂交叠中的 GEOS 区域处理与跨面 viewport 量化；本索引不会解决这些成本和表示边界。
