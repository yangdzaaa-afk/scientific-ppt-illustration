# 非平面连续变径圆截面扫掠

`scripts/spatial_sweep_surface.py` 新增明确 opt-in 的三维源与连续原生路径准备器；旧 `sweep_geometry.py`、`curved_sweep.py`、颜色场、mesh visibility、Canvas 和 Scene 默认注册均未修改。

[R13 实机记录](../assets/validation/round13-integration.json)覆盖同一集成源码的四幅 A/B、两幅 Scene 图及代表性原生移动/渐变/端盖/文字编辑；[公开导线图](../assets/gallery/round13/spatial/lead-2.pptx)保留实际可见的颜色域差异，不能称为无缝着色。编辑探针解组限制和未做控制点/自动重算均单独记录。

```python
from spatial_sweep_surface import (SpatialSweep, prepare_spatial_sweep,
    emit_spatial_sweep, bishop_frame, SweepAppearance)
from spatial_geometry import Camera

source = SpatialSweep(
    (((-4,0,0),(-1.3,.6,.2),(1.3,-.3,.9),(4,0,.6)),),
    ((.45,.55,.4,.5),),  # positive cubic Bernstein radius controls
)
camera = Camera(azimuth=25, elevation=-15, origin=(820,285), scale=43)
plan = prepare_spatial_sweep(source, camera,
    appearance=SweepAppearance('82A7BA', (-.4,.7,1), .5))
component = emit_spatial_sweep(canvas, 'Spatial feed', plan)
frame = bishop_frame(source, 0, .5)
```

世界 Y、共同 Camera、90 logical px/in 沿用既有空间库。半径是概念模型长度，`Camera.scale` 映射到最终页面 px。源有 1–6 段三维 cubic 中心线与一一对应的正 cubic Bernstein 半径；每段四个控制量，正控制量提供整段半径正的充分条件。源不是二维曲线加外部旋转，也没有把离散 Mesh 增密当作连续曲面。

中心线与半径使用完整参数 C1 接点，不自动重参数化、补桥或把 G1 当 C1。若中心线曲率在接点跳变，半径导数必须为零；非零半径导数时要求曲率向量连续，以免隐含一个真实的表面法向折痕。允许零曲率及普通拐点，不使用需要除以曲率的 Frenet 标架。

## 标架与真实变径法向

`bishop_frame` 解 rotation-minimizing / Bishop 方程 `dN/dt = -(dT/dt · N)T`，`B=T×N`。初始 normal 投影到第一切向的法平面，平行时拒绝；不隐式挑另一根世界轴。固定 RK4 每段128步，查询点从其前一个固定节点再执行有界的部分步，每步重投影和归一化。prepare 另外比较128/256步的有限测量，默认上限 `1e-6`。独立 oracle 用 DOP853 的自适应积分验证，方法和步进不同。

圆截面的几何与 frame 的旋转 gauge 无关。设弧长切向 `T`、曲率向量 `κ=dT/ds`、法平面单位径向 `u=N cosθ+B sinθ`，则：

```
X = C + r u
dX/ds = (1-r κ·u) T + (dr/ds) u
dX/dθ = r (-N sinθ+B cosθ)
normal = normalize((1-r κ·u)u - (dr/ds)T)
```

因此变径侧面法向通常有轴向分量，不能继续使用恒径的径向法向。实现逐截面求解真实 `normal·view=0` 的两支剪影。公开 `surface_point(source,camera,segment,t,fraction)` 的 fraction 为 `[-1,1]`，两端对应这两支根，0为可见角域的中间值；返回 world 点、真实单位法向与 page 点。圆周前域由两支稳定根限制。所有颜色都消费同一世界法向与显式世界光。

## 可交付的有限几何域

- 开放实心圆截面，正交不透明，连续正半径；没有空心壁厚、透视、透明或任意截面。
- 每段导数 Bernstein 凸包须沿整个源 chord 严格前进（每个控制导数的世界 chord 分量须大于 `1e-7`）；投影导数也须沿 screen chord 前进，并保留至少 `.25` 的方向余量。世界 chord 条件独立检查，不能被坐标区间给出的正速度下界代替。回头、闭环、近反向导数、近端视、折叠或不能证明该充分条件的合法曲线也会拒绝。
- de Casteljau 有界递归从导数/二阶导数凸包建立 `r|κ| <= .25` 与 `|dr/ds| <= .12` 的保守上界；最多深度12，失败拒绝。投影半径 `[2,1000]px`。
- 端盘为切向正交的真实实心圆截面，投影为椭圆。仅正面端盘绘制在侧面之后；精确侧视端盘省略，非零但轴向投影 `<.025` 拒绝。没有球形封头或假内孔。
- 只承诺受限、无非局部重叠的前面域。使用固定每段65个中心样点的远程分离筛查、实际原生前面轮廓和分区的简单性/并集检查；没有任意自遮挡求解。世界/屏幕导数锥与有限检查不升级为样点间的全局注入性证明。

## 连续原生轮廓、共同颜色场与成本

剪影一般不是 cubic。每个有界区间拟合三维源剪影的 Hermite cubic，端导数由固定五点差分计算；相切截面处采用端切向，避免四点插值的端斜率偏差。每区间另以15个非控制内点测量误差。环截面使用每段最多 π/8 的 conic cubic。`contour_px=.06` 是有限测量目标，非全域 Hausdorff 证明。

侧面先绘制一个完整不透明连续原生轮廓，再绘制有限沿程颜色场；不是三角面片或圆周细面条。场从同一世界法向/光/基色构建17个共享横向 ramp 站点，横向位置由该区间两支剪影的有限 minimax station 拟合。既有 `native_color_field.compile_field` 将同一 affine 场及 ramp 编码到每个 native fill frame。局部 affine 只近似二维 Lambert 示意色，不是 PBR 或 Office shader。默认 `color_rgb=14`、`seam_rgb=10`，在沿程/圆周与保存后另一组密集点上分别记录；它们不是 PowerPoint 像素误差界。

全部源点和控制点映射到全局页面10-EMU格点。prepare 对每条最终原生 cubic 进行96点的额外简单性筛查，再以 `.003px` 自适应 flatten 检查前面/分区/内部覆盖；这是有限原生拓扑检查，未作精确曲线交叉认证。小于格点的通道塌缩可被拒绝，不做 make-valid、填洞、扩大容差或丢片修复。独立解码的高密检查可能因接触点的浮点舍入产生数值微环，相关失败不会被描述成已证明的解析源自交。

相邻区间的共同截面下方增加一个有限内部 undercoat，消费左侧 owner 的同一 affine 场/ramp，并按新 frame 重编译。覆盖仅在相邻区间 union 内、距原侧轮廓至少 `.024px`；外轮廓、端面与源半径不扩张。没有加描边遮缝；字段界面本身的有限色差仍披露。实机 AA 接缝是否可见仍须 PowerPoint PNG 判定。

固定上限可由调用者降低：48颜色区、100含组 shapes、12000路径命令、3300 gradient stops、800000声明 work units。work 包含 fit/query 样本、几何点、配对容量和固定 RK4 stages；不是实际 FLOP 总数，每个剪影查询还有固定90次二分迭代。prepare/emit 完整重放开销另存，不将缓存后的时间当作所有输入的性能保证。预算、源、相机、光、误差目标、层、成本与证据全部冻结并参与 SHA；`record()` 返回副本。

`emit` 在第一次 Canvas 调用前重准备并精确核对全部字段；重复片区、伪造成本、改过源/光/路径/stop 或 evidence 均拒绝。发射成功只追加一个语义组；异常或静默修改旧内容时，递归恢复原 node 的 tag/attrs/raw text/tail/children identity/order，保留既有嵌套叶句柄。这只保护本发射器的 slide XML，不宣称文件系统或 Office 事务。

## 四页同源 A/B 与独立验收

```bash
cd scientific-ppt-illustration
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_spatial_sweep_benchmark.py --out-dir /absolute/new/spatial-sweep-geometry
/Users/yangz/Python/venvs/office/bin/python -B examples/build_spatial_sweep_benchmark.py --out-dir /absolute/new/spatial-sweep-office
/Users/yangz/Python/environments/main-py312/bin/python -B examples/build_spatial_sweep_benchmark.py --out-dir /absolute/new/spatial-sweep-main
```

两类源为非平面变径输送线和双段变截面电极引线，各两个姿态，白/彩背景。A 用独立参考源24×20每段的 Mesh / 原生 flat Lambert 面，关闭 seam outline；B用本准备器。两者 centerline/radius/camera/light/base/ambient/background/scale 完全相同，仅水平平移；不通过换光或加大 B 掩盖失败。画幅和文本保留，根组为 `B spatial sweep`，`side-field-*` 与可见 `start-cap-*`/`end-cap-*` 可单独编辑。

独立 oracle 从原始 cubic 的 power basis 与自适应 DOP853 frame 建源，用实际参数切向叉积得法向，另用真实源三角形的屏幕重心深度做射线归属；96×96每段密集参考网格与最终 OOXML 路径/angle/stops/grid/身份/命令计数比对。额外改变 native path/color/身份的负例必须检出。保存审计与 Python Presentation 只读重开不等于 PowerPoint 实机通过。

高密三角形投影 union、以及 native 端盘与侧面 union，在 double overlay 中可能产生极小孔缝或狭长连外裂缝。报告完整 union 边界 Hausdorff、孔数/总面积、面积对称差，另用双向“外边界密集样点到另一填充集合”的距离测量可见外轮廓。后者没有修复、填洞、buffer 或删除任何区域，也不冒充全边界 Hausdorff；射线在 `.15px` 外边界 guard 外独立比较实际侧面/端盘归属。不能把内部微缝造成的大边界距离解释为等量的外轮廓位移。

输出目录必须新建，已有目录和悬空 symlink 均拒绝。源码哈希在生成前后核对，所有文件先在本任务 staging 准备，发布目录独占创建并逐文件 exclusive hardlink；极端发布失败可保留部分目录供检查，不宣称多文件原子事务。只清理已知本任务 staging，不递归清理最终目录或并发用户文件。

主会话须串行渲染四页、查看同源曲率/半径/端面遮挡/渐变边界与接缝，移动根组、独立移动或改色 field/cap 叶，再保存独立副本和重开。工作会话所有 `PowerPoint render/edit/save-reopen` 均为 `not run`。SceneIR adapter、一般自交、任意 PL/闭合 sweep、透明介质、通用 UV 和外部场景 CSG 均不在本轮范围。

实现复用关系参见 [原平面恒径合同](curved-sweep.md)、[内部颜色场](curved-color-fields.md)、[离散运输标架](sweep-geometry.md)和 [共同颜色场编码](shared-color-fields.md)。本模块读取旧 `SweepAppearance/SweepLayer/SweepCost` 及 `_encode_lattice`；其源码 SHA 与其他只读依赖一起纳入 benchmark，未修改旧默认行为。
