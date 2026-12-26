# 固定正交视图的不透明表面可见区域与隐线

`scripts/mesh_visibility.py` 是显式可选的局部深度管线。它复用已有 `MeshLayer / Camera / PreparedMeshScene`，在交叠区域内比较面深度并切分区域，适用于相互遮挡或跨层相交的明确不透明科研示意曲面。默认 `draw_mesh_scene()` 继续采用 centroid 排序。第四轮已在 `scene_mesh.py` 接入显式 `opaque_visibility.mode="local_depth"`，接口见 [scene-mesh.md](scene-mesh.md)；省略该字段时保留原 centroid 路径和输出。第三轮独立模块初版的文件改动范围不代表当前 Scene IR 接入状态。

```python
from mesh_visibility import prepare_opaque_scene, emit_opaque_scene
from spatial_geometry import Camera, MeshLayer

prepared = prepare_opaque_scene(layers,
    Camera(azimuth=24, elevation=19, origin=(600,315), scale=95),
    edge_mode='features')
group = emit_opaque_scene(canvas, 'Opaque surfaces', prepared)
record = prepared.record()
```

`draw_opaque_scene(canvas,name,layers,camera,**options)` 是上述两步的便利入口。输入及全部输出预检在添加形状前完成；发射失败只回滚本次新建顶层 XML，不修改已有对象、窗口或文件。输出一个原生语义组，内部仍是可独立选择、改色和编辑的自由路径。

第五轮为此局部深度路径增加 [确定性 AABB 索引](mesh-visibility-index.md)。`prepare_opaque_scene()` 默认使用 `execution_mode='indexed'`，Scene IR 显式选择 local_depth 后也采用该策略；低层 Python 可显式选择 `execution_mode='brute_force'` 进行独立枚举对照。索引筛选同层三角形碰撞、投影面配对和源边/面候选，窄相位、深度切分与原生量化沿用原内核；不会启用或替换默认 centroid 路径。

## 适用域与明确拒绝

- 只接受 `Camera.projection='orthographic'`。透视的屏幕深度插值和近裁剪需要单独协议，目前明确拒绝，不静默套用正交公式。
- 输入为明确的 `MeshLayer`，颜色沿用不透明六位 RGB。透明、渐变、纹理、光学合成、投影阴影和实体布尔不在本接口内。
- 面必须是可靠的凸平面多边形或三角形。原 Mesh 的几何检查后，模块另做凸性、仿射深度残差和同层三角化相交/接触检查。相邻绕向不一致、非流形边、同层自交/异常接触均拒绝。浮点判据不能视为精确几何或物理有效性认证。
- 每层表面须自身嵌入；不同层可以有意相交，交线两侧分别选择更靠近相机的表面。输出只表示此视图看到的曲面，没有创建或推断固体并集。
- 有正面积的共面或在 depth 容差内近重合面无法确定所属来源时，抛 `VisibilityAmbiguity`，列出源面。不会用层顺序或索引打破这种歧义。
- 所有坐标必须有限，模型坐标每轴限制 ±1e9，局部投影坐标限制 ±1e6 px，并检查 DrawingML/EMU 范围。不可表示的小区域、洞/岛关系或原生路径拓扑拒绝；不自动补洞、删除小岛或修复自交。

合法开放曲面可以使用；对于双面薄片显式设置 `cull_backfaces=False`。默认 True 沿用原 Lambert 法向和面向相机约定，适合已正确绕向的闭合外表面。无非退化可见面的场景明确报错。

## 相机、深度与切分协议

世界 Y 向上，正相机深度朝向观察者。`Camera.coordinates()` 给出正交相机 `(u,v,d)`，屏幕位置为 `origin + scale*(u,v)`。每个非侧向面建立稳定的仿射深度：

`d(x,y) = d0 + ax*(x-x0) + ay*(y-y0)`

这里 x/y 是相机 origin 之外的局部页面 px，d、d0 和 depth 容差采用模型/相机深度单位。拟合选取投影面积较大的三点，并对全部面顶点检查残差。大页面平移不会进入深度系数中的大常数项。`ProjectedFace` 保存源层/原面索引、原始顶点索引、投影点、梯度、深度原点、世界法向、明暗颜色及裁剪状态。

每对投影凸面先求二维交叠多边形，再在其顶点比较 `db-da`：

1. 无正面积交叠只形成边/点接触，不当作面积遮挡。
2. 全部深度差在容差内时拒绝为近共面歧义。
3. 一面在整个交叠范围靠前时，把该交叠区域加入后面的遮挡区。
4. 深度差跨过正负容差时，沿仿射等深线切成两部分，分别加入两面的遮挡区。

最后对每个源面减去其所有遮挡区的并集。它允许不同交叠区域出现不同顺序，也允许局部深度循环；不是更换排序 key。边界附近不超过 depth 容差的差别按记录的容差前后关系处理；真正跨越时按零深度差线切分。`DepthEvidence` 保存每对源面、交叠面积、深度差范围、判定类别和容差。

可选 `depth_clip=(far,near)` 是明确的**相机深度区间**，要求 far < near，按模型单位裁掉区间之外的面和源边。它允许负深度，正交相机的 `near/focal_distance` 不被重新解释为裁剪平面。裁剪生成的边界单独标为 `depth_slab_clip`。

## 数值叠加与原生量化

`VisibilityTolerance` 默认 depth=1e-8 模型单位、area_px2=1e-9、normal=1e-10、min_feature_px=0.001、overlay_grid_px=1e-7。所有字段必须为有限正数，叠加网格不得大于最小特征阈值的十分之一。

投影轮廓、交叠、等深切分和差集在明确的 GEOS 固定叠加网格上运算。它解决浮点相接边留下约1e-14间隙/假孔的问题，属于已声明的数值表示容差，不是精确谓词。源面叠加网格前后的边界位移和面积变化逐面记录。落在网格以下的面拒绝；若深度拟合本身不可靠也拒绝。

同一源面的全部可见岛和洞复用一个 `PolygonRegion`，再调用已有 `path_regions.prepare_native()`，检查实际 Canvas 1/1000 px 局部路径网格、EMU 原点和尺寸映射、绕向、点退化、洞/岛关系及 minimum_clearance。只有量化检查通过后才会输出，不能把 XML 成功当作 PowerPoint 显示正确。

各面有独立的 Canvas viewport，原生量化可能在共享边产生约千分之一 px 的微缝/重叠。记录逐面最大顶点位移、前后面积、边界距离、全场景面积对称差及重叠面积。`native_union_boundary_distance_including_microseams_px` 还把这些微缝的内部边界算入距离，因此可能很大；不能把它解释为外轮廓移动。基准的独立射线二分测量另提供实际外轮廓采样距离。当前没有用扩张填充或同色描边偷偷掩盖这些面积变化，实机检查仍需关注细白缝。

## 可见边、有效轮廓与来源

`edge_mode` 可为 none、features（默认）或 all。none 只输出填充；features 输出原始边界、锐边、剪影和跨层共边材质边界；all 再保留平坦/光滑内部索引边。锐边阈值为 `sharp_angle_degrees=30`。线色默认344B58，线宽0.6逻辑px，可显式修改；这不改变填充颜色或面深度。

每条源几何边按索引保留 `(层名,a,b)` 和邻接原面。屏幕线段与其他面区域求交，在每段交叠内比较面深度与线段自身的线性深度，求出真正隐藏的参数区间；再取补集生成原生 M/L 子路径。邻接自身的面不遮挡其源边，深度相同的表面边保持可见。`VisibleEdge` 保存可见/隐藏区间、深度范围、类别、原生重构线段和量化位移。小于两倍叠加网格的可见接触片段作为数值未决长度记录，不伪称精确解析；其他不可表示短片段明确拒绝。

填充布尔切分本身不会变成新的几何边。`VisibleBoundary` 把产生的边界分为 `depth_occlusion_cut / depth_slab_clip`，再分为 `effective_silhouette / visible_surface_partition`，保留参与源面的集合。不同来源的可见分区包含材质和法向明暗切换，可通过源面颜色/法向追溯。重复切分线先合并再输出，避免双方等深边重复绘制。记录中另有每个可见面的真实几何边、裁剪边和遮挡切分边长度，以及整场景的有效轮廓多边形。

这些是几何中心线的可见性。有限线宽的外包络可越过边界半个线宽，当前不承诺整条描边实体的精确遮挡。来源分类在比 min_feature 更小、至少两倍 overlay_grid 的缓冲带内完成，以免固定精度网格使分类缓冲塌空；该带只用于分类，不改填充。生成边是额外的边界标记；长度小于 min_feature 的生成标记片段不绘制，合计长度明确记录为 `omitted_generated_boundary_length_below_min_feature_px`，完整填充轮廓仍保留。真实源边不适用此标记省略策略，不可表示时拒绝；其网格尺度未决接触长度单独记录。

## 不可变准备结果、预算和编辑成本

`PreparedOpaqueScene` 是 `PreparedMeshScene` 的冻结子类，继承 faces/bounds/seam_width，并保存投影、可见区域、隐线、切分边、证据与统计。`shape_count / path_commands` 包含填充、源边、生成边及外组。使用 `emit_opaque_scene()` 才会发射完整结果；旧 `emit_mesh_scene()` 仍只认识其原有 faces 填充语义，不能代替完整发射器。

默认预算为32层、512输入面、10000输入顶点、20000索引、每面128索引、200000面配对、200000同层三角形相交配对、500000边面配对、500000中间访问顶点、20000输出顶点、5000形状和20000路径命令。输入读取、所有中间结果、输出和实际准备成本分别检查。预算是有界算法访问/输出计数，不是墙钟时限；失败不静默画半个场景。

索引筛选前仍全量预扣原 `pair_tests / collision_tests / edge_face_tests` 逻辑成本，稀疏候选不放宽旧预算。低层 Python 的 `VisibilityIndexBudget` 另限 entries、build/query work、candidates 和 live structural storage slots；只允许降低默认上限，耗尽明确拒绝，不 fallback 到暴力枚举。新增策略统计位于 `/statistics/execution`，其余完整准备结果、record 和原生输出按对照要求保持相等。storage slots 是结构预留单位，不是字节或进程 RSS；细则和默认值见 [mesh-visibility-index.md](mesh-visibility-index.md)。

复杂源面被多个物体遮挡后仍只产生一个复合填充形状，减少小面片爆炸。每条源边最多一个多段路径，生成切分边按类别合并；细节编辑成本高于只排序原面，但增加的对象对应可解释的来源。处理后的网格可直接作为 MeshLayer 输入，源面索引对应处理后的网格；需要追溯更早的科学输入时沿用处理器的 face_map，不猜测索引含义。

## 六组集成与独立 oracle

```bash
"$SKILL_GEOMETRY_PYTHON" -B examples/build_mesh_visibility_benchmark.py --out-dir <新目录>
"$SKILL_GEOMETRY_PYTHON" -B -m unittest discover -s tests -p 'test_mesh_visibility.py' -v
```

三类结构各两个视角/参数变体：交叉升降带、相交多面棱柱、后板/开口框/斜带。均是解析示意曲面，原始坐标明确，不能当实验或模拟结果。基准生成12份同相机 before/after文件和一份6页双栏对比；双栏只平移相机 origin，保持两边相机角度和 scale 一致。

`examples/mesh_visibility_oracle.py` 从页面点独立构建世界射线，与原始面平面求交并用世界凸半空间检查命中，不调用可见性模块的仿射拟合、二维切分或深度证据。它验证源面归属、直接射线深度与拟合残差、源边隐藏区间、源切换与实际占据外轮廓的二分采样距离。逐项记录排除的深度平局/原生边界附近点、采样数及测量限制；不是全局可见性证明或严格 Hausdorff 上界。

基准专门统计原 centroid 路径的错误源面采样数。解析双平面用例还核对交线两侧的精确所属源面；遮挡条带用例独立得到隐藏区间[0.375,0.625]。测试覆盖洞/岛、旋转相机、深度裁剪、合法开放曲面、背面策略、共面/自交/凹面/透视拒绝、预算、原生保存审计、旧内容保护和失败回滚。

保留了一项可复现的精度拒绝：某相交棱柱视图缩放至原scale的0.94时，局部切分点在原生网格中重合，prepare 明确拒绝并保留已有内容。输出目标尺寸会影响可表示性；不能为追求通过而删点或改拓扑。基准用固定目标尺寸通过预检。

[第三轮证据](../assets/validation/round3-geometry-macos-20261203.json) 保留独立入口六组概念案例通过 PowerPoint 16.115.2 渲染、视觉检查和保存重开的历史记录。代表性场景整体移动及 Rear panel 叶路径移动/改色在独立副本中完成；叶编辑前解除了父组，原包保持不变。[第四轮证据](../assets/validation/round4-mesh-scene-macos-20261203.json) 单独记录 Scene IR opaque/centroid 四个变体及代表性根组、叶路径编辑的实机范围。

[第五轮索引证据](../assets/validation/round5-mesh-index-macos-20261203.json) 记录 sparse-96、ribbons-6x6、apertures-dense 三个 indexed 案例在 PowerPoint 16.115.2 中渲染、视检、保存重开，以及 sparse-96 根组移动和 apertures-dense 后板叶路径移动/改色后的独立重开。资格限定于这些页面和代表性原生 API 编辑；未执行鼠标控制点编辑。索引减少了所测稀疏场景的候选扫描，密集交叠未表现出稳定加速，可能更慢，具体比值见索引文档。后续瓶颈包括复杂交叠的 GEOS 区域计算和跨原生面 viewport 的共同量化/微缝控制；透视、精确谓词、有限宽描边实体遮挡、透明合成和一般实体几何仍不支持。

### 区分真实深度交叉和叠加网格取整造成的假交叉

默认叠加网格为 10⁻⁷ 逻辑像素。两个不同材质层在边缘接触时，网格取整可能把一个深度检测点推到**真实投影重叠区外**；在很陡的面上，这一点也可能产生假深度反转。对于正交局部深度网格，只有以下证据同时成立才使用原始模型的单侧顺序：

- 两面来自不同层、未被深度裁剪。至少一个正向面所有原始顶点在同一条世界轴上**完全等值**（无近似平面判定）；另一面的全部顶点都在该平面的同一侧或其上，且至少一个在严格同侧。多个证据必须给出相同前后关系。
- 使用未取整坐标重新求得有效且有正面积的凸投影重叠区。在其所有顶点上，原深度容差内的上下界与上述方向一致，且至少一个深度差超过容差。
- 每个给出相反顺序的叠加网格检测点都须**严格位于原始重叠区外**，距其不超过原先声明的一格。额外相交和距离检测计入工作预算。

报告的 `a_front_source_plane` / `b_front_source_plane` 记录原始与取整后的两个深度区间、支持平面、顶点侧别和越界距离。该证明只纠正不在真实重叠区内的错误深度分类，仍把同一经验证的叠加重叠区交给原生量化与拓扑检查，不删除短边或微小面。共面歧义、真正穿越、模型轴上没有精确支持面的情况继续走原规则。不能据此保证任意原点、比例或相机都可表示；若源图元在 0.001 逻辑像素局部路径网格合并、或其独立路径边框小于 0.1 逻辑像素，仍拒绝而不伪造输出。改变视角/尺度是不同示意，并非保证成功的等价修复。
