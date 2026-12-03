# SVG 颜色与原生渐变

SVG 文档 importer 支持颜色与 paint server 的明确子集；几何仍是可编辑的 PowerPoint 路径，不插入 SVG/位图。实现位于 `scripts/svg_paint.py`，定义预检和实例化仍通过 `scripts/svg_import.py` 的 `import_svg`。

## 颜色语法

- 保留原有 `#RGB`、`#RRGGBB`、基本颜色名、`none`、`currentColor` 和 `inherit` 行为；`transparent` 表示透明黑。
- 增加逗号形式 `rgb(r,g,b)` / `rgba(r,g,b,a)`。RGB 三个通道必须全是 0–255 数值，或全是 0–100% 百分数；alpha 为 0–1 或 0–100%。混合通道单位、CSS4 空格/slash 形式、HSL、颜色配置文件和未知名称拒绝，不夹取越界值。
- RGBA 自带 alpha 与 `fill-opacity`、`stop-opacity` 分别相乘。渐变 stop 的 sRGB 通道和 alpha 独立插值；透明色不会预乘。输出为 8-bit sRGB 时按最近整数半向上量化。

## 渐变定义和继承

- 根 `<svg>` 的直接子级 `<defs>` 可以含 `linearGradient` / `radialGradient`。paint server 只接受直接的 `<stop>` 子级；每个渐变支持 2–30 个 source stops，offset 必须在 [0,1] 且非递减。
- `href` 或 `xlink:href` 只接受一个 `#id`，且只能指向同类型本地渐变。渐变属性逐项从引用目标继承，本地属性覆盖；本地 stop 列表为空时从目标继承。外部、悬空、异类、循环链和重复 ID 拒绝；所有定义先验证，即使未被绘制。
- `spreadMethod="pad"` 是唯一接受值；`color-interpolation="sRGB"` 是唯一接受值。渐变 fill 只支持形状的 `fill`，不支持 stroke、fallback paint、pattern、filter 或组 opacity 合成。
- presentation `fill="url(#id)"` 与 `fill-opacity` 作为实例参数。stop 中的 `currentColor` 按渐变定义处继承的 `color` 解析；本子集不按每个引用形状重新计算 stop 颜色。

## 坐标到 DrawingML

对线性渐变，以 SVG 起点 `S`、终点 `E` 定义标量场 `t(P)=dot(P-S,E-S)/|E-S|²`。`userSpaceOnUse` 先用定义坐标，再组合 `gradientTransform` 与绘制对象/页面矩阵；`objectBoundingBox` 先用 SVG 真几何包围框矩阵，再组合 `gradientTransform` 与对象矩阵。对最终路径的原生填充框四角计算 `t` 范围，把 source stops 与 pad 端点重参数化到该框的本地色标位置，再由变换后的梯度标量场推导 `a:lin` 方向。这样非方形曲线、viewBox 和组/use 变换共享同一仿射场；仅把 SVG 角度作为 DrawingML 角度会丢掉坐标关系。

SVG 对象包围框使用 `path_geometry.path_bounds` 的曲线真极值。PowerPoint 路径渐变铺在 `Canvas.path` 生成的原生局部填充框上（含控制点 hull）；两者不混作一个边界，输出会重新映射 stop 位置。DrawingML 的 stop 位置量化到 1/100000；若两个有效 source stops 量化后重合则拒绝。

径向目前只接受可精确对应原生 `<a:path path="circle">` 的圆场：`r>0`、`fr=0`、焦点与中心重合、场中心落在原生填充框中心、变换后的场为轴对齐圆，而且 SVG 渐变半径必须等于该填充框的外接圆半径 `hypot(width,height)/2`。`cx/cy/r` 仍按 SVG `gradientUnits` 与 `gradientTransform` 计算；透明 stop alpha 保留。DrawingML `circle` 锚到包围原生填充框的圆，再按 `fillToRect` 收缩中心色区；所以正方形圆形路径若使用 objectBoundingBox 径向渐变，需将 SVG 半径设为约 `70.710678%` 才与外接圆半径匹配，默认 `50%` 并不等价。偏心焦点、旋转/椭圆场或半径不匹配都会报错，不近似成一个圆或线性角度。

每个渐变叶节点的 `metadata.paint_gradient` 保存源渐变 ID、单位模式、source object bbox、gradient-to-page 矩阵、native fill bbox、线性标量场或径向度量及 native parameter range，供独立坐标审计。

径向圆场校验使用完整二次型度量 `Q=A⁻ᵀA⁻¹/r²`：三个系数必须有限、对角项为正、归一化行列式为正，再检查 `Qxx≈Qyy` 且 `Qxy≈0`。仅检查一个方向半径和轴对齐不足以证明圆场；非正方形 objectBoundingBox 或非均匀几何变换会产生需拒绝的椭圆场。非方形路径、反射或非均匀几何变换本身并不禁用圆场，绘制坐标中的完整度量、中心和外接圆半径匹配时仍接受。

## 综合案例和裁剪扩展接口

运行 `examples/build_svg_gradient_benchmark.py --out-dir <新目录>`，生成三个原创科学概念几何、每例两个独立 `<use>` 变体：浓度带、金属薄膜、透明微结构。构建器检查源 ID/实例映射、原生形状/组/渐变数、无图片 audit，并将源 SVG 数值与最终 DrawingML 色标在关键点逐项比较。SVG 不代表测量数据；PowerPoint 显示/编辑/保存重开需单独执行。

下一阶段接入 clipPath 时，几何 API 至少需要：同一最终坐标系下对 path 与闭合裁剪区域做预算受限的矢量相交；返回片段命令、孔洞/拓扑说明、误差上界、变换和片段数；保证绘制顺序。梯度应保留原 paint field，并为裁剪片段按其新的 native fill frame 重算 stop 位置；裁剪边界不能被当成 SVG 原始对象 bbox。

规范依据：[W3C SVG 2 paint servers](https://www.w3.org/TR/SVG2/pservers.html)、[W3C SVG 2 painting](https://www.w3.org/TR/SVG2/painting.html)、[SVG 2 coordinate systems](https://www.w3.org/TR/SVG2/coords.html)；native 方向与 path fill 参考 [DrawingML linear gradient](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lineargradientfill?view=openxml-3.0.1)、[fillToRect](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.filltorectangle?view=openxml-3.0.1) 和 [Microsoft Q&A 对 circle path anchor circle 的说明](https://learn.microsoft.com/en-ie/answers/questions/2248059/non-preset-(a-tilerect)-behaves-strange-in-case-of)。
