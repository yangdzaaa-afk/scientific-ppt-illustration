# SVG 文档导入原生 PowerPoint

需要把一份受支持的 SVG 文档转换为原生 PPT 图形时，使用 scripts/svg_import.py 的 import_svg，再由现有 SceneCompiler 编译。它建立在 [SVG 路径编译](svg-paths.md) 上，进一步处理根画布、分组、基本几何、变换和样式。它不是完整 SVG 渲染器；未支持的语义会明确报错，不跳过后继续交付。

```bash
"$SKILL_PYTHON" -B scripts/compile_svg.py --svg source.svg --validate-only
"$SKILL_PYTHON" -B scripts/compile_svg.py --svg source.svg --output new-figure.pptx
```

CLI 读取本地 SVG 文件，生成新的 PPTX 和同名 .scene.json 侧车；任一目标已存在即拒绝。可用 --width/--height 覆盖页面大小。API `import_svg(source,width=None,height=None,max_elements=2000,max_depth=16,max_path_commands=20000,gradient_mode="strict",clip_options=None)` 只接收 XML 字符串或字节内容，不读取文件、URL或外部资源。默认严格模式拒绝 SVG 渐变；`gradient_mode="native-approximation"` 或 CLI `--gradient-mode native-approximation` 显式接受未校准的原生显示近似。`clip_options=ClipOptions(...)` 控制受限本地裁剪；裁剪和显式复合填充规则求解需要可选几何环境。返回值是标准 Scene IR，可另存、加入原生标注，或与其他场景对象组合。

有一份实际 SVG 附件时，「按这张参考图原样重建为原生可编辑 PPT，保留构图、遮挡、文字与颜色」也是矢量转换，不是给已有 PPT 改色。源格式不受支持时，应先保留原 SVG，渲染并检查失败语义；可由 Agent 在另存的、明确审阅过的 SVG 候选中重建可编辑的层和文字（例如将源中分行、定位的化学标签转换成原生上下标），再编译。分别比较原图和候选实际渲染、保留对象身份与字体替代记录；不能把编辑器的“纯 SVG”导出自动视为等价，也不能为通过导入删除滤镜、裁剪、透明或其他可见效果。仅交付已实际复原的质量，不把候选称作原样精确转换。

## 支持的文档子集

| 类别 | 已支持 | 明确拒绝的相关能力 |
| --- | --- | --- |
| 文档 | 外层 svg、title/desc 元数据 | 嵌套 svg、DOCTYPE、实体、处理指令、SVG 外的元素命名空间 |
| 几何 | path、rect及圆角、circle、ellipse、line、polyline、polygon、纯文本 text 和直接 tspan | image、滤镜、遮罩 |
| 层级 | g 的实际层级、绘制顺序、原始 ID 元数据；根级 defs、受限 use、symbol 与 clipPath 本地引用 | 隐式 symbol 视口、外部引用、悬空/循环引用 |
| 坐标 | viewBox、九种 meet 对齐、none；受限 paint-server 映射及 clipPath 的 userSpaceOnUse/objectBoundingBox | slice、普通嵌套 SVG 视口、几何百分比/物理长度 |
| 变换 | matrix/translate/scale/rotate/skewX/skewY | 完整 CSS transform 语法、奇异矩阵 |
| 颜色 | #RGB/#RRGGBB、原有基本色、currentColor/inherit、受限逗号 rgb()/rgba() 数值/百分数；独立 alpha 与 fill-opacity 合成 | CSS4 空格/slash 语法、HSL/颜色配置文件、未知颜色 token |
| 渐变 | 默认 strict 拒绝；显式 native-approximation 可解析本地线性/受限径向渐变与 stop/href 并编码原生填充，显示误差未认证 | SVG 显示等价性、外部 paint server、重复/循环/悬空引用、渐变描边、pad 以外扩展、不合几何约束的径向场 |
| 样式 | presentation 属性继承、局部 inline style 覆盖、stop-opacity/fill-opacity 合成、描边宽度/端帽/连接/miter limit；裁剪适配器中的 nonzero/evenodd 填充与 clip-rule；未裁剪源的有界直边复合填充及显式 evenodd 嵌套曲线通孔（见下） | CSS 样式表、class、未支持的复合曲线规则、dash、vector-effect、非1对象/组 opacity |
| 裁剪 | 根级 defs 中的本地 clipPath、直接基本几何/use 子项的并集、嵌套交集、显式 symbol 视口的静态裁剪、纯色填充与受支持纯色描边实体的孔岛轮廓 | 被裁渐变、dash/markers/vector-effect/paint-order/context paint、零长度点端帽、mask/filter、任意交叉/相接填充环、live clip 关系 |

**重叠和真孔。** 将作者 SVG 作为唯一附件，说“按参考图重建可编辑PPT”。当普通未裁剪的实色复合路径在源 SVG 显式声明 `fill-rule="nonzero"` 或 `evenodd`（含继承及 inline 覆盖）时，求每个区域按源绕向叠加后的填充，输出**一个**带原来源 ID 的原生可编辑轮廓。相反绕向可能确实抵消，不应一律合并。保持孔、各岛和原填充透明度；后续可按 `svg:原id` 定位改色。这是已计算的边界，不是 PPT 中可实时重算的原始布尔历史。源有明确规则但无法验证时直接报错，不给错误的候选。

直边区域运算只求各环自身简单、无可见描边/渐变的路径；只有填充可按 SVG 规则将末点连回起点，此操作绝不补画描边；若同一轴上所有子路径的控制点包围盒严格分开，nonzero 源沿用各自原生轮廓/描边，不因同属一个 d 而重画；这不是单条自交验证。求解时每路径最多 16 环、128 条输入命令、1024 个区域，另有文档累计和原生精度限制。空填充、量化后无法区分的孔、原生不支持的点接触岛等拒绝。SVG 标准默认 nonzero 且填充可隐式闭合，见 [SVG 2](https://www.w3.org/TR/SVG2/painting.html#FillRuleProperty)；此入口**不把缺省规则当作用户显式授权改写轮廓**。没有显式规则的复合源照旧保留原几何，回执 `compound_fills.unbound_legacy_paths` 非零意味着交叠和孔尚需人工比较，而不是已通过图像复验。只提供像素或手填 `svg_path.d` 时也不会推测填充规则。带渐变、曲线或描边的真实参考可能仍需经审阅的独立轮廓/描边计划。

**曲线通孔。** 对显式 `evenodd`、未裁剪、无描边的实色复合路径，若各环显式闭合、至少一个环嵌套、曲线为二次或三次 Bézier（不含 SVG `A/a` 弧），可在同一原生路径上保留曲线孔和岛；孔内随原图层序显示下层，没有铺背景色模拟孔。算法须验证每环径向单调、各环控制包络可证分离或嵌套，并在真实路径局部整数网格复验。只按深度调整绕向，不细分输出控制点、不裁切下层。不能证明时拒绝；不推断未画的背面、任意像素图中的孔或相交曲线的布尔关系。改 `svg:面层id` 只改变此面；改原生下层会透过孔显示。无改变孔数量的动态布尔关系；另存后仍应核对目标宿主的渲染。

**点状标记。** 一个显式的等端点直线段（例如 `M79 136 h0` 或等端点的 `line`）若使用可见实色圆端帽，在无裁剪的相似变换下对应一个圆盘。转换保留源 ID、顺序、颜色与透明度，输出一个原生椭圆；其可编辑参数是填充与直径，不是动态描边线宽。不会把只有移动命令、闭合/复合退化路径或一个短而非零的路径猜作圆点。方头、被裁点端帽、非均匀变换仍不在这个转换范围。

未知元素、属性和样式字段均拒绝。空组、零尺寸几何和无可绘制路径也拒绝。SVG 内的 title/desc 保存为元数据，不会变成页面可见文字；非空白文本不会被静默丢弃。要加标注，使用已有原生文本对象。

原生文字可使用直接 `tspan` 插入多段格式，并保留普通文字和片段间的尾部文字。输出逐段保存字体族、字级、粗斜体及实色，合成颜色内嵌透明度、`fill-opacity` 与允许的文字透明度。`fill="none"` 写入透明文字。文字沿旋转后的文本框对齐，逻辑像素按 90 px/in 换算为 pt。基线位置与字体回退受 PowerPoint 字体度量影响，需比较导出页。当前片段使用连续排版，独立 x/y/dx/dy、嵌套片段、裁剪文字、文字描边及渐变需要另外处理。

仅在涉及组件复用时读取 [svg-local-references.md](svg-local-references.md)：根级 `defs` 保存定义，`use` 通过一个 `href="#id"` 或 `xlink:href="#id"` 引用同文档的 `g`、基本几何或受限 `symbol`，每次展开为独立原生实例。use 的 unitless/px x/y、变换和继承样式参与计算；其他 use 或 svg 不能作为引用目标。受限 symbol 必须明确 viewBox 和实例正数宽高，默认视口裁剪需要可选几何后端。所有定义也先验证，未显示的循环或未知语义不会被跳过。

需要颜色解析、渐变模式、paint-server 继承和实机插值差异时，读取 [svg-gradients.md](svg-gradients.md)。渐变矩阵与色标参数编码不代表真实 PowerPoint 插值和 SVG 相同；黑白线性/径向 probe 已证实显示不等价，因此默认拒绝，近似输出必须显式选择。

需要本地裁剪时读取 [svg-clipping.md](svg-clipping.md)：调用 `import_svg(...,clip_options=ClipOptions(...))` 或 CLI 的 `--clip-*` 预算参数。裁剪生成可编辑原生复合路径，保留孔、岛、原始边界与 clip 来源；空交集叶节点会记录省略原因。填充轮廓先变换到最终页面坐标，再按选定容限展平和做区域布尔/原生量化预检。可见纯色描边按 [svg-stroke-clipping.md](svg-stroke-clipping.md) 在原局部坐标展开实体、应用完整仿射变换后裁剪；填充和描边按 fill→stroke 顺序独立输出，分别保留 alpha 与空角色省略原因。原始几何 bbox 不含描边展开或裁剪结果。被裁渐变、虚线、markers、vector-effect 和零长度点端帽仍拒绝。椭圆弧转 cubic、中心线展平、圆盘误差、布尔与原生量化分别记录，不宣称完整源弧、理想拓扑或渲染像素误差界。

组 opacity 需要整组合成，与每个子对象独立透明不同；当前不作替代。fill-opacity/stroke-opacity 则正确继承并分别映射到原生颜色 alpha。fill 默认 black，stroke 默认 none。颜色解析及声明优先级仅覆盖表内子集，不构成通用 CSS 级联实现。

## 坐标和描边

原 SVG 同时声明 `viewBox` 和两条物理尺寸时，根画布的 `mm`、`cm`、`in`、`pt`、`pc` 可按真实印刷尺寸导入，原始宽高和实际采用的轴写入元数据。例：`width="120mm" height="4cm" viewBox="0 0 1200 400"` 得到 120 × 40 mm 的幻灯片。没有明确 viewBox、混合物理/px 或缺少一边的物理画布不推断；百分比和内部几何的物理长度仍不支持。

原有 unitless/px 继续按 Canvas 逻辑 px（90/in）处理。页面每边须在90–5040逻辑 px之间。没有物理尺寸时，缺失的宽或高可用对应 viewBox 尺寸；没有 viewBox 时缺省300×150。显式 width/height 覆盖源页面尺寸。根物理尺寸不放宽对渐变、CSS 或元数据元素的支持；symbol 仅按上文限定的本地实例规则导入。

viewBox 默认 xMidYMid meet，等比例居中；支持其他八种对齐及 none。根视口映射整个 PPT 页面，页外几何保留以便编辑，导出按页面边界裁切；除上述明确 symbol 实例的静态视口裁剪外，不实现普通嵌套 SVG 视口，也不宣称完整 overflow/slice 兼容。

transform 列表按 SVG 属性矩阵顺序累计，包含嵌套组和旋转中心。此入口采用 SVG1.1 transform 属性的逗号/空白分隔语法；路径数字的紧凑符号写法不适用于 transform 列表。每个列表最多64个变换、4096字符，数值及乘积有限且有界。

填充轮廓可用一般可逆仿射变换。未裁剪的可见描边保持原生线条，只接受旋转、反射和平移加均匀缩放，宽度按累计缩放映射到原生线宽；butt 对应 flat，miter 比例映射到 DrawingML 的 lim。被裁纯色描边则先在局部坐标展开面积，再应用完整可逆仿射矩阵和裁剪，支持所列非均匀缩放、剪切与反射子集，不使用平均线宽。容差由完整线性矩阵的保守范数换算；病态矩阵、预算不足、原生塌缩或近顶点失败均拒绝，部分合法平滑曲线也可能因此拒绝。圆盘扫掠与 sampled-polyline cap/join 的误差范围不同，详见 [描边裁剪边界](svg-stroke-clipping.md)。

根、g 和 use 实例层级保留为原生组合，叶几何转为原生自由路径。生成 ID 为确定的 svg_N，原 ID 保存在 metadata.source_id；根为 svg_root。use 另记录 reference_source_id、instance_id，实例后代带 instance_path，以区分同一来源的多次展开。渐变叶节点还带 `metadata.paint_gradient` 数值证据；被裁叶节点另保留 clip chain、原始几何边界及量化记录，场景记录省略映射。带可见被裁描边的源对象以原 svg_N 作为语义组，其存活 paint 叶使用 svg_N_fill/svg_N_stroke，并记录 paint_role 与 semantic_source_scene_id；纯填充和未裁描边的旧叶身份保持。不要根据生成序号猜原对象身份，遍历元数据建立映射。输出裁剪和描边均为已展开静态轮廓，后续编辑不会重新执行 live clip 或重算线宽。裁剪范围内的文字需要使用适用的独立处理流程。

## 输入边界与验证

最大源文件1 MB、2000源元素、16层、20000源路径命令；引用展开后再限制2000场景节点、16层（包含生成根组）及20000输出路径命令。每次实例展开均重新计入输出成本，源定义不会因未显示而免于源预算和验证。路径、元素及场景预算共同生效；输入超过范围会在生成 PPTX 前拒绝。XML 解析不加载网络或外部实体。字符串仅接受无编码声明或UTF-8声明；实际字节输入遵循其真实编码声明，避免重复编码破坏非ASCII标识。源 SHA-256、尺寸策略和 title/desc 均保存在场景元数据。

`examples/build_svg_document_benchmark.py --out-dir <新目录>` 通过同一导入器处理微流道、环形传感器和曲面界面三份原创 SVG。它们是开发者构造的集成案例，不是陌生对象盲测或真实科研数据。实际 PowerPoint 显示、移动和保存重开范围见 assets/validation/svg-document-macos-20261203.json。只有移动/保存检查时，不宣称已验证手工拖动控制点。

裁剪另运行 `examples/build_svg_clip_benchmark.py --out-dir <新目录>`；它包含六个概念组件实例与独立几何比较。`assets/validation/round3-geometry-macos-20261203.json` 的 `svg-clipping` 已记录 PowerPoint 显示、视觉检查和保存重开通过；代表性 film 与 particle 叶路径是在独立副本解除祖先分组后移动/改色，原包未改。此证据不覆盖鼠标控制点编辑、live clip 重算或未列出的 SVG 语义。

描边裁剪基准使用 `examples/build_svg_stroke_benchmark.py --out-dir <新目录>`。[第四轮记录](../assets/validation/round4-svg-stroke-macos-20261203.json) 的 `svg-clipped-strokes` 覆盖管线、薄膜导电轨迹、分离窗口纤维三类各两变体的 PowerPoint 16.115.2 显示与保存重开，以及四个代表性 paint 叶在独立副本解除祖先分组后的移动、改色与独立重开。范围限列明案例，不代表全部 SVG 语义、跨平台资格、理想偏移或显示等价性。

算法依据：[SVG2 视口变换](https://www.w3.org/TR/SVG2/coords.html#ComputingAViewportsTransform)、[SVG1.1 transform 属性语法](https://www.w3.org/TR/SVG11/coords.html#TransformAttribute)、[SVG2 填充与描边](https://www.w3.org/TR/SVG2/painting.html)。


### 非等比描边：保留线宽，还是保留投影外形？

把斜视管线、孔口或装置剖面的 SVG 转成 PPT 时，原轮廓上不同方向的投影宽度可能不同。一条普通 PowerPoint 线不能用一个线宽表示这种变化。默认拒绝，不取近似平均值。明确接受可编辑**填充轮廓**时说：**“按参考图重建可编辑PPT，非等比描边展开为独立可编辑轮廓”**（或 `compile_svg.py --svg source.svg --output new.pptx --affine-strokes outline`）。只有不等比或剪切的可见描边切换；旋转、等比缩放、反射相似变换的普通线照旧。

这个选项先按源局部线宽、端帽和连接计算笔迹面积，再做完整仿射变换；不会创建虚拟裁剪边界。源填充先画，独立笔迹轮廓后画，原有前景/背景顺序不变。源组可用唯一的 `svg:<源ID>` 定位，组内 `role:stroke`（有原填充时另有 `role:fill`）可单独修改**填充色**和顶点。它不再是可调线宽的中心线；要改原线宽，应改 SVG 后重新编译。简报的 `affine_stroke_outlines.count` 是此方式展开的实例数。沿用现有可选几何后端和预算，只接受可验证原生网格精度的轮廓；虚线、奇异变换、复杂复合填充/渐变叠加描边、过细或量化坍缩的曲线不猜测、不栅格化。源曲线采样误差与原生导出/实际显示误差不同。

### 透明观察窗、薄膜和分组透明度

已有矢量原图可直接说「请把这份 SVG 矢量图原样转成可编辑原生 PPT」。SVG 的 opacity 作用于整个元素或组的合成结果，**不是**逐个给重叠子件设相同透明度。组内两个不透明色块重合时，重合位置在组内采用上方色块，然后才按整个组的不透明度让外部衬底透出。[W3C SVG 2 的对象/组透明度说明](https://www.w3.org/TR/SVG2/render.html#ObjectAndGroupOpacityProperties)。这里恢复的是作者声明的 2D 显示合成，不是从截图反演涂层光学常数或 3D 遮挡关系。

支持有明确闭合实色填充、没有同时可见描边的独立图形，以及带 opacity 的普通 g 下 1–32 个直接闭合实色图形。图形无重叠时保留路径/曲线和各自标识；页面包围盒重合不等于油墨相交；对原生曲线，若在同一方向上的完整投影能证明有足够的正间隙，仍保留原路径。无法证实分离时，求遮挡只接受可验证的简单闭合直边轮廓。只有一个**组内不透明的上层**才可扣除下层已被覆盖的部分。组外原生纸面、轨迹/衬底及另一整个透明组都保留，不能用它们裁掉透过透明窗仍然可见的内容。组内若半透明上层压着另一个成员、或者含需合成的描边、滤镜、复杂裁剪、嵌套不透明度组等，当前不会烘焙混色或假装可以独立修改。输出仍是原生组、具名可见形状及实际 alpha；不是插入一张 PNG。

可以据原始 SVG id 在保存的 PPTX 中单独改色，用清单中的 svg: 前缀标识（例如「只把第1页形状“svg:window-body”的填充色改为 #B77D65」），也可改下方衬底，看窗口叠色随之变化。仅改 RGB 不改 alpha。若要移动内部件、调换前后、改变原组总 opacity 或让完全遮住的部分重新出现，请改源 SVG 再导入。PPT 中保存的是当前视角的可编辑显示区域，并非动态离屏合成对象；透明边界的抗锯齿也可能随渲染器不同。普通实色文件没有这项声明时不添加透明或高光。

输出到新的**目录**时，透明 SVG 的原始字节一并保存为 authored-source.svg，短回执给出其 SHA256；若只指定 .pptx，则不另写 SVG、也不将源图嵌成一张图片，请保留原输入。保存前核验真正写出的原生组、路径、源ID、RGB和不透明度。两种交付都不提供已隐藏几何的实时重组。

SVG 原样转换按源文字的显示内容处理。样品编号 `scan_{ref}`、`A^{2}`、`V_RHE` 保留字面标点，不当作公式语法；源中实际写出的 Unicode 上下标（例如 CO₂）转换为可编辑原生基线。

### 原样保留不同信号虚线，再整体移动仪器组

有原始 SVG 时，不必逐段重画实线或从截图猜方向。可说「请把这张仪器示意图 SVG 原样转成一页原生可编辑的 PowerPoint，保留虚线、箭头方向以及原有分组，不要贴整图」。虚实段保留为同一条可编辑中心线的自定义笔型；原稿的独立箭头尖、前景遮挡、文字和作者组不重排。回执 `svg_dashed_strokes` 给出数量和最多四个源 ID。按保存的组 ID 可说「请在已保存的 PPTX 副本中，只把第 1 页的 ControlProbe 组整体向右移动 5 mm，其他对象保持不变」。若该 ID 同时指向多处，不猜选。

仅支持一条带可见纯色笔线、无填充、平端帽的开放 path、line 或 polyline；可旋转/等比缩放。支持零相位的一对正数长度，或**间隙相同**的两对，例如 `stroke-dasharray="8 4 2 4"`。保留源中心线，DML 虚实长度以线宽为单位，所以在 PPT 修改线宽也会按比例调整虚实长度。源指定非零偏移、不同间隙、复杂周期、闭合/裁剪/描边转轮廓、非等比变换或低于尺寸精度时不近似。某些宿主会把多种间隙错误地画成等距；不能以文件里有虚线 XML 代替实际渲染验收。这个路径不从画面推导分子键、自动接线或补画原稿不可见的部分。

### 单行原生文字的 SVG 基线

SVG 的 `text y` 是基线，不是字框底边。在平移、旋转、等比缩放的单行文字中，按最大非空文字段字号定位零内边距的上对齐字框，再整体旋转；`text-anchor` 仍决定左/中/右对齐。文字、字号、粗斜体和原分组仍可编辑。源文字的非等比拉伸、反射和剪切不能用未变形的原生字体保真表示，会拒绝，不会把字转轮廓。

单一具名字体保留原名称（也可能只在收件人的设备上安装）；简单逗号字体列表按顺序查导入机上实际存在的**字族**，将选定的一项写入原生文字，并在 `svg_alphabetic_baseline.font_bindings` 记录声明和选择。限定最多八项；无匹配时不静默改用任意字体。当前只在有 Fontconfig 的 Linux 主机解析未加引号的 `serif/sans-serif/monospace`。这不是字体嵌入或 CSS 逐字回退；缺字、混合文字、Unicode 上下标、字距、换字体后的重新排版及实际 Microsoft PowerPoint 字体度量要另行比较。取决于宿主的测量来自 LibreOffice Impress 重开导出，不保证 Windows 或 macOS PowerPoint 与 SVG 像素一致。


### 透明组中的斜向观察窗

相邻的斜光阑、错位观察窗可能只有**页面矩形包围盒**相交，实际两块透明材料之间有间隙。给出原 SVG，可说「请把这张观察窗示意图 SVG 原样转成一页原生可编辑 PowerPoint，保留配色和原有分组，不加高光」。另存局部改色：「只把第1页形状“svg:amber-filter”的填充色改为 #B83A86，保留原透明度。」用实际源 ID 替换示例名称。

仅对有界、封闭、无描边的实色成员：沿一个候选方向，使用**全部** Bézier 控制点（对于基本椭圆还包括仿射椭圆的解析投影；圆角矩形使用外框）包住整个填充。有明确间隙才认定两者分开。证明只用于排除遮挡，不改变任何控制点、组内次序或颜色，不会添加边线、高光、渐变或栅格遮罩。候选方向有限，不能证明的两条曲线继续拒绝；并不把它们判作已相交，也不把通用 SVG 弧的三次近似当作原弧的分离证据。间隙很小、内部透明笔线或需要真实曲线相交合成的组合不作近似。实机仍须复核字体、边缘抗锯齿及透明混色；这里的云端参考是 Inkscape 和 LibreOffice Impress，不是 Windows PowerPoint。

### 作者的共享样式与局部改色
拿到原始矢量剖面图时，可说「请把这份剖面示意图 SVG 原样转成一页原生可编辑 PowerPoint，保留配色和原有分组，不加高光」。若带材或地层的不同可见对象共用 `.silt { fill:#C39456; }`，它们仍是**不同的原生形状**。先「把第1页形状“svg:SiltLens”的填充色改为#A6658D」，再在新副本中「把第1页标签“svg:AshLabel”的文字改为“Marker seam”，保留原格式」。不按相同 RGB 搜索相邻物件，不把类名当作可编辑对象，不生成未画出的三维界面。

这是单一 SVG 原样转换入口中**静态单类调色表**的窄例外；并不是完整 CSS 或在 PPT 内实时联动的样式表。只有一个根级内嵌纯文本 `style`（可标 text/css），每类一条唯一的 `.name {…}`，作用于带原始 id 的单类 g、基本图形或 text。类属性优先于同名合格的 presentation 属性；元素已有 inline style 仍优先。仅接受十六进制 RGB/none 的 fill 和 stroke、简单 stroke-width/linecap、正的 px 字号及简单无引号英文字体名；最多 32 类、8192 字节样式，回执列出各类源成员数。多类、匿名或悬空/未用类、定义或复用、渐变类、动态/组合选择器、外部表、媒体规则、变量与 important 等不能由此通道解释；请作者提供审定的显式属性稿。低层 `import_svg` 默认仍为严格无样式表；只有显式启用 `static_classes=True` 才采用这一子集。成图仍须与真实源图比较。
