# 连续弯曲圆截面扫掠

`curved_sweep.py` 将实际 cubic 中心线的圆管表面投影为连续原生路径。它不调用旧 `sweep_tube()` 来构造 B；旧 Mesh 渲染器仅用于 A 对照。所有位置、端面、法向、剪影、锚点和颜色都消费同一套源参数。

```python
from curved_sweep import CurvedSweep, prepare_curved_sweep, emit_curved_sweep
from spatial_geometry import Camera

source = CurvedSweep((((-4, 0), (-2, 2), (2, -2), (4, 0)),), radius=.32)
camera = Camera(azimuth=25, elevation=8, origin=(870, 300), scale=48)
plan = prepare_curved_sweep(source, camera)
component = emit_curved_sweep(canvas, 'Transport bend', plan)
contour, bounds, anchors = plan.contour, plan.bounds, dict(plan.anchors)
```

世界坐标是调用者的示意模型单位；`Camera.scale` 将一模型单位映射为逻辑 px，Canvas 为 90 px/in。`plane_origin`、`plane_u`、`plane_v` 明确给出平面嵌入，u/v 必须单位且正交。负向轴可以表达反射，源法向、视向投影与端面照明一起重算，不在 PPT 中后加未核验的 flip。world Y 和共同 Camera 沿用 `spatial_geometry`；默认中心线位于 world XY 平面，Z=0。不推断实测长度、导电性、流速、变形或管壁厚度。

一个源包含 1–8 段 cubic，每段四个二维控制点；相邻位置与完整参数导数必须连续（C1），不接受仅 G1 的尖接。位置容差为 `1e-9` 模型单位；两侧非零导数的向量差不超过较大模长的 `1e-10`，单位切向差也不超过 `1e-10`。该相对检查避免低导数处把明显方向/速度跳变当作 C1，不做隐式 bridge 或重参数化。恒半径正圆截面位于切向 T 的正交平面；设平面 binormal 为 B、平面横法向为 N，管面为 `X=C+r*(N*cos(theta)+B*sin(theta))`。在局部未折叠条件下其法向即径向 n，侧剪影满足 `n·V=0`，故 `e=normalize(T×V)` 给出两支 `C±r*e`。前半环使用 `f=normalize(V-T*(T·V))`，`n=e*sin(phi)+f*cos(phi)`，phi 在 ±π/2 内。端面是法向 ±T 的完整圆盘；只有朝向相机的端盘在侧面后绘制。它们不是球形封头，也不是空心管口。

剪影曲线一般不是 cubic。实现用端点及解析导数构造 Hermite cubic，在同一自适应区间的七个内点测量误差；圆环用每段 π/8 的 conic cubic。默认 `contour_px=.08` 是有限测量目标，不是全域 Hausdorff 证明。`plan.contour` 为未着色的连续侧面轮廓，`bounds` 是所有实际路径控制点的保守页面框，`anchors` 为端点的页面位置。

## 有界几何与拒绝

- 只接受开放、全局 chord 方向上严格前进的平面链；每段 derivative 控制点必须沿 chord 正向。闭合回路、回头、零切向和不能满足该充分条件的曲线会拒绝，即使其中某些曲线本来可绘制。
- 通过 de Casteljau 递归，使用导数凸包的正速度下界和一阶/二阶导数控制点叉积上界，保守核验 `r*abs(kappa)<=.35`。这是局部曲率正则性界；不是全局可见性证明。递归深度最多12，无法核验就拒绝。
- 只支持共同正交 Camera；`abs(V·B)>=.80`，投影半径为 `[2,2000]` px。视线接近平面、透视、非零但端盘轴向分量小于 `.025` 的近侧边退化会拒绝；精确边视的零面积端盘省略。
- 最终侧面边界作有限采样相交检查；非局部中心样点的投影弧距大于四倍半径、距离却小于直径及余量时拒绝。这是明确的保守样本筛查，不是任意三维自遮挡检测器。没有检测或保证所有样点之间的全局注入性，不扩大到复杂重叠/透明/闭合管。

## 原生表达、着色与成本

输出一个连续不透明侧面底层、有限个纵向渐变片区，以及零至两个可见端盘，最后语义分组。各片区的两侧都是同一解析剪影的 cubic，端边是共同圆环；无三角面堆积、厚描边或额外白色光斑。所有路径、相邻共同圆环控制点均量化到同一个页面 10-EMU 格点，避免各局部 viewport 把同一点量成不同位置。共享格点和颜色差分别验收；不宣称 PowerPoint 的抗锯齿像素完全无缝。

`SweepAppearance(base_rgb, light, ambient)` 提供明确世界光向与不透明 RGB。每个有限区间的中间截面法向给出 `ambient+(1-ambient)*max(0,n·L)` 的 RGB ramp，并由既有 `native_color_field` 编码为局部 affine 场。曲线横向距离的二维 affine 近似只能在有限区间中使用；prepare 在沿程及圆周样本上检查颜色误差并细分。默认 `color_rgb=14`、`seam_rgb=10` 是 encoded-RGB 有限测量目标，既不是精确 Lambert 场也不是实机像素界、PBR 或物理材料。第一次独立保存检查曾捕获原较疏网格未发现的 18.80 RGB 误差及 15.83 边界差；本版加密生产采样，并由另一组独立样本复核，未放宽声明目标/预算。

默认预算为 `SweepBudget(max_patches=64,max_shapes=70,max_commands=4000,max_stops=2200,max_work=200000)`。成本包括语义组、每条 M/C/Z、真实 gs stop、实际片区数和声明工作单位。工作数为正则性访问、轮廓/颜色/接口样本与自交候选容量，不是 FLOP 或耗时。细分、颜色、命令、stop 或工作预算不能满足时拒绝，不静默提高预算。数据/相机/光/tolerance/budget/layers/cost/evidence 均冻结；`record()` 深拷贝、SHA 可重算。`emit` 在第一次 Canvas 写入前按源完整重准备，不接受改过 layer/cost 的计划。

发射成功保留旧 Canvas 元素和递归子节点的 identity、XML 和层序。若 path/group 中途失败或修改了旧节点，恢复原元素及原顺序，不用 clone 替换已有叶句柄。这是本发射器的局部保护，未宣称通用文件事务。直接 Canvas 保存与基准文件输出默认新路径；基准 staging 的任一失败或源 hash 变化都不会留下最终目录。

## opt-in Scene 与 Mesh 入口

```python
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_curved_sweep import register_curved_sweep_scene
registry = register_curved_sweep_scene(default_registry(), PreparedGeometry)
compiled = SceneCompiler(registry=registry).compile(scene)
```

调用者显式注册 `curved_sweep`；geometry 包含 `sweep`、`camera`、可选 `appearance/tolerance`。数值支持已有参数表达。组的页面 uniform scale/translation 作用于 camera origin/scale；world radius、plane 和光向仍为同一科学源。未知字段拒绝，不改共享 compiler/default registry/schema。额外预算可由注册函数传入，不为每对象动态放大。

`examples/curved_sweep_cases.py::source_mesh(sweep, longitudinal=24, radial=12)` 公开同源离散 Mesh，可交主会话的平面接收域投影阴影工具。控制点、plane embedding、radius 的模型单位与连续源完全相同；函数返回普通 `spatial_geometry.Mesh`，端面为三角扇。其 cubic 导数来自独立 Bernstein 算式；不是连续包络的严格等价模型，不附全域离散误差界。benchmark 同时保存 Mesh JSON、Camera/Light 及来源参数，便于复用，无需把阴影引入本模块。

## 六页对照与验收

```bash
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_curved_sweep_benchmark.py --out-dir /absolute/new/curved-sweep-geometry
/Users/yangz/Python/venvs/office/bin/python -B examples/build_curved_sweep_benchmark.py --out-dir /absolute/new/curved-sweep-office
```

输出六个单页：输送弯管、柔性导线弯头、双段弯纤维，各两个视角/半径配置。每页 A 为旧原生 flat Lambert Mesh（不加 seam outline），B 为新连续路径，同一 cubic/半径/视向/光向/RGB/背景/尺寸，只水平平移。页内输入/输出、方向箭头和参数文字均在主体外，保存后检查实际文字框与主体控制框净空。真实图面若有渐变分区带界或端面跳变，必须如实保留；原生/数值检查不等于视觉通过。

独立 oracle 从最终 ZIP 读取 XML、解码完整路径及实际原生角度/stop，按另一组沿程/圆周点比较原始 cubic 的 silhouette、单位法向与径向端圆残差；核验实际对象/命令/stop成本。它没有调用生产 `_frame/_side_curve/_ring/_fill`。独立颜色/接缝网格另留2.5 RGB有限测量容差，用于探测采样间差异，不升级为一般误差界。所有 worker 的 PowerPoint render/edit 状态为 `not run`。

主会话实机需查看六页是否保持连续曲边、圆截面体积与正确可见端盘，逐一检查弯曲处的渐变片区接缝与色带；在独立副本移动命名 `*-continuous` 根组并单叶改色，保存后独立重开。Mesh 对照不能代表 B 的实机显示。

R11 主会话预验收的真实 PowerPoint `transport-1` 和 `fiber-1` PNG 已只读查看：B 的整体曲边及主体明暗比 Mesh 连续，但底部仍能看到细小分区亮缝。因此共享整数控制点和上述有限颜色差检查没有取得“实机无缝”资格。低导数接点的 C1 修复只加强源几何校验，不会修掉该渲染现象；它也不提高片区预算或添加描边盖缝。保留这些失败外观供下一项有界着色/栅格边界研究。

最终主会话验收已覆盖六幅 A/B 页的 PowerPoint 16.115.2 渲染、实际图面查看、保存与独立重开，并完成根组移动和渐变叶移动/stop 改色两项编辑探针。[最终证据](../assets/validation/round11-curved.json)将通过范围与上述亮缝残余一并记录；工作会话原始 manifest 的 `not run` 是当时的状态。[公开图册](figure-gallery.md)中的预览来自实际 PowerPoint。

## 方法与格式来源

2026-12-04 经 Firecrawl 读取：

- [Wolfram MathWorld — Tube](https://mathworld.wolfram.com/Tube.html)：固定半径圆截面位于曲线正交平面，球族包络条件及大半径自交限制。本实现以平面正交框架跨越零曲率点，不要求 Frenet 曲率始终非零。
- [Anti-Grain Geometry — Adaptive Subdivision of Bézier Curves](https://agg.sourceforge.net/antigrain.com/research/adaptive_bezier/)：自适应分裂、距离与切向误差、尖点/均匀采样局限；本实现自己的 Hermite 包络拟合只承诺测量目标。
- [Microsoft — CubicBezierCurveTo](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.cubicbeziercurveto?view=openxml-3.0.1)：`a:cubicBezTo` 的两个控制点及终点、路径坐标域。格式可表达性不证明 PowerPoint 当前版本的渐变或抗锯齿外观。

透视、空间扭曲中心线、变半径、闭合环、自遮挡求解、空心壁厚、透明与真实材质不在该合同中。后续最有价值的是基于六页实际 PNG 评价纵向分区的编辑成本和色带，再研究可复用的连续着色表达；不能仅增加片区数量宣称成熟。
