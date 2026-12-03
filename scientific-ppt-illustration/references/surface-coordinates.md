# 解析面参数坐标与原生附着点

`scripts/surface_coordinates.py` 为调用者已经声明的解析几何提供 `(u,v) → world point / normal / tangent frame / fixed-camera projection`。
它复用现有 `GeometryFrame`、`RadiusTube`、`BentRibbon`、`ObliqueTube` 的严格源对象，不修改任何旧模块、
Scene registry 或编译器。坐标是调用者定义的示意点；模块不推断真实原子、受体、晶格或实验吸附坐标。
没有 Mesh UV unwrap、一般曲面重建、自动遮挡或 PowerPoint live reflow。

```python
from spatial_geometry import Camera
from smooth_surface import RadiusTube
from surface_coordinates import SurfaceMap, CoordinatePose, CoordinateBudget

mapping = SurfaceMap(
    RadiusTube(8, (.8, 1.1, .6, .9)),
    Camera(azimuth=0, elevation=0, origin=(600, 325), scale=70),
)
site = mapping.evaluate(.4, .75)
point, normal = site.world, site.normal
x, y = site.projected
canvas.ellipse('Site', x-4, y-4, 8, 8, 'E3A558')
inverse = mapping.inverse_world(point)  # declared surface only; no nearest fit
```

## 参数域及源几何对应

非周期轴均为闭区间 `[0,1]`，布尔值、非有限数值和域外值拒绝。周期轴默认仅接受 `[0,1]`，
其中 `1` 是 `0` 的别名，返回规范参数 `0`；设置 `wrap=True` 后才能把该轴的有限域外值按模 1 折回。
wrap 输入绝对值限于 `1e6`；非周期轴不会 wrap。没有自动裁掉后半球或背面。

| 源几何 | 参数定义（pose 前） | 周期与边界 |
| --- | --- | --- |
| `GeometryFrame('plane')` | `x=w(u−.5), y=h(v−.5), z=0`，再按源 roll/center 变换 | 两个轴均非周期；四边均属于面 |
| `GeometryFrame('cylinder_side')` | `θ=π(u−.5)`；`x=(w/2)sinθ, y=h(v−.5), z=(w/2)cosθ`，再 roll/center | 仅源前半圆柱侧带；`u=0/1` 是投影剪影，不是周期 seam；没有端盖 |
| `GeometryFrame('sphere')` | `θ=2π(u−.5), φ=π(v−.5)`；`p=(r sinθ cosφ, r sinφ, r cosθ cosφ)`，再 roll/center | `u` 周期，seam 在后向经线；`v=0/1` 为两极；完整数学球面包含背面 |
| `RadiusTube` | `u` 为源轴向 t；`θ=π(v−.5)`；`p=center+(L(u−.5),r(u)sinθ,r(u)cosθ)` | 前半圆周角坐标；对应旧 `source.point(u, sinθ)`，不是旧横截面参数的线性映射；不含端盘 |
| `BentRibbon` | `p=C(u)+(0,width(v−.5),0)` | 对应旧 `source.point(u,2v−1)`；四个边界均保留；源 X 导数的 Bernstein 控制量必须严格为正 |
| `ObliqueTube` | `θ=2πv`；`p=center+(L(u−.5),r(u)cosθ,r(u)sinθ)` | `v` 周期，seam 在 `+Y` 母线；完整侧面包含背面；端环属于侧面，端盖内部没有 UV |

所有法线都是源几何的外向法线；薄带使用 `(-C′z,0,C′x)` 的单位向量。
RadiusTube 的法线是 `unit(-r′(u)/L,sinθ,cosθ)`；ObliqueTube 则是
`unit(-slope,cosθ,sinθ)`。不把径向向量误当成变径体法线。

`du`、`dv` 是对**规范化参数**求导的真实世界导数，保留长度与单位；它们不是两个单位向量。
`frame_u=unit(du)`，`frame_v=unit(normal × frame_u)`，所以 frame 始终为外向右手正交系。
ObliqueTube 的声明参数方向导致 `du × dv` 向内，因此它的 `frame_v` 与递增 v 的方向相反；
需要按参数方向移动时使用 `dv`。其他图的 frame 同样不能代替真实参数速度。

## 奇点、相机与 pose

球极点拥有唯一位置和外向法线，但经度及完整切向 frame 不唯一。`evaluate()` 默认在极点抛出
`CoordinateSingularity`；`point()` 或 `evaluate(...,allow_singular=True)` 可取点，后者明确返回
`singularities=('sphere-pole',)`、`frame_u=None`、`frame_v=None` 和零 `du`。
`inverse_world` 在极点及横向半径 `≤1e-12×max(1,frame.width)` 的数值邻域拒绝经度反解。
单位化过程中长度 `≤1e-14` 的导数也拒绝完整 frame；不会编造极点经线或切向方向。

`GeometryFrame` 的尺寸/中心单位沿用逻辑 px，其默认 `camera=None` 意味页面 x 向右、y 向下、z 朝向观察者，
直接与 `emit_material` 对齐。源 roll 先作用于本地 XY，再加源 center。
另外三个源使用其现有世界坐标，必须显式提供 `spatial_geometry.Camera`，且仅接受正交投影。
若为 GeometryFrame 提供 Camera，它会把该数学背衬面作为世界坐标重新投影；旧材质发射器不会随之转动。

`CoordinatePose(translation,rotation,scale)` 在**完整源坐标**上依次执行正均匀缩放、世界原点周围右手 X/Y/Z
旋转及平移，与既有 `transform_points` 的同名操作一致。scale 范围 `[1e-6,1e6]`，旋转各轴在 `±360°`；
无隐含 pivot、镜像或非均匀缩放。需要绕别的点旋转时由调用者计算相应平移。
法线只旋转，导数同时旋转及缩放；平移不进入方向向量。pose 不会自动改变既有渲染器的输入或生成器。
案例均使用 identity pose，使底层原生曲面与 UV 锚点消费相同源和 Camera。

返回的 `projected_du/dv` 是固定相机下的页面雅可比列。`projection_singular` 独立说明投影秩退化，
不等于世界 chart 奇点；例如圆柱侧带剪影仍有规则世界 frame。
`facing` 仅为 `normal·view_direction` 的 `front/back/tangent` 分类，阈值 `1e-12`，**不是可见性证书**。
没有裁剪、遮挡求解或背面自动过滤。世界点、导数、页面投影及投影导数输出绝对值均限于 `1e9`，超额明确拒绝。

## 反解、离散候选及预算

`inverse_world(point,world_tolerance=1e-7)` 先逆 pose，再用解析反函数恢复参数。平面、圆柱、球面和管体
使用闭式反解；BentRibbon 使用严格单调 X 的有界二分。最后重新计算世界点并要求欧氏残差不超过
指定绝对 `world_tolerance`（pose 后世界单位，允许 `[1e-12,.01]`）。域外、离面及不唯一极点均拒绝。
它不最小化离面距离，不反解屏幕重叠或内部端盖。端域不使用固定 UV epsilon 或世界残差 tolerance 来吸附域外点。
闭边及其越界尾差要经过两项独立检查：先把输入/pose 的 ULP 半径逐坐标沿实际逆旋转各步、缩放、
几何居中和面内 roll 传播，再仅使用该参数依赖的坐标半径及本地轴长得到短运算尾差窗口；
随后正向重算端点，要求世界切向位置在该方向加权的输出 ULP 窗口内相符。每操作数采用八 ULP
的固定短运算窗口；这不是任意数学运算或全曲面的形式误差证明。第二项不使用源坐标绝对位置或
`world_tolerance`，无关方向的大坐标也不会扩大它。plane 的 UV 窗口只消费面内 X/Y 半径，
不会消费纯法向 Z 平移的 ULP；旋转只按实际系数把误差传给参与的方向。缩小 pose scale 后的合法正向端点可恢复，
源位置平移再用 pose 抵消也不会据此吸附明显轴外点。若参数尾差窗口达到半个参数域、无法区分两端，
反解以 `CoordinateSingularity` 拒绝；不返回猜测的边界。最终原世界点的 residual 检查仍保留。

二分目标参数区间同时受 `1e-13` 和 `world_tolerance/(4×pose.scale×speed_bound)` 约束；speed_bound
来自中心线导数的 Bernstein 凸包。迭代耗尽抛 `CoordinateBudgetError`，没有不收敛返回或静默退化。

`pick_projected(target,candidates,max_distance_px=...)` 只比较调用者列出的离散 UV 点，返回样点、距离和原索引。
它不是连续屏幕反解，不插值、不迭代拟合、不作隐藏面过滤。没有候选进入半径或出现距离差小于等于
`tie_tolerance_px`（默认 `1e-7`）的并列时拒绝；front/back 重合点及 seam 双声明也会形成明确歧义。

`CoordinateBudget` 的默认及硬上限为 `4096 samples / 256 candidates / 64 inverse iterations`，只可降低。
`sample_many` 和 `sample_grid` 在求点前预扣精确样点数；grid 在物化笛卡尔积前检查乘积。
候选查找先检查 candidate 数，再服从同一 sample 上限。只接受有限 tuple/list，拒绝无限生成器。
这些是**每次批操作**的上限，不声称会对任意调用者的多次单点 `evaluate()` 做全局计费。
无需 Shapely、GEOS、NumPy 或可选几何包；Office 与 geometry 解释器可执行相同映射。

## 六幅原生概念图与核验

```bash
/Users/yangz/Python/venvs/office/bin/python -B \
  examples/build_surface_coordinate_benchmark.py --out-dir /absolute/new/surface-coordinate-delivery
```

案例为支持颗粒催化、管状生物界面、柔性电子基底三类各两变体，覆盖全部六个 chart。
36 个调用者声明的功能位点分别生成原生圆点、沿外法线偏移的功能标记和附着标签引线；
所有主体及文字均为原生对象，无栅格或媒体替代。旧材质/曲面 shader 仍保持原有视觉近似边界。

独立 oracle 使用 power-basis cubic、三角公式、中心差分外法线及独立相机方程，不调用生产 map 的点/投影 helper。
检查最终 DrawingML 的 EMU `off/ext`、椭圆中心与自定义 path viewport，核对 36 个点/标记和 72 条引线起点；
每个案例还验证世界反解与 provenance。椭圆中心案例阈值 `.0001 px`，路径起点阈值 `.001 px`，
两者单列，避免把 `1/1000` 自定义路径网格误报为 EMU 精度。阈值只针对这些解码后的坐标，
不是 PowerPoint 像素、一般几何误差或理想曲面轮廓证书。

每份原 PPTX 和 Python 保存重开副本均执行 strict native audit、ZIP CRC、XML/rels 解析及 Python 重读，
两次的锚点证据必须相等。`benchmark-manifest.json` 记录各类最大误差、对象/命令成本、源码与产物 SHA。
`powerpoint-targets.json` 列出各图根组、`site-01`、`adsorbate-01` 与 `functional-label-01`，供主会话串行实机查看、
移动/改色及保存重开。worker 未操作 PowerPoint；主会话随后在 PowerPoint 16.115.2 实际导出、查看、保存并独立重开六图，
并对催化颗粒、斜视管体和弯曲基底三例执行根移动及独立点移动/RGB修改。
详见[验收记录](../assets/validation/round8-surface-coordinates-macos.json)和[原生文件与真实预览图册](figure-gallery.md)。
这些检查确认所列静态附着案例；斜视管体的既有渐变条带仍可见，没有由此扩大着色或可见性资格。

定向测试覆盖解析点/导数、独立有限差分、外向法线、pose 共变性、三个 Camera 的世界往返、经纬 wrap/seam、
球极点、圆柱剪影、BentRibbon 端域、离面与预算拒绝、离散反解歧义和实际原生坐标。
端域修复回归另覆盖 `scale=1e-6`、世界平移 `(10,10,0)` 的 plane 正向边界往返，
微短 ribbon 在源 X 平移 `±1000` 再抵消时仍拒绝轴外 `9e-10`，以及无关 Y 大坐标和精度不足的明确拒绝。
法向平移回归对 `.1×.1` plane、`scale=1e-6`、三个面内 roll 和 `Z=0/±1e8` 逐一核对正向页面、
四条边界反解与严格域外拒绝；纯 Z 平移不扩大可辨的面内参数窗口。
原点、源轴、shader 和 UV 各自保持其声明合同；不存在手工移动形状后重新推断参数坐标的协议。

下一步可在独立合同中研究正交屏幕射线与这些解析面的全候选交点、明确可见性选择和有界误差。
本轮没有任意 Mesh unwrap、全曲面最近点、透视、非均匀 pose、曲面测地线、一般跨曲面连续 UV 或动态附着。
