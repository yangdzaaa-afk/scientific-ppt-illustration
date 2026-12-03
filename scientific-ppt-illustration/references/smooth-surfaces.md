# 解析连续曲面的原生矢量表达

`smooth_surface.py` 提供可直接调用的 `prepare_surface / emit_surface / draw_surface`。
它把有限解析几何投影成闭合三次曲线与有限原生渐变区，保留对象角色和参数区间。
原有 Mesh、sweep、native3d、path 内核及 Scene IR 均未修改；新模块也不依赖其他并行材质模块。
普通导入、prepare 和 emit 不需要 Shapely，Office 与 geometry 解释器都可执行。

```python
from spatial_geometry import Camera
from smooth_surface import RadiusTube, BentRibbon, prepare_surface, emit_surface
from surface_shading import SurfaceStyle

tube = RadiusTube(length=10, radii=(.78, .34, .34, .78))
camera = Camera(azimuth=0, elevation=0, origin=(600, 300), scale=75)
plan = prepare_surface(tube, camera, style=SurfaceStyle(base='719CAC'))
group = emit_surface(canvas, 'Channel body', plan)

ribbon = BentRibbon(((-4.5,0,0),(-2.1,0,2.5),(1.6,0,-2),(4.5,0,.4)), width=1.35)
plan = prepare_surface(ribbon,
    Camera(azimuth=8, elevation=25, origin=(580,235), scale=77))
```

## 几何合同与可见域

`RadiusTube` 的轴为世界 X，`x(t)=center.x+length*(t-.5)`，半径 `r(t)` 由四个正值
Bézier 控制量定义。所有控制量为正保证整个半径曲线不夹断。只接受严格侧视的
正交 `Camera(azimuth=0,elevation=0)`；其前半表面为
`(x(t), center.y+r(t)*v, center.z+r(t)*sqrt(1-v²))`，`v∈[-1,1]`。
法向为 `normalize(-r'(t)/length, v, sqrt(1-v²))`。两条可见轮廓正好是 `y=±r(t)`
的投影三次曲线。端部截面在此视图中侧向投影为线；不添加虚构椭圆，不表示孔道内壁或透射。
改变相机为斜视会明确拒绝，需另行处理可见端面与旋转体包络。

`BentRibbon` 的中心线 `C(t)` 是位于固定 Y 平面的三维三次 Bézier，宽度沿世界 Y，
表面为 `C(t)+(0,width*v/2,0)`，是零厚度弯曲薄片。法向为
`normalize(-Cz'(t),0,Cx'(t))`。投影后宽度边沿屏幕竖直；要求所有投影 X 导数的
Bernstein 控制量严格为正，并要求投影宽度正且大于 0.1 px。这证明 X 单调、投影不折叠，
且整个面向观察者，允许通过普通原生渐变表达其前表面。背面、侧向、尖点或不满足该证书的
视图明确拒绝，不按层顺序猜测可见性。两端是开放边，没有伪造的厚度端面。

输入四控制量使用有界读取，数值严格有限，拒绝 bool；中心/控制点每轴限制 ±1e5 模型单位，
页面控制点限制 ±1e6 px，并复用 EMU 范围检查。参数方法 t∈[0,1]、v∈[-1,1]。
`PreparedSurface`、patch、几何、样式、预算和误差配置均冻结。`record()` 保存输入参数、
相机、光向、角色、区间、原始与原生重构路径、成本、误差和限制，不包含计时或对象地址。

## 自适应轮廓、截面与量化

解析投影保持 `M/C/L/C/Z`，没有把本来光滑的轮廓换成细三角面。
准备阶段复用 `path_geometry.flatten_path` 的 de Casteljau 细分与 Bernstein
控制差凸包界，获得给定屏幕误差内的截面参数。半径或中心线高度的解析导数根也显式加入
关键参数集。轮廓闭合、正绕向、投影宽度及原生重构后绕向分别检查。

`SurfaceTolerance.screen_px` 默认 0.12 px（范围 0.002–2）；轮廓 chord 证据使用其一半。
Canvas 自定义路径的控制点局部 1/1000 px 网格、EMU 原点与 extent 都在 prepare 时
按既有编码规则重构。每条 Bézier 的同参数差曲线由控制点误差的最大范数约束；再加入
64 倍页面坐标 ULP 的浮点余量。这个 native control displacement 分开记录，须小于
屏幕误差的一半。发射的仍是 cubic，chord 误差属于采样/网格对照，不应再错误相加到
实际 cubic 轮廓上。bounds 复用 `path_bounds` 的数值极值，不是区间算术包含盒。

相邻渐变区独立 viewport 可能产生千分之一 px 级切口差，实际配对端点差会记录。
全部区域下面放置同一解析轮廓的暗色 underlay，几何没有 padding、描边膨胀或轮廓移动；
它避免白底从微缝透出，不能据此声称消除了量化差或所有 PowerPoint 接缝。

## 连续渐变与光照误差

`SurfaceStyle` 使用有限 RGB 基色、世界光向、ambient、局部 Blinn 型高光权重与指数，
提供 shaded/flat 两模式。法向与相机、光向使用同一个世界坐标约定。
这是声明过的示意图着色模型，不是测量材质、光学模拟或真实反射率。

薄带用水平原生多停靠点渐变，X 单调保证可反解参数；管体用竖直渐变，按半径与轴向
法向变化把轴向区间细分。每区仍是完整闭合曲线带，只有外侧边与端边描线，内部没有黑色网格。
多停靠点的四分点/中点误差超限时细分；区域的 13×33（薄带13×3）样本继续检查
实际 native viewport 下的颜色误差。接收阈值比用户目标更紧，为密集对照留余量。
邻区在共同截面的 33 点检查颜色差，超过 seam 目标明确拒绝。

默认 `shade_rgb=28`、`seam_rgb=28` 是 0–255 RGB 通道最大绝对差目标。
报告的 shade/seam 值均是 **measured 样本结果**，没有把它们称为整个连续场的严格上界。
原生只使用 angle=0/90 的轴向线性渐变，避免不必要的任意角 scaled 解释差异。
比较模型为 RGB 通道线性插值；实际 PowerPoint 的色彩管理、抗锯齿和渲染误差仍须实机检查。
flat 模式没有渐变；两种模式都保留相同曲面轮廓与可编辑角色。

## 成本、失败与组合

`SurfaceBudget` 默认上限为64渐变区、每区33停靠点、500000采样/反解工作单位、
20000采样点、16000几何二分、深度16、2000路径命令、128形状，低层 Python 只能降低。
着色二分另由 max_patches/max_depth 有限约束；总细分不会无界。
所有参数、误差、路径/形状成本均在 Canvas 前准备检查；没有超限 fallback 或半成品发射。
冻结 dataclass 仍可用 `dataclasses.replace` 创建修改副本，因此发射前不以类型或已有 evidence
作为完整性证明。`emit_surface` 先从实际 patch/command/stop 元组重算精确输出成本并核对预算，
再按源几何、相机、样式、误差与预算确定性重建计划，比较全部字段（包括 native 路径、渐变、
bounds、关键参数与 evidence）。超限或与规范计划不一致均在第一次 Canvas 调用前拒绝。
这会增加一次受相同预算约束的准备开销；调用者应修改源参数并重新 prepare，不能直接替换
计划的 patch 或成本证据后要求发射。输出计划协议与合法计划的原生 XML 不变。
`emit_surface` 只增加一个包含各角色的原生组，path/group 中途失败会清除本次新增元素，
保留旧对象 XML、identity 和层级。

本域没有一般表面互遮挡：组合时由调用者给定明确的独立/装配层次，不能把渐变区直接当作
现有 mesh visibility 的可见面。多层装配例采用明确的爆炸布局；纤维与收集器是固定二维
装配示意。Scene IR compiler 没有自动注册或新 schema；通用 prepare/emit 可直接组合 Canvas。

## 六幅概念图与独立对照

```sh
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_smooth_surface_benchmark.py \
  --out-dir <全新目录> --preview
```

生成变径流体通道、柔性电极/载体装配、纤维收集器三类图各两参数变体，采用相反 Y 分量的
两个世界光向，包含标签、方向箭头、装配或功能界面、纯色/着色参考。尺寸均是规范化概念量，
没有伪造实验数据。每图上限350原生对象/2500路径命令，并记录半尺寸 publication probe。
另外生成六份代表对象原生曲面文件和六份相同轮廓误差目标的网格文件。
网格复用原 Mesh/Camera/prepare_mesh_scene，曲面截面来自有界轮廓采样，圆截面满足独立 chord 界，
每面颜色采样同一声明光照模型。网格平面法向、原生面间微缝与成本另记录，不声称两者着色完全等价。

独立 oracle 使用 power basis、解析微分法向及独立相机方程，解码实际发射 OOXML 的
cubic 控制点、EMU viewport、停靠点与渐变角，在至少257轴向×97截面值上比较；
额外包含关键参数和所有区间边界。轮廓、颜色、接缝与网格 chord 测量分别保存。
网格颜色另做同参数面颜色采样，明确不等于像素可见性实验。
全部18份 PPTX 执行 native audit、ZIP CRC、XML解析、Python 重读，主体零图片。
可选 Pillow PNG 是诊断渲染，绝不嵌入 PPTX，也不替代 PowerPoint 显示证据。

第六轮最终源码的六幅完整图已在 PowerPoint 16.115.2 中逐页渲染、视觉检查、保存并重开，覆盖曲率、相反 Y 分量光向、高光/接缝、标签/箭头及装配关系。[实机记录](../assets/validation/round6-smooth-surfaces-macos-20261203.json) 包含源与往返文件哈希、预览哈希和审计结果。`Channel body` 根组在独立副本中移动并保存重开；另一个解除祖先分组的 `Channel body / front-gradient 1` 叶路径移动 +6/+4 pt，首个渐变 stop 改为 `2878B4`，保存重开后该 stop 及其他 stop 保持一致。该叶的颜色编辑只验证列出的原生路径与 gradient stop 可编辑，不会据此重算光照或材质计划；UI 控制点编辑、其他 PowerPoint 版本与其他平台没有资格证据。

最终集成主回归为 725 项：geometry 723 通过、2 条件跳过；Office 594 通过、131 条可选几何跳过。发射完整性修复在 Canvas 首次调用前校验计划精确成本、预算与确定性重建结果；错误替换会被拒绝且不会产生部分图形。上述结构与保存检查仍不把 RGB/接缝采样升级为全域误差界或所有出版尺寸上的像素保证。

## 来源与下一边界

- [Anti-Grain Geometry: Adaptive Subdivision of Bézier Curves](https://agg.sourceforge.net/antigrain.com/research/adaptive_bezier/)
  说明 de Casteljau 分裂、屏幕 flatness、尖点及均匀采样的问题。本实现复用项目已有的保守
  Bernstein 同参数差界，不照搬经验 flatness 常数，也不声称适用于任意曲面轮廓。
- [Microsoft: LinearGradientFill](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lineargradientfill?view=openxml-3.0.1)
  说明 ang 的顺时针色变方向及 scaled 对 `(cos x,sin x)` 的矩形宽高缩放。
  规范证明可表达，不能证明 PowerPoint 当前版本的颜色或接缝显示。

第六轮原始 `smooth_surface.py` 尚未覆盖斜视端面、透视和一般自遮挡；第七轮的独立锥台入口只补足
有限正交斜视下的直轴圆锥台，不会扩大原始 RadiusTube/BentRibbon 合同。后续可研究更少渐变区的
连续着色与端盖/侧带的像素校准；透视、任意闭合扫掠、自遮挡、透明、CSG、任意网格重建和全域
网格简化仍需独立几何合同与误差验证。

## 斜视直轴锥台切片

`oblique_tube_surface.py` 是独立 API，提供 `ObliqueTube`、`prepare_oblique_tube`、
`emit_oblique_tube` 和 `draw_oblique_tube`。它只接受半径沿直世界 X 轴线性变化、端点半径为正
的圆形凸锥台和有限正交相机；根据观察方向计算切线母线，输出朝向相机的一侧和一个可见端盖。
侧带与端盖都转为原生三次曲线，侧带使用有限的 DrawingML 渐变条带。此模块不更改上面
RadiusTube/BentRibbon 几何域或默认 Scene registry。

```python
from spatial_geometry import Camera
from oblique_tube_surface import ObliqueTube, prepare_oblique_tube, emit_oblique_tube

plan = prepare_oblique_tube(
    ObliqueTube(length=7.1, radius_start=.72, radius_end=1.02),
    Camera(azimuth=35, elevation=24, origin=(600, 335), scale=53),
)
component = emit_oblique_tube(canvas, 'Channel body', plan)
```

`ObliqueTubeTolerance.max_arc_degrees` 同时约束侧带和端盖弧的三次段跨度；更严的上限会增加
端盖命令，命令及形状成本在发射前按 `ObliqueTubeBudget` 检查。默认预算为48侧带、1200路径命令、
56形状。冻结计划在 emit 前按输入和预算重新准备并逐字段比较，伪造的 stop、路径、成本或可见区间
会在第一次 Canvas 调用前拒绝；Canvas 中途失败只回滚本次新增对象。

第七轮三个完整概念图在 PowerPoint 16.115.2 中逐页渲染、检查、保存并重开；`Channel body` 根组
和一个 `lateral-gradient` 叶路径在独立副本中移动 +12/+8 pt 与 +6/+4 pt，并分别保存、独立重开。
叶路径的三个渐变 stop 和复合路径数量保持不变；没有执行改色或鼠标控制点编辑。当前渲染尺寸下，
23个有限渐变条带之间可见细微带界，因此不能宣称无缝曲面。独立 161×721 环网格、端盖与1440方向
支撑比较针对**Canvas 序列化前的计划路径**；原生控制点位移单独记录。两者均为有限测量，不是全域
Hausdorff界或PowerPoint像素误差界。详情见[斜视锥台实机记录](../assets/validation/round7-oblique-tubes-macos-20261203.json)。

仍不支持透视、轴向/端边退化、空心管、弯曲轴线、相交体、透明、自遮挡、CSG、光追或一般扫掠曲面。
