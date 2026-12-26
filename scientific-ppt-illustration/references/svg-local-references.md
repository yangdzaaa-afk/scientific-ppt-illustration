# 本地 SVG 组件引用

`scripts/svg_import.py` 可将受限的 SVG 本地组件引用展开为 Scene IR，再由 `SceneCompiler` 生成可编辑的 PowerPoint 原生组和路径。组件定义只复用几何：每次 `<use>` 都产生独立对象，保留源组与绘制顺序，不会把多个位置链接成同一个可编辑对象。

```bash
"$SKILL_PYTHON" -B examples/build_svg_reference_benchmark.py --out-dir <新目录>
```

## 支持范围

- `<defs>` 仅支持放在根 `<svg>` 的直接子级；容器本身只允许 `id`。定义树可包含 `g`、受限 `symbol`、`path`、`rect`、`circle`、`ellipse`、`line`、`polyline`、`polygon` 和嵌套的 `<use>`。
- `<use>` 只接受一个 `href="#id"` 或 `xlink:href="#id"`，引用必须指向文档内的 `g`、受限的 `symbol` 或受支持的基本几何。外部 URI、悬空 ID 和循环引用会报错。其他 `use`、`svg`、文字及不支持的图形元素不能作为目标。
- `<use>` 的 `x` / `y` 只接受 unitless 或 `px` 长度。其 `transform` 按现有 SVG 变换解析器处理，再与 x/y 平移和源组件内部变换组合；引用与嵌套 group 的坐标变换复用同一矩阵内核。
- `<use>` 上的 presentation 属性和受支持的 inline `style` 参与继承；定义组或图形上的本地值覆盖实例继承值。CSS 样式表、`class` 选择器和 CSS transform 不在此范围。
- 每个展开节点获得按显示树遍历顺序确定的唯一 Scene ID。来源 `id` 保留在 `metadata.source_id`；use 容器记录 `reference_source_id` 和自身 `instance_id`，复制出的后代记录 `instance_path`，可据此映射同一来源组件的多个可编辑实例。

### 明确视口的本地 symbol

在根 `defs` 内声明带 ID 与正数 `viewBox` 的 `symbol`。每个 `use` 必须显式给出正数宽高（unitless/px）。先应用实例的 x/y 和变换，再按符号自己的 viewBox、`preserveAspectRatio` 映射到该视口；支持九种 meet 对齐和 none，不支持 slice、百分比、refX/refY、外链或隐式宽高。各实例与后代保留独立原生身份；符号组元数据记录视口、对齐和 overflow。没有明确 viewBox 的符号不会被当作普通组。

默认或明确的 `overflow="hidden"` 使用已有的可选几何裁剪器，把**实际实例视口**（不是 viewBox 边界）之外的纯色填充和描边裁掉。得到的是带预算的静态可编辑轮廓，不是动态遮罩；新建裁剪采用与普通 clipPath 相同的形状/描边/拓扑限制，遇到不支持的曲线或无几何后端会拒绝。显式 `overflow="visible"` 不进行这种裁剪。符号内 paint server、被裁文字、定义自身的复合 clip-path 以及未声明支持的属性拒绝；不凭外观猜测默认尺寸或用图片代替符号。这不是完整 SVG symbol 实现。

实例可组合受限本地 [clipPath](svg-clipping.md)；其 userSpaceOnUse 裁剪框也包含该 use 的 x/y 平移。被裁纯色描边按 [描边裁剪](svg-stroke-clipping.md) 在原局部坐标展开面积，再应用完整实例仿射矩阵并裁剪；填充与描边保留独立 paint 角色、alpha 和 instance_path，原始 bbox 不含展开描边。生成结果是静态原生轮廓，修改某个实例不会重算 clip 或线宽，也不会更新其他实例。未裁可见描边仍限累计 similarity 变换。

本地符号实例以外，仍拒绝嵌套 SVG 视口、CSS、mask、pattern、filter、被裁文字、图像、外部链接、几何百分比和物理单位、非 unitless/px use 偏移，以及其他 SVG 子视口裁剪。被裁渐变、dash/markers/vector-effect/paint-order/context paint 和零长度点端帽仍拒绝。渐变默认严格拒绝；显式 `native-approximation` 输出的范围与未校准显示限制见 [svg-gradients.md](svg-gradients.md)。未知元素、属性、样式字段和重复 XML ID 不会跳过。源 XML 元素和 path 命令在解析时受限；展开 Scene 节点、层级、paint 角色和输出命令同样受 `import_svg` 与裁剪适配器的预算约束。局部采样、完整仿射放大、源弧转 cubic、布尔与原生量化的误差范围分开记录，不保证理想源拓扑。

算法边界参考 [W3C SVG 2 文档结构：use element](https://www.w3.org/TR/SVG2/struct.html#UseElement) 的实例树、x/y 和继承说明。这里实现的是明确列出的原生几何子集，不是完整 SVG 渲染器。
