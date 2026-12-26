# Scene IR 中的显式网格场景

`mesh_scene` 将已有 `Mesh / Camera / MeshLayer` 接入 `default_registry()`。JSON 可传明确的顶点、面、层名与相机，或给出下述有界回转管壁参数；不读取外部文件，不从图片推断科学结构。一个场景输出一个原生 `p:grpSp`，内部每个可见面是可编辑的二维封闭路径。跨层面片共同排序，不按层分组。

### 贯穿轴向的扇形剖口

在已经确认半径、剖切角和相机，或明确按自定模型单位绘制概念图时，可使用以下 `geometry`。它调用现有 `porous_shell` 和 `shell_layers`，再走与显式三层网格相同的局部深度遮挡计算。不要同时提供 `layers`。仅有 PNG 时不反推出物理半径或切角。

```json
{
  "porous_shell": {
    "stations": [{"height":0,"inner_radius":1,"outer_radius":1.5},
                 {"height":2,"inner_radius":1,"outer_radius":1.5}],
    "start_deg":140, "sweep_deg":240, "segments":16,
    "colors":{"exterior":"929DA9","lumen":"667481","section":"AA7844"}
  },
  "camera":{"azimuth":20,"elevation":24,"origin":[240,245],"scale":62},
  "opaque_visibility":{"mode":"local_depth","edge_mode":"none"},
  "ambient":0.48
}
```

世界 Y 为轴；从 +X 朝 +Z 量角。`sweep_deg` 是**保留**的范围，所以上例留 240° 管壁、开 120° 剖口。2–6 个严格递增的高度站点要求 0 < 内半径 < 外半径，弧向采用 3–120 个平面段；不同站间的内外半径分别线性插值。站点给出的壁厚为**径向**差值，并非锥面法向厚度。360° 为普通完整通孔，没有两个径向切面。非整周时两条径向剖面封住材料；通孔两端为环形端面。这不是只在中段挖窗，也不处理盲孔、实心芯或任意 CAD 布尔。

三个实色材料角色分别是外壁、内腔、剖面和端面（两种面共用 `section`）。相机须正交，背面剔除须开启；实际遮挡结果可能使某些面完全不可见。用三个角色颜色控制底色，修改审阅后的源参数并输出**另一份** PPT 以重算整层明暗；同一文件中已生成的面片可按对象 ID 单独编辑。不要把新的整体编译当成自动保留手改稿的增量修改。普通平面表现可显式令 `ambient:1` 取消法向明暗，不默认升格成金属光泽。可选几何后端、预算、原生量化检查均沿用 `opaque_visibility`；部分视角下的极细区域会被拒绝，不会回退成错误遮挡顺序。

```json
{
  "id": "surface",
  "type": "mesh_scene",
  "style": {"fill": "7298AB", "stroke": null},
  "geometry": {
    "layers": [{
      "name": "Patch",
      "vertices": [[0,0,0],[1,0,0],[0,1,0]],
      "faces": [[0,1,2]]
    }],
    "camera": {"origin": [300,250], "scale": 80, "azimuth": 0, "elevation": 0},
    "light": [-1,1,2],
    "ambient": 0.35,
    "seam_width": 0.2
  }
}
```

每层接受且仅接受 `name / vertices / faces / fill / processing`，`processing` 为可选的显式预处理。`name` 是 1–128 字符的 XML 安全非空名称，同一场景不能重名。顶点是三个数值字段，可引用已有参数或安全算术表达式；每轴绝对值不得超过 `1e9` 模型单位。面是 3–256 个不同的零基 JSON 整数索引，索引不接受表达式。省略处理时沿用 `Mesh` 的非退化和平面性检查；非平面四边形须先三角化。绕序决定法向和背面剔除，输入方负责一致性；只有显式选择的清理阶段会修正其声明支持的缺陷。层没有额外的隐式模型变换。

每层 `fill` 可覆盖继承的 `style.fill`，颜色只接受六位 RGB（可带一个 `#`）。未设置层色时使用已求值的场景/父组/对象填充；透明色、空填充和渐变不能用作该层颜色。所有层均显式给出 RGB 时可以覆盖父级其他填充。`style.stroke` 必须为 null；缝隙处理由 `seam_width` 控制，始终采用面片明暗处理后的同色描边。通用字号/文本色/线宽不改变网格，显式 line_cap/line_join/miter_limit 仍按扩展生成器边界拒绝。

`camera` 仅接受 `projection / azimuth / elevation / origin / scale / focal_distance / near`，默认值沿用 `Camera`：orthographic、35°、25°、[0,0]、1、600、1。除 projection 枚举外均可引用参数。世界 Y 向上，相机正深度向观察者，`scale` 为每模型单位的逻辑 px。透视观察者位于 `focal_distance`，距观察者不大于 `near` 的部分裁掉，跨近裁面的多边形可增加顶点。

对象及父组的 `transform.translate:[x,y] / scale:s` 是**投影之后的页面变换**：相机 origin 经过 context.point、相机 scale 乘累计 s，缝线宽也乘 s。顶点、光源方向、角度、focal_distance 和 near 保留模型空间数值，不随页面变换改变。没有非均匀缩放、旋转或从 JSON 指定任意三维变换。最终 seam_width 仍须为 0–0.5 px；放大对象时可降低原始 seam_width，或用 0 关闭。camera.scale 单独调节投影大小，不调节缝线宽。

几何额外接受 `light`（三值非零向量）、`ambient`（0–1）、`cull_backfaces`（严格布尔）、`seam_width`（默认 0.4），以及正整数预算 `max_layers / max_vertices / max_faces / max_shapes / max_path_commands`。预算可引用整数值表达式，只能降低以下上限：32 层、100000 顶点、100000 输入面、5000 输出形状、20000 路径命令；另有 400000 输入索引总上限。全部层合计，输出形状包括网格场景外组。近裁剪后的 M/L/Z 命令才计入输出路径预算，所有输入面（包括背面和裁掉的面）计入输入面预算。SceneCompiler 全局预算仍会进一步限制、合计多个网格对象、父组及连接符。

prepare 不创建 Canvas；先检查全部输入数组预算，复用内核的颜色、相机、光照、投影、EMU 范围、局部精度和组合跨度预检，再返回冻结的排序路径。不能显示的空场景报错。投影面片任一非零轴跨度小于 Canvas 的 0.1 px 路径 viewport 时明确拒绝，防止声明布局边界与实际输出缩放不符。输出名称为 `对象 id / 层名 / face 索引`，对象组保存 Scene IR 语义元数据。emit 只添加本场景的新组，沿用内核失败回滚；编译器还校验前序对象未被更改或重组。

布局 bounds 是所有可见投影面的 left/top/right/bottom，不含缝线的半线宽，也不描述三维体积。根对象 layout 引用网格或网格根绑定其他对象时，编译器会在平移后的 context 中第二次 prepare；顶点和相机模型参数不变，路径及 bounds 同量平移。固定输入和上下文确定性地产生相同 payload，不缓存或改写原始 JSON。

未提供 `opaque_visibility` 时，排序为各面相机坐标的平均深度，沿用 centroid painter order。该默认路径不切分相交多边形，不解决循环遮挡、透明体精确可见性、投影阴影或精确隐藏面消除，适合深度关系明确的不相交不透明曲面。需要受限不透明局部深度切分时使用下文的显式入口；两种输出均不是可在 PowerPoint 中旋转的三维模型。

## 可选网格处理与来源

`processing` 在模型空间运行 [mesh-processing.md](mesh-processing.md) 的固定管线 clean → simplify → merge_coplanar；仅执行显式提供的阶段，然后进入相机投影及既有输出预算。省略该字段时不进行清理或减面。Python 调用可先用 `inspect_mesh` 诊断，再用 `process_mesh(mesh,clean=...,simplify=...,merge_coplanar=...)`；JSON 层按专门文档填写 `processing`，不接受任意函数或阶段循环。

受控简化只处理符合条件的三角流形曲面，锁定输入边界、锐边、材质分区和指定保护点，并核对 link condition、法向、面积、累计源点位移及拓扑报告。共面合并只连接符合平面与材质条件的凸邻面。它们不是 QEM、实体布尔或自动自交修复；`max_error` 是指定源点对应位移限制，额外 measured 误差也不是全曲面 Hausdorff 严格上界。输入、工作量、尝试和结果预算分别保留，达不到目标面数时读取 `target_reached/stop_reason`，不能只检查面数。

处理返回原始到结果的顶点/面映射、删除原因及前后报告。管线 `protected_vertices` 按原始输入索引指定，再经前序清理映射；处理后面片名称中的 face 索引属于结果网格，需用映射追溯源面。只有显式处理时 payload 才附带冻结的 `processing_reports`；调用方需要时单独保存详细报告，源配置仍在场景侧车中。投影后锚点与页面变换继续按上述规则求值。

## 新增公共接口与兼容性

- `spatial_geometry.prepare_mesh_scene(layers,camera,**options)` 返回冻结 `PreparedMeshScene(faces,bounds,seam_width)`。`faces` 每项为 `(depth,layer_name,face_index,commands,shaded_rgb)`，commands 是元组，已按共同深度排序；只读 `shape_count/path_commands` 给出实际输出成本。Scene IR 显式处理使用兼容的 `PreparedProcessedMeshScene` 并附带逐层报告。
- `emit_mesh_scene(canvas,name,prepared)` 输出一个新语义组。`draw_mesh_scene()` 保留原参数和行为，内部改为 prepare + emit，并新增可选 `max_path_commands=None`。已有有效示例的形状和排序保持不变。
- `PreparationContext` 原三个位置参数保留；新增可选 `style=None / max_shapes=5000 / max_path_commands=20000`。编译器传入已求值且含累计线宽缩放的只读顶层 style 映射及全局预算。适配器应只读这些值。
- `PreparedGeometry(payload,bounds,path_commands=0)` 保留；新增可选 `shape_count=1`，必须是正整数，包含适配器自己输出的组及后代。编译器在 prepare 合计声明成本，输出阶段仍递归核对实际 shape 预算，兼容旧适配器默认声明。声明不是对不可信 Python 扩展的安全隔离。
- 网格适配在 `scene_mesh.py` 中执行，处理 helper 与空间投影内核保持各自模块边界；未选择处理的既有输入保留原路径。

网格版本与重生成风险分析使用 [scene-diff-mesh.md](scene-diff-mesh.md) 的内置协议；源声明、处理配置/报告与实际准备后输出的比较边界以该文档为准，不能仅按原始数组长度推断原生输出变化。比较不从 PPTX 恢复三维模型，也不赋予面片独立 Scene ID。[scene-update.md](scene-update.md) 的局部 apply 仍限定根级二维属性，网格或组重建不在写回白名单内。

## 集成案例与交接验证

`examples/scenes/mesh-polyhedra.json` 将八面体和四面体放在同一正交相机中，展示继承色、层覆盖色、参数坐标和锚点标签。`mesh-surface-patches.json` 用两个不相交的三角曲面片展示透视、层间深度参数与网格根锚点的二次 prepare。均为示意几何，没有晶体坐标或计算结果含义。

```bash
"$SKILL_PYTHON" -B examples/build_mesh_scene_benchmark.py --out-dir <新的目录>
"$SKILL_PYTHON" -B examples/build_mesh_processing_benchmark.py --out-dir <另一个新的目录>
"$SKILL_PYTHON" -B -m unittest discover -s tests -p 'test_scene_mesh.py' -v
```

基准另生成 separation=4.8 和 depth_gap=1.3 两个可见参数探针，共四个 PPTX、场景侧车、逐文件原生审计和清单。Python 保存重读与审计证明结构，不代表 PowerPoint 实机显示、编辑或保存重开已验证；清单对应项目保持 `not verified`，由集成会话检查。建议检查和移动的顶层组分别为 `particles` 与 `patches`，再选择一个带层名的内部 face 路径检查改色与独立编辑。

## 显式 opaque_visibility：Scene IR 局部深度

`geometry.opaque_visibility` 将已有 [mesh-visibility](mesh-visibility.md) 接入同一适配器。没有此字段时，原 centroid 准备/发射路径及四份既有案例保持原输出。存在该字段时只接受明确的 `mode:"local_depth"`，执行顺序为原始 JSON → 参数求值 → 各层显式 processing → 共同相机局部深度 → 完整可见区域/隐线发射。所有来源映射仍由 processing 的 vertex_map/face_map 提供，可见性源面索引对应处理后的网格。

```json
"opaque_visibility": {
  "mode": "local_depth",
  "edge_mode": "features",
  "edge_color": "344B58",
  "edge_width": "edge_px",
  "depth_clip": ["far", "near"],
  "sharp_angle_degrees": 30,
  "tolerance": {"overlay_grid_px": 0.00001},
  "budget": {"max_pair_tests": 10000}
}
```

选项仅接受 mode、edge_mode、edge_color、edge_width、depth_clip、sharp_angle_degrees、tolerance 和 budget。mode 必须是字面值 local_depth；edge_mode 为 none/features/all；edge_color 为六位RGB，可带一个#。枚举、RGB、索引和标签不解析表达式；数值包括深度区间、线宽、角度、容差和预算均通过 PreparationContext.numeric。布尔不能代替数字/整数；unknown字段和不完整/畸形嵌套对象在绘制前拒绝。

第五轮为 local_depth 内核增加 [确定性 AABB 候选索引](mesh-visibility-index.md)，此显式路径默认调用 `prepare_opaque_scene(..., execution_mode='indexed')`。JSON 白名单没有扩展，不接受 `execution_mode / index_budget`；低层 Python 可使用 `execution_mode='brute_force'` 独立枚举对照，或以只可降低的 `VisibilityIndexBudget` 限制索引成本。索引预算耗尽直接拒绝，无 fallback。未选择 local_depth 的 centroid 准备/发射路径不使用此索引。

默认值与独立 Visibility API 一致：edge_mode=features、edge_color=344B58、edge_width=0.6、sharp_angle_degrees=30、无 depth_clip。只接受正交相机、不透明RGB以及原独立接口支持的凸平面曲面；透视、透明/渐变层填充、正面积近共面歧义和同层自交仍拒绝。`seam_width` 在此模式中必须缺省或为0，不能把 centroid 的同色接缝描边隐式叠加到真实切分边上。

页面累计均匀 scale 作用于相机投影大小、origin 和 edge_width，平移只作用于投影origin。depth_clip、depth容差、顶点和法向保留模型/相机单位；overlay_grid_px、min_feature_px 和面积容差保持明确的页面单位，不随模型缩放。父组变换和根layout第二次prepare重新求值，不修改已有payload或原始JSON。

tolerance允许且仅允许 VisibilityTolerance 的 depth、area_px2、normal、min_feature_px、overlay_grid_px；正数及网格/特征关系沿用原内核检查。budget允许 VisibilityBudget 的 max_layers、max_faces、max_vertices、max_indices、max_face_vertices、max_pair_tests、max_collision_tests、max_edge_face_tests、max_work_vertices、max_output_vertices、max_shapes、max_path_commands。每项为正整数且只能降低独立接口默认上限，原 mesh_scene 的输入层/顶点/面预算在处理前仍检查；最终可见性预算进一步受 mesh_scene 和编译器的 shape/path 全局预算限制。配对等工作计数是每网格场景有界计数，整个 Scene IR 的节点/形状/路径预算仍由编译器合计。

索引筛选前全量预扣原面配对、同层 triangle 配对及每条实际处理源边的非 incident 面逻辑成本，不因候选稀疏放宽旧预算。新增执行统计只位于完整可见性 record 的 `/statistics/execution`，包含稳定策略、预算和计数；同一运行时的 prepare/重放/比较核验包括该字段。已有 runtime 指纹会使旧计划和 bundle 过期，须按原迁移或重生成流程处理。

新增冻结 `PreparedOpaqueMeshScene(PreparedOpaqueScene)` 是已知的内置包装类型，保存 processing_reports、规范化 visibility_options_json 和最终 page_transform。`scene_evidence()` 返回已求值选项、完整 PreparedOpaqueScene.record() 和处理报告。证据在prepare时检查为有限JSON并限制16MB；原始source JSON仍受现有2MB上限。比较适配器另将原始/求值模型/处理后模型/可见输出分开，详见 [scene-diff-mesh](scene-diff-mesh.md)。标准 `.scene.json` 保留原source与参数；需要完整证据时保存 scene_evidence 或比较快照，不能把PPT内的小型身份元数据当作完整模型存储。

注册适配器仅按精确内置payload类型分派：原 PreparedMeshScene、PreparedProcessedMeshScene 继续发射centroid；PreparedOpaqueMeshScene 发射完整opaque组，未知子类拒绝。一个mesh节点仍只形成一个顶层语义组，编译器写入唯一的 scene_id/scene_type/source_sha256/用户metadata，覆盖内层临时组摘要；子面、边和切分标记的角色及来源元数据保留。详细深度/处理证据在侧车，不重复塞入根对象。

成本按实际发射计数：可见源面填充（每源面一个含洞/岛复合路径）+非空可见源边路径+生成切分/裁剪标记+外组。被完全遮住的投影面保留在证据中，不占填充对象或路径预算。path_commands同样按实际M/L/Z命令合计，绘制失败回滚只移除本节点的新对象。

`examples/scenes/mesh-opaque-visibility.json` 包含交叉平面的局部顺序反转，以及清理/合并后被三个真实遮挡物切出双孔/双岛的后板。均为解析概念表面，不暗示物理并集或实验结果。

```bash
"$SKILL_GEOMETRY_PYTHON" -B examples/build_scene_mesh_visibility.py --out-dir <新目录> --grid 81
```

生成器提供 opaque/centroid 各两参数变体共四个PPTX，保留标准场景侧车、完整比较/可见性证据、参数差分、独立世界射线核验、逐文件审计和成本。worker 初交接的 not run 为当时状态；[第四轮实机证据](../assets/validation/round4-mesh-scene-macos-20261203.json) 已记录这四个变体在 PowerPoint 16.115.2 的显示、视检和保存重开，以及代表性根组和叶路径编辑。

[第五轮索引证据](../assets/validation/round5-mesh-index-macos-20261203.json) 另覆盖 sparse-96、ribbons-6x6、apertures-dense 三个 indexed 页面的渲染、视检与保存重开，以及 sparse-96 根组移动和 apertures-dense 后板叶路径移动/改色。这是索引独立入口的实机范围，不能替代其他 Scene IR 场景的逐例验收。所测稀疏案例候选扫描明显减少，密集交叠无稳定耗时收益且可能更慢；具体测量和预算见索引文档。原独立接口关于量化微缝、数值容差、有限描边宽度、透视/透明和非精确谓词的边界完全沿用。

### 审定参考图：多个部件在同一相机下相互遮挡

每个部件各自设置 local_depth 只解决该部件内部的遮挡。两个交错构件在左边 A 在前、右边 B 在前时，互换两个普通 PPT 组的先后顺序无法解决。若你已掌握各自的三维顶点/面、确知它们属于同一世界坐标和同一正交相机，可以在**参考重建计划顶层**加一条：

    "shared_opaque_depth":{"group":"Depth assembly","output":"editable_visible_faces"}

scene_ir 中保留名为 Depth assembly 的原生根组；其两个或更多直接子对象仍是已有的 mesh_scene。每个子对象显式给出 layers（每层 name/vertices/faces，fill 可在层上声明，也可按原 Scene 规则从成员、组或场景继承明确的纯 RGB）、相同 camera、光照/环境光/剔除策略、共同预算，opaque_visibility 为 mode:local_depth、edge_mode:none；不给缝线（seam_width:0），不引入新材质。审计中会注明每层基色来自哪一级；没有声明颜色时不猜。其他固定页面对象仍按原顺序绘制。把审定计划和参考 PNG 一起交给自然语言复刻入口。未声明时仍按普通组工作，不从图片假设共享相机或正确的三维交叉。

构建时所有这些原始面仅送入一次共同的原生遮挡计算，然后按原部件名分组。一个可见源面的名称仍为「部件 / 层 / face 原索引」；层名在不同部件间可重复。可指定确切页及形状名修改该可见面的填充，不会改其他面或前方夹片。真正完全挡住的面/部件不伪造为透明 PPT 对象；完整几何与输入指纹保存在 shared-depth.reviewed-plan.json，审计的源层、源面及可见归属见 shared-depth.audit.json。变动摄像机、三维位置或要露出原隐藏面时，改原计划并重新计算，不要把已裁去的二维面当成实体模型拖开。本路线不接受透视、半透明、不同相机/光照、带处理阶段或独立变换的网格、共享表面的描边重画以及依赖帧变化的布局/连接符；无法消解的共面重叠或超预算时不生成替代稿。边缘仍须结合实际渲染复核。
