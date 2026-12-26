# 跨解析几何的原生矢量材质

同一区域协调材质、纹理/晶界、高光、真实内缘与出版密度时，读取[visual-region.md](visual-region.md)。该适配器共享派生plane几何域，复用本模块；目前尚未将任意曲面材质统一到同一协议，球面高光改进仍在[视觉开发清单](visual-development.md)。

`scripts/material_compiler.py` 把明确的解析几何帧和有限外观参数准备成冻结 `LayerPlan`，再发射真实 PowerPoint 路径与渐变填充。`metal`、`matte-polymer`、`ceramic` 使用同一接口跨平面、圆柱侧面与球面组合，不绑定任何仪器或颗粒模板。输入不经过轮廓猜测三维，输出不插入 PNG、SVG 图片或图片填充。

这是一套固定视图的矢量着色近似。`roughness`、高光宽度、边缘暗化是艺术控制量，没有单位，不是实测光学常数，也不是 PowerPoint PBR。它不输出 `scene3d`、`sp3d` 或模型三维部件，不提供动态相机、真实遮挡、反射、折射或重光照。

## 接口与严格输入

```python
from material_compiler import (
    GeometryFrame, MaterialSpec, MaterialBudget,
    prepare_material, prepare_materials, emit_material,
)
from pptx_primitives import Canvas

frame = GeometryFrame('cylinder_side', center=(300, 290), size=(120, 220))
spec = MaterialSpec('metal', 'B38A59', light_direction=(-.55, -.65, 1),
                    opacity=100, texture_strength=.08, seed=23,
                    contact_strength=.18)
plan = prepare_material(frame, spec)       # 纯函数，不接触 Canvas
record = plan.record()                    # 新的深层 JSON 副本
canvas = Canvas()
component = emit_material(canvas, 'Collector', plan)
canvas.save('/absolute/new-figure.pptx')   # 现有文件拒绝
```

`GeometryFrame(kind, center, size, rotation_deg=0)` 使用 Canvas 逻辑 px（90 px/in）。本地 u 轴向右、v 轴向下；正 roll 在页面顺时针旋转。尺寸是正投影的宽高，不是深度。只接受：

| kind | 明确几何含义 |
|---|---|
| `plane` | 正面平面矩形，法线固定为朝向观察者的 `(0,0,1)`；roll 只改变面内轴 |
| `cylinder_side` | 直圆柱前半表面正交投影为矩形轴向侧带；本地 v 是圆柱轴；不包含端盖或自动透视 |
| `sphere` | 正交球面，宽高必须相等；连续圆形轮廓，roll 改变局部坐标而不使球变为椭球 |

尺寸限制为 `.1–20000` px；中心各分量为有限的 `±1e6` 范围内数值，最终控制点 bounds 限于 `±100000` px；roll 为 `[-360,360]` 度。所有布尔值、非有限值、错误维数、零/负尺寸、未知几何均拒绝。`from_record()` 另外拒绝未知或缺失字段。没有从任意路径恢复 frame 的 API。

`MaterialSpec` 的必需字段是精确材质名和六位 `base_rgb`，不接受主题颜色或隐含填充。其余字段如下：

| 字段 | 默认及含义 |
|---|---|
| `opacity` | 100，范围 `[0,100]`；**每层 alpha 的乘子**，不代表整组最终透射率 |
| `light_direction` | `(-.5,-.6,1)`，页面 x 向右、y 向下、z 朝向观察者；非零有限三维向量，prepare 内归一化 |
| `specular_strength` | 配方默认，范围 `[0,1]`；控制可编辑高光层峰值 |
| `highlight_width` | 配方默认，范围 `[.03,.8]`；控制有限高光支撑或圆柱 lobe 指数 |
| `roughness` | 配方默认，范围 `[0,1]`；使高光变宽并减弱的视觉控制 |
| `edge_darkening` | 配方默认，范围 `[0,1]`；边缘渐变的暗色混合与 alpha |
| `texture_strength` | 0，范围 `[0,.25]`；有界的可编辑点状纹理，不表示孔隙数据 |
| `seed` | 0，32 位无符号整数；只改变纹理空间位置，不扰动主光向或基础几何 |
| `contact_strength` | `.18`，范围 `[0,.6]`；局部底部的软接触提示，悬浮/爆炸结构应明确设为 0 |

`None` 只表示四个配方控制采用默认值。严格配方在 `assets/material-recipes-v1.json`，读取时检查 schema、全部键、数值和 32 KiB 文件预算；原始文件 SHA 进入计划。运行期间配方内容发生变化后，旧计划无法通过重新准备校验。不要用一个材质名称代替元素或科学相的语义：相同材质可以使用不同基色，图例另说明实际含义。

透明叠层在 PowerPoint 中逐层合成。例如两个覆盖相同像素、各 50% alpha 的层合成后不再是 50% 覆盖。该接口选择保留独立可编辑图层，而不假称 OOXML 有一个适用于本组所有子形状的物理透射率控制。0 opacity 会把全部材质层变为透明；需要透明容器、前后壁或内部结构时，应明确建模这些部件。

## 冻结图层、局部轴与颜色派生

`LayerPlan` 与嵌套 frame/spec/layer/fill/cost 均为冻结 dataclass，所有命令和 stop 为 tuple。`record()` 返回深副本，`sha256` 是规范有限 JSON 的 SHA-256。图层保持如下语义顺序：适用的 `contact`、`base`、`diffuse`、`specular`、`rim`，最后是可选 `texture`。

- `base` 保存调用者基色与解析轮廓。
- `diffuse` 从基色派生亮色和暗色，平面用常法向 Lambert 值，圆柱在横截面上采样 17 个法向 `n=(u,0,sqrt(1-u²))` 并计算 `max(0,n·L)`；球面采用朝向投影光向的径向渐变拟合。
- `specular` 从基色和白色派生材质相关高光色，使用观察向量 `(0,0,1)` 与 L 的 half-vector。圆柱用 33 个有限 lobe 样本；球面用完全位于球轮廓内的四段三次贝塞尔高光椭圆；平面用投影光向对齐的环境反射带。
- `rim` 是轮廓内部暗化提示，不改变球体半径或添加黑描边；`contact` 是独立的软椭圆支撑提示，不是光线追踪阴影。
- `texture` 每对象最多 16 个小型连续矢量 mark。球面每 mark 只消耗两次随机数抽样，不使用无界 rejection loop。

归一化页面光向先逆 roll 转为局部轴，再计算圆柱/球面响应；实际轮廓映射回页面。圆本身没有 roll，主圆的贝塞尔坐标轴保持页面对齐，以保持 Canvas 控制点框与直径相同。高光中心和漫反射焦点仍使用变换后的页面光向。

已声明平板/圆柱侧面旋转时，原生线性渐变仍由页面轴对齐形状框定义。因此不仅要转渐变方向，也要把局部材质站点映射到编码后的实际 EMU 框：按局部矩形的投影宽度布置原有颜色/不透明度，超出轮廓的字段做端色延伸（每个渐变至多多两个边界站）；如果 EMU 舍入仅裁到端部，按相邻样本插值。若原生 0–100000 站位刻度分不清有不同可见颜色或不透明度的采样，则拒绝而不合并高光。这里没有移动轮廓、添加面片或改变每层透明度配方。无滚转、整90°转位、球面径向场和纯色平板不套用此补偿。17/33 仍是圆柱横截面模型采样数，不是任意姿态下严格逐像素的 Lambert/Blinn 着色。球面径向渐变也不表示精确 Lambert 场。所有连续轮廓优先用四段三次贝塞尔，不把球面分解为数千三角面。圆的标准三次贝塞尔表示有约 `2.73e-4 × radius` 的最大径向偏差；这不是一般材质外观的误差界。

颜色由基色与明确 RGB 目标作分量插值，是可复核的艺术配方。没有声称线性光能运算，也没有声称 DrawingML 与 SVG/sRGB 渐变逐像素等价。原生 `a:alpha` 代表颜色不变时的不透明度；每个 stop 的颜色和 alpha 都由独立最终 XML 检查核对。

平面高光的对称带宽还受其中心到 `[0,100]` 两端距离限制；大宽度、高 roughness 和掠射光不会产生域外站点。prepare 在返回前检查所有层站点的有限性、范围及非递减顺序，合法计划不应到 emit 时才因站点越界失败。基准生成器另外独立遍历全部冻结计划，并保存 `plan-stop-oracle.json`，不只在已经成功发射的 XML 中检查范围。

## 成本、聚合限额与发射保护

`MaterialCost(layers, shapes, path_commands, gradient_stops, texture_marks)` 精确记录发射成本：`shapes=layers+1` 包含真实语义组；路径命令数包括 M/L/C/Z；gradient_stops 只包含真正渐变的 gs，不把纯色当成 stop。通常无纹理是 5 层、6 个含组对象、26–30 个路径命令，圆柱 57 个 gradient stops；禁用高光/边缘/接触会减少成本。

默认 `MaterialBudget` 为 64 层、65 个含组对象、1000 路径命令、600 gradient stops、24 个 texture marks。各预算必须为 `[0,100000]` 的整数；任何超额在 Canvas 创建前拒绝。`prepare_materials(((frame,spec),...), budget=...)` 返回 tuple 计划，并对整个批次的五类成本求和检查，不是每个部件分别占满一次额度。空批次和超过请求数预算的输入拒绝；生成器用同一批次上限约束整页。

发射只接受可重新准备得到相同结果的计划；篡改 role、commands、fill、cost、recipe SHA 等后只重算外层 SHA 无效。发射调用现有 `Canvas.path` 与 `Canvas.group`，不替换旧原语、不修改默认 registry。每个叶层的 `cNvPr@descr` 记录 role、plan SHA、材质、几何与参数来源；组记录 frame、spec、cost、recipe SHA、模型版本与限制。原生层可以单独选择和改色；手工修改不会反解为新的源配方。

发射前保存已有 Canvas 形状树与 XML，成功时逐项证明旧对象和顺序不变。失败撤回本次新增层和组；不会重组前面组件。相同顶层组件名称拒绝。模块自身不写 PPTX 或外部文件；保存使用已有 Canvas 的新路径语义，示例输出目录必须不存在。

## 显式 Scene IR 适配

```python
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_material import register_material_scene

registry = register_material_scene(default_registry(), PreparedGeometry)
compiler = SceneCompiler(registry=registry)
```

新增类型默认叫 `material`。只有调用者明确注册后才生效，默认 registry/compiler 文件完全不变。`geometry` 严格由 `frame` 和 `material` 两个对象组成，字段与上述 schema 一致。center/size/roll、光向、连续外观参数可以通过现有参数表达式求值；seed 保持整数常量，material/base_rgb 保持字面量。center、size 服从现有平移和正均匀缩放，light 保持页面方向；控制量与纹理数量不随几何缩放变化。`context.style` 不再成为第二个材质填充来源。

prepare 返回 `PreparedGeometry(plan, plan.bounds, path_commands, shape_count)`。bounds 是包含 contact/control points 的保守布局框，供现有锚点求解；不是实际阴影或字形边界。锚点二次 prepare 使用新 translation，仍必须纯粹且确定。SceneCompiler 对整个场景合计 shape/path 成本；该薄适配器的额外 gradient/texture 限额是单部件限额，整页五维资源限额应由调用者的 `prepare_materials` 检查。它不为任意场景增加新的全局预算字段。

## 完整示例与检查

```bash
<office-python> -B \
  examples/build_material_benchmark.py --out-dir /absolute/new/material-delivery
```

原创示例包含 3 材质 × 3 几何采样、两组光向/基色、白与有色背景对照，以及同 API 构造的完整科研概念图和 Scene IR 参数/锚点页。它们表达明确部件、接触、流程和标注；不提供特定仪器的默认模板或真实颗粒坐标。

输出记录参数、冻结计划、每页精确成本、源码及产物 SHA、独立 DrawingML 颜色/alpha/命令/角色核对、native audit、ZIP/XML 和 python-pptx 只读载入。聚焦测试另用独立贝塞尔采样、原生坐标反解和解析法向计算验证轮廓及局部光向；有超额/坏输入与注入失败的原件保护验证。文件结构通过不代表实际材质显示通过。

第六轮最终源码基准已在 PowerPoint 16.115.2 中渲染并检查七页，覆盖三种材料 × 三种解析几何、相反光向、白色/蓝灰背景、层状接触结构、相切颗粒装配和显式 Scene IR 锚点组合。根组 `warm-left-white-metal-sphere` 被移动；在独立副本解除其父组后，`base-00` 叶也被移动并改色；两份编辑都保存、重新打开并复核。此范围证明列出的渐变/路径对象能够编辑和保存，不证明组内几何重排、光照重算或任意外观配方都正确。结构审计与 PowerPoint 外观证据分别记在基准清单和[实机记录](../assets/validation/round6-material-compiler-macos-20261203.json)。

高光站点越界修复也在最终源码中：准备阶段约束并检查所有 stop 的有限值、`[0,100]` 范围和顺序；独立计划扫描覆盖 9,000 个合法计划，没有发现越界或乱序。两种解释器的材质聚焦测试各 28 项通过；集成主回归运行 725 项，geometry 723 通过、2 条件跳过，Office 594 通过、131 条可选几何跳过。测试结果不能替代颜色管理、印刷尺寸、跨 PowerPoint 版本或跨平台的实际外观验收。

## 官方依据与尚未证明的行为

以下 Microsoft 文档于 2026-12-03 通过 Firecrawl 读取；SDK 文档为 Open XML 3.0.1，remarks 引用 ISO/IEC 29500。这里只用它们确认格式含义，不把格式支持等同于像素结果：

- [GradientFill](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.gradientfill?view=openxml-3.0.1)：`gsLst` 表达颜色和位置，`lin/path` 是两类渐变，`rotWithShape` 控制随形旋转。
- [Alpha](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.alpha?view=openxml-3.0.1)：输入色保持不变，按指定 opacity 处理。
- [OuterShadow](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.outershadow?view=openxml-3.0.1)：真正原生阴影效果位于 effectLst/effectDag，具有 blurRad/dir/dist；本编译器没有使用该效果代替接触几何。
- [LightRig](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lightrig?view=openxml-3.0.1) 与 [Shape3DType](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.shape3dtype?view=openxml-3.0.1)：原生三维 scene 光照与 `prstMaterial` 是另一套格式机制，旧 `native3d` 接口保留；新矢量配方没有把 roughness 写成 PBR 属性。

下一项真实缺口是经过 PowerPoint 渲染校准的连续曲面光照与非轴向渐变拟合精度，而不是更多材质名称。更一般的曲面/相机、真实投影阴影和透明合成需要明确几何与独立数值/实机验证后组合；本轮不依赖并行光学/曲面模块。

## 只需要画一个可编辑样块时

无须先写场景 JSON：`scientific_ppt.py --brief --execute --request "画一个原生可编辑的金属球材质样块，基色 #B87333，左上光照，输出 PPT。" --output swatch.pptx`。也支持陶瓷平板、圆柱侧面的哑光聚合物等配对；可选末尾声明“纹理强度 0.15”。基色、材质与画框都须明确。无光照声明时使用左上示意光源，未声明纹理时为 0。产物为名为 `material-swatch` 的原生组；可按组移动或进入组修改形状。这个入口只绘制单独的固定视角示意样块，不推断实测材质、不美化其他图，也不把照片转换为 3-D 模型。
