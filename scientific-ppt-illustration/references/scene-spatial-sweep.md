# 空间变径扫掠的显式 Scene IR 适配

`scene_spatial_sweep.py` 只把既有 `spatial_sweep_surface` 公共 API 接到现有 Scene IR，不改变其几何域、默认 registry、compiler 或世界前进检查。调用者显式注册：

两幅 Scene 基准已在同一源码下实际 PowerPoint 渲染、保存和独立重开，代表性根组/原生文字编辑另存副本。[实机范围](../assets/validation/round13-integration.json)与[原生组合图](../assets/gallery/round13/scene-spatial/scene-spatial-1.pptx)可直接查看；手工移动单源后不自动重路由。

```python
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_spatial_sweep import register_spatial_sweep_scene

registry = register_spatial_sweep_scene(default_registry(), PreparedGeometry)
compiled = SceneCompiler(registry=registry).compile(scene)
compiled.canvas.save('/absolute/new/diagram.pptx')
```

可选 `kind='spatial_sweep'` 与 `budget=SpatialSweepBudget(...)` 由可信 Python 调用者给定。JSON 不能导入代码、重写预算或注册默认类型。注册返回原 registry，保留现有 duplicate/reserved-kind 拒绝规则。

## 几何字段和数值求值

```json
{
  "id": "Feed",
  "type": "spatial_sweep",
  "geometry": {
    "sweep": {
      "cubics": [[[ -4, 0, 0 ], [ -1.3, 0.6, 0.2 ], [ 1.3, -0.3, 0.9 ], [ 4, 0, 0.6 ]]],
      "radii": [[ "0.45*radius_factor", "0.55*radius_factor", "0.4*radius_factor", "0.5*radius_factor" ]],
      "initial_normal": [0, 1, 0]
    },
    "camera": {"azimuth": 25, "elevation": -15, "origin": [240, 150], "scale": "view_scale"},
    "appearance": {"base_rgb": "82A7BA", "light": ["light_x", "light_y", "light_z"], "ambient": "ambient"}
  }
}
```

顶层严格只接受必需 `sweep/camera` 和可选 `appearance/tolerance`。所有记录均有明确白名单；cubic/radius 数量1–6且一一对应，每 cubic 四个三维控制点、每半径四个 Bernstein 控制量；字符串算术由既有 `context.numeric` 求值。bool、错误维数、未知字段、无限迭代器或缺失记录在 prepare 阶段拒绝，不进入 Canvas。

三维控制点、半径、初始 normal、世界 light、ambient、相机角度/scale/origin、容差都支持既有有限参数算术。RGB 与 projection 是字面声明，不作为数值表达式。Camera 的公共字段保持白名单；内核继续拒绝 perspective。不存在隐式拟合、半径转换、世界坐标旋转或无序点修复。

Scene 已有正 uniform scale/translation 经过嵌套组合，只作用于：

```
camera.origin = context.point(local_origin_x, local_origin_y)
camera.scale  = local_camera_scale * context.scale
```

源控制点、科学半径、世界 normal 与世界 light 保留模型单位。Camera view/light 的相对关系不会因页面排版缩放改变。rotation/shear/reflection/matrix/非 uniform 或非正 scale 没有添加协议，按现有 compiler 规则拒绝。容差和内部覆盖宽度保持最终页面 px，适配器不会随 group scale 再乘一次。

`appearance` 拥有材质 RGB/世界光；Scene 通用 fill/stroke 不重涂冻结的照明字段，也不增加描边或层。显式 native line cap/join/miter 和 native3d 继续服从现有 compiler 对 adapter 的拒绝规则。

## payload、锚点与成本

`PreparedGeometry` payload 是既有冻结 `SpatialSweepPlan`，不再包装或反解。返回值准确使用：

- `bounds = plan.bounds`，为最终页面的实际控制框；
- `path_commands = plan.cost.commands`；
- `shape_count = plan.cost.shapes`，含 adapter 自己的语义组与全部后代。

注册预算与 `context.max_shapes/max_path_commands` 取较小值，然后把完整预算交给原准备器；Scene 再累计多个对象、外层 groups 和连接路径。Scene 的 geometry 不能覆盖 `max_*`。超预算在构造 Canvas 前拒绝。

真实世界端截面中心的 page `start/end` 留在 `plan.anchors`，可通过 `SceneCompiler.prepare()` 的 payload 取得。现有 Scene layout 的九种 anchors 仍是 declared bounds anchors，未把它们冒充端截面锚点。根 layout 指向嵌套扫掠的 bbox anchor 时，compiler 的第二次 prepare 以新 camera origin 完整重建；科学源与光保留，端点随同平移。

emit 直接调用原 `emit_spatial_sweep`。全部 deterministic source replay、伪造计划/成本拒绝、第一次 Canvas 调用前验证，以及异常或静默突变时对既有 slide XML/原 node identity/order 的恢复，都沿用已接受内核。适配器不新增文件系统、Office 或外部关系事务。

## 全部经过 SceneCompiler 的双源图

```bash
cd scientific-ppt-illustration
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_scene_spatial_sweep_benchmark.py --out-dir /absolute/new/scene-spatial
```

输出两个参数变体的 `scene-spatial-1/2.pptx`、原始表达式与 compiled mapping 的 `.scene.json`、保存后 oracle 和 manifest。两条非平面变径实心 conduit 复用同一内核；`Apparatus/Conduits` 有真实嵌套，根标签以 bbox layout 绑定到内部 `Feed/Product`。新图面的 render/edit/save-reopen 在工作会话均为 `not run`。

`Endpoint transfer` 是表示两体之间耦合的显式原生 cubic shaft 与独立三角 head，不表示融合接头、管壁或测得流量。它们作为普通 `path` 节点一起编译，没有在 SceneCompiler 之后调用 Canvas 补画。连接端点与控制方向来自相同字面源端点/相机角度的投影；重复投影折入现有参数 DAG，以满足有限 AST/长度预算。`page_scale/view_scale/radius_factor/receiver_x` 改变时，表达式同步更新连接与源。示例固定世界端点和相机角度；若改这些字面几何或角度，需要重新调用 `make_scene` 构建投影表达式，不宣称新增了通用 cross-node endpoint-binding 协议。

保存后检查实际 OOXML 的 link 起点、终点、head tip 与两个科学端锚点；另检查端切向、全部 shape/path aggregate cost、单源内核 oracle、标签框/主体及标签框/link ink 相交。只有源/目标各18px的明确 attachment disk 允许 link 进入主体；其外的主体/link 面积交必须为零。文字检查用真实原生 textbox frame，未将 FreeType 或 XML 当作 PowerPoint 字形校准。

已有目录或悬空 symlink 拒绝；先在任务 staging 生成和验证，再独占创建目标目录并逐文件 hardlink，极端发布失败可保留部分目录供检查。只清理本任务 staging。manifest 同时记录四个新文件和实际导入内核的绝对路径/SHA，因此可以只读预加载主会话 integration 内核验证兼容，而不复制或修改它。

主会话串行实机建议：看两幅图的曲率、半径、端面/连接含义与分区色差；移动 `Apparatus`，独立改色 `Feed / side-field-*` 或 `Product / end-cap-*`，保存并独立重开。手动在 PowerPoint 移动单源不会重新计算显式 link，这与源参数重编译分开验收。几何、透明、自遮挡和原生渐变的边界继续以 [空间扫掠合同](spatial-sweep-surfaces.md)及主会话最新内核修复为准。
