# 协调球面材质与自然高光

`sphere_material.py` 从同一球面、正交视向、世界光向和材质参数派生轮廓、明暗层、高光域与边缘层。输出是少量可独立编辑的 PowerPoint 原生连续路径和渐变。它消费既有材质配方和原生颜色场映射，不修改 `material_compiler.py`、`native_color_field.py` 或 Canvas。

## 从真实图面选择问题

2026-12-04 开发前读取了以下真实 PowerPoint 导出。旧记录的通过表示当时指定的显示、编辑和保存范围；不表示球面质感已经充分解决。

| 来源 | 观察与本轮处理 |
|---|---|
| 第六轮 material atlas，第 1 页；验证记录 `round6-material-compiler-macos-20261203.json` 中 preview SHA `e9fcddb18276d5c2977a4517fd555c7b29f51482d8a5b32b9e01f4eb8353b035` | 球面整体亮度变化较弱，metal/ceramic 的局部浅色椭圆明显，像贴在平坦圆片上的亮点；polymer 与 metal 的区分主要来自颜色和光斑尺寸。新 B 增加同法向来源的主体明暗与投影高光域。 |
| [第八轮 supported particle](../assets/gallery/round8/uv/catalysis-1-slide-1.png)，SHA `5ac8f94a72a9ab338fc9dade3792fa26661d7f6667ef1966aff5daef9dd84fbd` | 放大的金色球大部分接近同色，局部亮斑边界较独立；图上引线还暴露了文字保护问题。本轮科学组合复用完整文字框、完整引线实体的既有检查，材质本身只处理球面。 |
| [第八轮 biointerface](../assets/gallery/round8/uv/biointerface-1-slide-1.png) 与 [第九轮 integrated interface](../assets/gallery/round9/integrated/integrated-interface-default-slide-1.png)、[variant](../assets/gallery/round9/integrated/integrated-interface-variant-slide-1.png) | 主要是管面与平面，不是球面改善证据。它们提供统一光向、科学关系和文字保护的组合参照；没有把管面改善记为球面已解决。 |

本轮 worker 的任何诊断 PNG 都是明确标记的数值/插值代理，不是 PowerPoint 图。新输出仍需主会话在相同条件下实际渲染 A/B，判断球体是否更连续、材质差异是否自然，以及高光域是否有可见边界或色带。

## 有限合同与世界坐标

```python
from sphere_material import SphereFrame, SphereMaterial, prepare_sphere, emit_sphere
from pptx_primitives import Canvas

frame = SphereFrame(center=(300, 280), radius=80,
                    view_direction=(0, 0, 1), screen_right=(1, 0, 0))
material = SphereMaterial('metal', '8F9EAF', roughness=.15,
                          light_direction=(-.65, -.55, 1))
plan = prepare_sphere(frame, material)
canvas = Canvas()
group = emit_sphere(canvas, 'Supported particle', plan)
canvas.save('/absolute/new-particle.pptx')
```

`SphereFrame` 的 center/radius 是页面逻辑 px（90 px/in）。radius 范围 `[1,10000]`，球面最终坐标限于 ±100000 px。world `view_direction` 指向观察者，`screen_right` 明确给出正交的页面右向；两者都必须非零、有限且正交，不能靠隐式 Gram–Schmidt 改变相机。screen-down 为 `view × right`。默认屏幕 x 向右、y 向下、z 朝观察者。这里只支持正交球面，不接受椭球、透视、非均匀缩放或任意轮廓反解。

给定球内页面点 `(x,y)`，归一化局部坐标为 `u=(x-cx)/r`、`v=(y-cy)/r`，可见深度为 `w=sqrt(1-u²-v²)`。`normal_at(frame, page_point)` 返回 `u*right+v*down+w*view`，球外点明确拒绝。轮廓和所有材质层使用这一个来源，不通过光斑位置推测法向。

`SphereMaterial(material, base_rgb, roughness=None, light_direction=(-.5,-.6,1), specular_strength=None, edge_darkening=None, opacity=100, specular_alpha_support_scale=1.0)` 只接受既有 `metal`、`matte-polymer`、`ceramic` 配方。缺省 roughness/specular/edge 从旧配方验证器读取，RGB 必须六位明确颜色。roughness/specular/edge 范围 `[0,1]`，opacity `[0,100]`，`specular_alpha_support_scale` 范围 `(0,1]`，光向必须非零。未知字段、布尔数字、NaN/Inf、无效相机、未知材质均拒绝。`from_record()` 检查字段集合。该 scale 是渐变 stop 位置的显式经验外观代理；`1.0` 原样保留 v2 高光 stop，`0.70` 仅有已记录的 PowerPoint 配置证据，不表示一般球冠边界距离或普遍像素规律。过小的值若令任意相邻 stop 在原生 1/100000 位置量化后重合，prepare 会拒绝。

## 同源四角色与投影高光域

输出最多四个叶角色与一个语义组，未启用的 specular/rim 可省略：

1. **base**：球面 Nz 与世界光在视向的分量驱动径向颜色梯度。它是有体积感的基础层，仍保存调用者基色及配方来源。
2. **diffuse**：在光投影方向的可见球面子午线上采样 17 个单位法向，计算 `max(0,n·L)`。既有 `native_color_field.compile_field()` 把同一个页面仿射标量映射到原生 stop 与角度；方向层的 alpha 乘归一化光向的横向分量 `hypot(Lx,Ly)`。因此光趋于轴向时方向依赖连续趋零；精确轴向是同一透明极限，不再在有限 alpha 的 linear/radial 之间切换。base 保留轴向项。非子午线像素是明确的可视化近似，不是精确 Lambert 着色器。
3. **specular**：`H=normalize(L+V)`，roughness 控制球面角宽 `theta=10°+50°*roughness`，高光支撑域是 `n·H >= cos(theta)` 与 `n·V >= 0` 的交集。它的中心不乘 `.82` 等固定偏移，轮廓也不由一个固定屏幕白椭圆代替。粗糙度同时减弱峰值。填充在该域内采用有限透明 stop，焦点来自 H 的投影。v2 把此层的原生 `a:path@path` 明确编码为 `shape`，使渐变域跟随实际球冠路径，终端 100% stop alpha 为 0；不再假定控制点包围框内的 `circle` 渐变外域等同于球冠轮廓。只在球面发射器局部编码，不修改旧 Canvas 或材质 helper。
4. **rim**：同一球面 Nz 驱动 `(1-Nz)^2` 的暗化 alpha。它不扩张轮廓，也不模拟实测 Fresnel 系数。

`project_cap(frame, axis_world, threshold)` 是通用的有限球冠投影几何方法，threshold 限 `[0,1]`。球冠在视野内时，边界是小圆的投影圆锥曲线；跨越可见边时，边界由可见小圆弧和球面 limb 圆弧拼接。每个圆锥曲线弧转换为角跨度不超过 π/8 的三次贝塞尔。threshold=1 或完全背面的零面积域返回空 tuple。轴向、掠射、相切和背向情形都明确处理，不添加额外光斑。

π/8 三次圆弧有约 `1e-7 × radius` 的几何近似限额；它不代表高光颜色/像素误差。原生 Canvas 控制点和 EMU 量化位移由既有 `native_frame()` 单独记录。一个高光域若在原生路径尺度下宽或高小于 .1 px，prepare 明确拒绝 `visible specular domain collapses`，不放大光斑、移动光向或增加预算来掩盖。精确背光 `L=-V` 的 H 不唯一，specular 省略，明暗层保留声明的背向光。

该域只截取球体可见半球，没有计算外部遮挡物或自动 cutaway。其他对象的遮挡由调用者的原生层序表达。宽粗糙 lobe 也没有完整 BRDF 的入射遮蔽、能量归一化或多次反射。roughness 是视觉控制，不是 PPT PBR、真实微表面分布或实验粗糙度；不要把球冠域边界当作真实光学等值线。

## 冻结、预算与失败保护

`SpherePlan`、frame/material/layers/fills/cost 均冻结；commands/stops 是 tuple，source 存为规范 JSON。`source` 和 `record()` 返回深副本；SHA 绑定可重算内容。source 包含单位世界/屏幕视向、光向与 H、角宽/threshold、diffuse 法向样本、原生仿射场、配方 SHA、几何与量化说明。

`SphereCost(shapes, commands, stops, work)` 中 shapes 包括语义组，commands 是全部 M/C/Z，stops 是原生渐变 gs 数。典型单球 `specular_alpha_support_scale=1.0` 是 5 个含组对象、72 个命令、36 个 stop；有 specular 的 scale `<1.0` 在相同 shape/command 下多一个透明终端 stop，stop 与 work 预算各计 +1。`work` 是声明的法向样本数、圆锥曲线命令数与 stop 工作单位之和；它不是所有浮点运算次数或实测耗时，准备工作有固定有限上界。

默认 `SphereBudget(max_shapes=8,max_commands=256,max_stops=160,max_work=2048)`，字段只接受 `[0,100000]` 整数。`prepare_spheres(((frame,material),...), budget=...)` 对批次四项成本合计检查，空批次、无界请求及超额均拒绝。每个输出域都会检查 stop 有限/有序/范围、alpha 范围和原生 frame。SceneCompiler 仍合计实际 shape/path；额外 stop/work 聚合预算由批次接口负责。

`emit_sphere()` 在接触 Canvas 前确定性重新 prepare，比对完整 frozen plan。读取配方资源在 prepare 前后核对 SHA；资源变动、缺失或畸形不会把旧计划洗成有效。相同顶层组名拒绝。成功时原有 Canvas 节点身份、XML 和顺序必须完全保留；异常路径删除本次新增层/组并在原元素上恢复原有 XML，保留已有 Python shape 句柄。注入 path/group 错误以及既有节点突变都有回归，不重写旧内核。

组与叶的 metadata 保留 frame/material/model/成本/来源/计划 SHA，base/diffuse/specular/rim 可分别选择改色。手工改色不会重算其他层或反解源参数。

## 显式 Scene 注册

```python
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_sphere_material import register_sphere_material_scene

registry = register_sphere_material_scene(default_registry(), PreparedGeometry)
compiled = SceneCompiler(registry=registry).compile(scene)
```

默认新增类型叫 `sphere_material`，仅在调用者明确注册后可用。geometry 为 `{"frame":{...},"material":{...}}`，未知键拒绝；center/radius、相机向量、光向和连续材质控制支持现有参数表达式。uniform scale/translation 作用于 center/radius，世界方向不缩放。锚点沿用已声明球面 bounds，并通过二次 prepare 验证平移一致性。适配器不读取 JSON 模块、不修改 default_registry，不把普通 style 填充当作另一个材质真值。

## 严格 A/B 与完整科研图

```bash
"${GEOMETRY_PYTHON:-python}" -B \
  examples/build_sphere_material_benchmark.py \
  --out-dir /absolute/new/sphere-benchmark --require-research

"${OFFICE_PYTHON:-python}" -B \
  examples/build_sphere_material_benchmark.py \
  --out-dir /absolute/another/new/sphere-benchmark
```

六份单页 A/B（18 对）覆盖三材质、两光向/粗糙度配置、白/彩背景，以及同步把页面、坐标、球半径、字号缩至 .5 的出版尺寸。每对只改变水平位置与实现；shared controls 包括尺寸、视向、世界光、基色、roughness、specular、edge、opacity 和画幅。A 保持已接受的 `highlight_width` 并单独披露，texture/contact 均关闭；B 的角宽不是宣称与 A 的宽度参数数值等价。

旧 A 的代表成本为 5 shapes / 24 commands / 10 stops，新 B 为 5 / 72 / 36。没有增加球面碎面或光斑数，但连续域增加了命令和渐变编辑成本。逐对象准备/发射时间、整图时间和实际保存成本在 frozen manifest 中记录。

geometry 环境还生成“支撑颗粒”和“多相界面”两幅原创完整概念图，组合既有字体度量、固定标签布局及曲线箭头。最终参数文字、其他文字框、全部引线实体及先前箭头都进入保护集合；保存后独立核验实际 XML stroke/head 与文本框净空。Office 缺少这些既有模块所需 Shapely 时，只生成六份 A/B，并明确记录两幅图 omitted；`--require-research` 在输出前拒绝，不暗中替换为未经核验直线。

在完整基准中可显式设置 B 的经验支持比例，同时保留 A 为旧材质和 B 的所有其它几何/材质输入：`--specular-alpha-support-scale 0.70`；默认 `1.0` 可重现 v2 完整支持。该选项只影响 sphere-material B，不改 Plane 或旧 A。B 的 frozen material/source、原生 stop 成本与 emit 重准备共同记录该值；Scene 适配器也接受同名可查询参数。

输出目录必须不存在；使用 staging 及新路径发布，源哈希变化或生成失败不会留下看似完整的最终目录。参数、冻结计划、源与产物 SHA、原生审计、严格共同参数、独立球面法向/高光边界/量化 oracle 和 PowerPoint 待验对象都保留。最终 XML oracle 与独立 Bernstein 采样不调用生产球冠几何；误差判据是有限数值/结构检查，不是实际渲染。

主会话先逐份实际渲染 A/B，再看出版尺寸的光斑是否过硬/消失、球边是否有色带、金属/聚合物/陶瓷是否有自然差异；随后移动命名 B 组、单层改色、保存重开。worker 的 render/visual/edit 状态统一为 `not run`。如果相同原生表达仍不平滑，应保留失败图和参数，并调整域/插值表达；不能通过换光、放大球或静默加层宣称原 A/B 已改善。

2026-12-04 主会话的第一版真实 PowerPoint PNG 表明 B 的体积感改善，但强 specular 仍有可见圆/椭圆支撑边，宽金属域像贴片。因此 v1 只完成机械验证，视觉没有接受。v2 保留几何、光、粗糙度、基色和画幅，只修改方向层衰减与高光 fill domain；`--review-probes` 在新目录生成近轴向连续性页、两组完全同源的 `circle`/`shape` 填充窄对照和单独高光域。shape 候选的像素过渡是否足够自然仍须主会话重新渲染；XML 末站 0alpha 与格式域核对不是视觉通过。

随后 PowerPoint 16.115.2 的窄探针显示：`red0/blue100` 和两种相反 alpha 端点布局，在理论边界都未到对应终站颜色/透明度；因此不从终站 0alpha 推断 cap 边界的像素 alpha。三材质×两光配置的 isolated-cap 比较中，将 alpha 站点位置乘 `0.70`、并复制零 alpha 终站到 `100%`，比 v2 的全支持域减少明显贴片边；PowerPoint PNG 的独立局部像素剖面也在这些抽样点降低了边内/边外 RGB-Linf 差异。该比例只是已测配置的经验候选：不是 `fillToRect` 与一般球冠边界距离推导，没有形成插值模型、误差界或通用球冠保证。`--complete-fade-ab` 会生成两张出版尺寸页面，把当前 v2 与候选放在相同球面/光向/粗糙度/基色/背景旁，并在深底保留相同高光域的孤立参照；候选不改变光、材质、球半径或路径，只把每个 B specular 渐变增加一个重复透明终站，故不增加 shape/command、每球增加一个 native stop。候选生成器默认只供实机视觉核对，不切换生产 `emit_sphere` 行为；渲染、外观及编辑验证仍由主会话负责。

异常回滚同时保留旧顶层及组内所有元素的递归快照。恢复会按原顺序无条件重新放回原节点，递归还原属性/原生 text/tail/原子节点，保留已有组与叶 shape 句柄；不以克隆 XML 替换原子树。专门的先红后绿回归覆盖纯顺序变化、组改名后抛错、叶改名与旧节点存活性，不扩展为通用文件事务。

## 方法来源与后续边界

- [PBRT 3e, Microfacet Models](https://www.pbr-book.org/3ed-2018/Reflection_Models/Microfacet_Models)，2026-12-04 经 Firecrawl 读取：半向量、法向分布与 roughness 的关系；物理分布需要归一化。本工具只借用共同 H 与可解释宽度，未实现该 BRDF。
- [PBRT 3e, Sampling Reflection Functions](https://www.pbr-book.org/3ed-2018/Light_Transport_I_Surface_Reflection/Sampling_Reflection_Functions)：half-angle normal 与入射/反射方向的区别。
- [Microsoft PathGradientFill](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.pathgradientfill?view=openxml-3.0.1)，2026-12-04 经 Firecrawl 读取：path gradient 与 linear line 的格式区别，circle/rect/shape path 及 fillToRect。格式有渐变不证明像素插值已校准。
- [Microsoft PathShadeValues](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.pathshadevalues?view=openxml-3.0.1) 与 [FillToRectangle](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.filltorectangle?view=openxml-3.0.1)，同日通过 Firecrawl 读取：`shape/circle/rect` 是明确不同的枚举；fillToRect 声明相对于 fill tile 的中心 shade/focus 矩形。v2 用局部 `shape` 表达实际域，仍不假定 PowerPoint 的逐像素插值算法。
- [既有材质合同](material-compiler.md) 与 [共享颜色场合同](shared-color-fields.md)：本轮复用这些 helper，不扩展其 renderer 资格。

下一真实缺口是 PowerPoint 的径向插值、颜色与球冠形状之间的视觉校准，以及更广泛粗糙度/背光的连续过渡。精确二维 Lambert 场、真实微表面 PBR、透视球、透明多次合成和任意场景遮挡仍不在本包范围。

## 第十轮主会话最终实机范围

v2 的 `shape` 候选经真实 PowerPoint 导出后仍有高光域硬边，已保留失败结论。v3 增加显式 `SphereMaterial.specular_alpha_support_scale`，默认1.0复现旧站点；本轮所列两光向/粗糙度使用0.70，将原透明度曲线提前结束并补充透明尾站。该参数进入冻结源、成本与发射重放，也可经显式Scene适配器数值求值。站点量化塌缩会拒绝。

```python
material = SphereMaterial('metal', '8F9EAF',
    light_direction=(-.65, -.55, 1), roughness=.15,
    specular_alpha_support_scale=.70)
plan = prepare_sphere(SphereFrame((300, 220), 62), material)
emit_sphere(canvas, 'Particle', plan)
```

主会话实际导出、保存并独立重开8份完整图与2页出版尺寸同源对照，逐页查看；B保留球体体积并弱化原贴片边界。两次根组移动及两次specular渐变stop改色保存重开通过。每个常规球仍为5个含组对象、72个路径命令；stop由36增至37。默认1.0仍有原边界，0.70是实际案例得到的视觉控制，不是通用球冠边界/插值模型或物理BRDF。[实机证据](../assets/validation/round10-sphere-macos.json)及[公开原生对照](figure-gallery.md)同时保留成本和限制。

### 参考图里的彩色光泽颗粒：固定视角、原生可编辑

已知屏幕轮廓与色泽，但没有原子坐标、相机或物理材质参数时，在扩展 Scene IR 的 `sphere_material` 节点明确使用 `appearance.kind: "projected_gloss"`。这是可编辑的二维投影，不是球面反演或可转动的三维模型。对一排相近颗粒共用方向，用单颗粒的中心、半径、投影高宽比与前后绘制顺序表达参考图；不要把投影变扁说成原子形变。没有局部第二光带时不用加，密集晶格可把 `gloss` 设为 false，仅保留主体的连续渐变。

```json
{"id":"upper-oxide-site","type":"sphere_material","geometry":{
  "frame":{"center":[138,102],"radius":26},
  "material":{"material":"ceramic","base_rgb":"B9544B","roughness":0.4,"specular_strength":0.85,"edge_darkening":0.62},
  "appearance":{"kind":"projected_gloss","aspect_y":0.85,"light_from":[-0.65,-0.76],
                "gloss":true,"shadow":false,"rim_fraction":0.03,
                "rim_light_from":[0.75,-0.66],"rim_light_opacity":0.5}}}
```

- `light_from` 和可选 `rim_light_from` 为画面中**朝向光源**的非零方向（右为 +x，下为 +y）。`aspect_y` 为投影高/宽，支持 0.1–4；`rim_fraction` 为相对水平半径的原生描边宽度（0–0.15，默认无描边）。可选 `rim_light_opacity` 为第二光带相对不透明度（0–1），需显式方向。基底不透明度是 0–100。
- `roughness`、`specular_strength`、`edge_darkening` 从现有 material 配方继承或明确指定；粗糙度增大时主反射更宽更弱。这个模式不接收世界 `light_direction`、相机基向量或历史高光域校准因子，以免实际效果与物理参数被混淆。原有物理近似和原生倒角 metal 模式的默认参数不变。
- 生成一组原生椭圆/可选局部贝塞尔反射，无图片。对象编辑可按 `within_semantic_id: "upper-oxide-site"` + `role: "body"`、`"reflection"` 或 `"rim_reflection"` 定向调色标；组与图层改名后仍可选择。要移动光源或重新生成材质时，改 Scene 源，而非覆盖整页。

新编译的 Scene IR 球体需要跨环境连续改基色时，见[原生球体可移植改色](portable-native-spheres.md)。

参考 RGB 是已渲染的可见色，不等于本材质输入；二维锚色和已有审图区的通道偏差复核见[参考图可见色审查](figure-reconstruction.md#可见色的局部复核不反推材质)。
